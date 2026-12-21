import 'package:ai_agent_cripto_app/app.dart';
import 'package:ai_agent_cripto_app/core/network/api_exceptions.dart';
import 'package:ai_agent_cripto_app/screens/dashboard_screen.dart';
import 'package:ai_agent_cripto_app/screens/settings_screen.dart';
import 'package:ai_agent_cripto_app/screens/signals_screen.dart';
import 'package:ai_agent_cripto_app/services/config_storage.dart';
import 'package:ai_agent_cripto_app/state/app_controller.dart';
import 'package:ai_agent_cripto_app/widgets/floating_nav_island.dart';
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
  testWidgets(
    'Phantom Dashboard, Floating Island morphing, Kill Switch confirmation & position tap',
    (WidgetTester tester) async {
      final setup = await _buildTestApp(tester);

      // Compact Phantom top bar + Hero Equity
      expect(find.text('CAIA'), findsOneWidget);
      expect(find.text('COPILOTO'), findsOneWidget);
      expect(find.text('PAPER'), findsOneWidget);
      expect(find.text('1001.45 USDT'), findsOneWidget);

      // Floating island shows ONLY active tab label ("Dashboard"), hiding inactive labels
      final island = find.byType(FloatingNavIsland);
      expect(island, findsOneWidget);
      expect(
        find.descendant(of: island, matching: find.text('Dashboard')),
        findsOneWidget,
      );
      expect(
        find.descendant(of: island, matching: find.text('Sinais')),
        findsNothing,
      );
      expect(
        find.descendant(of: island, matching: find.text('Portfólio')),
        findsNothing,
      );
      expect(
        find.descendant(of: island, matching: find.text('Definições')),
        findsNothing,
      );

      // Normal state has no Kill Switch banner
      expect(find.byKey(const Key('kill_switch_banner')), findsNothing);

      // Tap Kill Switch quick action -> bottom sheet confirmation
      await tester.tap(find.byKey(const Key('kill_switch_action_button')));
      await tester.pumpAndSettle();

      // Cancelling does NOT call API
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
      expect(find.byKey(const Key('kill_switch_banner')), findsOneWidget);
      expect(find.text('Kill Switch Ativo'), findsOneWidget);

      // Deactivate again via bottom sheet
      await tester.tap(find.byKey(const Key('kill_switch_action_button')));
      await tester.pumpAndSettle();
      expect(find.text('Desativar Kill Switch?'), findsOneWidget);
      await tester.tap(find.text('Desativar'));
      await tester.pumpAndSettle();

      expect(setup.api.lastKillSwitchValue, isFalse);
      expect(find.byKey(const Key('kill_switch_banner')), findsNothing);

      // Tap open position preview tile -> opens Portfólio tab on Posições
      final dashboardScrollable = find.descendant(
        of: find.byType(DashboardScreen),
        matching: find.byType(Scrollable),
      );
      await tester.scrollUntilVisible(
        find.byKey(const Key('dashboard_position_BTC/USDT')),
        200,
        scrollable: dashboardScrollable,
      );
      await tester.drag(dashboardScrollable, const Offset(0, -160));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('dashboard_position_BTC/USDT')));
      await tester.pumpAndSettle();

      expect(
        find.descendant(of: island, matching: find.text('Portfólio')),
        findsOneWidget,
      );
      expect(find.text('Entrada'), findsOneWidget);

      // Switch Portfolio to Ordens, return to Dashboard, then tap "Ver tudo" -> resets to Posições
      await tester.tap(find.byKey(const Key('portfolio_seg_orders')));
      await tester.pumpAndSettle();
      expect(find.text('Sinal'), findsOneWidget);

      // Dismiss active snackbars so the floating nav island is unobstructed in rapid test taps
      ScaffoldMessenger.of(
        tester.element(find.byType(Scaffold).first),
      ).clearSnackBars();
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('nav_tab_dashboard')));
      await tester.pumpAndSettle();
      await tester.scrollUntilVisible(
        find.byKey(const Key('dashboard_see_all_positions')),
        200,
        scrollable: dashboardScrollable,
      );
      await tester.tap(find.byKey(const Key('dashboard_see_all_positions')));
      await tester.pumpAndSettle();

      expect(find.text('Entrada'), findsOneWidget);
      expect(find.text('SIGNAL'), findsNothing);

      // Switch Portfolio to Agente, return to Dashboard, then tap position tile -> resets to Posições
      await tester.tap(find.byKey(const Key('portfolio_seg_agent')));
      await tester.pumpAndSettle();
      expect(find.text('VALIDATION_ERROR'), findsOneWidget);

      ScaffoldMessenger.of(
        tester.element(find.byType(Scaffold).first),
      ).clearSnackBars();
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('nav_tab_dashboard')));
      await tester.pumpAndSettle();
      await tester.scrollUntilVisible(
        find.byKey(const Key('dashboard_position_BTC/USDT')),
        200,
        scrollable: dashboardScrollable,
      );
      await tester.tap(find.byKey(const Key('dashboard_position_BTC/USDT')));
      await tester.pumpAndSettle();

      expect(find.text('Entrada'), findsOneWidget);
      expect(find.text('VALIDATION_ERROR'), findsNothing);
    },
  );

  testWidgets('Copilot approve & reject flows and 409 Conflict handling', (
    WidgetTester tester,
  ) async {
    final fakeApi = FakeTradingApiService();
    await _buildTestApp(tester, fakeApi: fakeApi);

    // Switch to Tab 2 (Sinais) via floating island
    await tester.tap(find.byKey(const Key('nav_tab_signals')));
    await tester.pumpAndSettle();

    expect(
      find.descendant(
        of: find.byType(FloatingNavIsland),
        matching: find.text('Sinais'),
      ),
      findsOneWidget,
    );

    final signalsScrollable = find
        .descendant(
          of: find.byType(SignalsScreen),
          matching: find.byType(Scrollable),
        )
        .first;

    expect(find.text('Pendentes de Aprovação (1)'), findsOneWidget);

    // Scroll down to verify HOLD informativo card in history without APPROVED badge
    await tester.scrollUntilVisible(
      find.text('Manter · Informativo'),
      200,
      scrollable: signalsScrollable,
    );
    expect(find.text('Manter · Informativo'), findsOneWidget);
    expect(find.text('APPROVED'), findsNothing);

    // Verify all 4 filter pills fit on a single horizontal row inside SingleChildScrollView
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
    expect(find.text('Aprovar Compra ETH/USDT?'), findsOneWidget);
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

    await tester.tap(find.byKey(const Key('nav_tab_signals')));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Rejeitar'));
    await tester.pumpAndSettle();
    expect(find.text('Rejeitar Compra ETH/USDT?'), findsOneWidget);
    await tester.tap(find.widgetWithText(FilledButton, 'Rejeitar'));
    await tester.pumpAndSettle();

    expect(fakeApi.lastRejectedSignalId, 'sig-pending-1');
    expect(find.text('Pendentes de Aprovação (0)'), findsOneWidget);
  });

  testWidgets(
    'Dashboard 202 cycle trigger shows indicator + island dot and auto-refreshes when complete',
    (WidgetTester tester) async {
      final fakeApi = FakeTradingApiService();
      final setup = await _buildTestApp(
        tester,
        fakeApi: fakeApi,
        cyclePollInterval: const Duration(milliseconds: 500),
      );

      await tester.tap(find.byKey(const Key('run_agent_cycle_button')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));

      expect(find.text('Ciclo AI iniciado em segundo plano.'), findsOneWidget);
      expect(find.byKey(const Key('cycle_running_indicator')), findsOneWidget);
      expect(find.byKey(const Key('island_cycle_dot')), findsOneWidget);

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
      expect(find.byKey(const Key('island_cycle_dot')), findsNothing);
      expect(
        fakeApi.calls.sublist(callsBefore),
        containsAll(['getHealth', 'getPortfolio', 'getAgentRuns']),
      );
    },
  );

  testWidgets(
    'AUTONOMOUS mode hides empty pending block and Settings updates config + connection banner',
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

      // Signals tab in AUTONOMOUS mode with 0 pending hides 'Sem sinais pendentes' and mode badge
      await tester.tap(find.byKey(const Key('nav_tab_signals')));
      await tester.pumpAndSettle();
      expect(
        find.descendant(
          of: find.byType(SignalsScreen),
          matching: find.text('AUTÓNOMO'),
        ),
        findsNothing,
      );
      expect(find.text('Sem sinais pendentes'), findsNothing);
      expect(find.text('Histórico de Sinais'), findsOneWidget);

      // Settings tab: test connection first, then switch execution mode & scanner and save
      await tester.tap(find.byKey(const Key('nav_tab_settings')));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('settings_test_button')));
      await tester.pumpAndSettle();
      expect(
        find.text('Ligação OK: PAPER · SPOT · AUTONOMOUS'),
        findsOneWidget,
      );

      final settingsScrollable = find
          .descendant(
            of: find.byType(SettingsScreen),
            matching: find.byType(Scrollable),
          )
          .first;
      await tester.drag(settingsScrollable, const Offset(0, -400));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('exec_mode_copilot')));
      await tester.tap(find.byKey(const Key('universe_mode_scanner')));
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
        setup.controller.botConfig?.riskConfig.executionMode,
        'COPILOT',
      );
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

      // Scroll back up to confirm connection banner updated dynamically to COPILOT
      await tester.scrollUntilVisible(
        find.text('Ligação OK: PAPER · SPOT · COPILOT'),
        -400,
        scrollable: settingsScrollable,
      );
      expect(
        find.text('Ligação OK: PAPER · SPOT · COPILOT'),
        findsOneWidget,
      );
    },
  );
}
