import '../core/network/api_client.dart';
import '../models/models.dart';

abstract class TradingApiService {
  void updateConnection({
    required String baseUrl,
    required String bearerToken,
  });

  Future<HealthStatus> getHealth();
  Future<BotConfig> getConfig();
  Future<BotConfig> updateConfig({
    List<String>? pairWhitelist,
    String? executionMode,
    String? universeMode,
    int? maxOpenPositions,
    int? slCooldownHours,
    int? scannerMaxCandidates,
  });
  Future<BotConfig> setKillSwitch({required bool enabled, String? reason});
  Future<PauseControlResult> setPauseNewEntries({required bool paused});
  Future<ManualClosePositionResult> closePosition(String positionId);
  Future<SystemHealthSummary> getSystemHealthSummary();
  Future<PortfolioAnalyticsData> getPortfolioAnalytics({int? days});
  Future<PortfolioSummary> getPortfolio({
    bool refreshPrices = false,
    int? tzOffsetMinutes,
  });
  Future<PnlCalendarData> getPnlCalendar({
    required int year,
    required int month,
    required int tzOffsetMinutes,
  });
  Future<PaginatedSignals> getSignals({
    int limit = 20,
    int offset = 0,
    String? status,
  });
  Future<SignalActionResult> approveSignal(String signalId);
  Future<SignalActionResult> rejectSignal(String signalId, {String? reason});
  Future<PaginatedOrders> getOrders({int limit = 20, int offset = 0});
  Future<PaginatedAgentRuns> getAgentRuns({int limit = 20, int offset = 0});
  Future<AgentStatusData> getAgentStatus();
  Future<MonitorCycleSummary> runMonitor();
  Future<AgentCycleTriggerResult> runAgentCycle({String? symbol});
}

class HttpTradingApiService implements TradingApiService {
  HttpTradingApiService({required this._apiClient});

  final ApiClient _apiClient;

  @override
  void updateConnection({
    required String baseUrl,
    required String bearerToken,
  }) {
    _apiClient.updateConfig(baseUrl: baseUrl, bearerToken: bearerToken);
  }

  @override
  Future<HealthStatus> getHealth() async {
    final json = await _apiClient.getJson('/health', authenticated: false);
    return HealthStatus.fromJson(json);
  }

  @override
  Future<BotConfig> getConfig() async {
    final json = await _apiClient.getJson('/api/v1/config');
    return BotConfig.fromJson(json);
  }

  @override
  Future<BotConfig> updateConfig({
    List<String>? pairWhitelist,
    String? executionMode,
    String? universeMode,
    int? maxOpenPositions,
    int? slCooldownHours,
    int? scannerMaxCandidates,
  }) async {
    final payload = <String, dynamic>{
      'pair_whitelist': ?pairWhitelist,
      'execution_mode': ?executionMode,
      'universe_mode': ?universeMode,
      'max_open_positions': ?maxOpenPositions,
      'sl_cooldown_hours': ?slCooldownHours,
      'scanner_max_candidates': ?scannerMaxCandidates,
    };
    final json = await _apiClient.putJson('/api/v1/config', body: payload);
    return BotConfig.fromJson(json);
  }

  @override
  Future<BotConfig> setKillSwitch({
    required bool enabled,
    String? reason,
  }) async {
    final payload = <String, dynamic>{
      'enabled': enabled,
      if (reason != null && reason.trim().isNotEmpty) 'reason': reason.trim(),
    };
    final json = await _apiClient.postJson(
      '/api/v1/config/kill-switch',
      body: payload,
    );
    return BotConfig.fromJson(json);
  }

  @override
  Future<PauseControlResult> setPauseNewEntries({required bool paused}) async {
    final json = await _apiClient.postJson(
      '/api/v1/controls/pause',
      body: <String, dynamic>{'paused': paused},
    );
    return PauseControlResult.fromJson(json);
  }

  @override
  Future<ManualClosePositionResult> closePosition(String positionId) async {
    final json = await _apiClient.postJson(
      '/api/v1/positions/$positionId/close',
      body: const <String, dynamic>{},
    );
    return ManualClosePositionResult.fromJson(json);
  }

  @override
  Future<SystemHealthSummary> getSystemHealthSummary() async {
    final json = await _apiClient.getJson('/api/v1/system/health-summary');
    return SystemHealthSummary.fromJson(json);
  }

  @override
  Future<PortfolioAnalyticsData> getPortfolioAnalytics({int? days}) async {
    final json = await _apiClient.getJson(
      '/api/v1/portfolio/analytics',
      queryParameters: days != null ? {'days': days.toString()} : null,
    );
    return PortfolioAnalyticsData.fromJson(json);
  }

  @override
  Future<PortfolioSummary> getPortfolio({
    bool refreshPrices = false,
    int? tzOffsetMinutes,
  }) async {
    final query = <String, String>{
      if (refreshPrices) 'refresh_prices': 'true',
      if (tzOffsetMinutes != null)
        'tz_offset_minutes': tzOffsetMinutes.toString(),
    };
    final json = await _apiClient.getJson(
      '/api/v1/portfolio',
      queryParameters: query.isEmpty ? null : query,
    );
    return PortfolioSummary.fromJson(json);
  }

  @override
  Future<PnlCalendarData> getPnlCalendar({
    required int year,
    required int month,
    required int tzOffsetMinutes,
  }) async {
    final json = await _apiClient.getJson(
      '/api/v1/portfolio/pnl-calendar',
      queryParameters: {
        'year': year.toString(),
        'month': month.toString(),
        'tz_offset_minutes': tzOffsetMinutes.toString(),
      },
    );
    return PnlCalendarData.fromJson(json);
  }

  @override
  Future<PaginatedSignals> getSignals({
    int limit = 20,
    int offset = 0,
    String? status,
  }) async {
    final query = <String, String>{
      'limit': limit.toString(),
      'offset': offset.toString(),
      if (status != null && status.trim().isNotEmpty) 'status': status.trim(),
    };
    final json = await _apiClient.getJson(
      '/api/v1/signals',
      queryParameters: query,
    );
    return PaginatedSignals.fromJson(json);
  }

  @override
  Future<SignalActionResult> approveSignal(String signalId) async {
    final json = await _apiClient.postJson(
      '/api/v1/signals/$signalId/approve',
      body: const <String, dynamic>{},
    );
    return SignalActionResult.fromJson(json);
  }

  @override
  Future<SignalActionResult> rejectSignal(
    String signalId, {
    String? reason,
  }) async {
    final json = await _apiClient.postJson(
      '/api/v1/signals/$signalId/reject',
      body: <String, dynamic>{
        if (reason != null && reason.trim().isNotEmpty) 'reason': reason.trim(),
      },
    );
    return SignalActionResult.fromJson(json);
  }

  @override
  Future<PaginatedOrders> getOrders({
    int limit = 20,
    int offset = 0,
  }) async {
    final json = await _apiClient.getJson(
      '/api/v1/orders',
      queryParameters: {
        'limit': limit.toString(),
        'offset': offset.toString(),
      },
    );
    return PaginatedOrders.fromJson(json);
  }

  @override
  Future<PaginatedAgentRuns> getAgentRuns({
    int limit = 20,
    int offset = 0,
  }) async {
    final json = await _apiClient.getJson(
      '/api/v1/agent/runs',
      queryParameters: {
        'limit': limit.toString(),
        'offset': offset.toString(),
      },
    );
    return PaginatedAgentRuns.fromJson(json);
  }

  @override
  Future<AgentStatusData> getAgentStatus() async {
    final json = await _apiClient.getJson('/api/v1/agent/status');
    return AgentStatusData.fromJson(json);
  }

  @override
  Future<MonitorCycleSummary> runMonitor() async {
    final json = await _apiClient.postJson(
      '/api/v1/monitor/run',
      body: const <String, dynamic>{},
    );
    return MonitorCycleSummary.fromJson(json);
  }

  @override
  Future<AgentCycleTriggerResult> runAgentCycle({String? symbol}) async {
    final json = await _apiClient.postJson(
      '/api/v1/agent/run-cycle',
      body: <String, dynamic>{
        if (symbol != null && symbol.trim().isNotEmpty) 'symbol': symbol.trim(),
      },
    );
    return AgentCycleTriggerResult.fromJson(json);
  }
}
