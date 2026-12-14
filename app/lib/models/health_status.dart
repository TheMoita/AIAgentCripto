class HealthStatus {
  const HealthStatus({
    required this.status,
    required this.tradingMode,
    required this.marketType,
    required this.exchangeId,
    required this.executionMode,
    this.universeMode = 'WHITELIST',
    required this.killSwitch,
    required this.schedulerEnabled,
    this.cycleRunning = false,
    required this.llmProvider,
    required this.databaseDialect,
  });

  final String status;
  final String tradingMode;
  final String marketType;
  final String exchangeId;
  final String executionMode;
  final String universeMode;
  final bool killSwitch;
  final bool schedulerEnabled;
  final bool cycleRunning;
  final String llmProvider;
  final String databaseDialect;

  bool get isHealthy => status.toLowerCase() == 'ok';

  factory HealthStatus.fromJson(Map<String, dynamic> json) {
    return HealthStatus(
      status: (json['status'] ?? 'unknown').toString(),
      tradingMode: (json['trading_mode'] ?? 'PAPER').toString(),
      marketType: (json['market_type'] ?? 'SPOT').toString(),
      exchangeId: (json['exchange_id'] ?? 'binance').toString(),
      executionMode: (json['execution_mode'] ?? 'COPILOT').toString(),
      universeMode: (json['universe_mode'] ?? 'WHITELIST').toString(),
      killSwitch: json['kill_switch'] == true,
      schedulerEnabled: json['scheduler_enabled'] == true,
      cycleRunning: json['cycle_running'] == true,
      llmProvider: (json['llm_provider'] ?? 'mock').toString(),
      databaseDialect: (json['database_dialect'] ?? 'sqlite').toString(),
    );
  }
}
