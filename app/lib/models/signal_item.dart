DateTime? _parseSignalDate(dynamic value) {
  if (value == null) {
    return null;
  }
  return DateTime.tryParse(value.toString());
}

String? _optStr(dynamic value) => value?.toString();

class SignalItem {
  const SignalItem({
    required this.id,
    required this.symbol,
    required this.action,
    this.timeframe,
    required this.status,
    required this.riskStatus,
    required this.confidence,
    this.entryPrice,
    this.referencePrice,
    this.stopLossPrice,
    this.takeProfitPrice,
    this.stopLossPct,
    this.takeProfitPct,
    this.requestedSizePct,
    this.requestedNotionalQuote,
    required this.reasoning,
    this.rejectionReason,
    required this.riskRejectionReasons,
    this.expiresAt,
    this.evaluatedAt,
    this.decidedAt,
    this.createdAt,
  });

  final String id;
  final String symbol;
  final String action;
  final String? timeframe;
  final String status;
  final String riskStatus;
  final String confidence;
  final String? entryPrice;
  final String? referencePrice;
  final String? stopLossPrice;
  final String? takeProfitPrice;
  final String? stopLossPct;
  final String? takeProfitPct;
  final String? requestedSizePct;
  final String? requestedNotionalQuote;
  final String reasoning;
  final String? rejectionReason;
  final List<String> riskRejectionReasons;
  final DateTime? expiresAt;
  final DateTime? evaluatedAt;
  final DateTime? decidedAt;
  final DateTime? createdAt;

  bool get isPendingApproval => status == 'PENDING_APPROVAL';
  bool get isHold => action == 'HOLD';
  bool get isBlocked =>
      status == 'BLOCKED_BY_RISK' ||
      status == 'REJECTED_BY_USER' ||
      status == 'EXPIRED' ||
      status == 'EXECUTION_FAILED';

  factory SignalItem.fromJson(Map<String, dynamic> json) {
    final rawReasons =
        json['risk_rejection_reasons'] as List<dynamic>? ?? const [];
    return SignalItem(
      id: (json['id'] ?? '').toString(),
      symbol: (json['symbol'] ?? '').toString(),
      action: (json['action'] ?? '').toString(),
      timeframe: _optStr(json['timeframe']),
      status: (json['status'] ?? '').toString(),
      riskStatus: (json['risk_status'] ?? '').toString(),
      confidence: (json['confidence'] ?? '0').toString(),
      entryPrice: _optStr(json['entry_price']),
      referencePrice: _optStr(json['reference_price']),
      stopLossPrice: _optStr(json['stop_loss_price']),
      takeProfitPrice: _optStr(json['take_profit_price']),
      stopLossPct: _optStr(json['stop_loss_pct']),
      takeProfitPct: _optStr(json['take_profit_pct']),
      requestedSizePct: _optStr(json['requested_size_pct']),
      requestedNotionalQuote: _optStr(json['requested_notional_quote']),
      reasoning: (json['reasoning'] ?? '').toString(),
      rejectionReason: _optStr(json['rejection_reason']),
      riskRejectionReasons: rawReasons.map((e) => e.toString()).toList(),
      expiresAt: _parseSignalDate(json['expires_at']),
      evaluatedAt: _parseSignalDate(json['evaluated_at']),
      decidedAt: _parseSignalDate(json['decided_at']),
      createdAt: _parseSignalDate(json['created_at']),
    );
  }
}

class PaginatedSignals {
  const PaginatedSignals({
    required this.items,
    required this.total,
    required this.limit,
    required this.offset,
  });

  final List<SignalItem> items;
  final int total;
  final int limit;
  final int offset;

  bool get hasMore => offset + items.length < total;

  factory PaginatedSignals.fromJson(Map<String, dynamic> json) {
    final rawItems = json['items'] as List<dynamic>? ?? const [];
    return PaginatedSignals(
      items: rawItems
          .whereType<Map<String, dynamic>>()
          .map(SignalItem.fromJson)
          .toList(),
      total: (json['total'] as num?)?.toInt() ?? 0,
      limit: (json['limit'] as num?)?.toInt() ?? 20,
      offset: (json['offset'] as num?)?.toInt() ?? 0,
    );
  }
}

class ExecutionSummary {
  const ExecutionSummary({
    required this.orderId,
    required this.symbol,
    required this.side,
    required this.status,
    required this.quantity,
    required this.fillPrice,
    required this.notionalQuote,
    required this.fee,
    required this.feeCurrency,
  });

  final String orderId;
  final String symbol;
  final String side;
  final String status;
  final String quantity;
  final String fillPrice;
  final String notionalQuote;
  final String fee;
  final String feeCurrency;

  factory ExecutionSummary.fromJson(Map<String, dynamic> json) {
    return ExecutionSummary(
      orderId: (json['order_id'] ?? '').toString(),
      symbol: (json['symbol'] ?? '').toString(),
      side: (json['side'] ?? '').toString(),
      status: (json['status'] ?? '').toString(),
      quantity: (json['quantity'] ?? '0').toString(),
      fillPrice: (json['fill_price'] ?? '0').toString(),
      notionalQuote: (json['notional_quote'] ?? '0').toString(),
      fee: (json['fee'] ?? '0').toString(),
      feeCurrency: (json['fee_currency'] ?? 'USDT').toString(),
    );
  }
}

class SignalActionResult {
  const SignalActionResult({
    required this.signal,
    this.execution,
    this.error,
  });

  final SignalItem signal;
  final ExecutionSummary? execution;
  final String? error;

  factory SignalActionResult.fromJson(Map<String, dynamic> json) {
    final rawExec = json['execution'] as Map<String, dynamic>?;
    return SignalActionResult(
      signal: SignalItem.fromJson(
        (json['signal'] as Map<String, dynamic>?) ?? const {},
      ),
      execution: rawExec != null ? ExecutionSummary.fromJson(rawExec) : null,
      error: json['error']?.toString(),
    );
  }
}
