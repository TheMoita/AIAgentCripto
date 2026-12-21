import '../core/formatters.dart';

String? _optDecimal(dynamic value) => value?.toString();

class BalanceData {
  const BalanceData({
    required this.quoteCurrency,
    required this.initialBalanceQuote,
    required this.availableQuoteBalance,
    required this.allocatedQuoteValue,
    required this.totalEquityQuote,
    required this.dailyStartEquityQuote,
    required this.dailyPnlQuote,
    this.dailyRealizedPnlQuote,
    required this.dailyDrawdownPct,
    required this.realizedPnlQuote,
    required this.unrealizedPnlQuote,
  });

  final String quoteCurrency;
  final String initialBalanceQuote;
  final String availableQuoteBalance;
  final String allocatedQuoteValue;
  final String totalEquityQuote;
  final String dailyStartEquityQuote;
  final String dailyPnlQuote;
  final String? dailyRealizedPnlQuote;
  final String dailyDrawdownPct;
  final String realizedPnlQuote;
  final String unrealizedPnlQuote;

  factory BalanceData.fromJson(Map<String, dynamic> json) {
    return BalanceData(
      quoteCurrency: (json['quote_currency'] ?? 'USDT').toString(),
      initialBalanceQuote:
          (json['initial_balance_quote'] ?? '0').toString(),
      availableQuoteBalance:
          (json['available_quote_balance'] ?? '0').toString(),
      allocatedQuoteValue:
          (json['allocated_quote_value'] ?? '0').toString(),
      totalEquityQuote: (json['total_equity_quote'] ?? '0').toString(),
      dailyStartEquityQuote:
          (json['daily_start_equity_quote'] ?? '0').toString(),
      dailyPnlQuote: (json['daily_pnl_quote'] ?? '0').toString(),
      dailyRealizedPnlQuote: _optDecimal(json['daily_realized_pnl_quote']),
      dailyDrawdownPct: (json['daily_drawdown_pct'] ?? '0').toString(),
      realizedPnlQuote: (json['realized_pnl_quote'] ?? '0').toString(),
      unrealizedPnlQuote: (json['unrealized_pnl_quote'] ?? '0').toString(),
    );
  }
}

class OpenPositionItem {
  const OpenPositionItem({
    required this.positionId,
    required this.symbol,
    required this.quantity,
    required this.entryPrice,
    required this.costBasisQuote,
    required this.currentPrice,
    required this.marketValueQuote,
    required this.unrealizedPnlQuote,
    this.unrealizedPnlPct,
    this.stopLossPrice,
    this.takeProfitPrice,
    this.openedAt,
  });

  final String positionId;
  final String symbol;
  final String quantity;
  final String entryPrice;
  final String costBasisQuote;
  final String currentPrice;
  final String marketValueQuote;
  final String unrealizedPnlQuote;
  final String? unrealizedPnlPct;
  final String? stopLossPrice;
  final String? takeProfitPrice;
  final DateTime? openedAt;

  factory OpenPositionItem.fromJson(Map<String, dynamic> json) {
    return OpenPositionItem(
      positionId: (json['position_id'] ?? '').toString(),
      symbol: (json['symbol'] ?? '').toString(),
      quantity: (json['quantity'] ?? '0').toString(),
      entryPrice: (json['entry_price'] ?? '0').toString(),
      costBasisQuote: (json['cost_basis_quote'] ?? '0').toString(),
      currentPrice: (json['current_price'] ?? '0').toString(),
      marketValueQuote: (json['market_value_quote'] ?? '0').toString(),
      unrealizedPnlQuote: (json['unrealized_pnl_quote'] ?? '0').toString(),
      unrealizedPnlPct: _optDecimal(json['unrealized_pnl_pct']),
      stopLossPrice: _optDecimal(json['stop_loss_price']),
      takeProfitPrice: _optDecimal(json['take_profit_price']),
      openedAt: parseUtcDateTime(json['opened_at']),
    );
  }
}

class SnapshotItem {
  const SnapshotItem({
    required this.id,
    required this.tradingMode,
    required this.quoteCurrency,
    required this.totalEquityQuote,
    required this.availableQuoteBalance,
    required this.allocatedQuoteValue,
    required this.dailyStartEquityQuote,
    required this.dailyPnlQuote,
    required this.dailyDrawdownPct,
    this.snapshotAt,
  });

  final String id;
  final String tradingMode;
  final String quoteCurrency;
  final String totalEquityQuote;
  final String availableQuoteBalance;
  final String allocatedQuoteValue;
  final String dailyStartEquityQuote;
  final String dailyPnlQuote;
  final String dailyDrawdownPct;
  final DateTime? snapshotAt;

  factory SnapshotItem.fromJson(Map<String, dynamic> json) {
    return SnapshotItem(
      id: (json['id'] ?? '').toString(),
      tradingMode: (json['trading_mode'] ?? 'PAPER').toString(),
      quoteCurrency: (json['quote_currency'] ?? 'USDT').toString(),
      totalEquityQuote: (json['total_equity_quote'] ?? '0').toString(),
      availableQuoteBalance:
          (json['available_quote_balance'] ?? '0').toString(),
      allocatedQuoteValue:
          (json['allocated_quote_value'] ?? '0').toString(),
      dailyStartEquityQuote:
          (json['daily_start_equity_quote'] ?? '0').toString(),
      dailyPnlQuote: (json['daily_pnl_quote'] ?? '0').toString(),
      dailyDrawdownPct: (json['daily_drawdown_pct'] ?? '0').toString(),
      snapshotAt: parseUtcDateTime(json['snapshot_at']),
    );
  }
}

class PortfolioSummary {
  const PortfolioSummary({
    required this.balance,
    required this.openPositions,
    this.latestSnapshot,
  });

  final BalanceData balance;
  final List<OpenPositionItem> openPositions;
  final SnapshotItem? latestSnapshot;

  factory PortfolioSummary.fromJson(Map<String, dynamic> json) {
    final rawPositions =
        json['open_positions'] as List<dynamic>? ?? const [];
    final rawSnapshot = json['latest_snapshot'] as Map<String, dynamic>?;
    return PortfolioSummary(
      balance: BalanceData.fromJson(
        (json['balance'] as Map<String, dynamic>?) ?? const {},
      ),
      openPositions: rawPositions
          .whereType<Map<String, dynamic>>()
          .map(OpenPositionItem.fromJson)
          .toList(),
      latestSnapshot:
          rawSnapshot != null ? SnapshotItem.fromJson(rawSnapshot) : null,
    );
  }
}
