import '../core/formatters.dart';

class CalendarTradeItem {
  const CalendarTradeItem({
    required this.symbol,
    required this.realizedPnlQuote,
    required this.realizedPnlPct,
    required this.exitReason,
    this.closedAt,
  });

  final String symbol;
  final String realizedPnlQuote;
  final String realizedPnlPct;
  final String exitReason;
  final DateTime? closedAt;

  factory CalendarTradeItem.fromJson(Map<String, dynamic> json) {
    return CalendarTradeItem(
      symbol: (json['symbol'] ?? '').toString(),
      realizedPnlQuote: (json['realized_pnl_quote'] ?? '0').toString(),
      realizedPnlPct: (json['realized_pnl_pct'] ?? '0').toString(),
      exitReason: (json['exit_reason'] ?? 'MANUAL').toString(),
      closedAt: parseUtcDateTime(json['closed_at']),
    );
  }
}

class CalendarDaySummary {
  const CalendarDaySummary({
    required this.date,
    required this.realizedPnlQuote,
    required this.tradeCount,
    required this.winCount,
    required this.lossCount,
    required this.trades,
  });

  /// ISO date key in local timezone (`YYYY-MM-DD`).
  final String date;
  final String realizedPnlQuote;
  final int tradeCount;
  final int winCount;
  final int lossCount;
  final List<CalendarTradeItem> trades;

  int? get dayOfMonth {
    final parts = date.split('-');
    if (parts.length != 3) {
      return null;
    }
    return int.tryParse(parts[2]);
  }

  factory CalendarDaySummary.fromJson(Map<String, dynamic> json) {
    final rawTrades = json['trades'] as List<dynamic>? ?? const [];
    return CalendarDaySummary(
      date: (json['date'] ?? '').toString(),
      realizedPnlQuote: (json['realized_pnl_quote'] ?? '0').toString(),
      tradeCount: (json['trade_count'] as num?)?.toInt() ?? 0,
      winCount: (json['win_count'] as num?)?.toInt() ?? 0,
      lossCount: (json['loss_count'] as num?)?.toInt() ?? 0,
      trades: rawTrades
          .whereType<Map<String, dynamic>>()
          .map(CalendarTradeItem.fromJson)
          .toList(),
    );
  }
}

class PnlCalendarData {
  const PnlCalendarData({
    required this.year,
    required this.month,
    required this.totalPnlQuote,
    required this.totalTrades,
    required this.winCount,
    required this.lossCount,
    required this.winRatePct,
    required this.greenDays,
    required this.redDays,
    required this.days,
  });

  final int year;
  final int month;
  final String totalPnlQuote;
  final int totalTrades;
  final int winCount;
  final int lossCount;
  final String winRatePct;
  final int greenDays;
  final int redDays;
  final List<CalendarDaySummary> days;

  CalendarDaySummary? dayFor(int day) {
    final key =
        '${year.toString().padLeft(4, '0')}-${month.toString().padLeft(2, '0')}-${day.toString().padLeft(2, '0')}';
    for (final entry in days) {
      if (entry.date == key || entry.dayOfMonth == day) {
        return entry;
      }
    }
    return null;
  }

  factory PnlCalendarData.empty(int year, int month) {
    return PnlCalendarData(
      year: year,
      month: month,
      totalPnlQuote: '0.00000000',
      totalTrades: 0,
      winCount: 0,
      lossCount: 0,
      winRatePct: '0.00000000',
      greenDays: 0,
      redDays: 0,
      days: const [],
    );
  }

  factory PnlCalendarData.fromJson(Map<String, dynamic> json) {
    final rawDays = json['days'] as List<dynamic>? ?? const [];
    return PnlCalendarData(
      year: (json['year'] as num?)?.toInt() ?? DateTime.now().year,
      month: (json['month'] as num?)?.toInt() ?? DateTime.now().month,
      totalPnlQuote: (json['total_pnl_quote'] ?? '0').toString(),
      totalTrades: (json['total_trades'] as num?)?.toInt() ?? 0,
      winCount: (json['win_count'] as num?)?.toInt() ?? 0,
      lossCount: (json['loss_count'] as num?)?.toInt() ?? 0,
      winRatePct: (json['win_rate_pct'] ?? '0').toString(),
      greenDays: (json['green_days'] as num?)?.toInt() ?? 0,
      redDays: (json['red_days'] as num?)?.toInt() ?? 0,
      days: rawDays
          .whereType<Map<String, dynamic>>()
          .map(CalendarDaySummary.fromJson)
          .toList(),
    );
  }
}
