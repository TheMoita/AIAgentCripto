import 'package:flutter/material.dart';

import '../core/formatters.dart';
import '../core/theme/phantom_theme.dart';

/// Compact horizontal SL ──●── TP distance indicator for an open Spot position.
///
/// Omits itself safely when SL/TP/current price are unavailable or `TP <= SL`.
class PositionSlTpBar extends StatelessWidget {
  const PositionSlTpBar({
    super.key,
    required this.stopLossPrice,
    required this.takeProfitPrice,
    required this.currentPrice,
    this.entryPrice,
    this.stopLossLabel,
    this.takeProfitLabel,
  });

  factory PositionSlTpBar.fromStrings({
    Key? key,
    String? stopLossPrice,
    String? takeProfitPrice,
    String? currentPrice,
    String? entryPrice,
  }) {
    return PositionSlTpBar(
      key: key,
      stopLossPrice: double.tryParse(stopLossPrice ?? ''),
      takeProfitPrice: double.tryParse(takeProfitPrice ?? ''),
      currentPrice: double.tryParse(currentPrice ?? ''),
      entryPrice: double.tryParse(entryPrice ?? ''),
      stopLossLabel: stopLossPrice,
      takeProfitLabel: takeProfitPrice,
    );
  }

  final double? stopLossPrice;
  final double? takeProfitPrice;
  final double? currentPrice;
  final double? entryPrice;
  final String? stopLossLabel;
  final String? takeProfitLabel;

  /// Normalizes current price within `[stopLossPrice, takeProfitPrice]`, clamped to `[0.0, 1.0]`.
  static double computeProgress({
    required double currentPrice,
    required double stopLossPrice,
    required double takeProfitPrice,
  }) {
    final range = takeProfitPrice - stopLossPrice;
    if (range <= 0) {
      return 0.0;
    }
    return ((currentPrice - stopLossPrice) / range).clamp(0.0, 1.0);
  }

  /// Returns normalized entry tick position iff `stopLossPrice < entryPrice < takeProfitPrice`.
  static double? computeEntryProgress({
    required double? entryPrice,
    required double stopLossPrice,
    required double takeProfitPrice,
  }) {
    if (entryPrice == null) {
      return null;
    }
    if (entryPrice <= stopLossPrice || entryPrice >= takeProfitPrice) {
      return null;
    }
    return (entryPrice - stopLossPrice) / (takeProfitPrice - stopLossPrice);
  }

  static Color resolveDotColor(double progress) {
    final clamped = progress.clamp(0.0, 1.0);
    if (clamped <= 0.5) {
      return Color.lerp(
            PhantomColors.negative,
            PhantomColors.accent,
            clamped / 0.5,
          ) ??
          PhantomColors.negative;
    }
    return Color.lerp(
          PhantomColors.accent,
          PhantomColors.positive,
          (clamped - 0.5) / 0.5,
        ) ??
        PhantomColors.positive;
  }

  static String _formatDistancePct(double target, double current) {
    if (current <= 0) {
      return '--';
    }
    final pct = ((target - current) / current) * 100.0;
    final sign = pct > 0 ? '+' : '';
    return '$sign${pct.toStringAsFixed(1)}%';
  }

  @override
  Widget build(BuildContext context) {
    final sl = stopLossPrice;
    final tp = takeProfitPrice;
    final current = currentPrice;
    if (sl == null || tp == null || current == null || tp <= sl || current <= 0) {
      return const SizedBox.shrink();
    }

    final progress = computeProgress(
      currentPrice: current,
      stopLossPrice: sl,
      takeProfitPrice: tp,
    );
    final entryProgress = computeEntryProgress(
      entryPrice: entryPrice,
      stopLossPrice: sl,
      takeProfitPrice: tp,
    );
    final dotColor = resolveDotColor(progress);
    final theme = Theme.of(context);
    final slDist = _formatDistancePct(sl, current);
    final tpDist = _formatDistancePct(tp, current);
    final slText = stopLossLabel != null
        ? formatDecimal(stopLossLabel)
        : sl.toStringAsFixed(sl >= 100 ? 2 : 4);
    final tpText = takeProfitLabel != null
        ? formatDecimal(takeProfitLabel)
        : tp.toStringAsFixed(tp >= 100 ? 2 : 4);

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
      decoration: BoxDecoration(
        color: PhantomColors.surfaceElevated,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Expanded(
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(
                      'SL',
                      style: theme.textTheme.labelSmall?.copyWith(
                        color: PhantomColors.negative,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                    const SizedBox(width: 4),
                    Flexible(
                      child: Text(
                        slDist,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: tabularStyle(
                          theme.textTheme.labelSmall,
                          color: PhantomColors.textSecondary,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
              Expanded(
                child: Row(
                  mainAxisAlignment: MainAxisAlignment.end,
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Flexible(
                      child: Text(
                        tpDist,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: tabularStyle(
                          theme.textTheme.labelSmall,
                          color: PhantomColors.textSecondary,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ),
                    const SizedBox(width: 4),
                    Text(
                      'TP',
                      style: theme.textTheme.labelSmall?.copyWith(
                        color: PhantomColors.positive,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: 6),
          SizedBox(
            height: 16,
            child: LayoutBuilder(
              builder: (context, constraints) {
                final trackWidth = constraints.maxWidth;
                const dotSize = 12.0;
                const barHeight = 6.0;
                final usableWidth = (trackWidth - dotSize).clamp(0.0, trackWidth);
                final dotLeft = progress * usableWidth;
                final entryLeft = entryProgress != null
                    ? (entryProgress * (trackWidth - 2.0)).clamp(0.0, trackWidth - 2.0)
                    : null;

                return Stack(
                  alignment: Alignment.centerLeft,
                  clipBehavior: Clip.none,
                  children: [
                    Container(
                      height: barHeight,
                      width: double.infinity,
                      decoration: BoxDecoration(
                        borderRadius: BorderRadius.circular(999),
                        gradient: LinearGradient(
                          colors: [
                            PhantomColors.negative.withValues(alpha: 0.45),
                            PhantomColors.textSecondary.withValues(alpha: 0.22),
                            PhantomColors.positive.withValues(alpha: 0.45),
                          ],
                        ),
                      ),
                    ),
                    if (entryLeft != null)
                      Positioned(
                        left: entryLeft,
                        child: Container(
                          key: const Key('sl_tp_entry_marker'),
                          width: 2,
                          height: 12,
                          decoration: BoxDecoration(
                            color: PhantomColors.textPrimary.withValues(alpha: 0.65),
                            borderRadius: BorderRadius.circular(1),
                          ),
                        ),
                      ),
                    Positioned(
                      left: dotLeft,
                      child: Container(
                        key: const Key('sl_tp_current_dot'),
                        width: dotSize,
                        height: dotSize,
                        decoration: BoxDecoration(
                          color: dotColor,
                          shape: BoxShape.circle,
                          border: Border.all(
                            color: PhantomColors.background,
                            width: 1.5,
                          ),
                          boxShadow: [
                            BoxShadow(
                              color: dotColor.withValues(alpha: 0.45),
                              blurRadius: 6,
                              spreadRadius: 0.5,
                            ),
                          ],
                        ),
                      ),
                    ),
                  ],
                );
              },
            ),
          ),
          const SizedBox(height: 4),
          Row(
            children: [
              Expanded(
                child: Text(
                  slText,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: tabularStyle(
                    theme.textTheme.labelSmall,
                    color: PhantomColors.textSecondary,
                  ),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  tpText,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  textAlign: TextAlign.right,
                  style: tabularStyle(
                    theme.textTheme.labelSmall,
                    color: PhantomColors.textSecondary,
                  ),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}
