import '../core/formatters.dart';
import 'portfolio_summary.dart';

class RecentFailoverInfo {
  const RecentFailoverInfo({
    required this.primaryModel,
    required this.fallbackModel,
    this.occurredAt,
  });

  final String primaryModel;
  final String fallbackModel;
  final DateTime? occurredAt;

  factory RecentFailoverInfo.fromJson(Map<String, dynamic> json) {
    return RecentFailoverInfo(
      primaryModel: (json['primary_model'] ?? '').toString(),
      fallbackModel: (json['fallback_model'] ?? '').toString(),
      occurredAt: parseUtcDateTime(json['occurred_at']),
    );
  }
}

class SystemHealthSummary {
  const SystemHealthSummary({
    required this.tradingMode,
    required this.pauseNewEntries,
    this.nextCycleAt,
    this.lastMonitorTickAt,
    this.lastMonitorAgeSeconds,
    required this.activeLlmProvider,
    required this.activeLlmModel,
    this.hasRecentFailover = false,
    this.recentFailover,
  });

  final String tradingMode;
  final bool pauseNewEntries;
  final DateTime? nextCycleAt;
  final DateTime? lastMonitorTickAt;
  final int? lastMonitorAgeSeconds;
  final String activeLlmProvider;
  final String activeLlmModel;
  final bool hasRecentFailover;
  final RecentFailoverInfo? recentFailover;

  SystemHealthSummary copyWith({
    bool? pauseNewEntries,
    DateTime? nextCycleAt,
  }) {
    return SystemHealthSummary(
      tradingMode: tradingMode,
      pauseNewEntries: pauseNewEntries ?? this.pauseNewEntries,
      nextCycleAt: nextCycleAt ?? this.nextCycleAt,
      lastMonitorTickAt: lastMonitorTickAt,
      lastMonitorAgeSeconds: lastMonitorAgeSeconds,
      activeLlmProvider: activeLlmProvider,
      activeLlmModel: activeLlmModel,
      hasRecentFailover: hasRecentFailover,
      recentFailover: recentFailover,
    );
  }

  factory SystemHealthSummary.fromJson(Map<String, dynamic> json) {
    final rawFailover = json['recent_failover'];
    final failover = rawFailover is Map<String, dynamic>
        ? RecentFailoverInfo.fromJson(rawFailover)
        : null;
    return SystemHealthSummary(
      tradingMode: (json['trading_mode'] ?? 'PAPER').toString(),
      pauseNewEntries: json['pause_new_entries'] == true,
      nextCycleAt: parseUtcDateTime(json['next_cycle_at']),
      lastMonitorTickAt: parseUtcDateTime(json['last_monitor_tick_at']),
      lastMonitorAgeSeconds:
          (json['last_monitor_age_seconds'] as num?)?.toInt(),
      activeLlmProvider: (json['active_llm_provider'] ?? 'mock').toString(),
      activeLlmModel: (json['active_llm_model'] ?? '').toString(),
      hasRecentFailover:
          json['has_recent_failover'] == true || failover != null,
      recentFailover: failover,
    );
  }
}

class PauseControlResult {
  const PauseControlResult({
    required this.pauseNewEntries,
    required this.tradingMode,
    this.updatedAt,
  });

  final bool pauseNewEntries;
  final String tradingMode;
  final DateTime? updatedAt;

  factory PauseControlResult.fromJson(Map<String, dynamic> json) {
    return PauseControlResult(
      pauseNewEntries: json['pause_new_entries'] == true,
      tradingMode: (json['trading_mode'] ?? 'PAPER').toString(),
      updatedAt: parseUtcDateTime(json['updated_at']),
    );
  }
}

class ManualClosePositionResult {
  const ManualClosePositionResult({
    required this.positionId,
    required this.symbol,
    required this.status,
    required this.closeReason,
    required this.orderId,
    required this.quantity,
    required this.exitPrice,
    required this.fee,
    required this.realizedPnlQuote,
    this.realizedPnlPct,
    this.closedAt,
    this.balance,
  });

  final String positionId;
  final String symbol;
  final String status;
  final String closeReason;
  final String orderId;
  final String quantity;
  final String exitPrice;
  final String fee;
  final String realizedPnlQuote;
  final String? realizedPnlPct;
  final DateTime? closedAt;
  final BalanceData? balance;

  factory ManualClosePositionResult.fromJson(Map<String, dynamic> json) {
    final rawBalance = json['balance'];
    return ManualClosePositionResult(
      positionId: (json['position_id'] ?? '').toString(),
      symbol: (json['symbol'] ?? '').toString(),
      status: (json['status'] ?? 'CLOSED').toString(),
      closeReason: (json['close_reason'] ?? 'MANUAL').toString(),
      orderId: (json['order_id'] ?? '').toString(),
      quantity: (json['quantity'] ?? '0').toString(),
      exitPrice: (json['exit_price'] ?? '0').toString(),
      fee: (json['fee'] ?? '0').toString(),
      realizedPnlQuote: (json['realized_pnl_quote'] ?? '0').toString(),
      realizedPnlPct: json['realized_pnl_pct']?.toString(),
      closedAt: parseUtcDateTime(json['closed_at']),
      balance: rawBalance is Map<String, dynamic>
          ? BalanceData.fromJson(rawBalance)
          : null,
    );
  }
}
