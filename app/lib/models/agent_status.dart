import '../core/formatters.dart';

class HybridTriggerStatus {
  const HybridTriggerStatus({
    required this.enabled,
    required this.triggersUsedToday,
    required this.maxTriggersPerDay,
    required this.priceChangePctThreshold,
    required this.windowMinutes,
    required this.cooldownMinutes,
    this.lastTriggerAt,
    this.lastTriggerSymbol,
    this.lastTriggerReason,
  });

  final bool enabled;
  final int triggersUsedToday;
  final int maxTriggersPerDay;
  final double priceChangePctThreshold;
  final int windowMinutes;
  final int cooldownMinutes;
  final DateTime? lastTriggerAt;
  final String? lastTriggerSymbol;
  final String? lastTriggerReason;

  factory HybridTriggerStatus.fromJson(Map<String, dynamic> json) {
    final rawThreshold = json['price_change_pct_threshold'];
    final threshold = rawThreshold is num
        ? rawThreshold.toDouble()
        : double.tryParse(rawThreshold?.toString() ?? '') ?? 0.0;
    return HybridTriggerStatus(
      enabled: json['enabled'] == true,
      triggersUsedToday: (json['triggers_used_today'] as num?)?.toInt() ?? 0,
      maxTriggersPerDay: (json['max_triggers_per_day'] as num?)?.toInt() ?? 0,
      priceChangePctThreshold: threshold,
      windowMinutes: (json['window_minutes'] as num?)?.toInt() ?? 60,
      cooldownMinutes: (json['cooldown_minutes'] as num?)?.toInt() ?? 120,
      lastTriggerAt: parseUtcDateTime(json['last_trigger_at']),
      lastTriggerSymbol: json['last_trigger_symbol']?.toString(),
      lastTriggerReason: json['last_trigger_reason']?.toString(),
    );
  }
}

class SlCooldownItem {
  const SlCooldownItem({
    required this.symbol,
    required this.remainingSeconds,
    this.expiresAt,
  });

  final String symbol;
  final int remainingSeconds;
  final DateTime? expiresAt;

  factory SlCooldownItem.fromJson(Map<String, dynamic> json) {
    return SlCooldownItem(
      symbol: (json['symbol'] ?? '').toString(),
      remainingSeconds: (json['remaining_seconds'] as num?)?.toInt() ?? 0,
      expiresAt: parseUtcDateTime(json['expires_at']),
    );
  }
}

class AgentStatusData {
  const AgentStatusData({
    required this.hybridTrigger,
    required this.slCooldowns,
  });

  final HybridTriggerStatus hybridTrigger;
  final List<SlCooldownItem> slCooldowns;

  factory AgentStatusData.fromJson(Map<String, dynamic> json) {
    final rawHybrid = json['hybrid_trigger'];
    final rawCooldowns = json['sl_cooldowns'] as List<dynamic>? ?? const [];
    return AgentStatusData(
      hybridTrigger: HybridTriggerStatus.fromJson(
        rawHybrid is Map<String, dynamic> ? rawHybrid : const {},
      ),
      slCooldowns: rawCooldowns
          .whereType<Map<String, dynamic>>()
          .map(SlCooldownItem.fromJson)
          .toList(),
    );
  }
}
