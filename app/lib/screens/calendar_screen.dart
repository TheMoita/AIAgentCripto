import 'package:flutter/material.dart';

import '../core/formatters.dart';
import '../core/theme/phantom_theme.dart';
import '../models/pnl_calendar.dart';
import '../state/app_controller.dart';
import '../widgets/state_views.dart';
import '../widgets/status_badge.dart';
import '../widgets/token_avatar.dart';

const List<String> _ptMonths = [
  'Janeiro',
  'Fevereiro',
  'Março',
  'Abril',
  'Maio',
  'Junho',
  'Julho',
  'Agosto',
  'Setembro',
  'Outubro',
  'Novembro',
  'Dezembro',
];

const List<String> _ptWeekdaysShort = [
  'Seg',
  'Ter',
  'Qua',
  'Qui',
  'Sex',
  'Sáb',
  'Dom',
];

String _formatMonthTitle(int year, int month) {
  final idx = (month - 1).clamp(0, 11);
  return '${_ptMonths[idx]} $year';
}

String _formatCompactSigned(String? raw) {
  final formatted = formatSignedUsdtFixed(raw);
  if (formatted == '--') {
    return '—';
  }
  return formatted.replaceFirst(RegExp(r'\s+USDT$'), '');
}

String _formatLocalTimeHHmm(DateTime? dt) {
  if (dt == null) {
    return '--:--';
  }
  final local = dt.toLocal();
  final hh = local.hour.toString().padLeft(2, '0');
  final mm = local.minute.toString().padLeft(2, '0');
  return '$hh:$mm';
}

String _formatDaySheetTitle(int year, int month, int day) {
  final idx = (month - 1).clamp(0, 11);
  return '$day de ${_ptMonths[idx]} de $year';
}

Color _exitReasonColor(String reason) {
  return switch (reason.toUpperCase()) {
    'TAKE_PROFIT' => PhantomColors.positive,
    'STOP_LOSS' => PhantomColors.negative,
    'MANUAL' => PhantomColors.warning,
    'SIGNAL' => PhantomColors.accent,
    _ => PhantomColors.textSecondary,
  };
}

String _exitReasonLabel(String reason) {
  return switch (reason.toUpperCase()) {
    'TAKE_PROFIT' => 'Take Profit',
    'STOP_LOSS' => 'Stop Loss',
    'SIGNAL' => 'Sinal',
    'MANUAL' => 'Fecho Manual',
    _ => reason,
  };
}

class CalendarScreen extends StatelessWidget {
  const CalendarScreen({
    super.key,
    required this.controller,
    required this.onOpenSettings,
  });

  final AppController controller;
  final VoidCallback onOpenSettings;

  Future<void> _showDayTradesSheet(
    BuildContext context, {
    required int year,
    required int month,
    required int day,
    required CalendarDaySummary summary,
  }) async {
    final isPos = isPositiveDecimal(summary.realizedPnlQuote);
    final isNeg = isNegativeDecimal(summary.realizedPnlQuote);
    final dayColor = isPos
        ? PhantomColors.positive
        : isNeg
            ? PhantomColors.negative
            : PhantomColors.textSecondary;

    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (sheetContext) {
        final maxHeight = MediaQuery.of(sheetContext).size.height * 0.7;
        return SafeArea(
          top: false,
          child: ConstrainedBox(
            constraints: BoxConstraints(maxHeight: maxHeight),
            child: Padding(
              padding: const EdgeInsets.fromLTRB(18, 12, 18, 18),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Center(
                    child: Container(
                      width: 36,
                      height: 4,
                      margin: const EdgeInsets.only(bottom: 14),
                      decoration: BoxDecoration(
                        color: Colors.white.withValues(alpha: 0.18),
                        borderRadius: BorderRadius.circular(999),
                      ),
                    ),
                  ),
                  Row(
                    children: [
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              _formatDaySheetTitle(year, month, day),
                              style: const TextStyle(
                                fontSize: 16,
                                fontWeight: FontWeight.w800,
                                color: PhantomColors.textPrimary,
                              ),
                            ),
                            const SizedBox(height: 2),
                            Text(
                              summary.tradeCount == 1
                                  ? '1 trade fechada'
                                  : '${summary.tradeCount} trades fechadas',
                              style: const TextStyle(
                                fontSize: 12,
                                color: PhantomColors.textSecondary,
                              ),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(width: 8),
                      Container(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 10,
                          vertical: 6,
                        ),
                        decoration: BoxDecoration(
                          color: dayColor.withValues(alpha: 0.16),
                          borderRadius: BorderRadius.circular(12),
                          border: Border.all(
                            color: dayColor.withValues(alpha: 0.4),
                          ),
                        ),
                        child: Text(
                          formatSignedUsdtFixed(summary.realizedPnlQuote),
                          style: tabularStyle(
                            Theme.of(sheetContext).textTheme.bodyMedium,
                            fontSize: 13,
                            fontWeight: FontWeight.w800,
                            color: dayColor,
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 14),
                  Flexible(
                    child: ListView.separated(
                      shrinkWrap: true,
                      itemCount: summary.trades.length,
                      separatorBuilder: (_, _) => const Divider(
                        height: 1,
                        indent: 50,
                        color: PhantomColors.subtleBorder,
                      ),
                      itemBuilder: (_, idx) {
                        final trade = summary.trades[idx];
                        final tPos = isPositiveDecimal(trade.realizedPnlQuote);
                        final tNeg = isNegativeDecimal(trade.realizedPnlQuote);
                        final tColor = tPos
                            ? PhantomColors.positive
                            : tNeg
                                ? PhantomColors.negative
                                : PhantomColors.textSecondary;
                        final pctFmt = formatDecimal(
                          trade.realizedPnlPct,
                          minDecimals: 2,
                          maxDecimals: 2,
                        );
                        final pctLabel = pctFmt == '--'
                            ? '--'
                            : (tPos && !pctFmt.startsWith('+')
                                ? '+$pctFmt%'
                                : '$pctFmt%');

                        return Padding(
                          padding: const EdgeInsets.symmetric(vertical: 10),
                          child: Row(
                            children: [
                              TokenAvatar(symbol: trade.symbol, size: 36),
                              const SizedBox(width: 10),
                              Expanded(
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Text(
                                      trade.symbol,
                                      maxLines: 1,
                                      overflow: TextOverflow.ellipsis,
                                      style: const TextStyle(
                                        fontSize: 14,
                                        fontWeight: FontWeight.w700,
                                        color: PhantomColors.textPrimary,
                                      ),
                                    ),
                                    const SizedBox(height: 4),
                                    Wrap(
                                      spacing: 6,
                                      runSpacing: 4,
                                      crossAxisAlignment:
                                          WrapCrossAlignment.center,
                                      children: [
                                        StatusBadge(
                                          label: _exitReasonLabel(
                                            trade.exitReason,
                                          ),
                                          color: _exitReasonColor(
                                            trade.exitReason,
                                          ),
                                        ),
                                        Text(
                                          _formatLocalTimeHHmm(trade.closedAt),
                                          style: tabularStyle(
                                            Theme.of(sheetContext)
                                                .textTheme
                                                .bodySmall,
                                            fontSize: 11.5,
                                            color: PhantomColors.textSecondary,
                                          ),
                                        ),
                                      ],
                                    ),
                                  ],
                                ),
                              ),
                              const SizedBox(width: 8),
                              Column(
                                crossAxisAlignment: CrossAxisAlignment.end,
                                children: [
                                  Text(
                                    formatSignedUsdtFixed(
                                      trade.realizedPnlQuote,
                                    ),
                                    style: tabularStyle(
                                      Theme.of(sheetContext)
                                          .textTheme
                                          .bodyMedium,
                                      fontSize: 13.5,
                                      fontWeight: FontWeight.w700,
                                      color: tColor,
                                    ),
                                  ),
                                  const SizedBox(height: 2),
                                  Text(
                                    pctLabel,
                                    style: tabularStyle(
                                      Theme.of(sheetContext)
                                          .textTheme
                                          .bodySmall,
                                      fontSize: 11.5,
                                      fontWeight: FontWeight.w600,
                                      color: tColor,
                                    ),
                                  ),
                                ],
                              ),
                            ],
                          ),
                        );
                      },
                    ),
                  ),
                ],
              ),
            ),
          ),
        );
      },
    );
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: controller,
      builder: (context, _) {
        if (!controller.isConfigured) {
          return SafeArea(
            bottom: false,
            child: ListView(
              padding: const EdgeInsets.fromLTRB(
                16,
                12,
                16,
                kFloatingNavBottomPadding,
              ),
              children: [
                const Text(
                  'Calendário',
                  style: TextStyle(
                    fontSize: 22,
                    fontWeight: FontWeight.w800,
                    color: PhantomColors.textPrimary,
                  ),
                ),
                const SizedBox(height: 16),
                const EmptyStateView(
                  icon: Icons.vpn_key_outlined,
                  title: 'API Token não configurado',
                  subtitle: 'Configura o API Bearer Token nas Definições.',
                ),
                const SizedBox(height: 12),
                FilledButton.icon(
                  onPressed: onOpenSettings,
                  icon: const Icon(Icons.tune_rounded),
                  label: const Text('Abrir Definições'),
                ),
              ],
            ),
          );
        }

        final year = controller.calendarYear;
        final month = controller.calendarMonth;
        final nowLocal = controller.currentLocalDate;
        final calendarData =
            controller.pnlCalendar != null &&
                    controller.pnlCalendar!.year == year &&
                    controller.pnlCalendar!.month == month
                ? controller.pnlCalendar!
                : PnlCalendarData.empty(year, month);

        final totalPos = isPositiveDecimal(calendarData.totalPnlQuote);
        final totalNeg = isNegativeDecimal(calendarData.totalPnlQuote);
        final totalColor = totalPos
            ? PhantomColors.positive
            : totalNeg
                ? PhantomColors.negative
                : PhantomColors.textPrimary;

        final daysInMonth = DateUtils.getDaysInMonth(year, month);
        final firstWeekdayOffset = DateTime(year, month, 1).weekday - 1;
        final totalCells = firstWeekdayOffset + daysInMonth;
        final rowCount = (totalCells / 7).ceil();

        return SafeArea(
          bottom: false,
          child: RefreshIndicator(
            color: PhantomColors.accent,
            backgroundColor: PhantomColors.surfaceElevated,
            onRefresh: () => controller.loadPnlCalendar(year: year, month: month),
            child: ListView(
              physics: const AlwaysScrollableScrollPhysics(),
              padding: const EdgeInsets.fromLTRB(
                14,
                12,
                14,
                kFloatingNavBottomPadding,
              ),
              children: [
                // Header + Month Switcher
                Row(
                  children: [
                    const Text(
                      'Calendário',
                      style: TextStyle(
                        fontSize: 22,
                        fontWeight: FontWeight.w800,
                        color: PhantomColors.textPrimary,
                      ),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Align(
                        alignment: Alignment.centerRight,
                        child: FittedBox(
                          fit: BoxFit.scaleDown,
                          child: Container(
                            decoration: BoxDecoration(
                              color: PhantomColors.surface,
                              borderRadius: BorderRadius.circular(14),
                              border:
                                  Border.all(color: PhantomColors.subtleBorder),
                            ),
                            child: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                IconButton(
                                  key: const Key('calendar_prev_month'),
                                  icon: const Icon(Icons.chevron_left_rounded),
                                  iconSize: 20,
                                  visualDensity: VisualDensity.compact,
                                  constraints: const BoxConstraints(
                                    minWidth: 30,
                                    minHeight: 32,
                                  ),
                                  padding: EdgeInsets.zero,
                                  color: PhantomColors.textPrimary,
                                  onPressed:
                                      controller.goToPreviousCalendarMonth,
                                ),
                                Padding(
                                  padding:
                                      const EdgeInsets.symmetric(horizontal: 2),
                                  child: Text(
                                    _formatMonthTitle(year, month),
                                    key: const Key('calendar_month_label'),
                                    maxLines: 1,
                                    softWrap: false,
                                    style: const TextStyle(
                                      fontSize: 12.5,
                                      fontWeight: FontWeight.w700,
                                      color: PhantomColors.textPrimary,
                                    ),
                                  ),
                                ),
                                IconButton(
                                  key: const Key('calendar_next_month'),
                                  icon: const Icon(Icons.chevron_right_rounded),
                                  iconSize: 20,
                                  visualDensity: VisualDensity.compact,
                                  constraints: const BoxConstraints(
                                    minWidth: 30,
                                    minHeight: 32,
                                  ),
                                  padding: EdgeInsets.zero,
                                  color: controller.canGoToNextCalendarMonth
                                      ? PhantomColors.textPrimary
                                      : PhantomColors.textSecondary
                                          .withValues(alpha: 0.35),
                                  onPressed: controller.canGoToNextCalendarMonth
                                      ? controller.goToNextCalendarMonth
                                      : null,
                                ),
                              ],
                            ),
                          ),
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 12),

                if (controller.calendarErrorMessage != null) ...[
                  ErrorRetryView(
                    message: controller.calendarErrorMessage!,
                    onRetry: () =>
                        controller.loadPnlCalendar(year: year, month: month),
                    onOpenSettings:
                        controller.isAuthError ? onOpenSettings : null,
                  ),
                  const SizedBox(height: 12),
                ],

                // Two Top Summary Cards Side by Side
                IntrinsicHeight(
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Expanded(
                        child: Card(
                          child: Padding(
                            padding: const EdgeInsets.all(14),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              mainAxisAlignment: MainAxisAlignment.center,
                              children: [
                                const Text(
                                  'P&L do Mês',
                                  style: TextStyle(
                                    fontSize: 12,
                                    fontWeight: FontWeight.w600,
                                    color: PhantomColors.textSecondary,
                                  ),
                                ),
                                const SizedBox(height: 6),
                                FittedBox(
                                  fit: BoxFit.scaleDown,
                                  alignment: Alignment.centerLeft,
                                  child: Text(
                                    formatSignedUsdtFixed(
                                      calendarData.totalPnlQuote,
                                    ),
                                    key: const Key('calendar_monthly_pnl'),
                                    style: tabularStyle(
                                      Theme.of(context).textTheme.headlineSmall,
                                      fontSize: 22,
                                      fontWeight: FontWeight.w800,
                                      color: totalColor,
                                    ),
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Card(
                          child: Padding(
                            padding: const EdgeInsets.all(14),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                const Text(
                                  'Resumo do Mês',
                                  style: TextStyle(
                                    fontSize: 12,
                                    fontWeight: FontWeight.w600,
                                    color: PhantomColors.textSecondary,
                                  ),
                                ),
                                const SizedBox(height: 6),
                                FittedBox(
                                  fit: BoxFit.scaleDown,
                                  alignment: Alignment.centerLeft,
                                  child: Text(
                                    '${formatTradeCount(calendarData.totalTrades)} · ${formatUsdtFixed(calendarData.winRatePct, decimals: 1).replaceFirst(RegExp(r'\s+USDT$'), '')}% win',
                                    style: tabularStyle(
                                      Theme.of(context).textTheme.bodyMedium,
                                      fontSize: 13.5,
                                      fontWeight: FontWeight.w700,
                                      color: PhantomColors.textPrimary,
                                    ),
                                  ),
                                ),
                                const SizedBox(height: 6),
                                Wrap(
                                  spacing: 8,
                                  runSpacing: 4,
                                  children: [
                                    _MiniDayCount(
                                      color: PhantomColors.positive,
                                      text: '${calendarData.greenDays} verdes',
                                    ),
                                    _MiniDayCount(
                                      color: PhantomColors.negative,
                                      text: '${calendarData.redDays} verm.',
                                    ),
                                  ],
                                ),
                              ],
                            ),
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 14),

                if (controller.isLoadingCalendar)
                  const Padding(
                    padding: EdgeInsets.only(bottom: 8),
                    child: ClipRRect(
                      borderRadius: BorderRadius.all(Radius.circular(999)),
                      child: LinearProgressIndicator(
                        minHeight: 3,
                        backgroundColor: PhantomColors.surfaceElevated,
                        color: PhantomColors.accent,
                      ),
                    ),
                  ),

                // Weekday labels (Seg..Dom)
                Padding(
                  padding: const EdgeInsets.only(bottom: 6),
                  child: Row(
                    children: _ptWeekdaysShort
                        .map(
                          (label) => Expanded(
                            child: Center(
                              child: Text(
                                label,
                                style: const TextStyle(
                                  fontSize: 11,
                                  fontWeight: FontWeight.w700,
                                  color: PhantomColors.textSecondary,
                                ),
                              ),
                            ),
                          ),
                        )
                        .toList(),
                  ),
                ),

                // 7-Column Month Grid
                Column(
                  children: List.generate(rowCount, (rowIndex) {
                    return Padding(
                      padding: const EdgeInsets.only(bottom: 6),
                      child: Row(
                        children: List.generate(7, (colIndex) {
                          final cellIndex = rowIndex * 7 + colIndex;
                          final dayNumber = cellIndex - firstWeekdayOffset + 1;
                          if (dayNumber < 1 || dayNumber > daysInMonth) {
                            return const Expanded(child: SizedBox(height: 64));
                          }

                          final summary = calendarData.dayFor(dayNumber);
                          final todayDate = DateTime(
                            nowLocal.year,
                            nowLocal.month,
                            nowLocal.day,
                          );
                          final cellDate = DateTime(year, month, dayNumber);
                          final isToday = cellDate == todayDate;
                          final isFuture = cellDate.isAfter(todayDate);

                          return Expanded(
                            child: Padding(
                              padding:
                                  const EdgeInsets.symmetric(horizontal: 2.5),
                              child: _CalendarDayCell(
                                key: Key('calendar_day_$dayNumber'),
                                day: dayNumber,
                                summary: summary,
                                isToday: isToday,
                                isFuture: isFuture,
                                onTap: summary != null && summary.tradeCount > 0
                                    ? () => _showDayTradesSheet(
                                          context,
                                          year: year,
                                          month: month,
                                          day: dayNumber,
                                          summary: summary,
                                        )
                                    : null,
                              ),
                            ),
                          );
                        }),
                      ),
                    );
                  }),
                ),
              ],
            ),
          ),
        );
      },
    );
  }
}

class _MiniDayCount extends StatelessWidget {
  const _MiniDayCount({
    required this.color,
    required this.text,
  });

  final Color color;
  final String text;

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Container(
          width: 7,
          height: 7,
          decoration: BoxDecoration(
            shape: BoxShape.circle,
            color: color,
          ),
        ),
        const SizedBox(width: 4),
        Text(
          text,
          style: tabularStyle(
            Theme.of(context).textTheme.bodySmall,
            fontSize: 11,
            fontWeight: FontWeight.w600,
            color: PhantomColors.textSecondary,
          ),
        ),
      ],
    );
  }
}

class _CalendarDayCell extends StatelessWidget {
  const _CalendarDayCell({
    super.key,
    required this.day,
    required this.summary,
    required this.isToday,
    this.isFuture = false,
    this.onTap,
  });

  final int day;
  final CalendarDaySummary? summary;
  final bool isToday;
  final bool isFuture;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final hasTrades = summary != null && summary!.tradeCount > 0;
    final isPos = hasTrades && isPositiveDecimal(summary!.realizedPnlQuote);
    final isNeg = hasTrades && isNegativeDecimal(summary!.realizedPnlQuote);
    final dimFuture = isFuture && !hasTrades;

    final Color bgColor;
    final Color borderColor;
    final Color pnlColor;

    if (isPos) {
      bgColor = PhantomColors.positive.withValues(alpha: 0.16);
      borderColor = isToday
          ? PhantomColors.accent
          : PhantomColors.positive.withValues(alpha: 0.45);
      pnlColor = PhantomColors.positive;
    } else if (isNeg) {
      bgColor = PhantomColors.negative.withValues(alpha: 0.16);
      borderColor = isToday
          ? PhantomColors.accent
          : PhantomColors.negative.withValues(alpha: 0.45);
      pnlColor = PhantomColors.negative;
    } else {
      bgColor = PhantomColors.surface;
      borderColor =
          isToday ? PhantomColors.accent : PhantomColors.subtleBorder;
      pnlColor = PhantomColors.textSecondary;
    }

    final borderWidth = isToday ? 1.6 : 1.0;

    final cell = Material(
      color: Colors.transparent,
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(11),
        child: Ink(
          height: 64,
          padding: const EdgeInsets.fromLTRB(4, 5, 4, 4),
          decoration: BoxDecoration(
            color: bgColor,
            borderRadius: BorderRadius.circular(11),
            border: Border.all(color: borderColor, width: borderWidth),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Text(
                '$day',
                textAlign: TextAlign.left,
                style: tabularStyle(
                  Theme.of(context).textTheme.bodySmall,
                  fontSize: 10.5,
                  fontWeight: isToday ? FontWeight.w800 : FontWeight.w600,
                  color: isToday
                      ? PhantomColors.accent
                      : (hasTrades
                          ? PhantomColors.textPrimary
                          : PhantomColors.textSecondary),
                ),
              ),
              if (hasTrades) ...[
                FittedBox(
                  fit: BoxFit.scaleDown,
                  child: Text(
                    _formatCompactSigned(summary!.realizedPnlQuote),
                    maxLines: 1,
                    style: tabularStyle(
                      Theme.of(context).textTheme.bodySmall,
                      fontSize: 11,
                      fontWeight: FontWeight.w800,
                      color: pnlColor,
                    ),
                  ),
                ),
                Text(
                  '${summary!.tradeCount}t',
                  textAlign: TextAlign.center,
                  maxLines: 1,
                  style: tabularStyle(
                    Theme.of(context).textTheme.bodySmall,
                    fontSize: 9.5,
                    fontWeight: FontWeight.w600,
                    color: PhantomColors.textSecondary,
                  ),
                ),
              ] else if (!dimFuture) ...[
                const Center(
                  child: Text(
                    '—',
                    style: TextStyle(
                      fontSize: 12,
                      color: PhantomColors.textSecondary,
                    ),
                  ),
                ),
                const SizedBox(height: 6),
              ] else ...[
                const SizedBox(height: 18),
              ],
            ],
          ),
        ),
      ),
    );

    if (dimFuture) {
      return Opacity(opacity: 0.38, child: cell);
    }
    return cell;
  }
}
