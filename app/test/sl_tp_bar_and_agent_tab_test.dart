import 'package:ai_agent_cripto_app/core/network/api_exceptions.dart';
import 'package:ai_agent_cripto_app/core/theme/phantom_theme.dart';
import 'package:ai_agent_cripto_app/models/models.dart';
import 'package:ai_agent_cripto_app/screens/portfolio_audit_screen.dart';
import 'package:ai_agent_cripto_app/services/config_storage.dart';
import 'package:ai_agent_cripto_app/state/app_controller.dart';
import 'package:ai_agent_cripto_app/widgets/position_sl_tp_bar.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'fakes/fake_app_update_service.dart';
import 'fakes/fake_trading_api_service.dart';

void main() {
  group('PositionSlTpBar math', () {
    test('computeProgress clamps below SL to 0.0 and above TP to 1.0', () {
      expect(
        PositionSlTpBar.computeProgress(
          currentPrice: 90,
          stopLossPrice: 95,
          takeProfitPrice: 115,
        ),
        0.0,
      );
      expect(
        PositionSlTpBar.computeProgress(
          currentPrice: 120,
          stopLossPrice: 95,
          takeProfitPrice: 115,
        ),
        1.0,
      );
      expect(
        PositionSlTpBar.computeProgress(
          currentPrice: 105,
          stopLossPrice: 95,
          takeProfitPrice: 115,
        ),
        closeTo(0.5, 1e-9),
      );
    });

    test('computeEntryProgress returns marker only when SL < entry < TP', () {
      expect(
        PositionSlTpBar.computeEntryProgress(
          entryPrice: 100,
          stopLossPrice: 90,
          takeProfitPrice: 110,
        ),
        closeTo(0.5, 1e-9),
      );
      expect(
        PositionSlTpBar.computeEntryProgress(
          entryPrice: 90,
          stopLossPrice: 90,
          takeProfitPrice: 110,
        ),
        isNull,
      );
      expect(
        PositionSlTpBar.computeEntryProgress(
          entryPrice: 115,
          stopLossPrice: 90,
          takeProfitPrice: 110,
        ),
        isNull,
      );
      expect(
        PositionSlTpBar.computeEntryProgress(
          entryPrice: null,
          stopLossPrice: 90,
          takeProfitPrice: 110,
        ),
        isNull,
      );
    });
  });

  group('PositionSlTpBar widget', () {
    testWidgets('renders SL/TP labels, distances, and entry marker', (
      WidgetTester tester,
    ) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: buildPhantomTheme(),
          home: const Scaffold(
            body: Padding(
              padding: EdgeInsets.all(16),
              child: PositionSlTpBar(
                stopLossPrice: 95,
                takeProfitPrice: 110,
                currentPrice: 100,
                entryPrice: 98,
                stopLossLabel: '95.00',
                takeProfitLabel: '110.00',
              ),
            ),
          ),
        ),
      );

      expect(find.text('SL'), findsOneWidget);
      expect(find.text('TP'), findsOneWidget);
      expect(find.text('-5.0%'), findsOneWidget);
      expect(find.text('+10.0%'), findsOneWidget);
      expect(find.text('95.00'), findsOneWidget);
      expect(find.text('110.00'), findsOneWidget);
      expect(find.byKey(const Key('sl_tp_current_dot')), findsOneWidget);
      expect(find.byKey(const Key('sl_tp_entry_marker')), findsOneWidget);
    });

    testWidgets('omits bar safely when SL/TP missing or TP <= SL', (
      WidgetTester tester,
    ) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: buildPhantomTheme(),
          home: const Scaffold(
            body: Column(
              children: [
                PositionSlTpBar(
                  stopLossPrice: null,
                  takeProfitPrice: 110,
                  currentPrice: 100,
                ),
                PositionSlTpBar(
                  stopLossPrice: 100,
                  takeProfitPrice: null,
                  currentPrice: 100,
                ),
                PositionSlTpBar(
                  stopLossPrice: 110,
                  takeProfitPrice: 100,
                  currentPrice: 105,
                ),
              ],
            ),
          ),
        ),
      );

      expect(find.byKey(const Key('sl_tp_current_dot')), findsNothing);
      expect(find.text('SL'), findsNothing);
      expect(find.text('TP'), findsNothing);
    });
  });

  group('PortfolioAuditScreen SL/TP bar & Agent tab', () {
    Future<AppController> buildController(FakeTradingApiService api) async {
      final store = InMemoryStringStore();
      final storage = ConfigStorage(secureStore: store, localStore: store);
      await storage.save(
        baseUrl: 'http://10.0.2.2:8000',
        apiToken: 'agent-tab-test-token',
      );
      final controller = AppController(
        storage: storage,
        apiService: api,
        updateService: FakeAppUpdateService(),
        clock: () => DateTime(2026, 12, 20, 14, 0),
      );
      await controller.initialize();
      return controller;
    }

    testWidgets(
      'renders SL-TP bar in Positions and status panel, badges, and filters in Agent tab',
      (WidgetTester tester) async {
        tester.view.physicalSize = const Size(412, 915);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);

        final api = FakeTradingApiService(
          initialAgentStatus: AgentStatusData(
            hybridTrigger: HybridTriggerStatus(
              enabled: true,
              triggersUsedToday: 2,
              maxTriggersPerDay: 8,
              priceChangePctThreshold: 3.0,
              windowMinutes: 60,
              cooldownMinutes: 120,
              lastTriggerAt: DateTime.utc(2026, 12, 20, 13, 30),
              lastTriggerSymbol: 'SOL/USDT',
              lastTriggerReason: '+3.40% in 60m',
            ),
            slCooldowns: [
              SlCooldownItem(
                symbol: 'BNB/USDT',
                remainingSeconds: 5 * 3600 + 20 * 60,
                expiresAt: DateTime.utc(2026, 12, 20, 19, 20),
              ),
            ],
          ),
          initialAgentRuns: [
            AgentRunItem(
              id: 'run-hybrid',
              symbol: 'SOL/USDT',
              timeframe: '4h',
              provider: 'gemini',
              modelName: 'gemini-3.5-flash-lite',
              status: 'SUCCESS',
              latencyMs: 1200,
              totalTokens: 950,
              triggerSource: 'hybrid_event',
              triggerReason: '+3.40% in 60m',
              signalAction: 'BUY',
              signalStatus: 'EXECUTED',
              createdAt: DateTime.utc(2026, 12, 20, 13, 30),
            ),
            AgentRunItem(
              id: 'run-sched-hold',
              symbol: 'ETH/USDT',
              timeframe: '4h',
              provider: 'gemini',
              modelName: 'gemini-3.5-flash-lite',
              status: 'SUCCESS',
              latencyMs: 900,
              totalTokens: 700,
              triggerSource: 'scheduled',
              signalAction: 'HOLD',
              signalStatus: 'APPROVED',
              createdAt: DateTime.utc(2026, 12, 20, 12, 0),
            ),
            AgentRunItem(
              id: 'run-err',
              symbol: 'BTC/USDT',
              timeframe: '4h',
              provider: 'gemini',
              modelName: 'gemini-3.5-flash-lite',
              status: 'PROVIDER_ERROR',
              latencyMs: 2000,
              triggerSource: 'scheduled',
              errorMessage: 'HTTP 503 Service Unavailable',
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
              body: PortfolioAuditScreen(
                controller: controller,
                onOpenSettings: () {},
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        // Open position card includes SL-TP bar.
        expect(find.byKey(const Key('sl_tp_bar_pos-1')), findsOneWidget);
        expect(find.byKey(const Key('sl_tp_current_dot')), findsOneWidget);

        // Switch to Agent tab.
        await tester.tap(find.byKey(const Key('portfolio_seg_agent')));
        await tester.pumpAndSettle();

        // Compact status panel shows hybrid quota, last event, and Cooldown SL chip.
        expect(find.byKey(const Key('agent_status_panel')), findsOneWidget);
        expect(find.text('Híbrido: 2/8 hoje'), findsOneWidget);
        expect(find.text('≥ 3.0% / 60m'), findsOneWidget);
        expect(find.text('Último: SOL/USDT · +3.40% in 60m'), findsOneWidget);
        expect(find.text('BNB/USDT · 5h 20m'), findsOneWidget);

        // Origin badges distinguish hybrid_event vs scheduled.
        expect(find.text('Híbrido'), findsOneWidget);
        expect(find.text('4h'), findsNWidgets(2));
        expect(find.text('+3.40% in 60m'), findsOneWidget);

        // Quick filters with counts.
        expect(find.text('Todas (3)'), findsOneWidget);
        expect(find.text('Trades (1)'), findsOneWidget);
        expect(find.text('Erros (1)'), findsOneWidget);
        expect(find.text('Híbrido (1)'), findsOneWidget);

        // Filter: Trades -> only SOL/USDT run visible.
        await tester.tap(find.byKey(const Key('agent_filter_trades')));
        await tester.pumpAndSettle();
        expect(find.text('SOL/USDT'), findsOneWidget);
        expect(find.text('ETH/USDT'), findsNothing);
        expect(find.text('BTC/USDT'), findsNothing);

        // Filter: Erros -> only BTC/USDT error visible.
        await tester.tap(find.byKey(const Key('agent_filter_errors')));
        await tester.pumpAndSettle();
        expect(find.text('BTC/USDT'), findsOneWidget);
        expect(find.text('SOL/USDT'), findsNothing);

        // Filter: Híbrido -> only SOL/USDT hybrid event visible.
        await tester.ensureVisible(find.byKey(const Key('agent_filter_hybrid')));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('agent_filter_hybrid')));
        await tester.pumpAndSettle();
        expect(find.text('SOL/USDT'), findsOneWidget);
        expect(find.text('BTC/USDT'), findsNothing);

        // Verify no overflow exceptions occurred.
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'shows friendly empty state for Híbrido filter and degrades gracefully on 404 agent status',
      (WidgetTester tester) async {
        tester.view.physicalSize = const Size(412, 915);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);

        final api = FakeTradingApiService(
          initialAgentRuns: [
            AgentRunItem(
              id: 'run-only-sched',
              symbol: 'ETH/USDT',
              timeframe: '4h',
              provider: 'mock',
              modelName: 'mock-v1',
              status: 'SUCCESS',
              latencyMs: 12,
              triggerSource: 'scheduled',
              signalAction: 'HOLD',
              createdAt: DateTime.utc(2026, 12, 20, 12, 0),
            ),
          ],
        )..agentStatusError = const NotFoundException('Not Found');

        final controller = await buildController(api);
        addTearDown(controller.dispose);

        await tester.pumpWidget(
          MaterialApp(
            theme: buildPhantomTheme(),
            home: Scaffold(
              body: PortfolioAuditScreen(
                controller: controller,
                onOpenSettings: () {},
                selectedTab: PortfolioAuditTab.agent,
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        // No blocking error and no status panel when endpoint returned 404.
        expect(controller.errorMessage, isNull);
        expect(find.byKey(const Key('agent_status_panel')), findsNothing);
        expect(find.text('ETH/USDT'), findsOneWidget);

        // Tapping Híbrido filter with 0 matches shows friendly empty state.
        await tester.ensureVisible(find.byKey(const Key('agent_filter_hybrid')));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('agent_filter_hybrid')));
        await tester.pumpAndSettle();
        expect(find.text('Sem eventos híbridos neste histórico'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );
  });
}
