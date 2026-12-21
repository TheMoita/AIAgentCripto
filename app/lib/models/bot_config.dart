String? _nullableDecStr(dynamic value) {
  if (value == null) {
    return null;
  }
  return value.toString();
}

class RiskConfigData {
  const RiskConfigData({
    required this.pairWhitelist,
    required this.maxPositionSizePct,
    this.maxPositionSizeQuote,
    required this.maxOpenPositions,
    required this.requireStopLoss,
    required this.minStopLossPct,
    required this.maxStopLossPct,
    required this.minRiskRewardRatio,
    required this.maxDailyDrawdownPct,
    required this.symbolCooldownMinutes,
    required this.minConfidence,
    required this.executionMode,
    required this.signalTtlMinutes,
    this.slCooldownHours = 8,
    this.universeMode = 'WHITELIST',
    this.scannerMaxCandidates = 4,
    this.scannerMinVolumeUsdt = '50000000',
    required this.killSwitch,
  });

  final List<String> pairWhitelist;
  final String maxPositionSizePct;
  final String? maxPositionSizeQuote;
  final int maxOpenPositions;
  final bool requireStopLoss;
  final String minStopLossPct;
  final String maxStopLossPct;
  final String minRiskRewardRatio;
  final String maxDailyDrawdownPct;
  final int symbolCooldownMinutes;
  final String minConfidence;
  final String executionMode;
  final int signalTtlMinutes;
  final int slCooldownHours;
  final String universeMode;
  final int scannerMaxCandidates;
  final String scannerMinVolumeUsdt;
  final bool killSwitch;

  factory RiskConfigData.fromJson(Map<String, dynamic> json) {
    final rawWhitelist = json['pair_whitelist'] as List<dynamic>? ?? const [];
    return RiskConfigData(
      pairWhitelist: rawWhitelist.map((item) => item.toString()).toList(),
      maxPositionSizePct: (json['max_position_size_pct'] ?? '0.10').toString(),
      maxPositionSizeQuote: _nullableDecStr(json['max_position_size_quote']),
      maxOpenPositions: (json['max_open_positions'] as num?)?.toInt() ?? 3,
      requireStopLoss: json['require_stop_loss'] != false,
      minStopLossPct: (json['min_stop_loss_pct'] ?? '0.01').toString(),
      maxStopLossPct: (json['max_stop_loss_pct'] ?? '0.08').toString(),
      minRiskRewardRatio: (json['min_risk_reward_ratio'] ?? '1.5').toString(),
      maxDailyDrawdownPct: (json['max_daily_drawdown_pct'] ?? '0.03').toString(),
      symbolCooldownMinutes:
          (json['symbol_cooldown_minutes'] as num?)?.toInt() ?? 240,
      minConfidence: (json['min_confidence'] ?? '0.65').toString(),
      executionMode: (json['execution_mode'] ?? 'COPILOT').toString(),
      signalTtlMinutes: (json['signal_ttl_minutes'] as num?)?.toInt() ?? 30,
      slCooldownHours: (json['sl_cooldown_hours'] as num?)?.toInt() ?? 8,
      universeMode: (json['universe_mode'] ?? 'WHITELIST').toString(),
      scannerMaxCandidates:
          (json['scanner_max_candidates'] as num?)?.toInt() ?? 4,
      scannerMinVolumeUsdt:
          (json['scanner_min_volume_usdt'] ?? '50000000').toString(),
      killSwitch: json['kill_switch'] == true,
    );
  }
}

class BotConfig {
  const BotConfig({
    required this.tradingMode,
    required this.marketType,
    required this.exchangeId,
    required this.killSwitch,
    this.killSwitchReason,
    this.pauseNewEntries = false,
    this.cycleRunning = false,
    required this.riskConfig,
  });

  final String tradingMode;
  final String marketType;
  final String exchangeId;
  final bool killSwitch;
  final String? killSwitchReason;
  final bool pauseNewEntries;
  final bool cycleRunning;
  final RiskConfigData riskConfig;

  factory BotConfig.fromJson(Map<String, dynamic> json) {
    return BotConfig(
      tradingMode: (json['trading_mode'] ?? 'PAPER').toString(),
      marketType: (json['market_type'] ?? 'SPOT').toString(),
      exchangeId: (json['exchange_id'] ?? 'binance').toString(),
      killSwitch: json['kill_switch'] == true,
      killSwitchReason: json['kill_switch_reason']?.toString(),
      pauseNewEntries: json['pause_new_entries'] == true,
      cycleRunning: json['cycle_running'] == true,
      riskConfig: RiskConfigData.fromJson(
        (json['risk_config'] as Map<String, dynamic>?) ?? const {},
      ),
    );
  }
}
