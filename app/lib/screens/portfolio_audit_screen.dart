import 'package:flutter/material.dart';

import '../core/formatters.dart';
import '../models/agent_run_item.dart';
import '../models/order_item.dart';
import '../models/portfolio_summary.dart';
import '../state/app_controller.dart';
import '../widgets/state_views.dart';
import '../widgets/status_badge.dart';

enum PortfolioAuditTab { positions, orders, agent }

class PortfolioAuditScreen extends StatefulWidget {
  const PortfolioAuditScreen({
    super.key,
    required this.controller,
    required this.onOpenSettings,
  });

  final AppController controller;
  final VoidCallback onOpenSettings;

  @override
  State<PortfolioAuditScreen> createState() => _PortfolioAuditScreenState();
}

class _PortfolioAuditScreenState extends State<PortfolioAuditScreen> {
  PortfolioAuditTab _selectedTab = PortfolioAuditTab.positions;

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: widget.controller,
      builder: (context, _) {
        if (!widget.controller.isConfigured) {
          return ListView(
            padding: const EdgeInsets.all(16),
            children: [
              const EmptyStateView(
                icon: Icons.vpn_key_outlined,
                title: 'API Token não configurado',
                subtitle: 'Configura o API Bearer Token nas Definições.',
              ),
              const SizedBox(height: 12),
              FilledButton.icon(
                onPressed: widget.onOpenSettings,
                icon: const Icon(Icons.settings),
                label: const Text('Abrir Definições'),
              ),
            ],
          );
        }

        return RefreshIndicator(
          onRefresh: widget.controller.refreshAll,
          child: ListView(
            padding: const EdgeInsets.all(16),
            children: [
              if (widget.controller.errorMessage != null) ...[
                ErrorRetryView(
                  message: widget.controller.errorMessage!,
                  onRetry: widget.controller.refreshAll,
                  onOpenSettings: widget.controller.isAuthError
                      ? widget.onOpenSettings
                      : null,
                ),
                const SizedBox(height: 12),
              ],
              SizedBox(
                width: double.infinity,
                child: SegmentedButton<PortfolioAuditTab>(
                  showSelectedIcon: false,
                  segments: const [
                    ButtonSegment(
                      value: PortfolioAuditTab.positions,
                      label: Text('Posições', softWrap: false),
                    ),
                    ButtonSegment(
                      value: PortfolioAuditTab.orders,
                      label: Text('Ordens', softWrap: false),
                    ),
                    ButtonSegment(
                      value: PortfolioAuditTab.agent,
                      label: Text('Agente', softWrap: false),
                    ),
                  ],
                  selected: {_selectedTab},
                  onSelectionChanged: (selection) {
                    setState(() {
                      _selectedTab = selection.first;
                    });
                  },
                ),
              ),
              const SizedBox(height: 14),
              switch (_selectedTab) {
                PortfolioAuditTab.positions => _PositionsList(
                    positions: widget.controller.portfolio?.openPositions ??
                        const [],
                  ),
                PortfolioAuditTab.orders => _OrdersList(
                    orders: widget.controller.orders,
                    hasMore: widget.controller.hasMoreOrders,
                    isLoadingMore: widget.controller.isLoadingMoreOrders,
                    onLoadMore: widget.controller.loadMoreOrders,
                  ),
                PortfolioAuditTab.agent => _AgentRunsList(
                    runs: widget.controller.agentRuns,
                    hasMore: widget.controller.hasMoreAgentRuns,
                    isLoadingMore: widget.controller.isLoadingMoreAgentRuns,
                    onLoadMore: widget.controller.loadMoreAgentRuns,
                  ),
              },
            ],
          ),
        );
      },
    );
  }
}

class _PositionsList extends StatelessWidget {
  const _PositionsList({required this.positions});

  final List<OpenPositionItem> positions;

  @override
  Widget build(BuildContext context) {
    if (positions.isEmpty) {
      return const EmptyStateView(
        icon: Icons.account_balance_wallet_outlined,
        title: 'Sem posições abertas',
        subtitle: 'As posições Spot abertas aparecem aqui após execução.',
      );
    }

    final theme = Theme.of(context);
    return Column(
      children: positions.map((pos) {
        final pnlColor = isNegativeDecimal(pos.unrealizedPnlQuote)
            ? const Color(0xFFDC2626)
            : isPositiveDecimal(pos.unrealizedPnlQuote)
                ? const Color(0xFF16A34A)
                : theme.colorScheme.onSurface;
        return Padding(
          padding: const EdgeInsets.only(bottom: 10),
          child: Card(
            margin: EdgeInsets.zero,
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          pos.symbol,
                          style: theme.textTheme.titleSmall?.copyWith(
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                      ),
                      Text(
                        formatSignedUsdt(pos.unrealizedPnlQuote),
                        style: theme.textTheme.titleSmall?.copyWith(
                          fontWeight: FontWeight.w700,
                          color: pnlColor,
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  _InfoRow(
                    leftLabel: 'Quantidade',
                    leftValue: formatDecimal(
                      pos.quantity,
                      minDecimals: 4,
                      maxDecimals: 8,
                    ),
                    rightLabel: 'Entrada',
                    rightValue: formatDecimal(pos.entryPrice),
                  ),
                  const SizedBox(height: 6),
                  _InfoRow(
                    leftLabel: 'Stop Loss',
                    leftValue: formatDecimal(pos.stopLossPrice),
                    rightLabel: 'Take Profit',
                    rightValue: formatDecimal(pos.takeProfitPrice),
                  ),
                  const SizedBox(height: 6),
                  Text(
                    'Valor atual: ${formatUsdt(pos.marketValueQuote)} · Aberta ${formatShortDateTime(pos.openedAt)}',
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: theme.colorScheme.onSurfaceVariant,
                    ),
                  ),
                ],
              ),
            ),
          ),
        );
      }).toList(),
    );
  }
}

class _OrdersList extends StatelessWidget {
  const _OrdersList({
    required this.orders,
    required this.hasMore,
    required this.isLoadingMore,
    required this.onLoadMore,
  });

  final List<OrderItem> orders;
  final bool hasMore;
  final bool isLoadingMore;
  final VoidCallback onLoadMore;

  @override
  Widget build(BuildContext context) {
    if (orders.isEmpty) {
      return const EmptyStateView(
        icon: Icons.receipt_long_outlined,
        title: 'Sem ordens executadas',
        subtitle: 'O histórico de ordens Spot aparecerá aqui.',
      );
    }

    final theme = Theme.of(context);
    return Column(
      children: [
        ...orders.map((order) {
          final sideColor = order.side == 'BUY'
              ? const Color(0xFF16A34A)
              : const Color(0xFFDC2626);
          return Padding(
            padding: const EdgeInsets.only(bottom: 10),
            child: Card(
              margin: EdgeInsets.zero,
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
                          order.symbol,
                          style: theme.textTheme.titleSmall?.copyWith(
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                        StatusBadge(label: order.side, color: sideColor),
                        StatusBadge(
                          label: order.triggerSource,
                          color: const Color(0xFF2563EB),
                        ),
                        StatusBadge(
                          label: order.status,
                          color: const Color(0xFF0D9488),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                    _InfoRow(
                      leftLabel: 'Preço Fill',
                      leftValue: formatDecimal(order.averageFillPrice),
                      rightLabel: 'Quantidade',
                      rightValue: formatDecimal(
                        order.quantity,
                        minDecimals: 4,
                        maxDecimals: 8,
                      ),
                    ),
                    const SizedBox(height: 6),
                    _InfoRow(
                      leftLabel: 'Notional',
                      leftValue: formatUsdt(order.notionalQuote),
                      rightLabel: 'Taxa (Fee)',
                      rightValue:
                          '${formatDecimal(order.fee, minDecimals: 2, maxDecimals: 6)} ${order.feeCurrency ?? 'USDT'}',
                    ),
                    const SizedBox(height: 4),
                    Text(
                      formatShortDateTime(order.filledAt ?? order.createdAt),
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: theme.colorScheme.onSurfaceVariant,
                      ),
                    ),
                  ],
                ),
              ),
            ),
          );
        }),
        if (hasMore)
          OutlinedButton(
            onPressed: isLoadingMore ? null : onLoadMore,
            child: Text(isLoadingMore ? 'A carregar...' : 'Carregar mais ordens'),
          ),
      ],
    );
  }
}

class _AgentRunsList extends StatelessWidget {
  const _AgentRunsList({
    required this.runs,
    required this.hasMore,
    required this.isLoadingMore,
    required this.onLoadMore,
  });

  final List<AgentRunItem> runs;
  final bool hasMore;
  final bool isLoadingMore;
  final VoidCallback onLoadMore;

  Color _runStatusColor(String status) {
    return switch (status) {
      'SUCCESS' => const Color(0xFF16A34A),
      'SKIPPED' => const Color(0xFFD97706),
      _ => const Color(0xFFDC2626),
    };
  }

  @override
  Widget build(BuildContext context) {
    if (runs.isEmpty) {
      return const EmptyStateView(
        icon: Icons.smart_toy_outlined,
        title: 'Sem execuções do agente',
        subtitle: 'Corre um ciclo AI no Dashboard para auditar respostas.',
      );
    }

    final theme = Theme.of(context);
    return Column(
      children: [
        ...runs.map((run) {
          final statusColor = _runStatusColor(run.status);
          return Padding(
            padding: const EdgeInsets.only(bottom: 10),
            child: Card(
              margin: EdgeInsets.zero,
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
                          run.symbol,
                          style: theme.textTheme.titleSmall?.copyWith(
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                        StatusBadge(label: run.status, color: statusColor),
                        StatusBadge(
                          label: '${run.latencyMs} ms',
                          color: theme.colorScheme.secondary,
                        ),
                        if (run.totalTokens != null)
                          StatusBadge(
                            label: formatTokenCount(run.totalTokens),
                            color: theme.colorScheme.primary,
                          ),
                      ],
                    ),
                    const SizedBox(height: 6),
                    Text(
                      '${run.provider} · ${run.modelName} · ${run.timeframe} · ${formatShortDateTime(run.createdAt)}',
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: theme.colorScheme.onSurfaceVariant,
                      ),
                    ),
                    if (run.errorMessage != null &&
                        run.errorMessage!.trim().isNotEmpty) ...[
                      const SizedBox(height: 6),
                      Container(
                        width: double.infinity,
                        padding: const EdgeInsets.all(8),
                        decoration: BoxDecoration(
                          color: statusColor.withValues(alpha: 0.08),
                          borderRadius: BorderRadius.circular(6),
                        ),
                        child: Text(
                          run.errorMessage!,
                          style: theme.textTheme.bodySmall?.copyWith(
                            color: statusColor,
                          ),
                        ),
                      ),
                    ],
                  ],
                ),
              ),
            ),
          );
        }),
        if (hasMore)
          OutlinedButton(
            onPressed: isLoadingMore ? null : onLoadMore,
            child: Text(
              isLoadingMore ? 'A carregar...' : 'Carregar mais auditoria',
            ),
          ),
      ],
    );
  }
}

class _InfoRow extends StatelessWidget {
  const _InfoRow({
    required this.leftLabel,
    required this.leftValue,
    required this.rightLabel,
    required this.rightValue,
  });

  final String leftLabel;
  final String leftValue;
  final String rightLabel;
  final String rightValue;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Row(
      children: [
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                leftLabel,
                style: theme.textTheme.labelSmall?.copyWith(
                  color: theme.colorScheme.onSurfaceVariant,
                ),
              ),
              FittedBox(
                fit: BoxFit.scaleDown,
                alignment: Alignment.centerLeft,
                child: Text(
                  leftValue,
                  maxLines: 1,
                  style: theme.textTheme.bodySmall?.copyWith(
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
            ],
          ),
        ),
        const SizedBox(width: 8),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                rightLabel,
                style: theme.textTheme.labelSmall?.copyWith(
                  color: theme.colorScheme.onSurfaceVariant,
                ),
              ),
              FittedBox(
                fit: BoxFit.scaleDown,
                alignment: Alignment.centerLeft,
                child: Text(
                  rightValue,
                  maxLines: 1,
                  style: theme.textTheme.bodySmall?.copyWith(
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }
}
