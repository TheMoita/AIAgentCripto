import 'dart:convert';

import 'package:ai_agent_cripto_app/core/network/api_client.dart';
import 'package:ai_agent_cripto_app/core/network/api_exceptions.dart';
import 'package:ai_agent_cripto_app/core/theme/phantom_theme.dart';
import 'package:ai_agent_cripto_app/models/models.dart';
import 'package:ai_agent_cripto_app/screens/portfolio_audit_screen.dart';
import 'package:ai_agent_cripto_app/services/config_storage.dart';
import 'package:ai_agent_cripto_app/services/trading_api_service.dart';
import 'package:ai_agent_cripto_app/state/app_controller.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'fakes/fake_app_update_service.dart';
import 'fakes/fake_trading_api_service.dart';

void main() {
  test('HttpTradingApiService sends refresh_prices=true when requested', () async {
    final seenUris = <Uri>[];
    final client = ApiClient(
      baseUrl: 'http://127.0.0.1:8000',
      bearerToken: 'tok',
      httpClient: MockClient((request) async {
        seenUris.add(request.url);
        return http.Response(
          jsonEncode({
            'balance': {
              'quote_currency': 'USDT',
              'initial_balance_quote': '1000.00000000',
              'available_quote_balance': '900.00000000',
              'allocated_quote_value': '110.00000000',
              'total_equity_quote': '1010.00000000',
              'daily_start_equity_quote': '1000.00000000',
              'daily_pnl_quote': '10.00000000',
              'daily_drawdown_pct': '0.00000000',
              'realized_pnl_quote': '0.00000000',
              'unrealized_pnl_quote': '10.00000000',
            },
            'open_positions': [
              {
                'position_id': 'p1',
                'symbol': 'BTC/USDT',
                'quantity': '0.00200000',
                'entry_price': '50000.00000000',
                'cost_basis_quote': '100.00000000',
                'current_price': '55000.00000000',
                'market_value_quote': '110.00000000',
                'unrealized_pnl_quote': '10.00000000',
                'unrealized_pnl_pct': '10.00000000',
              },
            ],
            'latest_snapshot': null,
          }),
          200,
        );
      }),
    );

    final service = HttpTradingApiService(apiClient: client);
    final normal = await service.getPortfolio();
    final refreshed = await service.getPortfolio(refreshPrices: true);

    expect(seenUris[0].queryParameters.containsKey('refresh_prices'), isFalse);
    expect(seenUris[1].queryParameters['refresh_prices'], 'true');
    expect(normal.openPositions.first.currentPrice, '55000.00000000');
    expect(refreshed.openPositions.first.unrealizedPnlPct, '10.00000000');
  });

  testWidgets(
    'PortfolioAuditScreen pull-to-refresh requests refresh_prices=true and preserves data on error',
    (tester) async {
      final api = FakeTradingApiService(
        initialPortfolio: const PortfolioSummary(
          balance: BalanceData(
            quoteCurrency: 'USDT',
            initialBalanceQuote: '1000.00',
            availableQuoteBalance: '900.00',
            allocatedQuoteValue: '100.00',
            totalEquityQuote: '1000.00',
            dailyStartEquityQuote: '1000.00',
            dailyPnlQuote: '0.00',
            dailyDrawdownPct: '0.00',
            realizedPnlQuote: '0.00',
            unrealizedPnlQuote: '0.00',
          ),
          openPositions: [
            OpenPositionItem(
              positionId: 'pos-1',
              symbol: 'ETH/USDT',
              quantity: '0.05000000',
              entryPrice: '2000.00000000',
              costBasisQuote: '100.00000000',
              currentPrice: '2000.00000000',
              marketValueQuote: '100.00000000',
              unrealizedPnlQuote: '0.00000000',
              unrealizedPnlPct: '0.00000000',
            ),
          ],
        ),
      );
      final store = InMemoryStringStore();
      final storage = ConfigStorage(secureStore: store, localStore: store);
      await storage.save(
        baseUrl: 'http://127.0.0.1:8000',
        apiToken: 'test-token',
      );
      final controller = AppController(
        storage: storage,
        apiService: api,
        updateService: FakeAppUpdateService(),
      );
      addTearDown(controller.dispose);
      await controller.initialize();
      expect(api.lastPortfolioRefreshPrices, isFalse);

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
      expect(find.text('100.00 USDT'), findsOneWidget);

      // Simulate market price change before pull-to-refresh
      api.portfolio = const PortfolioSummary(
        balance: BalanceData(
          quoteCurrency: 'USDT',
          initialBalanceQuote: '1000.00',
          availableQuoteBalance: '900.00',
          allocatedQuoteValue: '115.00',
          totalEquityQuote: '1015.00',
          dailyStartEquityQuote: '1000.00',
          dailyPnlQuote: '15.00',
          dailyDrawdownPct: '0.00',
          realizedPnlQuote: '0.00',
          unrealizedPnlQuote: '15.00',
        ),
        openPositions: [
          OpenPositionItem(
            positionId: 'pos-1',
            symbol: 'ETH/USDT',
            quantity: '0.05000000',
            entryPrice: '2000.00000000',
            costBasisQuote: '100.00000000',
            currentPrice: '2300.00000000',
            marketValueQuote: '115.00000000',
            unrealizedPnlQuote: '15.00000000',
            unrealizedPnlPct: '15.00000000',
          ),
        ],
      );

      final refreshIndicator = tester.widget<RefreshIndicator>(
        find.byType(RefreshIndicator),
      );
      await refreshIndicator.onRefresh();
      await tester.pumpAndSettle();

      expect(api.lastPortfolioRefreshPrices, isTrue);
      expect(api.portfolioRefreshCalls, 1);
      expect(find.text('115.00 USDT'), findsOneWidget);
      expect(find.text('+15.00 USDT (+15.00%)'), findsOneWidget);
      expect(find.text('2300.00'), findsOneWidget);

      // Simulate transient network failure during pull-to-refresh -> keep visible data
      api.portfolioError = const NetworkException('Sem ligação ao backend.');
      await refreshIndicator.onRefresh();
      await tester.pumpAndSettle();

      expect(find.text('115.00 USDT'), findsOneWidget);
      expect(find.text('Sem ligação ao backend.'), findsOneWidget);
    },
  );
}
