class SymbolAnalyticsItem {
  const SymbolAnalyticsItem({
    required this.symbol,
    required this.tradeCount,
    required this.winCount,
    required this.lossCount,
    required this.winRatePct,
    required this.totalPnlQuote,
    required this.avgPnlQuote,
    required this.source,
  });

  final String symbol;
  final int tradeCount;
  final int winCount;
  final int lossCount;
  final String winRatePct;
  final String totalPnlQuote;
  final String avgPnlQuote;
  final String source;

  bool get isWhitelist => source == 'WHITELIST';

  factory SymbolAnalyticsItem.fromJson(Map<String, dynamic> json) {
    return SymbolAnalyticsItem(
      symbol: (json['symbol'] ?? '').toString(),
      tradeCount: (json['trade_count'] as num?)?.toInt() ?? 0,
      winCount: (json['win_count'] as num?)?.toInt() ?? 0,
      lossCount: (json['loss_count'] as num?)?.toInt() ?? 0,
      winRatePct: (json['win_rate_pct'] ?? '0').toString(),
      totalPnlQuote: (json['total_pnl_quote'] ?? '0').toString(),
      avgPnlQuote: (json['avg_pnl_quote'] ?? '0').toString(),
      source: (json['source'] ?? 'WHITELIST').toString(),
    );
  }
}

class SourceAnalyticsItem {
  const SourceAnalyticsItem({
    required this.source,
    required this.tradeCount,
    required this.winCount,
    required this.lossCount,
    required this.winRatePct,
    required this.totalPnlQuote,
  });

  final String source;
  final int tradeCount;
  final int winCount;
  final int lossCount;
  final String winRatePct;
  final String totalPnlQuote;

  factory SourceAnalyticsItem.fromJson(Map<String, dynamic> json) {
    return SourceAnalyticsItem(
      source: (json['source'] ?? 'WHITELIST').toString(),
      tradeCount: (json['trade_count'] as num?)?.toInt() ?? 0,
      winCount: (json['win_count'] as num?)?.toInt() ?? 0,
      lossCount: (json['loss_count'] as num?)?.toInt() ?? 0,
      winRatePct: (json['win_rate_pct'] ?? '0').toString(),
      totalPnlQuote: (json['total_pnl_quote'] ?? '0').toString(),
    );
  }
}

class ExitReasonAnalyticsItem {
  const ExitReasonAnalyticsItem({
    required this.reason,
    required this.tradeCount,
    required this.winCount,
    required this.lossCount,
    required this.winRatePct,
    required this.totalPnlQuote,
  });

  final String reason;
  final int tradeCount;
  final int winCount;
  final int lossCount;
  final String winRatePct;
  final String totalPnlQuote;

  factory ExitReasonAnalyticsItem.fromJson(Map<String, dynamic> json) {
    return ExitReasonAnalyticsItem(
      reason: (json['reason'] ?? 'UNKNOWN').toString(),
      tradeCount: (json['trade_count'] as num?)?.toInt() ?? 0,
      winCount: (json['win_count'] as num?)?.toInt() ?? 0,
      lossCount: (json['loss_count'] as num?)?.toInt() ?? 0,
      winRatePct: (json['win_rate_pct'] ?? '0').toString(),
      totalPnlQuote: (json['total_pnl_quote'] ?? '0').toString(),
    );
  }
}

class PortfolioAnalyticsData {
  const PortfolioAnalyticsData({
    this.days,
    required this.totalClosedTrades,
    required this.winCount,
    required this.lossCount,
    required this.totalRealizedPnlQuote,
    required this.winRatePct,
    this.profitFactor,
    required this.totalFeesQuote,
    this.avgSlippagePct,
    this.avgSlippageBps,
    required this.bySymbol,
    required this.bySource,
    required this.byExitReason,
  });

  final int? days;
  final int totalClosedTrades;
  final int winCount;
  final int lossCount;
  final String totalRealizedPnlQuote;
  final String winRatePct;
  final String? profitFactor;
  final String totalFeesQuote;
  final String? avgSlippagePct;
  final String? avgSlippageBps;
  final List<SymbolAnalyticsItem> bySymbol;
  final List<SourceAnalyticsItem> bySource;
  final List<ExitReasonAnalyticsItem> byExitReason;

  factory PortfolioAnalyticsData.fromJson(Map<String, dynamic> json) {
    final rawSymbols = json['by_symbol'] as List<dynamic>? ?? const [];
    final rawSources = json['by_source'] as List<dynamic>? ?? const [];
    final rawReasons = json['by_exit_reason'] as List<dynamic>? ?? const [];
    return PortfolioAnalyticsData(
      days: (json['days'] as num?)?.toInt(),
      totalClosedTrades: (json['total_closed_trades'] as num?)?.toInt() ?? 0,
      winCount: (json['win_count'] as num?)?.toInt() ?? 0,
      lossCount: (json['loss_count'] as num?)?.toInt() ?? 0,
      totalRealizedPnlQuote:
          (json['total_realized_pnl_quote'] ?? '0').toString(),
      winRatePct: (json['win_rate_pct'] ?? '0').toString(),
      profitFactor: json['profit_factor']?.toString(),
      totalFeesQuote: (json['total_fees_quote'] ?? '0').toString(),
      avgSlippagePct: json['avg_slippage_pct']?.toString(),
      avgSlippageBps: json['avg_slippage_bps']?.toString(),
      bySymbol: rawSymbols
          .whereType<Map<String, dynamic>>()
          .map(SymbolAnalyticsItem.fromJson)
          .toList(),
      bySource: rawSources
          .whereType<Map<String, dynamic>>()
          .map(SourceAnalyticsItem.fromJson)
          .toList(),
      byExitReason: rawReasons
          .whereType<Map<String, dynamic>>()
          .map(ExitReasonAnalyticsItem.fromJson)
          .toList(),
    );
  }
}
