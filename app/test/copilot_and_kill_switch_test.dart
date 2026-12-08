import 'package:ai_agent_cripto_app/app.dart';
import 'package:ai_agent_cripto_app/core/network/api_exceptions.dart';
import 'package:ai_agent_cripto_app/screens/dashboard_screen.dart';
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
  );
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
    );

    expect(find.text('Pendentes de Aprovação (1)'), findsOneWidget);

    // Scroll down to verify HOLD informativo card in history
    await tester.scrollUntilVisible(
      find.text('HOLD · Informativo'),
      200,
      scrollable: signalsScrollable,
    );
    expect(find.text('HOLD · Informativo'), findsOneWidget);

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
}
