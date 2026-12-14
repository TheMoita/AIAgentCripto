import 'package:flutter/material.dart';

import '../core/formatters.dart';
import '../models/signal_item.dart';
import 'status_badge.dart';

Color _actionColor(String action) {
  return switch (action) {
    'BUY' => const Color(0xFF16A34A),
    'SELL' => const Color(0xFFDC2626),
    _ => const Color(0xFF64748B),
  };
}

Color _statusColor(String status) {
  return switch (status) {
    'PENDING_APPROVAL' => const Color(0xFFD97706),
    'EXECUTED' => const Color(0xFF16A34A),
    'APPROVED' => const Color(0xFF2563EB),
    'BLOCKED_BY_RISK' ||
    'REJECTED_BY_USER' ||
    'EXECUTION_FAILED' =>
      const Color(0xFFDC2626),
    'EXPIRED' => const Color(0xFF64748B),
    _ => const Color(0xFF475569),
  };
}

class PendingSignalCard extends StatelessWidget {
  const PendingSignalCard({
    super.key,
    required this.signal,
    required this.isProcessing,
    required this.onApprove,
    required this.onReject,
  });

  final SignalItem signal;
  final bool isProcessing;
  final VoidCallback onApprove;
  final VoidCallback onReject;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final actionColor = _actionColor(signal.action);
    final ttlLabel = formatRemainingTtl(signal.expiresAt);
    final isExpiredLocally = ttlLabel == 'Expirado';

    return Card(
      margin: EdgeInsets.zero,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(
          color: const Color(0xFFD97706).withValues(alpha: 0.7),
          width: 1.5,
        ),
      ),
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Wrap(
              spacing: 6,
              runSpacing: 6,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                Text(
                  signal.symbol,
                  style: theme.textTheme.titleMedium?.copyWith(
                    fontWeight: FontWeight.w800,
                  ),
                ),
                StatusBadge(label: signal.action, color: actionColor),
                StatusBadge(
                  label: 'Conf. ${formatPercent(signal.confidence, decimals: 0)}',
                  color: theme.colorScheme.primary,
                ),
                StatusBadge(
                  label: ttlLabel,
                  color: isExpiredLocally
                      ? const Color(0xFFDC2626)
                      : const Color(0xFFD97706),
                  icon: Icons.timer_outlined,
                ),
              ],
            ),
            const SizedBox(height: 10),
            _SignalMetricsGrid(signal: signal),
            const SizedBox(height: 10),
            Text(
              'Raciocínio da IA',
              style: theme.textTheme.labelMedium?.copyWith(
                fontWeight: FontWeight.w700,
                color: theme.colorScheme.onSurfaceVariant,
              ),
            ),
            const SizedBox(height: 4),
            Text(signal.reasoning, style: theme.textTheme.bodyMedium),
            const SizedBox(height: 12),
            Row(
              children: [
                Expanded(
                  child: FilledButton.icon(
                    onPressed: isProcessing ? null : onApprove,
                    style: FilledButton.styleFrom(
                      backgroundColor: const Color(0xFF16A34A),
                      foregroundColor: Colors.white,
                      minimumSize: const Size(0, 42),
                    ),
                    icon: isProcessing
                        ? const SizedBox(
                            width: 14,
                            height: 14,
                            child: CircularProgressIndicator(
                              strokeWidth: 2,
                              color: Colors.white,
                            ),
                          )
                        : const Icon(Icons.check, size: 18),
                    label: const Text('Aprovar', softWrap: false),
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: OutlinedButton.icon(
                    onPressed: isProcessing ? null : onReject,
                    style: OutlinedButton.styleFrom(
                      foregroundColor: const Color(0xFFDC2626),
                      side: const BorderSide(color: Color(0xFFDC2626)),
                      minimumSize: const Size(0, 42),
                    ),
                    icon: const Icon(Icons.close, size: 18),
                    label: const Text('Rejeitar', softWrap: false),
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class HistorySignalCard extends StatelessWidget {
  const HistorySignalCard({super.key, required this.signal});

  final SignalItem signal;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isHold = signal.isHold;
    final actionColor = _actionColor(signal.action);
    final statusColor = _statusColor(signal.status);

    return Card(
      margin: EdgeInsets.zero,
      color: isHold
          ? theme.colorScheme.surfaceContainerLow
          : theme.colorScheme.surface,
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Wrap(
              spacing: 6,
              runSpacing: 6,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                Text(
                  signal.symbol,
                  style: theme.textTheme.titleSmall?.copyWith(
                    fontWeight: FontWeight.w700,
                  ),
                ),
                StatusBadge(
                  label: isHold ? 'HOLD · Informativo' : signal.action,
                  color: actionColor,
                ),
                if (!isHold)
                  StatusBadge(label: signal.status, color: statusColor),
                if (signal.timeframe != null)
                  StatusBadge(
                    label: signal.timeframe!,
                    color: theme.colorScheme.secondary,
                  ),
              ],
            ),
            const SizedBox(height: 8),
            Text(
              'Confiança: ${formatPercent(signal.confidence, decimals: 0)} · ${formatShortDateTime(signal.createdAt)}',
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.onSurfaceVariant,
              ),
            ),
            if (!isHold) ...[
              const SizedBox(height: 8),
              _SignalMetricsGrid(signal: signal),
            ],
            const SizedBox(height: 8),
            Text(signal.reasoning, style: theme.textTheme.bodySmall),
            if (signal.rejectionReason != null &&
                signal.rejectionReason!.trim().isNotEmpty) ...[
              const SizedBox(height: 8),
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(8),
                decoration: BoxDecoration(
                  color: const Color(0xFFDC2626).withValues(alpha: 0.08),
                  borderRadius: BorderRadius.circular(6),
                ),
                child: Text(
                  'Motivo: ${signal.rejectionReason}',
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: const Color(0xFFDC2626),
                  ),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _SignalMetricsGrid extends StatelessWidget {
  const _SignalMetricsGrid({required this.signal});

  final SignalItem signal;

  @override
  Widget build(BuildContext context) {
    final refPrice = signal.referencePrice ?? signal.entryPrice;
    final slDisplay = signal.stopLossPct != null
        ? formatPercent(signal.stopLossPct)
        : formatDecimal(signal.stopLossPrice);
    final tpDisplay = signal.takeProfitPct != null
        ? formatPercent(signal.takeProfitPct)
        : formatDecimal(signal.takeProfitPrice);
    final sizeDisplay = signal.requestedSizePct != null
        ? formatPercent(signal.requestedSizePct)
        : formatUsdt(signal.requestedNotionalQuote);

    return Column(
      children: [
        Row(
          children: [
            Expanded(
              child: _KVCell(
                label: 'Ref. Preço',
                value: formatDecimal(refPrice, minDecimals: 2, maxDecimals: 4),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: _KVCell(label: 'Tamanho', value: sizeDisplay),
            ),
          ],
        ),
        const SizedBox(height: 6),
        Row(
          children: [
            Expanded(
              child: _KVCell(label: 'Stop Loss', value: slDisplay),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: _KVCell(label: 'Take Profit', value: tpDisplay),
            ),
          ],
        ),
      ],
    );
  }
}

class _KVCell extends StatelessWidget {
  const _KVCell({required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 6),
      decoration: BoxDecoration(
        color: theme.colorScheme.surfaceContainerHighest.withValues(alpha: 0.45),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            label,
            style: theme.textTheme.labelSmall?.copyWith(
              color: theme.colorScheme.onSurfaceVariant,
            ),
          ),
          const SizedBox(height: 2),
          FittedBox(
            fit: BoxFit.scaleDown,
            alignment: Alignment.centerLeft,
            child: Text(
              value,
              maxLines: 1,
              style: theme.textTheme.bodySmall?.copyWith(
                fontWeight: FontWeight.w700,
              ),
            ),
          ),
        ],
      ),
    );
  }
}
