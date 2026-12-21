import 'package:flutter/material.dart';

import '../core/formatters.dart';
import '../core/theme/phantom_theme.dart';
import '../models/agent_run_item.dart';
import '../models/agent_status.dart';
import '../models/order_item.dart';
import '../models/portfolio_analytics.dart';
import '../models/portfolio_summary.dart';
import '../state/app_controller.dart';
import '../widgets/phantom_segmented_control.dart';
import '../widgets/position_sl_tp_bar.dart';
import '../widgets/state_views.dart';
import '../widgets/status_badge.dart';
import '../widgets/token_avatar.dart';

enum PortfolioAuditTab { positions, orders, agent, analytics }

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

  Future<void> _confirmClosePosition(
    BuildContext context,
    OpenPositionItem pos,
  ) async {
    final tradingMode = widget.controller.botConfig?.tradingMode ??
        widget.controller.health?.tradingMode ??
        'PAPER';
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        backgroundColor: PhantomColors.surface,
        title: Text(
          'Fechar ${pos.symbol}?',
          style: const TextStyle(
            fontWeight: FontWeight.w800,
            color: PhantomColors.textPrimary,
          ),
        ),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'Esta ação executa uma venda a mercado ($tradingMode) para encerrar a posição imediatamente.',
              style: const TextStyle(
                color: PhantomColors.textSecondary,
                height: 1.4,
              ),
            ),
            const SizedBox(height: 12),
            Text(
              'Modo: $tradingMode',
              style: const TextStyle(
                color: PhantomColors.textPrimary,
                fontWeight: FontWeight.w600,
                fontSize: 13,
              ),
            ),
            const SizedBox(height: 4),
            Text(
              'Preço atual: ${formatDecimal(pos.currentPrice)}',
              style: tabularStyle(
                const TextStyle(fontSize: 13),
                color: PhantomColors.textPrimary,
              ),
            ),
            const SizedBox(height: 4),
            Text(
              'P&L estimado: ${formatSignedUsdtFixed(pos.unrealizedPnlQuote)}',
              style: tabularStyle(
                const TextStyle(fontSize: 13),
                color: isNegativeDecimal(pos.unrealizedPnlQuote)
                    ? PhantomColors.negative
                    : isPositiveDecimal(pos.unrealizedPnlQuote)
                        ? PhantomColors.positive
                        : PhantomColors.textSecondary,
                fontWeight: FontWeight.w700,
              ),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('Cancelar'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(dialogContext).pop(true),
            style: FilledButton.styleFrom(
              backgroundColor: PhantomColors.negative,
              foregroundColor: Colors.white,
            ),
            child: const Text('Fechar Posição'),
          ),
        ],
      ),
    );
    if (confirmed != true || !context.mounted) {
      return;
    }
    final feedback = await widget.controller.closePosition(pos.positionId);
    if (!context.mounted) {
      return;
    }
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(feedback.message),
        backgroundColor: feedback.success ? null : PhantomColors.negative,
      ),
    );
  }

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
                    PhantomSegmentOption(
                      key: Key('portfolio_seg_analytics'),
                      value: PortfolioAuditTab.analytics,
                      label: 'Análise',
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
                      closingPositionId: widget.controller.closingPositionId,
                      onClosePosition: (pos) =>
                          _confirmClosePosition(context, pos),
                    ),
                  PortfolioAuditTab.orders => _OrdersList(
                      orders: widget.controller.orders,
                      hasMore: widget.controller.hasMoreOrders,
                      isLoadingMore: widget.controller.isLoadingMoreOrders,
                      onLoadMore: widget.controller.loadMoreOrders,
                    ),
                  PortfolioAuditTab.agent => _AgentRunsList(
                      runs: widget.controller.agentRuns,
                      agentStatus: widget.controller.agentStatus,
                      hasMore: widget.controller.hasMoreAgentRuns,
                      isLoadingMore: widget.controller.isLoadingMoreAgentRuns,
                      onLoadMore: widget.controller.loadMoreAgentRuns,
                    ),
                  PortfolioAuditTab.analytics => _PortfolioAnalyticsView(
                      analytics: widget.controller.portfolioAnalytics,
                      selectedDays: widget.controller.analyticsDays,
                      isLoading: widget.controller.isLoadingAnalytics,
                      onSelectDays: (days) =>
                          widget.controller.loadPortfolioAnalytics(days: days),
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
  const _PositionsList({
    required this.positions,
    this.closingPositionId,
    required this.onClosePosition,
  });

  final List<OpenPositionItem> positions;
  final String? closingPositionId;
  final ValueChanged<OpenPositionItem> onClosePosition;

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
                              '${formatQuantity(pos.quantity)} un.',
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
                            () {
                              final pnlText =
                                  formatSignedUsdtFixed(pos.unrealizedPnlQuote);
                              final rawPct = pos.unrealizedPnlPct;
                              if (rawPct == null || rawPct.trim().isEmpty) {
                                return pnlText;
                              }
                              final pctNum = formatDecimal(
                                rawPct,
                                minDecimals: 2,
                                maxDecimals: 2,
                              );
                              if (pctNum == '--') {
                                return pnlText;
                              }
                              final signedPct = isPositiveDecimal(rawPct) &&
                                      !pctNum.startsWith('+')
                                  ? '+$pctNum%'
                                  : '$pctNum%';
                              return '$pnlText ($signedPct)';
                            }(),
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
                  PositionSlTpBar.fromStrings(
                    key: Key('sl_tp_bar_${pos.positionId}'),
                    stopLossPrice: pos.stopLossPrice,
                    takeProfitPrice: pos.takeProfitPrice,
                    currentPrice: pos.currentPrice,
                    entryPrice: pos.entryPrice,
                  ),
                  const SizedBox(height: 8),
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          'Aberta ${formatShortDateTime(pos.openedAt)}',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: tabularStyle(
                            theme.textTheme.bodySmall,
                            color: PhantomColors.textSecondary,
                          ),
                        ),
                      ),
                      const SizedBox(width: 8),
                      OutlinedButton.icon(
                        key: Key('close_position_${pos.positionId}'),
                        onPressed: closingPositionId == pos.positionId
                            ? null
                            : () => onClosePosition(pos),
                        style: OutlinedButton.styleFrom(
                          foregroundColor: PhantomColors.negative,
                          side: BorderSide(
                            color: PhantomColors.negative.withValues(alpha: 0.45),
                          ),
                          padding: const EdgeInsets.symmetric(
                            horizontal: 10,
                            vertical: 4,
                          ),
                          minimumSize: const Size(0, 32),
                          tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                        ),
                        icon: closingPositionId == pos.positionId
                            ? const SizedBox(
                                width: 12,
                                height: 12,
                                child: CircularProgressIndicator(
                                  strokeWidth: 1.8,
                                  color: PhantomColors.negative,
                                ),
                              )
                            : const Icon(Icons.close_rounded, size: 14),
                        label: const Text(
                          'Fechar',
                          style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                    ],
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

String _orderSideLabel(String side) {
  return switch (side.toUpperCase()) {
    'BUY' => 'Compra',
    'SELL' => 'Venda',
    _ => side,
  };
}

String _orderStatusLabel(String status) {
  return switch (status.toUpperCase()) {
    'FILLED' => 'Executada',
    'CANCELED' => 'Cancelada',
    'REJECTED' => 'Rejeitada',
    'FAILED' => 'Falhada',
    'PENDING' => 'Pendente',
    'OPEN' => 'Aberta',
    'PARTIALLY_FILLED' => 'Parcial',
    _ => status,
  };
}

String _orderTriggerLabel(String trigger) {
  return switch (trigger.toUpperCase()) {
    'STOP_LOSS' => 'Stop Loss',
    'TAKE_PROFIT' => 'Take Profit',
    'SIGNAL' => 'Sinal',
    'MANUAL' => 'Fecho Manual',
    _ => trigger,
  };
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
                                    label: _orderSideLabel(order.side),
                                    color: sideColor,
                                  ),
                                  if (order.side.toUpperCase() == 'SELL' &&
                                      order.realizedPnlQuote != null)
                                    StatusBadge(
                                      key: Key('order_realized_pnl_${order.id}'),
                                      label: formatSignedUsdtFixed(
                                        order.realizedPnlQuote,
                                      ),
                                      color: isNegativeDecimal(
                                        order.realizedPnlQuote,
                                      )
                                          ? PhantomColors.negative
                                          : isPositiveDecimal(
                                              order.realizedPnlQuote,
                                            )
                                              ? PhantomColors.positive
                                              : PhantomColors.textSecondary,
                                    ),
                                ],
                              ),
                              const SizedBox(height: 4),
                              Wrap(
                                spacing: 6,
                                runSpacing: 4,
                                children: [
                                  StatusBadge(
                                    label: _orderTriggerLabel(
                                      order.triggerSource,
                                    ),
                                    color: PhantomColors.accent,
                                  ),
                                  StatusBadge(
                                    label: _orderStatusLabel(order.status),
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
                            label: 'Comissão',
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

enum _AgentRunFilter { all, trades, errors, hybrid }

String _formatCooldownRemaining(int seconds) {
  if (seconds <= 0) {
    return '0m';
  }
  if (seconds < 60) {
    return '<1m';
  }
  final totalMinutes = seconds ~/ 60;
  if (totalMinutes < 60) {
    return '${totalMinutes}m';
  }
  final hours = totalMinutes ~/ 60;
  final minutes = totalMinutes % 60;
  if (minutes == 0) {
    return '${hours}h';
  }
  return '${hours}h ${minutes}m';
}

class _AgentRunsList extends StatefulWidget {
  const _AgentRunsList({
    required this.runs,
    required this.agentStatus,
    required this.hasMore,
    required this.isLoadingMore,
    required this.onLoadMore,
  });

  final List<AgentRunItem> runs;
  final AgentStatusData? agentStatus;
  final bool hasMore;
  final bool isLoadingMore;
  final VoidCallback onLoadMore;

  @override
  State<_AgentRunsList> createState() => _AgentRunsListState();
}

class _AgentRunsListState extends State<_AgentRunsList> {
  _AgentRunFilter _selectedFilter = _AgentRunFilter.all;

  Color _runStatusColor(String status) {
    return switch (status) {
      'SUCCESS' => PhantomColors.positive,
      'SKIPPED' => PhantomColors.warning,
      _ => PhantomColors.negative,
    };
  }

  List<AgentRunItem> _applyFilter(List<AgentRunItem> runs) {
    return switch (_selectedFilter) {
      _AgentRunFilter.all => runs,
      _AgentRunFilter.trades => runs.where((r) => r.isTrade).toList(),
      _AgentRunFilter.errors => runs.where((r) => r.isError).toList(),
      _AgentRunFilter.hybrid => runs.where((r) => r.isHybridEvent).toList(),
    };
  }

  String _emptyMessageForFilter() {
    return switch (_selectedFilter) {
      _AgentRunFilter.all => 'Sem execuções do agente',
      _AgentRunFilter.trades => 'Sem trades neste histórico',
      _AgentRunFilter.errors => 'Sem erros neste histórico',
      _AgentRunFilter.hybrid => 'Sem eventos híbridos neste histórico',
    };
  }

  String _emptySubtitleForFilter() {
    return switch (_selectedFilter) {
      _AgentRunFilter.all => 'Corre um ciclo AI no Dashboard para auditar respostas.',
      _ => 'Tenta outro filtro ou carrega mais execuções.',
    };
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final status = widget.agentStatus;
    final allRuns = widget.runs;
    final filteredRuns = _applyFilter(allRuns);

    final allCount = allRuns.length;
    final tradesCount = allRuns.where((r) => r.isTrade).length;
    final errorsCount = allRuns.where((r) => r.isError).length;
    final hybridCount = allRuns.where((r) => r.isHybridEvent).length;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (status != null) ...[
          _AgentStatusPanel(status: status),
          const SizedBox(height: 12),
        ],
        if (allRuns.isNotEmpty) ...[
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(
              children: [
                _AgentFilterChip(
                  key: const Key('agent_filter_all'),
                  label: 'Todas ($allCount)',
                  selected: _selectedFilter == _AgentRunFilter.all,
                  onTap: () => setState(() => _selectedFilter = _AgentRunFilter.all),
                ),
                const SizedBox(width: 8),
                _AgentFilterChip(
                  key: const Key('agent_filter_trades'),
                  label: 'Trades ($tradesCount)',
                  selected: _selectedFilter == _AgentRunFilter.trades,
                  onTap: () => setState(() => _selectedFilter = _AgentRunFilter.trades),
                ),
                const SizedBox(width: 8),
                _AgentFilterChip(
                  key: const Key('agent_filter_errors'),
                  label: 'Erros ($errorsCount)',
                  selected: _selectedFilter == _AgentRunFilter.errors,
                  onTap: () => setState(() => _selectedFilter = _AgentRunFilter.errors),
                ),
                const SizedBox(width: 8),
                _AgentFilterChip(
                  key: const Key('agent_filter_hybrid'),
                  label: 'Híbrido ($hybridCount)',
                  selected: _selectedFilter == _AgentRunFilter.hybrid,
                  onTap: () => setState(() => _selectedFilter = _AgentRunFilter.hybrid),
                ),
              ],
            ),
          ),
          const SizedBox(height: 12),
        ],
        if (filteredRuns.isEmpty)
          EmptyStateView(
            icon: _selectedFilter == _AgentRunFilter.hybrid
                ? Icons.bolt_rounded
                : Icons.smart_toy_outlined,
            title: _emptyMessageForFilter(),
            subtitle: _emptySubtitleForFilter(),
          )
        else
          ...filteredRuns.map((run) {
            final statusColor = _runStatusColor(run.status);
            final isHybrid = run.isHybridEvent;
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
                          if (isHybrid)
                            _OriginBadge(
                              label: 'Híbrido',
                              icon: Icons.bolt_rounded,
                              color: PhantomColors.accent,
                            )
                          else
                            _OriginBadge(
                              label: run.timeframe.isNotEmpty
                                  ? run.timeframe
                                  : '4h',
                              color: PhantomColors.textSecondary,
                            ),
                          StatusBadge(label: run.status, color: statusColor),
                          StatusBadge(
                            label: formatLatency(run.latencyMs),
                            color: PhantomColors.textSecondary,
                          ),
                          if (run.totalTokens != null)
                            StatusBadge(
                              label: formatTokenCount(run.totalTokens),
                              color: PhantomColors.accent,
                            ),
                        ],
                      ),
                      if (isHybrid &&
                          run.triggerReason != null &&
                          run.triggerReason!.trim().isNotEmpty) ...[
                        const SizedBox(height: 6),
                        Text(
                          run.triggerReason!,
                          style: tabularStyle(
                            theme.textTheme.labelSmall,
                            color: PhantomColors.accent,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ],
                      const SizedBox(height: 8),
                      Text(
                        '${run.modelName} · ${formatShortDateTime(run.createdAt)}',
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
        if (widget.hasMore)
          OutlinedButton(
            onPressed: widget.isLoadingMore ? null : widget.onLoadMore,
            child: Text(
              widget.isLoadingMore ? 'A carregar...' : 'Carregar mais auditoria',
            ),
          ),
      ],
    );
  }
}

class _AgentStatusPanel extends StatelessWidget {
  const _AgentStatusPanel({required this.status});

  final AgentStatusData status;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final hybrid = status.hybridTrigger;
    final cooldowns = status.slCooldowns;
    final hasLast = hybrid.lastTriggerSymbol != null &&
        hybrid.lastTriggerSymbol!.trim().isNotEmpty;

    return Card(
      key: const Key('agent_status_panel'),
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Wrap(
              spacing: 8,
              runSpacing: 6,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                Icon(
                  Icons.bolt_rounded,
                  size: 16,
                  color: hybrid.enabled
                      ? PhantomColors.accent
                      : PhantomColors.textSecondary,
                ),
                Text(
                  hybrid.enabled
                      ? 'Híbrido: ${hybrid.triggersUsedToday}/${hybrid.maxTriggersPerDay} hoje'
                      : 'Híbrido: Desativado',
                  style: tabularStyle(
                    theme.textTheme.bodySmall,
                    color: PhantomColors.textPrimary,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                if (hybrid.enabled)
                  Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 8,
                      vertical: 2,
                    ),
                    decoration: BoxDecoration(
                      color: PhantomColors.surfaceElevated,
                      borderRadius: BorderRadius.circular(999),
                      border: Border.all(color: PhantomColors.subtleBorder),
                    ),
                    child: Text(
                      '≥ ${hybrid.priceChangePctThreshold.toStringAsFixed(1)}% / ${hybrid.windowMinutes}m',
                      style: tabularStyle(
                        theme.textTheme.labelSmall,
                        color: PhantomColors.textSecondary,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ),
              ],
            ),
            if (hasLast) ...[
              const SizedBox(height: 4),
              Text(
                hybrid.lastTriggerReason != null &&
                        hybrid.lastTriggerReason!.trim().isNotEmpty
                    ? 'Último: ${hybrid.lastTriggerSymbol} · ${hybrid.lastTriggerReason}'
                    : 'Último: ${hybrid.lastTriggerSymbol}',
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: tabularStyle(
                  theme.textTheme.labelSmall,
                  color: PhantomColors.textSecondary,
                ),
              ),
            ],
            const SizedBox(height: 10),
            if (cooldowns.isEmpty)
              Row(
                children: [
                  const Icon(
                    Icons.timer_off_outlined,
                    size: 14,
                    color: PhantomColors.textSecondary,
                  ),
                  const SizedBox(width: 6),
                  Expanded(
                    child: Text(
                      'Cooldown SL: Sem pares em cooldown',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: theme.textTheme.labelSmall?.copyWith(
                        color: PhantomColors.textSecondary,
                      ),
                    ),
                  ),
                ],
              )
            else ...[
              Row(
                children: [
                  const Icon(
                    Icons.timer_outlined,
                    size: 14,
                    color: PhantomColors.warning,
                  ),
                  const SizedBox(width: 6),
                  Text(
                    'Cooldown SL',
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: PhantomColors.textSecondary,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 6),
              Wrap(
                spacing: 8,
                runSpacing: 6,
                children: cooldowns.map((item) {
                  final rem = _formatCooldownRemaining(item.remainingSeconds);
                  return Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 10,
                      vertical: 4,
                    ),
                    decoration: BoxDecoration(
                      color: PhantomColors.warning.withValues(alpha: 0.14),
                      borderRadius: BorderRadius.circular(999),
                      border: Border.all(
                        color: PhantomColors.warning.withValues(alpha: 0.35),
                      ),
                    ),
                    child: Text(
                      '${item.symbol} · $rem',
                      style: tabularStyle(
                        theme.textTheme.labelSmall,
                        color: PhantomColors.warning,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  );
                }).toList(),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _AgentFilterChip extends StatelessWidget {
  const _AgentFilterChip({
    super.key,
    required this.label,
    required this.selected,
    required this.onTap,
  });

  final String label;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(999),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 7),
        decoration: BoxDecoration(
          color: selected
              ? PhantomColors.accent.withValues(alpha: 0.18)
              : PhantomColors.surfaceElevated,
          borderRadius: BorderRadius.circular(999),
          border: Border.all(
            color: selected
                ? PhantomColors.accent.withValues(alpha: 0.5)
                : PhantomColors.subtleBorder,
          ),
        ),
        child: Text(
          label,
          style: tabularStyle(
            theme.textTheme.labelSmall,
            color: selected
                ? PhantomColors.accent
                : PhantomColors.textSecondary,
            fontWeight: selected ? FontWeight.w800 : FontWeight.w600,
          ),
        ),
      ),
    );
  }
}

class _OriginBadge extends StatelessWidget {
  const _OriginBadge({
    required this.label,
    required this.color,
    this.icon,
  });

  final String label;
  final Color color;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.14),
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: color.withValues(alpha: 0.3)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (icon != null) ...[
            Icon(icon, size: 12, color: color),
            const SizedBox(width: 3),
          ],
          Text(
            label,
            style: theme.textTheme.labelSmall?.copyWith(
              color: color,
              fontWeight: FontWeight.w700,
            ),
          ),
        ],
      ),
    );
  }
}

class _PortfolioAnalyticsView extends StatelessWidget {
  const _PortfolioAnalyticsView({
    required this.analytics,
    required this.selectedDays,
    required this.isLoading,
    required this.onSelectDays,
  });

  final PortfolioAnalyticsData? analytics;
  final int? selectedDays;
  final bool isLoading;
  final ValueChanged<int?> onSelectDays;

  String _exitReasonLabel(String reason) {
    return switch (reason.toUpperCase()) {
      'TAKE_PROFIT' => 'Take Profit',
      'STOP_LOSS' => 'Stop Loss',
      'SIGNAL' => 'Sinal AI',
      'MANUAL' => 'Fecho Manual',
      _ => reason,
    };
  }

  Color _exitReasonColor(String reason) {
    return switch (reason.toUpperCase()) {
      'TAKE_PROFIT' => PhantomColors.positive,
      'STOP_LOSS' => PhantomColors.negative,
      'MANUAL' => PhantomColors.warning,
      _ => PhantomColors.accent,
    };
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final data = analytics;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            _AgentFilterChip(
              key: const Key('analytics_filter_30d'),
              label: '30d',
              selected: selectedDays == 30,
              onTap: () => onSelectDays(30),
            ),
            const SizedBox(width: 8),
            _AgentFilterChip(
              key: const Key('analytics_filter_all'),
              label: 'Tudo',
              selected: selectedDays == null,
              onTap: () => onSelectDays(null),
            ),
            if (isLoading) ...[
              const SizedBox(width: 10),
              const SizedBox(
                width: 14,
                height: 14,
                child: CircularProgressIndicator(
                  strokeWidth: 2,
                  color: PhantomColors.accent,
                ),
              ),
            ],
          ],
        ),
        const SizedBox(height: 12),
        if (data == null)
          const EmptyStateView(
            icon: Icons.analytics_outlined,
            title: 'Análise indisponível',
            subtitle: 'Atualiza o backend para consultar métricas de execução.',
          )
        else if (data.totalClosedTrades == 0)
          const EmptyStateView(
            icon: Icons.analytics_outlined,
            title: 'Sem trades fechadas',
            subtitle: 'As estatísticas aparecem após fechar posições Spot.',
          )
        else ...[
          // 1. Execution card
          Card(
            key: const Key('analytics_execution_card'),
            margin: EdgeInsets.zero,
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Execução',
                    style: theme.textTheme.titleSmall?.copyWith(
                      fontWeight: FontWeight.w800,
                      color: PhantomColors.textPrimary,
                    ),
                  ),
                  const SizedBox(height: 10),
                  Row(
                    children: [
                      Expanded(
                        child: _ElevatedBox(
                          label: 'Profit Factor',
                          value: data.profitFactor ?? 'N/D',
                        ),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: _ElevatedBox(
                          label: 'Comissões',
                          value: formatUsdtFixed(data.totalFeesQuote),
                        ),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: _ElevatedBox(
                          label: 'Slippage',
                          value: data.avgSlippageBps != null
                              ? '${formatDecimal(data.avgSlippageBps, minDecimals: 1, maxDecimals: 1)} bps'
                              : 'N/D',
                        ),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 10),

          // 2. Whitelist vs Scanner
          Row(
            key: const Key('analytics_source_comparison'),
            children: data.bySource.map((src) {
              final isWhitelist = src.source == 'WHITELIST';
              final isNeg = isNegativeDecimal(src.totalPnlQuote);
              final isPos = isPositiveDecimal(src.totalPnlQuote);
              final pnlColor = isNeg
                  ? PhantomColors.negative
                  : isPos
                      ? PhantomColors.positive
                      : PhantomColors.textSecondary;
              return Expanded(
                child: Padding(
                  padding: EdgeInsets.only(
                    right: isWhitelist ? 5 : 0,
                    left: isWhitelist ? 0 : 5,
                  ),
                  child: Card(
                    margin: EdgeInsets.zero,
                    child: Padding(
                      padding: const EdgeInsets.all(12),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            isWhitelist ? 'Whitelist' : 'Scanner',
                            style: theme.textTheme.labelMedium?.copyWith(
                              fontWeight: FontWeight.w700,
                              color: isWhitelist
                                  ? PhantomColors.accent
                                  : PhantomColors.warning,
                            ),
                          ),
                          const SizedBox(height: 6),
                          FittedBox(
                            fit: BoxFit.scaleDown,
                            alignment: Alignment.centerLeft,
                            child: Text(
                              formatSignedUsdtFixed(src.totalPnlQuote),
                              style: tabularStyle(
                                theme.textTheme.titleSmall,
                                fontWeight: FontWeight.w800,
                                color: pnlColor,
                              ),
                            ),
                          ),
                          const SizedBox(height: 4),
                          Text(
                            '${formatTradeCount(src.tradeCount)} · ${formatDecimal(src.winRatePct, minDecimals: 0, maxDecimals: 1)}% WR',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: tabularStyle(
                              theme.textTheme.labelSmall,
                              color: PhantomColors.textSecondary,
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
              );
            }).toList(),
          ),
          const SizedBox(height: 10),

          // 3. By Exit Reason
          Card(
            key: const Key('analytics_exit_reason_card'),
            margin: EdgeInsets.zero,
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Por Razão de Fecho',
                    style: theme.textTheme.titleSmall?.copyWith(
                      fontWeight: FontWeight.w800,
                      color: PhantomColors.textPrimary,
                    ),
                  ),
                  const SizedBox(height: 10),
                  ...data.byExitReason.map((item) {
                    final color = _exitReasonColor(item.reason);
                    final isNeg = isNegativeDecimal(item.totalPnlQuote);
                    final isPos = isPositiveDecimal(item.totalPnlQuote);
                    final pnlColor = isNeg
                        ? PhantomColors.negative
                        : isPos
                            ? PhantomColors.positive
                            : PhantomColors.textSecondary;
                    final share = data.totalClosedTrades > 0
                        ? (item.tradeCount / data.totalClosedTrades)
                            .clamp(0.0, 1.0)
                        : 0.0;

                    return Padding(
                      padding: const EdgeInsets.only(bottom: 10),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              Expanded(
                                child: Text(
                                  '${_exitReasonLabel(item.reason)} (${item.tradeCount})',
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: theme.textTheme.bodySmall?.copyWith(
                                    color: PhantomColors.textPrimary,
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                              ),
                              Text(
                                formatSignedUsdtFixed(item.totalPnlQuote),
                                style: tabularStyle(
                                  theme.textTheme.bodySmall,
                                  color: pnlColor,
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 4),
                          ClipRRect(
                            borderRadius: BorderRadius.circular(999),
                            child: LinearProgressIndicator(
                              value: share,
                              minHeight: 5,
                              backgroundColor: PhantomColors.surfaceElevated,
                              valueColor: AlwaysStoppedAnimation<Color>(color),
                            ),
                          ),
                        ],
                      ),
                    );
                  }),
                ],
              ),
            ),
          ),
          const SizedBox(height: 10),

          // 4. Symbol ranking
          Card(
            key: const Key('analytics_symbol_ranking_card'),
            margin: EdgeInsets.zero,
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Ranking por Moeda',
                    style: theme.textTheme.titleSmall?.copyWith(
                      fontWeight: FontWeight.w800,
                      color: PhantomColors.textPrimary,
                    ),
                  ),
                  const SizedBox(height: 10),
                  ...data.bySymbol.map((sym) {
                    final isNeg = isNegativeDecimal(sym.totalPnlQuote);
                    final isPos = isPositiveDecimal(sym.totalPnlQuote);
                    final pnlColor = isNeg
                        ? PhantomColors.negative
                        : isPos
                            ? PhantomColors.positive
                            : PhantomColors.textSecondary;
                    return Padding(
                      padding: const EdgeInsets.only(bottom: 8),
                      child: Row(
                        children: [
                          TokenAvatar(symbol: sym.symbol, size: 30),
                          const SizedBox(width: 10),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Row(
                                  children: [
                                    Flexible(
                                      child: Text(
                                        sym.symbol,
                                        maxLines: 1,
                                        overflow: TextOverflow.ellipsis,
                                        style:
                                            theme.textTheme.bodySmall?.copyWith(
                                          color: PhantomColors.textPrimary,
                                          fontWeight: FontWeight.w800,
                                        ),
                                      ),
                                    ),
                                    const SizedBox(width: 6),
                                    Container(
                                      padding: const EdgeInsets.symmetric(
                                        horizontal: 5,
                                        vertical: 1,
                                      ),
                                      decoration: BoxDecoration(
                                        color: (sym.isWhitelist
                                                ? PhantomColors.accent
                                                : PhantomColors.warning)
                                            .withValues(alpha: 0.16),
                                        borderRadius: BorderRadius.circular(6),
                                      ),
                                      child: Text(
                                        sym.isWhitelist ? 'WL' : 'SC',
                                        style: TextStyle(
                                          fontSize: 9.5,
                                          fontWeight: FontWeight.w800,
                                          color: sym.isWhitelist
                                              ? PhantomColors.accent
                                              : PhantomColors.warning,
                                        ),
                                      ),
                                    ),
                                  ],
                                ),
                                Text(
                                  '${formatTradeCount(sym.tradeCount)} · ${formatDecimal(sym.winRatePct, minDecimals: 0, maxDecimals: 1)}% WR',
                                  style: tabularStyle(
                                    theme.textTheme.labelSmall,
                                    color: PhantomColors.textSecondary,
                                  ),
                                ),
                              ],
                            ),
                          ),
                          const SizedBox(width: 8),
                          Text(
                            formatSignedUsdtFixed(sym.totalPnlQuote),
                            style: tabularStyle(
                              theme.textTheme.bodySmall,
                              color: pnlColor,
                              fontWeight: FontWeight.w800,
                            ),
                          ),
                        ],
                      ),
                    );
                  }),
                ],
              ),
            ),
          ),
        ],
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
