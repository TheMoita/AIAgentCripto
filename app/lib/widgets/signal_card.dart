import 'package:flutter/material.dart';

import '../core/formatters.dart';
import '../core/theme/phantom_theme.dart';
import '../models/signal_item.dart';
import 'status_badge.dart';
import 'token_avatar.dart';

Color _actionColor(String action) {
  return switch (action) {
    'BUY' => PhantomColors.positive,
    'SELL' => PhantomColors.negative,
    _ => PhantomColors.textSecondary,
  };
}

String _actionLabel(String action) {
  return switch (action.toUpperCase()) {
    'BUY' => 'Compra',
    'SELL' => 'Venda',
    'HOLD' => 'Manter',
    _ => action,
  };
}

String _statusLabel(String status) {
  return switch (status.toUpperCase()) {
    'PENDING_APPROVAL' => 'Pendente',
    'PENDING_RISK' => 'Em análise',
    'EXECUTED' => 'Executado',
    'APPROVED' => 'Aprovado',
    'BLOCKED_BY_RISK' => 'Bloqueado',
    'REJECTED_BY_USER' => 'Rejeitado',
    'EXECUTION_FAILED' => 'Falha',
    'EXPIRED' => 'Expirado',
    _ => status,
  };
}

Color _statusColor(String status) {
  return switch (status) {
    'PENDING_APPROVAL' => PhantomColors.warning,
    'EXECUTED' => PhantomColors.positive,
    'APPROVED' => PhantomColors.accent,
    'BLOCKED_BY_RISK' ||
    'REJECTED_BY_USER' ||
    'EXECUTION_FAILED' =>
      PhantomColors.negative,
    'EXPIRED' => PhantomColors.textSecondary,
    _ => PhantomColors.textSecondary,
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
        borderRadius: BorderRadius.circular(20),
        side: BorderSide(
          color: PhantomColors.warning.withValues(alpha: 0.55),
          width: 1.4,
        ),
      ),
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                TokenAvatar(symbol: signal.symbol, size: 34),
                const SizedBox(width: 10),
                Expanded(
                  child: Wrap(
                    spacing: 6,
                    runSpacing: 6,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: [
                      Text(
                        signal.symbol,
                        style: theme.textTheme.titleMedium?.copyWith(
                          fontWeight: FontWeight.w800,
                          color: PhantomColors.textPrimary,
                        ),
                      ),
                      StatusBadge(
                        label: _actionLabel(signal.action),
                        color: actionColor,
                      ),
                      StatusBadge(
                        label:
                            'Conf. ${formatPercent(signal.confidence, decimals: 0)}',
                        color: PhantomColors.accent,
                      ),
                      StatusBadge(
                        label: ttlLabel,
                        color: isExpiredLocally
                            ? PhantomColors.negative
                            : PhantomColors.warning,
                        icon: Icons.timer_outlined,
                      ),
                    ],
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            _SignalMetricsGrid(signal: signal),
            const SizedBox(height: 12),
            const Text(
              'Raciocínio da IA',
              style: TextStyle(
                fontSize: 12,
                fontWeight: FontWeight.w700,
                color: PhantomColors.textSecondary,
              ),
            ),
            const SizedBox(height: 4),
            Text(
              signal.reasoning,
              style: theme.textTheme.bodyMedium?.copyWith(
                color: PhantomColors.textPrimary,
                height: 1.38,
              ),
            ),
            const SizedBox(height: 14),
            Row(
              children: [
                Expanded(
                  child: FilledButton.icon(
                    onPressed: isProcessing ? null : onApprove,
                    style: FilledButton.styleFrom(
                      backgroundColor: PhantomColors.positive,
                      foregroundColor: PhantomColors.background,
                      minimumSize: const Size(0, 44),
                    ),
                    icon: isProcessing
                        ? const SizedBox(
                            width: 14,
                            height: 14,
                            child: CircularProgressIndicator(
                              strokeWidth: 2,
                              color: PhantomColors.background,
                            ),
                          )
                        : const Icon(Icons.check_rounded, size: 18),
                    label: const Text('Aprovar', softWrap: false),
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: OutlinedButton.icon(
                    onPressed: isProcessing ? null : onReject,
                    style: OutlinedButton.styleFrom(
                      foregroundColor: PhantomColors.negative,
                      side: BorderSide(
                        color: PhantomColors.negative.withValues(alpha: 0.65),
                      ),
                      minimumSize: const Size(0, 44),
                    ),
                    icon: const Icon(Icons.close_rounded, size: 18),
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
          ? PhantomColors.surface.withValues(alpha: 0.72)
          : PhantomColors.surface,
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                TokenAvatar(symbol: signal.symbol, size: 32),
                const SizedBox(width: 10),
                Expanded(
                  child: Wrap(
                    spacing: 6,
                    runSpacing: 6,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: [
                      Text(
                        signal.symbol,
                        style: theme.textTheme.titleSmall?.copyWith(
                          fontWeight: isHold ? FontWeight.w600 : FontWeight.w800,
                          color: isHold
                              ? PhantomColors.textSecondary
                              : PhantomColors.textPrimary,
                        ),
                      ),
                      StatusBadge(
                        label: isHold
                            ? 'Manter · Informativo'
                            : _actionLabel(signal.action),
                        color: actionColor,
                      ),
                      if (!isHold)
                        StatusBadge(
                          label: _statusLabel(signal.status),
                          color: statusColor,
                        ),
                      if (signal.timeframe != null)
                        StatusBadge(
                          label: signal.timeframe!,
                          color: PhantomColors.accent,
                        ),
                    ],
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Text(
              'Confiança: ${formatPercent(signal.confidence, decimals: 0)} · ${formatShortDateTime(signal.createdAt)}',
              style: tabularStyle(
                theme.textTheme.bodySmall,
                color: PhantomColors.textSecondary,
              ),
            ),
            if (!isHold) ...[
              const SizedBox(height: 10),
              _SignalMetricsGrid(signal: signal),
            ],
            const SizedBox(height: 8),
            Text(
              signal.reasoning,
              style: theme.textTheme.bodySmall?.copyWith(
                color: isHold
                    ? PhantomColors.textSecondary
                    : PhantomColors.textPrimary,
                height: 1.38,
              ),
            ),
            if (signal.rejectionReason != null &&
                signal.rejectionReason!.trim().isNotEmpty) ...[
              const SizedBox(height: 8),
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: PhantomColors.negative.withValues(alpha: 0.12),
                  borderRadius: BorderRadius.circular(12),
                ),
                child: Text(
                  'Motivo: ${signal.rejectionReason}',
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: PhantomColors.negative,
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
        const SizedBox(height: 8),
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
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
      decoration: BoxDecoration(
        color: PhantomColors.surfaceElevated,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            label,
            style: theme.textTheme.labelSmall?.copyWith(
              color: PhantomColors.textSecondary,
            ),
          ),
          const SizedBox(height: 2),
          FittedBox(
            fit: BoxFit.scaleDown,
            alignment: Alignment.centerLeft,
            child: Text(
              value,
              maxLines: 1,
              style: tabularStyle(
                theme.textTheme.bodySmall,
                fontWeight: FontWeight.w700,
                color: PhantomColors.textPrimary,
              ),
            ),
          ),
        ],
      ),
    );
  }
}
