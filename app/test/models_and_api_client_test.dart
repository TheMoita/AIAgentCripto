import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:ai_agent_cripto_app/core/formatters.dart';
import 'package:ai_agent_cripto_app/core/network/api_client.dart';
import 'package:ai_agent_cripto_app/core/network/api_exceptions.dart';
import 'package:ai_agent_cripto_app/models/models.dart';
import 'package:ai_agent_cripto_app/services/config_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  group('Formatters', () {
    test('preserves decimal precision without floating-point drift', () {
      expect(formatUsdt('1000.00000000'), '1000.00 USDT');
      expect(formatUsdt('949.95123456'), '949.9512 USDT');
      expect(formatUsdtFixed('999.918'), '999.92 USDT');
      expect(formatUsdtFixed('80.00000000'), '80.00 USDT');
      expect(formatUsdtFixed('949.95123456'), '949.95 USDT');
      expect(formatSignedUsdt('12.5'), '+12.50 USDT');
      expect(formatSignedUsdt('-4.1'), '-4.10 USDT');
      expect(formatSignedUsdtFixed('1.454'), '+1.45 USDT');
      expect(formatSignedUsdtFixed('-0.0001'), '0.00 USDT');
      expect(formatSignedUsdtFixed('-4.1'), '-4.10 USDT');
      expect(formatPercent('0.03'), '3.00%');
      expect(formatPercent('0.0005'), '0.05%');
      expect(formatPercent('0.78', decimals: 0), '78%');
      expect(formatTokenCount(null), '--');
      expect(formatTokenCount(450), '450 tok');
      expect(formatTokenCount(1420), '1.4k tok');
      expect(formatTokenCount(10000), '10k tok');
    });

    test('parses UTC timestamps reliably and formats in local timezone', () {
      final parsedZ = parseUtcDateTime('2026-12-08T16:05:00Z');
      final parsedNaive = parseUtcDateTime('2026-12-08 16:05:00');
      expect(parsedZ, isNotNull);
      expect(parsedZ!.isUtc, isTrue);
      expect(parsedNaive, parsedZ);

      final expectedLocal = parsedZ.toLocal();
      final dd = expectedLocal.day.toString().padLeft(2, '0');
      final mm = expectedLocal.month.toString().padLeft(2, '0');
      final hh = expectedLocal.hour.toString().padLeft(2, '0');
      final min = expectedLocal.minute.toString().padLeft(2, '0');
      expect(formatShortDateTime(parsedZ), '$dd/$mm $hh:$min');
    });
  });

  group('Model parsing', () {
    test('parses HealthStatus, BotConfig, PortfolioSummary, Signal, Order, AgentRun', () {
      final health = HealthStatus.fromJson({
        'status': 'ok',
        'trading_mode': 'PAPER',
        'market_type': 'SPOT',
        'exchange_id': 'binance',
        'execution_mode': 'AUTONOMOUS',
        'universe_mode': 'DYNAMIC_SCANNER',
        'kill_switch': false,
        'scheduler_enabled': false,
        'cycle_running': true,
        'llm_provider': 'mock',
        'database_dialect': 'sqlite',
      });
      expect(health.isHealthy, isTrue);
      expect(health.tradingMode, 'PAPER');
      expect(health.executionMode, 'AUTONOMOUS');
      expect(health.universeMode, 'DYNAMIC_SCANNER');
      expect(health.cycleRunning, isTrue);

      final config = BotConfig.fromJson({
        'trading_mode': 'PAPER',
        'market_type': 'SPOT',
        'exchange_id': 'binance',
        'kill_switch': false,
        'cycle_running': true,
        'risk_config': {
          'pair_whitelist': ['BTC/USDT', 'ETH/USDT'],
          'max_position_size_pct': '0.10000000',
          'max_open_positions': 3,
          'require_stop_loss': true,
          'min_stop_loss_pct': '0.01',
          'max_stop_loss_pct': '0.08',
          'min_risk_reward_ratio': '1.5',
          'max_daily_drawdown_pct': '0.03',
          'symbol_cooldown_minutes': 240,
          'min_confidence': '0.65',
          'execution_mode': 'AUTONOMOUS',
          'signal_ttl_minutes': 30,
          'sl_cooldown_hours': 8,
          'universe_mode': 'DYNAMIC_SCANNER',
          'scanner_max_candidates': 4,
          'scanner_min_volume_usdt': '50000000',
          'kill_switch': false,
        },
      });
      expect(config.cycleRunning, isTrue);
      expect(config.riskConfig.executionMode, 'AUTONOMOUS');
      expect(config.riskConfig.slCooldownHours, 8);
      expect(config.riskConfig.universeMode, 'DYNAMIC_SCANNER');
      expect(config.riskConfig.scannerMaxCandidates, 4);
      expect(config.riskConfig.pairWhitelist, ['BTC/USDT', 'ETH/USDT']);
      expect(config.riskConfig.maxPositionSizePct, '0.10000000');

      final portfolio = PortfolioSummary.fromJson({
        'balance': {
          'quote_currency': 'USDT',
          'initial_balance_quote': '1000.00000000',
          'available_quote_balance': '949.95000000',
          'allocated_quote_value': '50.00000000',
          'total_equity_quote': '999.95000000',
          'daily_start_equity_quote': '1000.00000000',
          'daily_pnl_quote': '-0.05000000',
          'daily_drawdown_pct': '0.00005000',
          'realized_pnl_quote': '0.00000000',
          'unrealized_pnl_quote': '-0.05000000',
        },
        'open_positions': [
          {
            'position_id': 'pos-1',
            'symbol': 'BTC/USDT',
            'quantity': '0.00100000',
            'entry_price': '50025.00000000',
            'cost_basis_quote': '50.05000000',
            'current_price': '50000.00000000',
            'market_value_quote': '50.00000000',
            'unrealized_pnl_quote': '-0.05000000',
            'stop_loss_price': '48500.00000000',
            'take_profit_price': '53500.00000000',
          }
        ],
      });
      expect(portfolio.openPositions.length, 1);
      expect(portfolio.openPositions.first.quantity, '0.00100000');

      final signalPage = PaginatedSignals.fromJson({
        'items': [
          {
            'id': 'sig-1',
            'symbol': 'BTC/USDT',
            'action': 'BUY',
            'status': 'PENDING_APPROVAL',
            'risk_status': 'APPROVED',
            'confidence': '0.78',
            'reference_price': '50000.00000000',
            'stop_loss_pct': '0.03',
            'take_profit_pct': '0.07',
            'reasoning': 'Breakout 4h.',
            'risk_rejection_reasons': [],
          }
        ],
        'total': 1,
        'limit': 20,
        'offset': 0,
      });
      expect(signalPage.items.first.isPendingApproval, isTrue);

      final orderPage = PaginatedOrders.fromJson({
        'items': [
          {
            'id': 'ord-1',
            'trigger_source': 'SIGNAL',
            'trading_mode': 'PAPER',
            'market_type': 'SPOT',
            'exchange_id': 'binance',
            'client_order_id': 'paper-1',
            'symbol': 'BTC/USDT',
            'side': 'BUY',
            'order_type': 'MARKET',
            'status': 'FILLED',
            'quantity': '0.001',
            'filled_quantity': '0.001',
            'notional_quote': '50',
            'fee': '0.05',
          }
        ],
        'total': 1,
        'limit': 20,
        'offset': 0,
      });
      expect(orderPage.items.first.fee, '0.05');

      final runsPage = PaginatedAgentRuns.fromJson({
        'items': [
          {
            'id': 'run-1',
            'symbol': 'BTC/USDT',
            'timeframe': '4h',
            'provider': 'mock',
            'model_name': 'mock-v1',
            'status': 'VALIDATION_ERROR',
            'latency_ms': 11,
            'prompt_tokens': 800,
            'output_tokens': 220,
            'thoughts_tokens': 400,
            'total_tokens': 1420,
            'error_message': 'Invalid JSON',
            'created_at': '2026-12-14T10:30:00Z',
          }
        ],
        'total': 1,
        'limit': 20,
        'offset': 0,
      });
      expect(runsPage.items.first.status, 'VALIDATION_ERROR');
      expect(runsPage.items.first.promptTokens, 800);
      expect(runsPage.items.first.outputTokens, 220);
      expect(runsPage.items.first.thoughtsTokens, 400);
      expect(runsPage.items.first.totalTokens, 1420);
      expect(runsPage.items.first.createdAt?.isUtc, isTrue);

      final startedTrigger = AgentCycleTriggerResult.fromJson({
        'status': 'started',
      });
      expect(startedTrigger.isStarted, isTrue);
      expect(startedTrigger.isAlreadyRunning, isFalse);

      final runningTrigger = AgentCycleTriggerResult.fromJson({
        'status': 'already_running',
      });
      expect(runningTrigger.isStarted, isFalse);
      expect(runningTrigger.isAlreadyRunning, isTrue);
    });
  });

  group('ApiClient auth & error mapping', () {
    test('attaches Bearer token on protected calls and omits on /health', () async {
      final capturedHeaders = <String, Map<String, String>>{};
      final client = ApiClient(
        baseUrl: 'http://10.0.2.2:8000/',
        bearerToken: 'secret-token',
        httpClient: MockClient((request) async {
          capturedHeaders[request.url.path] = request.headers;
          return http.Response(jsonEncode({'status': 'ok'}), 200);
        }),
      );

      await client.getJson('/health', authenticated: false);
      expect(capturedHeaders['/health']!.containsKey('Authorization'), isFalse);

      await client.getJson('/api/v1/config');
      expect(
        capturedHeaders['/api/v1/config']!['Authorization'],
        'Bearer secret-token',
      );
    });

    test('accepts HTTP 202 started and already_running from run-cycle', () async {
      var callCount = 0;
      final client = ApiClient(
        bearerToken: 'secret-token',
        httpClient: MockClient((request) async {
          callCount++;
          return http.Response(
            jsonEncode({
              'status': callCount == 1 ? 'started' : 'already_running',
            }),
            202,
          );
        }),
      );

      final first = await client.postJson('/api/v1/agent/run-cycle', body: const {});
      expect(AgentCycleTriggerResult.fromJson(first).isStarted, isTrue);

      final second = await client.postJson('/api/v1/agent/run-cycle', body: const {});
      expect(AgentCycleTriggerResult.fromJson(second).isAlreadyRunning, isTrue);
    });

    test('putJson sends PUT request with Bearer auth header', () async {
      late String capturedMethod;
      late Map<String, String> capturedHeaders;
      final client = ApiClient(
        bearerToken: 'secret-token',
        httpClient: MockClient((request) async {
          capturedMethod = request.method;
          capturedHeaders = request.headers;
          return http.Response(
            jsonEncode({'trading_mode': 'PAPER', 'risk_config': {}}),
            200,
          );
        }),
      );

      await client.putJson(
        '/api/v1/config',
        body: {'execution_mode': 'AUTONOMOUS'},
      );
      expect(capturedMethod, 'PUT');
      expect(capturedHeaders['Authorization'], 'Bearer secret-token');
    });

    test('maps 401, 409, 503 and network errors to typed exceptions', () async {
      Future<ApiClient> clientReturning(int code, Map<String, dynamic> body) async {
        return ApiClient(
          bearerToken: 'tok',
          httpClient: MockClient(
            (_) async => http.Response(jsonEncode(body), code),
          ),
        );
      }

      final c401 = await clientReturning(401, {'detail': 'Token inválido.'});
      await expectLater(
        c401.getJson('/api/v1/config'),
        throwsA(
          isA<UnauthorizedException>().having(
            (e) => e.message,
            'message',
            'Token inválido.',
          ),
        ),
      );

      final c409 = await clientReturning(
        409,
        {'detail': 'Price drift 0.0400 exceeded limit.'},
      );
      await expectLater(
        c409.postJson('/api/v1/signals/1/approve', body: const {}),
        throwsA(
          isA<ConflictException>().having(
            (e) => e.message,
            'message',
            'Price drift 0.0400 exceeded limit.',
          ),
        ),
      );

      final c503 = await clientReturning(
        503,
        {'detail': 'API authentication is not configured.'},
      );
      await expectLater(
        c503.getJson('/api/v1/config'),
        throwsA(isA<ServiceUnavailableException>()),
      );

      final cTimeout = ApiClient(
        httpClient: MockClient((_) async => throw TimeoutException('timeout')),
      );
      await expectLater(
        cTimeout.getJson('/health', authenticated: false),
        throwsA(isA<NetworkException>()),
      );

      final cSocket = ApiClient(
        httpClient: MockClient(
          (_) async => throw const SocketException('Connection refused'),
        ),
      );
      await expectLater(
        cSocket.getJson('/health', authenticated: false),
        throwsA(isA<NetworkException>()),
      );
    });
  });

  group('ConfigStorage', () {
    test('defaults to 10.0.2.2:8000 and persists token + url securely', () async {
      final store = InMemoryStringStore();
      final storage = ConfigStorage(secureStore: store, localStore: store);

      final initial = await storage.load();
      expect(initial.baseUrl, AppConnectionConfig.defaultBaseUrl);
      expect(initial.hasToken, isFalse);

      final saved = await storage.save(
        baseUrl: 'http://192.168.1.10:8000/',
        apiToken: 'my-secret-token',
      );
      expect(saved.baseUrl, 'http://192.168.1.10:8000');
      expect(saved.apiToken, 'my-secret-token');

      final reloaded = await storage.load();
      expect(reloaded.baseUrl, 'http://192.168.1.10:8000');
      expect(reloaded.apiToken, 'my-secret-token');
    });
  });
}
