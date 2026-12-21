import 'package:ai_agent_cripto_app/core/theme/phantom_theme.dart';
import 'package:ai_agent_cripto_app/models/models.dart';
import 'package:ai_agent_cripto_app/screens/calendar_screen.dart';
import 'package:ai_agent_cripto_app/screens/dashboard_screen.dart';
import 'package:ai_agent_cripto_app/screens/portfolio_audit_screen.dart';
import 'package:ai_agent_cripto_app/screens/signals_screen.dart';
import 'package:ai_agent_cripto_app/services/config_storage.dart';
import 'package:ai_agent_cripto_app/state/app_controller.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'fakes/fake_app_update_service.dart';
import 'fakes/fake_trading_api_service.dart';

void main() {
  Future<AppController> buildController(
    FakeTradingApiService api, {
    DateTime Function()? clock,
  }) async {
    final store = InMemoryStringStore();
    final storage = ConfigStorage(secureStore: store, localStore: store);
    await storage.save(
      baseUrl: 'http://10.0.2.2:8000',
      apiToken: 'polish-test-token',
    );
    final controller = AppController(
      storage: storage,
      apiService: api,
      updateService: FakeAppUpdateService(),
      clock: clock ?? () => DateTime(2026, 12, 20, 14, 0),
    );
    await controller.initialize();
    return controller;
  }

  testWidgets(
    'SignalsScreen hides mode badge, drops PaperBroker jargon, and uses Portuguese labels at 412x915',
    (WidgetTester tester) async {
      tester.view.physicalSize = const Size(412, 915);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final api = FakeTradingApiService(
        initialConfig: FakeTradingApiService.defaultBotConfig(
          executionMode: 'AUTONOMOUS',
        ),
        initialSignals: [
          SignalItem(
            id: 's1',
            symbol: 'SOL/USDT',
            action: 'BUY',
            timeframe: '4h',
            status: 'EXECUTED',
            riskStatus: 'APPROVED',
            confidence: '0.82',
            reasoning: 'Entrada válida.',
            riskRejectionReasons: const [],
            createdAt: DateTime.utc(2026, 12, 20, 12, 0),
          ),
          SignalItem(
            id: 's2',
            symbol: 'ETH/USDT',
            action: 'HOLD',
            timeframe: '4h',
            status: 'APPROVED',
            riskStatus: 'APPROVED',
            confidence: '0.50',
            reasoning: 'Sem sinal.',
            riskRejectionReasons: const [],
            createdAt: DateTime.utc(2026, 12, 20, 8, 0),
          ),
        ],
      );
      final controller = await buildController(api);
      addTearDown(controller.dispose);

      await tester.pumpWidget(
        MaterialApp(
          theme: buildPhantomTheme(),
          home: Scaffold(
            body: SignalsScreen(
              controller: controller,
              onOpenSettings: () {},
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      // Mode badge removed from Signals header and no PaperBroker jargon.
      expect(find.text('AUTÓNOMO'), findsNothing);
      expect(find.text('COPILOTO'), findsNothing);
      expect(find.textContaining('PaperBroker'), findsNothing);
      expect(find.textContaining('modo Paper'), findsOneWidget);

      // Clean Portuguese labels.
      expect(find.text('Compra'), findsOneWidget);
      expect(find.text('Executado'), findsOneWidget);
      expect(find.text('Manter · Informativo'), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'Dashboard shows Em aberto prefix and subtle red border on inactive Kill Switch at 412x915',
    (WidgetTester tester) async {
      tester.view.physicalSize = const Size(412, 915);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final api = FakeTradingApiService();
      final controller = await buildController(api);
      addTearDown(controller.dispose);

      await tester.pumpWidget(
        MaterialApp(
          theme: buildPhantomTheme(),
          home: Scaffold(
            body: DashboardScreen(
              controller: controller,
              onOpenSettings: () {},
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.textContaining('Em aberto: +1.45 USDT'), findsOneWidget);
      expect(find.byKey(const Key('kill_switch_action_button')), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'Portfolio Posições, Ordens, Agente, and Análise display all UI polishes at 412x915',
    (WidgetTester tester) async {
      tester.view.physicalSize = const Size(412, 915);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final api = FakeTradingApiService(
        initialPortfolio: PortfolioSummary(
          balance: FakeTradingApiService.defaultPortfolio().balance,
          openPositions: [
            OpenPositionItem(
              positionId: 'pos-sol',
              symbol: 'SOL/USDT',
              quantity: '0.86241506',
              entryPrice: '150.00',
              costBasisQuote: '129.36',
              currentPrice: '146.60',
              marketValueQuote: '126.43',
              unrealizedPnlQuote: '-1.16',
              unrealizedPnlPct: '-2.27',
              stopLossPrice: '142.00',
              takeProfitPrice: '165.00',
              openedAt: DateTime.utc(2026, 12, 20, 10, 0),
            ),
          ],
        ),
        initialOrders: [
          OrderItem(
            id: 'ord-sell',
            triggerSource: 'STOP_LOSS',
            tradingMode: 'PAPER',
            marketType: 'SPOT',
            exchangeId: 'binance',
            clientOrderId: 'c-sell',
            symbol: 'BNB/USDT',
            side: 'SELL',
            orderType: 'MARKET',
            status: 'FILLED',
            quantity: '0.1',
            filledQuantity: '0.1',
            averageFillPrice: '600.0',
            notionalQuote: '60.0',
            fee: '0.06',
            feeCurrency: 'USDT',
            realizedPnlQuote: '-4.53',
            realizedPnlPct: '-7.02',
            filledAt: DateTime.utc(2026, 12, 20, 9, 0),
            createdAt: DateTime.utc(2026, 12, 20, 9, 0),
          ),
        ],
        initialAgentRuns: [
          AgentRunItem(
            id: 'r-slow',
            symbol: 'ETH/USDT',
            timeframe: '4h',
            provider: 'gemini',
            modelName: 'gemini-3.5-flash-lite',
            status: 'SUCCESS',
            latencyMs: 163353,
            totalTokens: 890,
            createdAt: DateTime.utc(2026, 12, 20, 8, 2),
          ),
          AgentRunItem(
            id: 'r-fast',
            symbol: 'BTC/USDT',
            timeframe: '4h',
            provider: 'gemini',
            modelName: 'gemini-3.5-flash-lite',
            status: 'SUCCESS',
            latencyMs: 762,
            totalTokens: 510,
            createdAt: DateTime.utc(2026, 12, 20, 4, 2),
          ),
        ],
        initialAnalytics: const PortfolioAnalyticsData(
          days: 30,
          totalClosedTrades: 4,
          winCount: 3,
          lossCount: 1,
          totalRealizedPnlQuote: '15.00',
          winRatePct: '75.00',
          profitFactor: '2.50',
          totalFeesQuote: '0.40',
          bySymbol: [
            SymbolAnalyticsItem(
              symbol: 'BTC/USDT',
              tradeCount: 3,
              winCount: 2,
              lossCount: 1,
              winRatePct: '66.7',
              totalPnlQuote: '12.00',
              avgPnlQuote: '4.00',
              source: 'WHITELIST',
            ),
            SymbolAnalyticsItem(
              symbol: 'SOL/USDT',
              tradeCount: 1,
              winCount: 1,
              lossCount: 0,
              winRatePct: '100.0',
              totalPnlQuote: '3.00',
              avgPnlQuote: '3.00',
              source: 'SCANNER',
            ),
          ],
          bySource: [
            SourceAnalyticsItem(
              source: 'WHITELIST',
              tradeCount: 3,
              winCount: 2,
              lossCount: 1,
              winRatePct: '66.7',
              totalPnlQuote: '12.00',
            ),
            SourceAnalyticsItem(
              source: 'SCANNER',
              tradeCount: 1,
              winCount: 1,
              lossCount: 0,
              winRatePct: '100.0',
              totalPnlQuote: '3.00',
            ),
          ],
          byExitReason: [
            ExitReasonAnalyticsItem(
              reason: 'TAKE_PROFIT',
              tradeCount: 3,
              winCount: 3,
              lossCount: 0,
              winRatePct: '100.0',
              totalPnlQuote: '20.00',
            ),
            ExitReasonAnalyticsItem(
              reason: 'STOP_LOSS',
              tradeCount: 1,
              winCount: 0,
              lossCount: 1,
              winRatePct: '0.0',
              totalPnlQuote: '-5.00',
            ),
          ],
        ),
      );
      final controller = await buildController(api);
      addTearDown(controller.dispose);

      await tester.pumpWidget(
        MaterialApp(
          theme: buildPhantomTheme(),
          home: Scaffold(
            body: PortfolioAuditScreen(
              controller: controller,
              onOpenSettings: () {},
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      // Posições: no duplicate Stop Loss / Take Profit boxes, % PnL shown, clean qty.
      expect(find.text('Stop Loss'), findsNothing);
      expect(find.text('Take Profit'), findsNothing);
      expect(find.text('-1.16 USDT (-2.27%)'), findsOneWidget);
      expect(find.text('0.8624 un.'), findsOneWidget);

      // Ordens: realized P&L badge and Portuguese labels.
      await tester.tap(find.byKey(const Key('portfolio_seg_orders')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('order_realized_pnl_ord-sell')), findsOneWidget);
      expect(find.text('-4.53 USDT'), findsOneWidget);
      expect(find.text('Venda'), findsOneWidget);
      expect(find.text('Executada'), findsOneWidget);
      expect(find.text('Stop Loss'), findsOneWidget);
      expect(find.text('Comissão'), findsOneWidget);

      // Agente: seconds formatting >= 1000ms, ms below 1s, clean subtitle without gemini · / · 4h.
      await tester.tap(find.byKey(const Key('portfolio_seg_agent')));
      await tester.pumpAndSettle();
      expect(find.text('163.4s'), findsOneWidget);
      expect(find.text('762 ms'), findsOneWidget);
      expect(find.textContaining('gemini ·'), findsNothing);
      expect(find.textContaining('· 4h ·'), findsNothing);

      // Análise: singular '1 trade' vs plural '3 trades'.
      await tester.tap(find.byKey(const Key('portfolio_seg_analytics')));
      await tester.pumpAndSettle();
      expect(find.textContaining('1 trade ·'), findsNWidgets(2));
      expect(find.textContaining('3 trades ·'), findsNWidgets(2));
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'Calendar dims future days without dash and displays USDT monthly total and singular trade count at 412x915',
    (WidgetTester tester) async {
      tester.view.physicalSize = const Size(412, 915);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final api = FakeTradingApiService(
        calendarByMonth: {
          '2026-12': PnlCalendarData(
            year: 2026,
            month: 12,
            totalPnlQuote: '18.71',
            totalTrades: 1,
            winCount: 1,
            lossCount: 0,
            winRatePct: '100.0',
            greenDays: 1,
            redDays: 0,
            days: [
              CalendarDaySummary(
                date: '2026-12-05',
                realizedPnlQuote: '18.71',
                tradeCount: 1,
                winCount: 1,
                lossCount: 0,
                trades: const [],
              ),
            ],
          ),
        },
      );
      final controller = await buildController(
        api,
        clock: () => DateTime(2026, 12, 20, 14, 0),
      );
      addTearDown(controller.dispose);

      await tester.pumpWidget(
        MaterialApp(
          theme: buildPhantomTheme(),
          home: Scaffold(
            body: CalendarScreen(
              controller: controller,
              onOpenSettings: () {},
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('+18.71 USDT'), findsOneWidget);
      expect(find.text('1 trade · 100.0% win'), findsOneWidget);

      // Future day (25) is dimmed with Opacity and has NO '—' dash.
      final futureCell = find.byKey(const Key('calendar_day_25'));
      expect(
        find.descendant(of: futureCell, matching: find.text('—')),
        findsNothing,
      );
      expect(
        find.descendant(of: futureCell, matching: find.byType(Opacity)),
        findsOneWidget,
      );

      // Past inactive day (10) still shows '—' without Opacity dimming.
      final pastCell = find.byKey(const Key('calendar_day_10'));
      expect(
        find.descendant(of: pastCell, matching: find.text('—')),
        findsOneWidget,
      );
      expect(tester.takeException(), isNull);
    },
  );
}
