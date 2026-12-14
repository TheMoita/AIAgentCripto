import 'package:ai_agent_cripto_app/app.dart';
import 'package:ai_agent_cripto_app/core/network/api_exceptions.dart';
import 'package:ai_agent_cripto_app/screens/dashboard_screen.dart';
import 'package:ai_agent_cripto_app/screens/settings_screen.dart';
import 'package:ai_agent_cripto_app/screens/signals_screen.dart';
import 'package:ai_agent_cripto_app/services/config_storage.dart';
import 'package:ai_agent_cripto_app/state/app_controller.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'fakes/fake_app_update_service.dart';
import 'fakes/fake_trading_api_service.dart';

Future<({AppController controller, FakeTradingApiService api})> _buildTestApp(
  WidgetTester tester, {
  FakeTradingApiService? fakeApi,
  Duration cyclePollInterval = const Duration(seconds: 3),
}) async {
  final store = InMemoryStringStore();
  final storage = ConfigStorage(secureStore: store, localStore: store);
  await storage.save(
    baseUrl: 'http://10.0.2.2:8000',
    apiToken: 'test-bearer-token',
  );
  final api = fakeApi ?? FakeTradingApiService();
  final controller = AppController(
    storage: storage,
    apiService: api,
    updateService: FakeAppUpdateService(),
    cyclePollInterval: cyclePollInterval,
  );
  addTearDown(controller.dispose);
  await controller.initialize();
  await tester.pumpWidget(AIAgentCriptoApp(controller: controller));
  await tester.pumpAndSettle();
  return (controller: controller, api: api);
}

void main() {
  testWidgets('Dashboard Kill Switch requires explicit confirmation dialog', (
    WidgetTester tester,
  ) async {
    final setup = await _buildTestApp(tester);
    final dashboardScrollable = find.descendant(
      of: find.byType(DashboardScreen),
      matching: find.byType(Scrollable),
    );

    expect(find.text('KILL SWITCH OFF'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.byKey(const Key('kill_switch_action_button')),
      200,
      scrollable: dashboardScrollable,
    );
    await tester.tap(find.byKey(const Key('kill_switch_action_button')));
    await tester.pumpAndSettle();

    // Dialog shown; cancelling does NOT call API
    expect(find.text('Ativar Kill Switch?'), findsOneWidget);
    await tester.tap(find.text('Cancelar'));
    await tester.pumpAndSettle();
    expect(setup.api.lastKillSwitchValue, isNull);

    // Re-open and confirm
    await tester.tap(find.byKey(const Key('kill_switch_action_button')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Ativar'));
    await tester.pumpAndSettle();

    expect(setup.api.lastKillSwitchValue, isTrue);
    expect(find.text('Desativar Kill Switch'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.text('KILL SWITCH ON'),
      -200,
      scrollable: dashboardScrollable,
    );
    expect(find.text('KILL SWITCH ON'), findsOneWidget);
  });

  testWidgets('Copilot approve & reject flows and 409 Conflict handling', (
    WidgetTester tester,
  ) async {
    final fakeApi = FakeTradingApiService();
    await _buildTestApp(tester, fakeApi: fakeApi);

    // Switch to Tab 2 (Sinais)
    await tester.tap(find.text('Sinais'));
    await tester.pumpAndSettle();

    final signalsScrollable = find.descendant(
      of: find.byType(SignalsScreen),
      matching: find.byType(Scrollable),
    ).first;

    expect(find.text('Pendentes de Aprovação (1)'), findsOneWidget);

    // Scroll down to verify HOLD informativo card in history without APPROVED badge
    await tester.scrollUntilVisible(
      find.text('HOLD · Informativo'),
      200,
      scrollable: signalsScrollable,
    );
    expect(find.text('HOLD · Informativo'), findsOneWidget);
    expect(find.text('APPROVED'), findsNothing);

    // Verify all 4 filter chips fit on a single horizontal row inside SingleChildScrollView
    expect(find.byKey(const Key('signal_filters_scroll')), findsOneWidget);
    final todosCenterY = tester.getCenter(find.text('Todos')).dy;
    final pendentesCenterY = tester.getCenter(find.text('Pendentes')).dy;
    final executadosCenterY = tester.getCenter(find.text('Executados')).dy;
    final bloqueadosCenterY = tester.getCenter(find.text('Bloqueados')).dy;
    expect(pendentesCenterY, closeTo(todosCenterY, 1.0));
    expect(executadosCenterY, closeTo(todosCenterY, 1.0));
    expect(bloqueadosCenterY, closeTo(todosCenterY, 1.0));

    // Scroll back up to the top of SignalsScreen
    await tester.scrollUntilVisible(
      find.text('Pendentes de Aprovação (1)'),
      -200,
      scrollable: signalsScrollable,
    );
    await tester.pumpAndSettle();

    // Simulate 409 Conflict (e.g. price drift) on approve
    fakeApi.approveError = const ConflictException(
      'Price drift 0.0400 exceeded max_approval_price_drift_pct 0.0200.',
    );

    await tester.tap(find.text('Aprovar'));
    await tester.pumpAndSettle();
    expect(find.text('Aprovar BUY ETH/USDT?'), findsOneWidget);
    await tester.tap(find.text('Confirmar'));
    await tester.pumpAndSettle();

    expect(
      find.text(
        'Price drift 0.0400 exceeded max_approval_price_drift_pct 0.0200.',
      ),
      findsOneWidget,
    );

    // Clear error and approve successfully
    fakeApi.approveError = null;
    await tester.tap(find.text('Aprovar'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Confirmar'));
    await tester.pumpAndSettle();

    expect(fakeApi.lastApprovedSignalId, 'sig-pending-1');
    await tester.scrollUntilVisible(
      find.text('Pendentes de Aprovação (0)'),
      -200,
      scrollable: signalsScrollable,
    );
    expect(find.text('Pendentes de Aprovação (0)'), findsOneWidget);
  });

  testWidgets('Copilot reject flow marks signal rejected after confirmation', (
    WidgetTester tester,
  ) async {
    final fakeApi = FakeTradingApiService();
    await _buildTestApp(tester, fakeApi: fakeApi);

    await tester.tap(find.text('Sinais'));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Rejeitar'));
    await tester.pumpAndSettle();
    expect(find.text('Rejeitar BUY ETH/USDT?'), findsOneWidget);
    await tester.tap(find.widgetWithText(FilledButton, 'Rejeitar'));
    await tester.pumpAndSettle();

    expect(fakeApi.lastRejectedSignalId, 'sig-pending-1');
    expect(find.text('Pendentes de Aprovação (0)'), findsOneWidget);
  });

  testWidgets(
    'Dashboard 202 cycle trigger shows indicator and auto-refreshes when complete',
    (WidgetTester tester) async {
      final fakeApi = FakeTradingApiService();
      final setup = await _buildTestApp(
        tester,
        fakeApi: fakeApi,
        cyclePollInterval: const Duration(milliseconds: 500),
      );
      final dashboardScrollable = find.descendant(
        of: find.byType(DashboardScreen),
        matching: find.byType(Scrollable),
      );

      await tester.drag(dashboardScrollable, const Offset(0, -300));
      await tester.pumpAndSettle();
      await tester.ensureVisible(
        find.byKey(const Key('run_agent_cycle_button')),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('run_agent_cycle_button')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));

      expect(find.text('Ciclo AI iniciado em segundo plano.'), findsOneWidget);
      expect(find.byKey(const Key('cycle_running_indicator')), findsOneWidget);

      // Polling while cycleRunning=true keeps indicator active
      await tester.pump(const Duration(milliseconds: 500));
      expect(setup.controller.isCycleRunning, isTrue);

      // Calling controller.runAgentCycle again while already_running returns brief feedback
      fakeApi.nextCycleTriggerStatus = 'already_running';
      final dupFeedback = await setup.controller.runAgentCycle();
      expect(dupFeedback.success, isTrue);
      expect(dupFeedback.message, 'Ciclo já em curso.');

      // Backend finishes cycle -> next poll turns indicator off and refreshes data
      final callsBefore = fakeApi.calls.length;
      fakeApi.setCycleRunning(false);
      await tester.pump(const Duration(milliseconds: 600));
      await tester.pumpAndSettle();

      expect(setup.controller.isCycleRunning, isFalse);
      expect(find.byKey(const Key('cycle_running_indicator')), findsNothing);
      expect(
        fakeApi.calls.sublist(callsBefore),
        containsAll(['getHealth', 'getPortfolio', 'getAgentRuns']),
      );
    },
  );

  testWidgets(
    'AUTONOMOUS mode hides empty pending block and Settings edits config cleanly',
    (WidgetTester tester) async {
      final fakeApi = FakeTradingApiService(
        initialHealth: FakeTradingApiService.defaultHealth(
          executionMode: 'AUTONOMOUS',
        ),
        initialConfig: FakeTradingApiService.defaultBotConfig(
          executionMode: 'AUTONOMOUS',
        ),
        initialSignals: [
          FakeTradingApiService.defaultSignals()[1],
          FakeTradingApiService.defaultSignals()[2],
        ],
      );
      final setup = await _buildTestApp(tester, fakeApi: fakeApi);

      // Signals tab in AUTONOMOUS mode with 0 pending hides 'Sem sinais pendentes'
      await tester.tap(find.text('Sinais'));
      await tester.pumpAndSettle();
      expect(find.text('Sinais · Autónomo'), findsOneWidget);
      expect(find.text('Sem sinais pendentes'), findsNothing);
      expect(find.text('Histórico de Sinais'), findsOneWidget);

      // Settings tab: edit execution mode, universe mode, whitelist & save
      await tester.tap(find.text('Definições'));
      await tester.pumpAndSettle();

      final settingsScrollable = find
          .descendant(
            of: find.byType(SettingsScreen),
            matching: find.byType(Scrollable),
          )
          .first;
      await tester.drag(settingsScrollable, const Offset(0, -350));
      await tester.pumpAndSettle();

      await tester.tap(find.text('Scanner'));
      await tester.pumpAndSettle();

      await tester.enterText(
        find.byKey(const Key('whitelist_add_field')),
        'BNB/USDT',
      );
      await tester.tap(find.byKey(const Key('whitelist_add_button')));
      await tester.pumpAndSettle();

      await tester.ensureVisible(
        find.byKey(const Key('config_max_open_positions_field')),
      );
      await tester.enterText(
        find.byKey(const Key('config_max_open_positions_field')),
        '4',
      );
      await tester.enterText(
        find.byKey(const Key('config_sl_cooldown_hours_field')),
        '12',
      );
      await tester.ensureVisible(
        find.byKey(const Key('save_bot_config_button')),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('save_bot_config_button')));
      await tester.pumpAndSettle();

      expect(fakeApi.calls, contains('updateConfig'));
      expect(
        setup.controller.botConfig?.riskConfig.universeMode,
        'DYNAMIC_SCANNER',
      );
      expect(
        setup.controller.botConfig?.riskConfig.pairWhitelist,
        contains('BNB/USDT'),
      );
      expect(setup.controller.botConfig?.riskConfig.maxOpenPositions, 4);
      expect(setup.controller.botConfig?.riskConfig.slCooldownHours, 12);
    },
  );
}
