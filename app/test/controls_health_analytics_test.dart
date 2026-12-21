import 'package:ai_agent_cripto_app/core/network/api_exceptions.dart';
import 'package:ai_agent_cripto_app/core/theme/phantom_theme.dart';
import 'package:ai_agent_cripto_app/models/models.dart';
import 'package:ai_agent_cripto_app/screens/dashboard_screen.dart';
import 'package:ai_agent_cripto_app/screens/portfolio_audit_screen.dart';
import 'package:ai_agent_cripto_app/services/config_storage.dart';
import 'package:ai_agent_cripto_app/state/app_controller.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'fakes/fake_app_update_service.dart';
import 'fakes/fake_trading_api_service.dart';

void main() {
  Future<AppController> buildController(FakeTradingApiService api) async {
    final store = InMemoryStringStore();
    final storage = ConfigStorage(secureStore: store, localStore: store);
    await storage.save(
      baseUrl: 'http://10.0.2.2:8000',
      apiToken: 'upgrade-ui-token',
    );
    final controller = AppController(
      storage: storage,
      apiService: api,
      updateService: FakeAppUpdateService(),
      clock: () => DateTime(2026, 12, 21, 10, 0),
    );
    await controller.initialize();
    return controller;
  }

  testWidgets(
    'Dashboard health strip shows mode, failover, monitor age, and toggles pause with confirmation at 412x915',
    (WidgetTester tester) async {
      tester.view.physicalSize = const Size(412, 915);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final api = FakeTradingApiService(
        initialSystemHealth: FakeTradingApiService.defaultSystemHealth(
          tradingMode: 'PAPER',
          pauseNewEntries: false,
          hasRecentFailover: true,
          lastMonitorAgeSeconds: 22,
        ),
      );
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

      expect(find.byKey(const Key('system_health_strip')), findsOneWidget);
      expect(find.byKey(const Key('health_failover_badge')), findsOneWidget);
      expect(find.text('Failover'), findsOneWidget);
      expect(find.text('Monitor: há 22s'), findsOneWidget);
      expect(find.text('Ativo'), findsOneWidget);

      // Tap pause pill -> confirmation dialog explaining SL/TP stays active.
      await tester.tap(find.byKey(const Key('pause_entries_toggle')));
      await tester.pumpAndSettle();
      expect(find.text('Pausar novas entradas?'), findsOneWidget);
      expect(
        find.textContaining('SL/TP de 60s'),
        findsOneWidget,
      );

      await tester.tap(find.text('Pausar'));
      await tester.pumpAndSettle();

      expect(api.calls.contains('setPauseNewEntries:true'), isTrue);
      expect(find.text('Entradas Pausadas'), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'Open position card manual close shows confirmation dialog, calls API, and refreshes state at 412x915',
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
            body: PortfolioAuditScreen(
              controller: controller,
              onOpenSettings: () {},
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('close_position_pos-1')), findsOneWidget);
      await tester.tap(find.byKey(const Key('close_position_pos-1')));
      await tester.pumpAndSettle();

      expect(find.text('Fechar BTC/USDT?'), findsOneWidget);
      expect(find.textContaining('Modo: PAPER'), findsOneWidget);
      expect(find.textContaining('P&L estimado: +1.45 USDT'), findsOneWidget);

      await tester.tap(find.text('Fechar Posição'));
      await tester.pumpAndSettle();

      expect(api.lastClosedPositionId, 'pos-1');
      expect(find.text('Sem posições abertas'), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'Portfolio 4 segments navigate without overflow and render Análise cards and empty state at 412x915',
    (WidgetTester tester) async {
      tester.view.physicalSize = const Size(412, 915);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final api = FakeTradingApiService(
        initialAnalytics: const PortfolioAnalyticsData(
          days: 30,
          totalClosedTrades: 3,
          winCount: 2,
          lossCount: 1,
          totalRealizedPnlQuote: '15.00000000',
          winRatePct: '66.67',
          profitFactor: '2.50',
          totalFeesQuote: '0.45000000',
          avgSlippagePct: '0.0500',
          avgSlippageBps: '5.00',
          bySymbol: [
            SymbolAnalyticsItem(
              symbol: 'BTC/USDT',
              tradeCount: 2,
              winCount: 2,
              lossCount: 0,
              winRatePct: '100.00',
              totalPnlQuote: '25.00000000',
              avgPnlQuote: '12.50000000',
              source: 'WHITELIST',
            ),
            SymbolAnalyticsItem(
              symbol: 'DOGE/USDT',
              tradeCount: 1,
              winCount: 0,
              lossCount: 1,
              winRatePct: '0.00',
              totalPnlQuote: '-10.00000000',
              avgPnlQuote: '-10.00000000',
              source: 'SCANNER',
            ),
          ],
          bySource: [
            SourceAnalyticsItem(
              source: 'WHITELIST',
              tradeCount: 2,
              winCount: 2,
              lossCount: 0,
              winRatePct: '100.00',
              totalPnlQuote: '25.00000000',
            ),
            SourceAnalyticsItem(
              source: 'SCANNER',
              tradeCount: 1,
              winCount: 0,
              lossCount: 1,
              winRatePct: '0.00',
              totalPnlQuote: '-10.00000000',
            ),
          ],
          byExitReason: [
            ExitReasonAnalyticsItem(
              reason: 'TAKE_PROFIT',
              tradeCount: 1,
              winCount: 1,
              lossCount: 0,
              winRatePct: '100.00',
              totalPnlQuote: '15.00000000',
            ),
            ExitReasonAnalyticsItem(
              reason: 'MANUAL',
              tradeCount: 1,
              winCount: 1,
              lossCount: 0,
              winRatePct: '100.00',
              totalPnlQuote: '10.00000000',
            ),
            ExitReasonAnalyticsItem(
              reason: 'STOP_LOSS',
              tradeCount: 1,
              winCount: 0,
              lossCount: 1,
              winRatePct: '0.00',
              totalPnlQuote: '-10.00000000',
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

      // Switch to 4th sub-tab: Análise.
      await tester.tap(find.byKey(const Key('portfolio_seg_analytics')));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('analytics_execution_card')), findsOneWidget);
      expect(find.text('2.50'), findsOneWidget);
      expect(find.text('0.45 USDT'), findsOneWidget);
      expect(find.text('5.0 bps'), findsOneWidget);
      expect(find.byKey(const Key('analytics_source_comparison')), findsOneWidget);
      expect(find.text('Whitelist'), findsOneWidget);
      expect(find.text('Scanner'), findsOneWidget);
      expect(find.text('Take Profit (1)'), findsOneWidget);
      expect(find.text('Fecho Manual (1)'), findsOneWidget);
      expect(find.text('Stop Loss (1)'), findsOneWidget);
      expect(find.text('WL'), findsOneWidget);
      expect(find.text('SC'), findsOneWidget);

      // Filter toggle Tudo triggers API with days == null.
      await tester.tap(find.byKey(const Key('analytics_filter_all')));
      await tester.pumpAndSettle();
      expect(api.lastAnalyticsDays, isNull);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'Degrades silently on 404 from health-summary and analytics endpoints',
    (WidgetTester tester) async {
      tester.view.physicalSize = const Size(412, 915);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final api = FakeTradingApiService()
        ..systemHealthError = const NotFoundException('Not Found')
        ..analyticsError = const NotFoundException('Not Found');
      final controller = await buildController(api);
      addTearDown(controller.dispose);

      await tester.pumpWidget(
        MaterialApp(
          theme: buildPhantomTheme(),
          home: Scaffold(
            body: PortfolioAuditScreen(
              controller: controller,
              onOpenSettings: () {},
              selectedTab: PortfolioAuditTab.analytics,
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(controller.errorMessage, isNull);
      expect(controller.systemHealth, isNull);
      expect(find.text('Análise indisponível'), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );
}
