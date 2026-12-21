import 'package:ai_agent_cripto_app/app.dart';
import 'package:ai_agent_cripto_app/core/theme/phantom_theme.dart';
import 'package:ai_agent_cripto_app/models/models.dart';
import 'package:ai_agent_cripto_app/services/config_storage.dart';
import 'package:ai_agent_cripto_app/state/app_controller.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'fakes/fake_app_update_service.dart';
import 'fakes/fake_trading_api_service.dart';

void main() {
  PnlCalendarData decemberSample() => PnlCalendarData(
        year: 2026,
        month: 12,
        totalPnlQuote: '9.45000000',
        totalTrades: 3,
        winCount: 2,
        lossCount: 1,
        winRatePct: '66.67000000',
        greenDays: 1,
        redDays: 1,
        days: [
          CalendarDaySummary(
            date: '2026-12-05',
            realizedPnlQuote: '19.31000000',
            tradeCount: 2,
            winCount: 2,
            lossCount: 0,
            trades: [
              CalendarTradeItem(
                symbol: 'BTC/USDT',
                realizedPnlQuote: '15.00000000',
                realizedPnlPct: '15.00000000',
                exitReason: 'TAKE_PROFIT',
                closedAt: DateTime.utc(2026, 12, 5, 11, 30),
              ),
              CalendarTradeItem(
                symbol: 'ETH/USDT',
                realizedPnlQuote: '4.31000000',
                realizedPnlPct: '4.31000000',
                exitReason: 'SIGNAL',
                closedAt: DateTime.utc(2026, 12, 5, 16, 45),
              ),
            ],
          ),
          CalendarDaySummary(
            date: '2026-12-08',
            realizedPnlQuote: '-9.86000000',
            tradeCount: 1,
            winCount: 0,
            lossCount: 1,
            trades: [
              CalendarTradeItem(
                symbol: 'SOL/USDT',
                realizedPnlQuote: '-9.86000000',
                realizedPnlPct: '-6.57000000',
                exitReason: 'STOP_LOSS',
                closedAt: DateTime.utc(2026, 12, 8, 9, 15),
              ),
            ],
          ),
        ],
      );

  PnlCalendarData novemberSample() => const PnlCalendarData(
        year: 2026,
        month: 11,
        totalPnlQuote: '-12.50000000',
        totalTrades: 1,
        winCount: 0,
        lossCount: 1,
        winRatePct: '0.00000000',
        greenDays: 0,
        redDays: 1,
        days: [
          CalendarDaySummary(
            date: '2026-11-20',
            realizedPnlQuote: '-12.50000000',
            tradeCount: 1,
            winCount: 0,
            lossCount: 1,
            trades: [],
          ),
        ],
      );

  testWidgets(
    'CalendarScreen renders green/red/neutral days, navigates months, opens trades bottom sheet, and renders cleanly on standard Android viewport',
    (WidgetTester tester) async {
      tester.view.physicalSize = const Size(412, 915);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final store = InMemoryStringStore();
      final storage = ConfigStorage(secureStore: store, localStore: store);
      await storage.save(
        baseUrl: 'http://10.0.2.2:8000',
        apiToken: 'cal-test-token',
      );
      final fakeApi = FakeTradingApiService(
        calendarByMonth: {
          '2026-12': decemberSample(),
          '2026-11': novemberSample(),
        },
      );
      final controller = AppController(
        storage: storage,
        apiService: fakeApi,
        updateService: FakeAppUpdateService(),
        clock: () => DateTime(2026, 12, 20, 17, 0),
      );
      addTearDown(controller.dispose);
      await controller.initialize();

      await tester.pumpWidget(AIAgentCriptoApp(controller: controller));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('nav_tab_calendar')));
      await tester.pumpAndSettle();

      expect(find.text('Dezembro 2026'), findsOneWidget);
      expect(find.text('+9.45 USDT'), findsOneWidget);
      expect(find.text('3 trades · 66.7% win'), findsOneWidget);
      expect(find.text('+19.31'), findsOneWidget);
      expect(find.text('-9.86'), findsOneWidget);
      expect(find.text('2t'), findsOneWidget);

      // Verify distinct visual colors: green (day 5), red (day 8), neutral (day 1)
      BoxDecoration decorationOfDay(int day) {
        final ink = tester.widget<Ink>(
          find.descendant(
            of: find.byKey(Key('calendar_day_$day')),
            matching: find.byType(Ink),
          ),
        );
        return ink.decoration! as BoxDecoration;
      }

      expect(
        decorationOfDay(5).color,
        PhantomColors.positive.withValues(alpha: 0.16),
      );
      expect(
        decorationOfDay(8).color,
        PhantomColors.negative.withValues(alpha: 0.16),
      );
      expect(decorationOfDay(1).color, PhantomColors.surface);

      // Next month button is disabled on current month (Dec 2026)
      final nextBtn = tester.widget<IconButton>(
        find.byKey(const Key('calendar_next_month')),
      );
      expect(nextBtn.onPressed, isNull);

      // Tap green day (day 5) -> opens bottom sheet with closed trades
      final day5 = find.byKey(const Key('calendar_day_5'));
      await tester.ensureVisible(day5);
      await tester.tap(day5);
      await tester.pumpAndSettle();
      expect(find.text('5 de Dezembro de 2026'), findsOneWidget);
      expect(find.text('BTC/USDT'), findsOneWidget);
      expect(find.text('ETH/USDT'), findsOneWidget);
      expect(find.text('Take Profit'), findsOneWidget);
      expect(find.text('+15.00 USDT'), findsOneWidget);

      // Dismiss bottom sheet and navigate to November 2026
      Navigator.of(tester.element(find.text('5 de Dezembro de 2026'))).pop();
      await tester.pumpAndSettle();

      final prevMonthBtn = find.byKey(const Key('calendar_prev_month'));
      await tester.ensureVisible(prevMonthBtn);
      await tester.tap(prevMonthBtn);
      await tester.pumpAndSettle();
      expect(find.text('Novembro 2026'), findsOneWidget);
      expect(find.text('-12.50 USDT'), findsOneWidget);
      expect(fakeApi.lastCalendarYear, 2026);
      expect(fakeApi.lastCalendarMonth, 11);
      expect(tester.takeException(), isNull);
    },
  );
}
