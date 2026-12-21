import '../core/formatters.dart';

class OrderItem {
  const OrderItem({
    required this.id,
    this.signalId,
    required this.triggerSource,
    required this.tradingMode,
    required this.marketType,
    required this.exchangeId,
    required this.clientOrderId,
    required this.symbol,
    required this.side,
    required this.orderType,
    required this.status,
    required this.quantity,
    required this.filledQuantity,
    this.averageFillPrice,
    this.stopLossPrice,
    this.takeProfitPrice,
    required this.notionalQuote,
    required this.fee,
    this.feeCurrency,
    this.realizedPnlQuote,
    this.realizedPnlPct,
    this.filledAt,
    this.createdAt,
  });

  final String id;
  final String? signalId;
  final String triggerSource;
  final String tradingMode;
  final String marketType;
  final String exchangeId;
  final String clientOrderId;
  final String symbol;
  final String side;
  final String orderType;
  final String status;
  final String quantity;
  final String filledQuantity;
  final String? averageFillPrice;
  final String? stopLossPrice;
  final String? takeProfitPrice;
  final String notionalQuote;
  final String fee;
  final String? feeCurrency;
  final String? realizedPnlQuote;
  final String? realizedPnlPct;
  final DateTime? filledAt;
  final DateTime? createdAt;

  factory OrderItem.fromJson(Map<String, dynamic> json) {
    return OrderItem(
      id: (json['id'] ?? '').toString(),
      signalId: json['signal_id']?.toString(),
      triggerSource: (json['trigger_source'] ?? 'SIGNAL').toString(),
      tradingMode: (json['trading_mode'] ?? 'PAPER').toString(),
      marketType: (json['market_type'] ?? 'SPOT').toString(),
      exchangeId: (json['exchange_id'] ?? 'binance').toString(),
      clientOrderId: (json['client_order_id'] ?? '').toString(),
      symbol: (json['symbol'] ?? '').toString(),
      side: (json['side'] ?? '').toString(),
      orderType: (json['order_type'] ?? 'MARKET').toString(),
      status: (json['status'] ?? '').toString(),
      quantity: (json['quantity'] ?? '0').toString(),
      filledQuantity: (json['filled_quantity'] ?? '0').toString(),
      averageFillPrice: json['average_fill_price']?.toString(),
      stopLossPrice: json['stop_loss_price']?.toString(),
      takeProfitPrice: json['take_profit_price']?.toString(),
      notionalQuote: (json['notional_quote'] ?? '0').toString(),
      fee: (json['fee'] ?? '0').toString(),
      feeCurrency: json['fee_currency']?.toString(),
      realizedPnlQuote: json['realized_pnl_quote']?.toString(),
      realizedPnlPct: json['realized_pnl_pct']?.toString(),
      filledAt: parseUtcDateTime(json['filled_at']),
      createdAt: parseUtcDateTime(json['created_at']),
    );
  }
}

class PaginatedOrders {
  const PaginatedOrders({
    required this.items,
    required this.total,
    required this.limit,
    required this.offset,
  });

  final List<OrderItem> items;
  final int total;
  final int limit;
  final int offset;

  bool get hasMore => offset + items.length < total;

  factory PaginatedOrders.fromJson(Map<String, dynamic> json) {
    final rawItems = json['items'] as List<dynamic>? ?? const [];
    return PaginatedOrders(
      items: rawItems
          .whereType<Map<String, dynamic>>()
          .map(OrderItem.fromJson)
          .toList(),
      total: (json['total'] as num?)?.toInt() ?? 0,
      limit: (json['limit'] as num?)?.toInt() ?? 20,
      offset: (json['offset'] as num?)?.toInt() ?? 0,
    );
  }
}
