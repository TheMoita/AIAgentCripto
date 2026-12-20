import 'package:ai_agent_cripto_app/app.dart';
import 'package:ai_agent_cripto_app/screens/dashboard_screen.dart';
import 'package:ai_agent_cripto_app/screens/settings_screen.dart';
import 'package:ai_agent_cripto_app/services/config_storage.dart';
import 'package:ai_agent_cripto_app/state/app_controller.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';

import 'fakes/fake_app_update_service.dart';
import 'fakes/fake_trading_api_service.dart';

void main() {
  testWidgets(
    'All 5 tabs and 3 portfolio segments render without overflow at 360x800',
    (WidgetTester tester) async {
      final previousOnError = FlutterError.onError;
      final capturedErrors = <FlutterErrorDetails>[];
      FlutterError.onError = (details) {
        capturedErrors.add(details);
      };

      addTearDown(() {
        FlutterError.onError = previousOnError;
      });

      await tester.binding.setSurfaceSize(const Size(360, 800));
      addTearDown(() => tester.binding.setSurfaceSize(null));

      final store = InMemoryStringStore();
      final storage = ConfigStorage(secureStore: store, localStore: store);
      await storage.save(
        baseUrl: 'http://10.0.2.2:8000',
        apiToken: 'token-360-test',
      );
      final fakeApi = FakeTradingApiService(
        initialConfig: FakeTradingApiService.defaultBotConfig(killSwitch: true),
      );
      final controller = AppController(
        storage: storage,
        apiService: fakeApi,
        updateService: FakeAppUpdateService(),
      );
      addTearDown(controller.dispose);
      await controller.initialize();

      await tester.pumpWidget(AIAgentCriptoApp(controller: controller));
      await tester.pumpAndSettle();

      // Tab 1: Phantom Dashboard + compact quick actions without truncation at 360px
      expect(find.text('CAIA'), findsOneWidget);
      expect(find.text('Equity Total'), findsOneWidget);
      expect(find.text('1001.45 USDT'), findsOneWidget);
      expect(find.byKey(const Key('kill_switch_banner')), findsOneWidget);

      // Header pills sit side-by-side vertically centered, not stacked
      final modePillCenterY = tester.getCenter(find.text('COPILOTO')).dy;
      final envPillCenterY = tester.getCenter(find.text('PAPER')).dy;
      expect(envPillCenterY, closeTo(modePillCenterY, 1.0));

      // Monitor action uses monitor_heart_outlined icon
      expect(
        find.descendant(
          of: find.byKey(const Key('run_monitor_button')),
          matching: find.byIcon(Icons.monitor_heart_outlined),
        ),
        findsOneWidget,
      );

      // Daily drawdown at 0.00% has zero residual progress bar fill
      expect(find.byKey(const Key('daily_risk_progress_fill')), findsNothing);

      expect(find.text('Ciclo AI'), findsOneWidget);
      expect(find.text('Monitor'), findsOneWidget);
      expect(find.text('Kill Switch'), findsOneWidget);
      final monitorParagraph = tester.renderObject<RenderParagraph>(
        find.text('Monitor'),
      );
      final cycleParagraph = tester.renderObject<RenderParagraph>(
        find.text('Ciclo AI'),
      );
      expect(monitorParagraph.didExceedMaxLines, isFalse);
      expect(cycleParagraph.didExceedMaxLines, isFalse);

      final dashboardScrollable = find.descendant(
        of: find.byType(DashboardScreen),
        matching: find.byType(Scrollable),
      );
      await tester.drag(dashboardScrollable, const Offset(0, -250));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('dashboard_position_BTC/USDT')), findsOneWidget);

      // Tab 2: Sinais
      await tester.tap(find.byKey(const Key('nav_tab_signals')));
      await tester.pumpAndSettle();
      expect(find.text('Pendentes de Aprovação (1)'), findsOneWidget);

      // Tab 3: Portfólio (Posições, Ordens, Agente)
      await tester.tap(find.byKey(const Key('nav_tab_portfolio')));
      await tester.pumpAndSettle();
      expect(find.text('BTC/USDT'), findsWidgets);

      await tester.tap(find.byKey(const Key('portfolio_seg_orders')));
      await tester.pumpAndSettle();
      expect(find.text('SIGNAL'), findsOneWidget);

      await tester.tap(find.byKey(const Key('portfolio_seg_agent')));
      await tester.pumpAndSettle();
      expect(find.text('VALIDATION_ERROR'), findsOneWidget);
      expect(find.text('1.4k tok'), findsOneWidget);

      // Tab 4: Calendário
      await tester.tap(find.byKey(const Key('nav_tab_calendar')));
      await tester.pumpAndSettle();
      expect(find.text('P&L do Mês'), findsOneWidget);
      expect(find.text('Resumo do Mês'), findsOneWidget);

      // Tab 5: Definições
      await tester.tap(find.byKey(const Key('nav_tab_settings')));
      await tester.pumpAndSettle();
      expect(find.text('Testar Ligação'), findsOneWidget);

      final settingsScrollable = find
          .descendant(
            of: find.byType(SettingsScreen),
            matching: find.byType(Scrollable),
          )
          .first;
      await tester.drag(settingsScrollable, const Offset(0, -450));
      await tester.pumpAndSettle();
      expect(find.text('Modo Autónomo & Scanner'), findsOneWidget);
      expect(
        find.byKey(const Key('save_bot_config_button')),
        findsOneWidget,
      );

      await tester.drag(settingsScrollable, const Offset(0, -450));
      await tester.pumpAndSettle();
      expect(find.text('BTC/USDT'), findsWidgets);
      expect(find.text('ETH/USDT'), findsWidgets);
      expect(find.text('SOL/USDT'), findsWidgets);
      expect(find.text('Cooldown (Normal / SL)'), findsOneWidget);
      final cooldownParagraph = tester.renderObject<RenderParagraph>(
        find.text('Cooldown (Normal / SL)'),
      );
      expect(cooldownParagraph.didExceedMaxLines, isFalse);

      FlutterError.onError = previousOnError;
      expect(tester.takeException(), isNull);
      expect(
        capturedErrors,
        isEmpty,
        reason: capturedErrors.map((e) => e.exceptionAsString()).join('\n'),
      );
    },
  );
}
