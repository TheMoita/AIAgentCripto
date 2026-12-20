import 'package:flutter/material.dart';

import '../core/formatters.dart';
import '../core/theme/phantom_theme.dart';
import '../models/agent_run_item.dart';
import '../models/order_item.dart';
import '../models/portfolio_summary.dart';
import '../state/app_controller.dart';
import '../widgets/phantom_segmented_control.dart';
import '../widgets/state_views.dart';
import '../widgets/status_badge.dart';
import '../widgets/token_avatar.dart';

enum PortfolioAuditTab { positions, orders, agent }

class PortfolioAuditScreen extends StatefulWidget {
  const PortfolioAuditScreen({
    super.key,
    required this.controller,
    required this.onOpenSettings,
    this.selectedTab,
    this.onTabChanged,
  });

  final AppController controller;
  final VoidCallback onOpenSettings;
  final PortfolioAuditTab? selectedTab;
  final ValueChanged<PortfolioAuditTab>? onTabChanged;

  @override
  State<PortfolioAuditScreen> createState() => _PortfolioAuditScreenState();
}

class _PortfolioAuditScreenState extends State<PortfolioAuditScreen> {
  PortfolioAuditTab _selectedTab = PortfolioAuditTab.positions;

  @override
  Widget build(BuildContext context) {
    final activeTab = widget.selectedTab ?? _selectedTab;
    return ListenableBuilder(
      listenable: widget.controller,
      builder: (context, _) {
        if (!widget.controller.isConfigured) {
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
                  'Portfólio',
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
                  onPressed: widget.onOpenSettings,
                  icon: const Icon(Icons.tune_rounded),
                  label: const Text('Abrir Definições'),
                ),
              ],
            ),
          );
        }

        return SafeArea(
          bottom: false,
          child: RefreshIndicator(
            color: PhantomColors.accent,
            backgroundColor: PhantomColors.surfaceElevated,
            onRefresh: () => widget.controller.refreshAll(refreshPrices: true),
            child: ListView(
              physics: const AlwaysScrollableScrollPhysics(),
              padding: const EdgeInsets.fromLTRB(
                16,
                12,
                16,
                kFloatingNavBottomPadding,
              ),
              children: [
                const Text(
                  'Portfólio',
                  style: TextStyle(
                    fontSize: 22,
                    fontWeight: FontWeight.w800,
                    color: PhantomColors.textPrimary,
                  ),
                ),
                const SizedBox(height: 12),
                if (widget.controller.errorMessage != null) ...[
                  ErrorRetryView(
                    message: widget.controller.errorMessage!,
                    onRetry: () =>
                        widget.controller.refreshAll(refreshPrices: true),
                    onOpenSettings: widget.controller.isAuthError
                        ? widget.onOpenSettings
                        : null,
                  ),
                  const SizedBox(height: 12),
                ],
                PhantomSegmentedControl<PortfolioAuditTab>(
                  options: const [
                    PhantomSegmentOption(
                      key: Key('portfolio_seg_positions'),
                      value: PortfolioAuditTab.positions,
                      label: 'Posições',
                    ),
                    PhantomSegmentOption(
                      key: Key('portfolio_seg_orders'),
                      value: PortfolioAuditTab.orders,
                      label: 'Ordens',
                    ),
                    PhantomSegmentOption(
                      key: Key('portfolio_seg_agent'),
                      value: PortfolioAuditTab.agent,
                      label: 'Agente',
                    ),
                  ],
                  selectedValue: activeTab,
                  onChanged: (tab) {
                    widget.onTabChanged?.call(tab);
                    setState(() {
                      _selectedTab = tab;
                    });
                  },
                ),
                const SizedBox(height: 14),
                switch (activeTab) {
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
        final isNeg = isNegativeDecimal(pos.unrealizedPnlQuote);
        final isPos = isPositiveDecimal(pos.unrealizedPnlQuote);
        final pnlColor = isNeg
            ? PhantomColors.negative
            : isPos
                ? PhantomColors.positive
                : PhantomColors.textSecondary;

        return Padding(
          padding: const EdgeInsets.only(bottom: 10),
          child: Card(
            margin: EdgeInsets.zero,
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      TokenAvatar(symbol: pos.symbol, size: 38),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              pos.symbol,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: theme.textTheme.titleSmall?.copyWith(
                                fontWeight: FontWeight.w800,
                                color: PhantomColors.textPrimary,
                              ),
                            ),
                            const SizedBox(height: 2),
                            Text(
                              '${formatDecimal(pos.quantity, minDecimals: 4, maxDecimals: 8)} un.',
                              style: tabularStyle(
                                theme.textTheme.bodySmall,
                                color: PhantomColors.textSecondary,
                              ),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(width: 8),
                      Column(
                        crossAxisAlignment: CrossAxisAlignment.end,
                        children: [
                          Text(
                            formatUsdtFixed(pos.marketValueQuote),
                            style: tabularStyle(
                              theme.textTheme.titleSmall,
                              fontWeight: FontWeight.w700,
                              color: PhantomColors.textPrimary,
                            ),
                          ),
                          const SizedBox(height: 2),
                          Text(
                            formatSignedUsdtFixed(pos.unrealizedPnlQuote),
                            style: tabularStyle(
                              theme.textTheme.bodySmall,
                              fontWeight: FontWeight.w700,
                              color: pnlColor,
                            ),
                          ),
                        ],
                      ),
                    ],
                  ),
                  const SizedBox(height: 12),
                  Row(
                    children: [
                      Expanded(
                        child: _ElevatedBox(
                          label: 'Entrada',
                          value: formatDecimal(pos.entryPrice),
                        ),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: _ElevatedBox(
                          label: 'Atual',
                          value: formatDecimal(pos.currentPrice),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  Row(
                    children: [
                      Expanded(
                        child: _ElevatedBox(
                          label: 'Stop Loss',
                          value: formatDecimal(pos.stopLossPrice),
                        ),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: _ElevatedBox(
                          label: 'Take Profit',
                          value: formatDecimal(pos.takeProfitPrice),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  Text(
                    'Aberta ${formatShortDateTime(pos.openedAt)}',
                    style: tabularStyle(
                      theme.textTheme.bodySmall,
                      color: PhantomColors.textSecondary,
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
              ? PhantomColors.positive
              : PhantomColors.negative;
          return Padding(
            padding: const EdgeInsets.only(bottom: 10),
            child: Card(
              margin: EdgeInsets.zero,
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        TokenAvatar(symbol: order.symbol, size: 36),
                        const SizedBox(width: 10),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Wrap(
                                spacing: 6,
                                runSpacing: 4,
                                crossAxisAlignment: WrapCrossAlignment.center,
                                children: [
                                  Text(
                                    order.symbol,
                                    style: theme.textTheme.titleSmall?.copyWith(
                                      fontWeight: FontWeight.w800,
                                      color: PhantomColors.textPrimary,
                                    ),
                                  ),
                                  StatusBadge(
                                    label: order.side,
                                    color: sideColor,
                                  ),
                                ],
                              ),
                              const SizedBox(height: 4),
                              Wrap(
                                spacing: 6,
                                runSpacing: 4,
                                children: [
                                  StatusBadge(
                                    label: order.triggerSource,
                                    color: PhantomColors.accent,
                                  ),
                                  StatusBadge(
                                    label: order.status,
                                    color: PhantomColors.positive,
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
                              formatUsdt(order.notionalQuote),
                              style: tabularStyle(
                                theme.textTheme.titleSmall,
                                fontWeight: FontWeight.w700,
                                color: PhantomColors.textPrimary,
                              ),
                            ),
                            const SizedBox(height: 2),
                            Text(
                              '@ ${formatDecimal(order.averageFillPrice)}',
                              style: tabularStyle(
                                theme.textTheme.bodySmall,
                                color: PhantomColors.textSecondary,
                              ),
                            ),
                          ],
                        ),
                      ],
                    ),
                    const SizedBox(height: 10),
                    Row(
                      children: [
                        Expanded(
                          child: _ElevatedBox(
                            label: 'Quantidade',
                            value: formatDecimal(
                              order.quantity,
                              minDecimals: 4,
                              maxDecimals: 8,
                            ),
                          ),
                        ),
                        const SizedBox(width: 8),
                        Expanded(
                          child: _ElevatedBox(
                            label: 'Taxa (Fee)',
                            value:
                                '${formatDecimal(order.fee, minDecimals: 2, maxDecimals: 6)} ${order.feeCurrency ?? 'USDT'}',
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                    Text(
                      formatShortDateTime(order.filledAt ?? order.createdAt),
                      style: tabularStyle(
                        theme.textTheme.bodySmall,
                        color: PhantomColors.textSecondary,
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
      'SUCCESS' => PhantomColors.positive,
      'SKIPPED' => PhantomColors.warning,
      _ => PhantomColors.negative,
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
                          run.symbol,
                          style: theme.textTheme.titleSmall?.copyWith(
                            fontWeight: FontWeight.w800,
                            color: PhantomColors.textPrimary,
                          ),
                        ),
                        StatusBadge(label: run.status, color: statusColor),
                        StatusBadge(
                          label: '${run.latencyMs} ms',
                          color: PhantomColors.textSecondary,
                        ),
                        if (run.totalTokens != null)
                          StatusBadge(
                            label: formatTokenCount(run.totalTokens),
                            color: PhantomColors.accent,
                          ),
                      ],
                    ),
                    const SizedBox(height: 8),
                    Text(
                      '${run.provider} · ${run.modelName} · ${run.timeframe} · ${formatShortDateTime(run.createdAt)}',
                      style: tabularStyle(
                        theme.textTheme.bodySmall,
                        color: PhantomColors.textSecondary,
                      ),
                    ),
                    if (run.errorMessage != null &&
                        run.errorMessage!.trim().isNotEmpty) ...[
                      const SizedBox(height: 8),
                      Container(
                        width: double.infinity,
                        padding: const EdgeInsets.all(10),
                        decoration: BoxDecoration(
                          color: statusColor.withValues(alpha: 0.12),
                          borderRadius: BorderRadius.circular(12),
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

class _ElevatedBox extends StatelessWidget {
  const _ElevatedBox({required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 7),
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
