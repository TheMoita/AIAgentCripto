import 'package:flutter/material.dart';

import '../core/formatters.dart';
import '../core/theme/phantom_theme.dart';
import '../models/portfolio_summary.dart';
import '../models/system_health_summary.dart';
import '../state/app_controller.dart';
import '../widgets/state_views.dart';
import '../widgets/status_badge.dart';
import '../widgets/token_avatar.dart';

class DashboardScreen extends StatelessWidget {
  const DashboardScreen({
    super.key,
    required this.controller,
    required this.onOpenSettings,
    this.onOpenPortfolio,
  });

  final AppController controller;
  final VoidCallback onOpenSettings;
  final VoidCallback? onOpenPortfolio;

  Future<void> _confirmKillSwitch(
    BuildContext context, {
    required bool targetEnabled,
  }) async {
    final reasonController = TextEditingController();
    final confirmed = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      builder: (sheetContext) {
        final bottomInset = MediaQuery.of(sheetContext).viewInsets.bottom;
        return Padding(
          padding: EdgeInsets.fromLTRB(20, 12, 20, 20 + bottomInset),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Center(
                child: Container(
                  width: 36,
                  height: 4,
                  margin: const EdgeInsets.only(bottom: 16),
                  decoration: BoxDecoration(
                    color: Colors.white.withValues(alpha: 0.18),
                    borderRadius: BorderRadius.circular(999),
                  ),
                ),
              ),
              Row(
                children: [
                  Container(
                    width: 40,
                    height: 40,
                    decoration: BoxDecoration(
                      color: (targetEnabled
                              ? PhantomColors.negative
                              : PhantomColors.positive)
                          .withValues(alpha: 0.16),
                      borderRadius: BorderRadius.circular(12),
                    ),
                    child: Icon(
                      targetEnabled
                          ? Icons.gpp_bad_rounded
                          : Icons.play_arrow_rounded,
                      color: targetEnabled
                          ? PhantomColors.negative
                          : PhantomColors.positive,
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Text(
                      targetEnabled
                          ? 'Ativar Kill Switch?'
                          : 'Desativar Kill Switch?',
                      style: Theme.of(sheetContext).textTheme.titleMedium?.copyWith(
                            fontWeight: FontWeight.w800,
                            color: PhantomColors.textPrimary,
                          ),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              Text(
                targetEnabled
                    ? 'Isto bloqueia imediatamente todas as novas ordens de compra (BUY). Posições abertas ainda podem ser fechadas manualmente.'
                    : 'Isto volta a permitir novas ordens de compra validadas pelo motor de risco.',
                style: Theme.of(sheetContext).textTheme.bodySmall?.copyWith(
                      color: PhantomColors.textSecondary,
                      height: 1.4,
                    ),
              ),
              const SizedBox(height: 14),
              TextField(
                controller: reasonController,
                decoration: const InputDecoration(
                  labelText: 'Motivo (opcional)',
                  isDense: true,
                ),
              ),
              const SizedBox(height: 18),
              Row(
                children: [
                  Expanded(
                    child: OutlinedButton(
                      onPressed: () => Navigator.of(sheetContext).pop(false),
                      style: OutlinedButton.styleFrom(
                        minimumSize: const Size(0, 46),
                      ),
                      child: const Text('Cancelar'),
                    ),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: FilledButton(
                      onPressed: () => Navigator.of(sheetContext).pop(true),
                      style: FilledButton.styleFrom(
                        backgroundColor: targetEnabled
                            ? PhantomColors.negative
                            : PhantomColors.accent,
                        foregroundColor: targetEnabled
                            ? Colors.white
                            : PhantomColors.background,
                        minimumSize: const Size(0, 46),
                      ),
                      child: Text(targetEnabled ? 'Ativar' : 'Desativar'),
                    ),
                  ),
                ],
              ),
            ],
          ),
        );
      },
    );

    final reason = reasonController.text.trim();
    reasonController.dispose();

    if (confirmed != true || !context.mounted) {
      return;
    }

    final feedback = await controller.toggleKillSwitch(
      enabled: targetEnabled,
      reason: reason.isEmpty ? null : reason,
    );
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

  Future<void> _confirmPauseToggle(
    BuildContext context, {
    required bool targetPaused,
  }) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        backgroundColor: PhantomColors.surface,
        title: Text(
          targetPaused ? 'Pausar novas entradas?' : 'Retomar novas entradas?',
          style: const TextStyle(
            fontWeight: FontWeight.w800,
            color: PhantomColors.textPrimary,
          ),
        ),
        content: Text(
          targetPaused
              ? 'O agente deixará de abrir novas posições (BUY). O monitor de SL/TP de 60s e a gestão de posições abertas continuam 100% ativos.'
              : 'O agente volta a avaliar e abrir novas entradas (BUY) respeitando todas as regras de risco.',
          style: const TextStyle(
            color: PhantomColors.textSecondary,
            height: 1.4,
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('Cancelar'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(dialogContext).pop(true),
            style: FilledButton.styleFrom(
              backgroundColor:
                  targetPaused ? PhantomColors.warning : PhantomColors.positive,
              foregroundColor: PhantomColors.background,
            ),
            child: Text(targetPaused ? 'Pausar' : 'Retomar'),
          ),
        ],
      ),
    );
    if (confirmed != true || !context.mounted) {
      return;
    }
    final feedback = await controller.togglePauseNewEntries(paused: targetPaused);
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

  Future<void> _runMonitor(BuildContext context) async {
    final feedback = await controller.runMonitor();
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

  Future<void> _runAgentCycle(BuildContext context) async {
    final feedback = await controller.runAgentCycle();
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

  double _computeDrawdownRatio(String? currentRaw, String? limitRaw) {
    final current = double.tryParse(currentRaw ?? '') ?? 0.0;
    final limit = double.tryParse(limitRaw ?? '') ?? 0.03;
    if (limit <= 0) {
      return 0.0;
    }
    return (current / limit).clamp(0.0, 1.0);
  }

  String _formatPnlPct(BalanceData? balance) {
    if (balance == null) {
      return '0.00%';
    }
    final unrealized = double.tryParse(balance.unrealizedPnlQuote);
    final initial = double.tryParse(balance.initialBalanceQuote);
    if (unrealized == null || initial == null || initial <= 0) {
      return '0.00%';
    }
    final pct = (unrealized / initial) * 100.0;
    final sign = pct > 0 ? '+' : '';
    return '$sign${pct.toStringAsFixed(2)}%';
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: controller,
      builder: (context, _) {
        if (controller.isInitializing && controller.portfolio == null) {
          return const SafeArea(
            bottom: false,
            child: LoadingView(message: 'A ligar ao backend...'),
          );
        }

        final theme = Theme.of(context);
        final health = controller.health;
        final config = controller.botConfig;
        final riskConfig = config?.riskConfig;
        final balance = controller.portfolio?.balance;
        final openPositions =
            controller.portfolio?.openPositions ?? const <OpenPositionItem>[];
        final killSwitchActive =
            config?.killSwitch ?? health?.killSwitch ?? false;
        final tradingMode =
            config?.tradingMode ?? health?.tradingMode ?? 'PAPER';
        final executionMode =
            riskConfig?.executionMode ?? health?.executionMode ?? 'COPILOT';
        final universeMode =
            riskConfig?.universeMode ?? health?.universeMode ?? 'WHITELIST';
        final isAutonomous = executionMode == 'AUTONOMOUS';
        final isConnected =
            health?.isHealthy == true && controller.errorMessage == null;

        final unrealizedRaw = balance?.unrealizedPnlQuote;
        final isNegPnl = isNegativeDecimal(unrealizedRaw);
        final isPosPnl = isPositiveDecimal(unrealizedRaw);
        final pnlColor = isNegPnl
            ? PhantomColors.negative
            : isPosPnl
                ? PhantomColors.positive
                : PhantomColors.textSecondary;

        final drawdownRatio = _computeDrawdownRatio(
          balance?.dailyDrawdownPct,
          riskConfig?.maxDailyDrawdownPct,
        );
        final drawdownBarColor = drawdownRatio >= 0.8
            ? PhantomColors.negative
            : drawdownRatio >= 0.5
                ? PhantomColors.warning
                : PhantomColors.accent;

        return SafeArea(
          bottom: false,
          child: RefreshIndicator(
            color: PhantomColors.accent,
            backgroundColor: PhantomColors.surfaceElevated,
            onRefresh: () => controller.refreshAll(refreshPrices: true),
            child: ListView(
              physics: const AlwaysScrollableScrollPhysics(),
              padding: const EdgeInsets.fromLTRB(
                16,
                12,
                16,
                kFloatingNavBottomPadding,
              ),
              children: [
                // 1. Compact Phantom Top Bar
                Row(
                  children: [
                    ClipOval(
                      child: SizedBox(
                        width: 32,
                        height: 32,
                        child: Image.asset(
                          'assets/icon/caia_icon.png',
                          fit: BoxFit.cover,
                          errorBuilder: (_, _, _) => Container(
                            color: PhantomColors.accentStrong,
                            alignment: Alignment.center,
                            child: const Icon(
                              Icons.smart_toy_rounded,
                              size: 18,
                              color: Colors.white,
                            ),
                          ),
                        ),
                      ),
                    ),
                    const SizedBox(width: 10),
                    const Text(
                      'CAIA',
                      style: TextStyle(
                        fontSize: 18,
                        fontWeight: FontWeight.w800,
                        color: PhantomColors.textPrimary,
                        letterSpacing: -0.2,
                      ),
                    ),
                    const SizedBox(width: 8),
                    Container(
                      key: const Key('connection_status_dot'),
                      width: 8,
                      height: 8,
                      decoration: BoxDecoration(
                        shape: BoxShape.circle,
                        color: isConnected
                            ? PhantomColors.positive
                            : PhantomColors.negative,
                        boxShadow: [
                          BoxShadow(
                            color: (isConnected
                                    ? PhantomColors.positive
                                    : PhantomColors.negative)
                                .withValues(alpha: 0.6),
                            blurRadius: 6,
                          ),
                        ],
                      ),
                    ),
                    const Spacer(),
                    Flexible(
                      child: FittedBox(
                        fit: BoxFit.scaleDown,
                        alignment: Alignment.centerRight,
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          crossAxisAlignment: CrossAxisAlignment.center,
                          children: [
                            StatusBadge(
                              label: isAutonomous ? 'AUTÓNOMO' : 'COPILOTO',
                              color: isAutonomous
                                  ? PhantomColors.warning
                                  : PhantomColors.accent,
                            ),
                            const SizedBox(width: 6),
                            StatusBadge(
                              label: tradingMode,
                              color: tradingMode == 'PAPER'
                                  ? PhantomColors.accentStrong
                                  : PhantomColors.warning,
                            ),
                          ],
                        ),
                      ),
                    ),
                  ],
                ),

                if (controller.isConfigured &&
                    controller.systemHealth != null) ...[
                  const SizedBox(height: 10),
                  _SystemHealthStrip(
                    summary: controller.systemHealth!,
                    isTogglingPause: controller.isTogglingPause,
                    onTogglePause: () => _confirmPauseToggle(
                      context,
                      targetPaused: !controller.systemHealth!.pauseNewEntries,
                    ),
                  ),
                ],

                if (controller.updateCheck?.hasUpdate == true &&
                    controller.updateCheck?.latestRelease != null) ...[
                  const SizedBox(height: 14),
                  Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 12,
                      vertical: 10,
                    ),
                    decoration: BoxDecoration(
                      color: PhantomColors.positive.withValues(alpha: 0.12),
                      borderRadius: BorderRadius.circular(16),
                      border: Border.all(
                        color: PhantomColors.positive.withValues(alpha: 0.35),
                      ),
                    ),
                    child: Row(
                      children: [
                        const Icon(
                          Icons.system_update_outlined,
                          size: 18,
                          color: PhantomColors.positive,
                        ),
                        const SizedBox(width: 8),
                        Expanded(
                          child: Text(
                            'Atualização ${controller.updateCheck!.latestRelease!.tagName} disponível.',
                            style: theme.textTheme.bodySmall?.copyWith(
                              fontWeight: FontWeight.w700,
                              color: PhantomColors.textPrimary,
                            ),
                          ),
                        ),
                        TextButton(
                          onPressed: onOpenSettings,
                          child: const Text('Atualizar', softWrap: false),
                        ),
                      ],
                    ),
                  ),
                ],

                if (!controller.isConfigured) ...[
                  const SizedBox(height: 16),
                  EmptyStateView(
                    icon: Icons.vpn_key_outlined,
                    title: 'API Token não configurado',
                    subtitle:
                        'Configura a Base URL (${controller.connection.baseUrl}) e o Bearer Token nas Definições.',
                  ),
                  const SizedBox(height: 12),
                  FilledButton.icon(
                    onPressed: onOpenSettings,
                    icon: const Icon(Icons.tune_rounded),
                    label: const Text('Abrir Definições'),
                  ),
                ] else if (controller.errorMessage != null) ...[
                  const SizedBox(height: 14),
                  ErrorRetryView(
                    message: controller.errorMessage!,
                    onRetry: () => controller.refreshAll(refreshPrices: true),
                    onOpenSettings: controller.isAuthError ? onOpenSettings : null,
                  ),
                ],

                // 2. Hero Balance Block
                const SizedBox(height: 16),
                Column(
                  children: [
                    const Text(
                      'Equity Total',
                      style: TextStyle(
                        fontSize: 13,
                        fontWeight: FontWeight.w500,
                        color: PhantomColors.textSecondary,
                      ),
                    ),
                    const SizedBox(height: 6),
                    FittedBox(
                      fit: BoxFit.scaleDown,
                      child: Text(
                        formatUsdtFixed(balance?.totalEquityQuote),
                        maxLines: 1,
                        style: tabularStyle(
                          theme.textTheme.headlineLarge,
                          fontSize: 34,
                          fontWeight: FontWeight.w800,
                          color: PhantomColors.textPrimary,
                        ),
                      ),
                    ),
                    const SizedBox(height: 10),
                    Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 5,
                      ),
                      decoration: BoxDecoration(
                        color: (isNegPnl || isPosPnl)
                            ? pnlColor.withValues(alpha: 0.14)
                            : PhantomColors.surfaceElevated,
                        borderRadius: BorderRadius.circular(999),
                        border: Border.all(
                          color: (isNegPnl || isPosPnl)
                              ? pnlColor.withValues(alpha: 0.30)
                              : PhantomColors.subtleBorder,
                        ),
                      ),
                      child: Text(
                        '${formatSignedUsdtFixed(unrealizedRaw)} (${_formatPnlPct(balance)})',
                        style: tabularStyle(
                          theme.textTheme.labelMedium,
                          fontSize: 12.5,
                          fontWeight: FontWeight.w700,
                          color: pnlColor,
                        ),
                      ),
                    ),
                    const SizedBox(height: 10),
                    Wrap(
                      alignment: WrapAlignment.center,
                      spacing: 10,
                      runSpacing: 4,
                      children: [
                        Text(
                          'Livre: ${formatUsdtFixed(balance?.availableQuoteBalance)}',
                          style: tabularStyle(
                            theme.textTheme.bodySmall,
                            fontSize: 12.5,
                            color: PhantomColors.textSecondary,
                          ),
                        ),
                        const Text(
                          '·',
                          style: TextStyle(color: PhantomColors.textSecondary),
                        ),
                        Text(
                          'Alocado: ${formatUsdtFixed(balance?.allocatedQuoteValue)}',
                          style: tabularStyle(
                            theme.textTheme.bodySmall,
                            fontSize: 12.5,
                            color: PhantomColors.textSecondary,
                          ),
                        ),
                      ],
                    ),
                  ],
                ),

                // 3. Quick Actions Row
                const SizedBox(height: 24),
                Row(
                  children: [
                    Expanded(
                      child: _QuickActionSquircle(
                        key: const Key('run_agent_cycle_button'),
                        label: 'Ciclo AI',
                        icon: Icons.auto_awesome_rounded,
                        isLoading: controller.isRunningAgentCycle ||
                            controller.isCycleRunning,
                        backgroundColor:
                            PhantomColors.accent.withValues(alpha: 0.16),
                        borderColor:
                            PhantomColors.accent.withValues(alpha: 0.35),
                        iconColor: PhantomColors.accent,
                        labelColor: PhantomColors.textPrimary,
                        onTap: !controller.isConfigured ||
                                controller.isRunningAgentCycle ||
                                controller.isCycleRunning
                            ? null
                            : () => _runAgentCycle(context),
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: _QuickActionSquircle(
                        key: const Key('run_monitor_button'),
                        label: 'Monitor',
                        icon: Icons.monitor_heart_outlined,
                        isLoading: controller.isRunningMonitor,
                        backgroundColor: PhantomColors.surfaceElevated,
                        borderColor: PhantomColors.subtleBorder,
                        iconColor: PhantomColors.textPrimary,
                        labelColor: PhantomColors.textPrimary,
                        onTap: !controller.isConfigured ||
                                controller.isRunningMonitor
                            ? null
                            : () => _runMonitor(context),
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: _QuickActionSquircle(
                        key: const Key('kill_switch_action_button'),
                        label: 'Kill Switch',
                        icon: killSwitchActive
                            ? Icons.gpp_bad_rounded
                            : Icons.power_settings_new_rounded,
                        isLoading: controller.isTogglingKillSwitch,
                        backgroundColor: killSwitchActive
                            ? PhantomColors.negative
                            : PhantomColors.surfaceElevated,
                        borderColor: killSwitchActive
                            ? PhantomColors.negative
                            : PhantomColors.subtleBorder,
                        iconColor: killSwitchActive
                            ? Colors.white
                            : PhantomColors.textPrimary,
                        labelColor: killSwitchActive
                            ? PhantomColors.negative
                            : PhantomColors.textPrimary,
                        onTap: !controller.isConfigured ||
                                controller.isTogglingKillSwitch
                            ? null
                            : () => _confirmKillSwitch(
                                  context,
                                  targetEnabled: !killSwitchActive,
                                ),
                      ),
                    ),
                  ],
                ),

                // 4. Contextual Banners (ONLY when needed)
                if (killSwitchActive) ...[
                  const SizedBox(height: 16),
                  Container(
                    key: const Key('kill_switch_banner'),
                    padding: const EdgeInsets.symmetric(
                      horizontal: 14,
                      vertical: 12,
                    ),
                    decoration: BoxDecoration(
                      color: PhantomColors.negative.withValues(alpha: 0.14),
                      borderRadius: BorderRadius.circular(16),
                      border: Border.all(
                        color: PhantomColors.negative.withValues(alpha: 0.40),
                      ),
                    ),
                    child: Row(
                      children: [
                        const Icon(
                          Icons.gpp_bad_rounded,
                          size: 20,
                          color: PhantomColors.negative,
                        ),
                        const SizedBox(width: 10),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              const Text(
                                'Kill Switch Ativo',
                                style: TextStyle(
                                  fontSize: 13,
                                  fontWeight: FontWeight.w800,
                                  color: PhantomColors.negative,
                                ),
                              ),
                              const SizedBox(height: 2),
                              Text(
                                config?.killSwitchReason != null &&
                                        config!.killSwitchReason!
                                            .trim()
                                            .isNotEmpty
                                    ? 'Novas compras bloqueadas: ${config.killSwitchReason}'
                                    : 'Novas compras bloqueadas. Toca em Kill Switch para retomar.',
                                style: const TextStyle(
                                  fontSize: 12,
                                  color: PhantomColors.textPrimary,
                                ),
                              ),
                            ],
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
                if (controller.isCycleRunning) ...[
                  const SizedBox(height: 14),
                  Container(
                    key: const Key('cycle_running_indicator'),
                    padding: const EdgeInsets.symmetric(
                      horizontal: 14,
                      vertical: 11,
                    ),
                    decoration: BoxDecoration(
                      color: PhantomColors.accent.withValues(alpha: 0.14),
                      borderRadius: BorderRadius.circular(16),
                      border: Border.all(
                        color: PhantomColors.accent.withValues(alpha: 0.35),
                      ),
                    ),
                    child: const Row(
                      children: [
                        SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(
                            strokeWidth: 2,
                            color: PhantomColors.accent,
                          ),
                        ),
                        SizedBox(width: 10),
                        Expanded(
                          child: Text(
                            'Análise AI em curso em segundo plano...',
                            style: TextStyle(
                              fontSize: 12.5,
                              fontWeight: FontWeight.w600,
                              color: PhantomColors.textPrimary,
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
                ],

                // 5. Daily Risk Card
                const SizedBox(height: 20),
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            const Expanded(
                              child: Text(
                                'Risco Diário',
                                style: TextStyle(
                                  fontSize: 14,
                                  fontWeight: FontWeight.w700,
                                  color: PhantomColors.textPrimary,
                                ),
                              ),
                            ),
                            Text(
                              '${formatPercent(balance?.dailyDrawdownPct)} / ${formatPercent(riskConfig?.maxDailyDrawdownPct)}',
                              style: tabularStyle(
                                theme.textTheme.bodySmall,
                                fontSize: 12.5,
                                fontWeight: FontWeight.w700,
                                color: drawdownBarColor,
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 10),
                        LayoutBuilder(
                          builder: (context, constraints) {
                            final fillWidth = drawdownRatio > 0
                                ? (constraints.maxWidth * drawdownRatio).clamp(
                                    0.0,
                                    constraints.maxWidth,
                                  )
                                : 0.0;
                            return Container(
                              height: 6,
                              width: double.infinity,
                              decoration: BoxDecoration(
                                color: PhantomColors.surfaceElevated,
                                borderRadius: BorderRadius.circular(999),
                              ),
                              alignment: Alignment.centerLeft,
                              child: fillWidth > 0
                                  ? Container(
                                      key: const Key('daily_risk_progress_fill'),
                                      width: fillWidth,
                                      height: 6,
                                      decoration: BoxDecoration(
                                        color: drawdownBarColor,
                                        borderRadius: BorderRadius.circular(999),
                                      ),
                                    )
                                  : null,
                            );
                          },
                        ),
                        const SizedBox(height: 12),
                        Wrap(
                          spacing: 12,
                          runSpacing: 6,
                          children: [
                            _RiskMetaChip(
                              label: 'Posições',
                              value:
                                  '${openPositions.length}/${riskConfig?.maxOpenPositions ?? 3}',
                            ),
                            _RiskMetaChip(
                              label: 'Universo',
                              value: universeMode == 'DYNAMIC_SCANNER'
                                  ? 'SCANNER'
                                  : 'WHITELIST',
                            ),
                            _RiskMetaChip(
                              label: 'PnL Dia',
                              value: formatSignedUsdtFixed(
                                balance?.dailyPnlQuote,
                              ),
                            ),
                          ],
                        ),
                      ],
                    ),
                  ),
                ),

                // 6. Phantom Token-List Style Open Positions Preview
                if (openPositions.isNotEmpty) ...[
                  const SizedBox(height: 20),
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          'Posições Abertas (${openPositions.length})',
                          style: const TextStyle(
                            fontSize: 15,
                            fontWeight: FontWeight.w700,
                            color: PhantomColors.textPrimary,
                          ),
                        ),
                      ),
                      if (onOpenPortfolio != null)
                        GestureDetector(
                          key: const Key('dashboard_see_all_positions'),
                          onTap: onOpenPortfolio,
                          child: const Text(
                            'Ver tudo',
                            style: TextStyle(
                              fontSize: 13,
                              fontWeight: FontWeight.w600,
                              color: PhantomColors.accent,
                            ),
                          ),
                        ),
                    ],
                  ),
                  const SizedBox(height: 10),
                  Card(
                    child: Column(
                      children: [
                        for (var i = 0; i < openPositions.length; i++) ...[
                          if (i > 0)
                            const Divider(
                              height: 1,
                              indent: 62,
                              color: PhantomColors.subtleBorder,
                            ),
                          _DashboardPositionTile(
                            key: Key('dashboard_position_${openPositions[i].symbol}'),
                            position: openPositions[i],
                            onTap: onOpenPortfolio,
                          ),
                        ],
                      ],
                    ),
                  ),
                ],
              ],
            ),
          ),
        );
      },
    );
  }
}

class _QuickActionSquircle extends StatelessWidget {
  const _QuickActionSquircle({
    super.key,
    required this.label,
    required this.icon,
    required this.backgroundColor,
    required this.borderColor,
    required this.iconColor,
    required this.labelColor,
    required this.onTap,
    this.isLoading = false,
  });

  final String label;
  final IconData icon;
  final Color backgroundColor;
  final Color borderColor;
  final Color iconColor;
  final Color labelColor;
  final VoidCallback? onTap;
  final bool isLoading;

  @override
  Widget build(BuildContext context) {
    final disabled = onTap == null;
    return Opacity(
      opacity: disabled && !isLoading ? 0.55 : 1.0,
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(18),
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 4),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Container(
                width: 56,
                height: 56,
                decoration: BoxDecoration(
                  color: backgroundColor,
                  borderRadius: BorderRadius.circular(18),
                  border: Border.all(color: borderColor),
                ),
                alignment: Alignment.center,
                child: isLoading
                    ? SizedBox(
                        width: 20,
                        height: 20,
                        child: CircularProgressIndicator(
                          strokeWidth: 2,
                          color: iconColor,
                        ),
                      )
                    : Icon(icon, size: 24, color: iconColor),
              ),
              const SizedBox(height: 8),
              Text(
                label,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w600,
                  color: labelColor,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _RiskMetaChip extends StatelessWidget {
  const _RiskMetaChip({required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
      decoration: BoxDecoration(
        color: PhantomColors.surfaceElevated,
        borderRadius: BorderRadius.circular(10),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            '$label: ',
            style: const TextStyle(
              fontSize: 11.5,
              color: PhantomColors.textSecondary,
            ),
          ),
          Text(
            value,
            style: tabularStyle(
              Theme.of(context).textTheme.bodySmall,
              fontSize: 11.5,
              fontWeight: FontWeight.w700,
              color: PhantomColors.textPrimary,
            ),
          ),
        ],
      ),
    );
  }
}

class _DashboardPositionTile extends StatelessWidget {
  const _DashboardPositionTile({
    super.key,
    required this.position,
    this.onTap,
  });

  final OpenPositionItem position;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final isNeg = isNegativeDecimal(position.unrealizedPnlQuote);
    final isPos = isPositiveDecimal(position.unrealizedPnlQuote);
    final pnlColor = isNeg
        ? PhantomColors.negative
        : isPos
            ? PhantomColors.positive
            : PhantomColors.textSecondary;

    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(20),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
        child: Row(
          children: [
            TokenAvatar(symbol: position.symbol, size: 38),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    position.symbol,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      fontSize: 14,
                      fontWeight: FontWeight.w700,
                      color: PhantomColors.textPrimary,
                    ),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    '${formatDecimal(position.quantity, minDecimals: 2, maxDecimals: 6)} un.',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: tabularStyle(
                      Theme.of(context).textTheme.bodySmall,
                      fontSize: 12,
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
                  formatUsdtFixed(position.marketValueQuote),
                  style: tabularStyle(
                    Theme.of(context).textTheme.bodyMedium,
                    fontSize: 14,
                    fontWeight: FontWeight.w700,
                    color: PhantomColors.textPrimary,
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  formatSignedUsdtFixed(position.unrealizedPnlQuote),
                  style: tabularStyle(
                    Theme.of(context).textTheme.bodySmall,
                    fontSize: 12,
                    fontWeight: FontWeight.w600,
                    color: pnlColor,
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

class _SystemHealthStrip extends StatelessWidget {
  const _SystemHealthStrip({
    required this.summary,
    required this.isTogglingPause,
    required this.onTogglePause,
  });

  final SystemHealthSummary summary;
  final bool isTogglingPause;
  final VoidCallback onTogglePause;

  String _formatNextCycle(DateTime? dt, bool paused) {
    if (paused) {
      return 'Próx. 4h: Pausado';
    }
    if (dt == null) {
      return 'Próx. 4h: --';
    }
    final local = dt.toLocal();
    final hh = local.hour.toString().padLeft(2, '0');
    final mm = local.minute.toString().padLeft(2, '0');
    return 'Próx. 4h: $hh:$mm';
  }

  String _formatMonitorAge(int? ageSeconds) {
    if (ageSeconds == null) {
      return 'Monitor: --';
    }
    if (ageSeconds < 60) {
      return 'Monitor: há ${ageSeconds}s';
    }
    final mins = ageSeconds ~/ 60;
    return 'Monitor: há ${mins}m';
  }

  Color _monitorAgeColor(int? ageSeconds) {
    if (ageSeconds == null) {
      return PhantomColors.textSecondary;
    }
    if (ageSeconds > 300) {
      return PhantomColors.negative;
    }
    if (ageSeconds > 150) {
      return PhantomColors.warning;
    }
    return PhantomColors.textSecondary;
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isLive = summary.tradingMode.toUpperCase() == 'LIVE';
    final paused = summary.pauseNewEntries;
    final ageColor = _monitorAgeColor(summary.lastMonitorAgeSeconds);
    final shortModel = summary.activeLlmModel.isNotEmpty
        ? summary.activeLlmModel
        : summary.activeLlmProvider;

    return Container(
      key: const Key('system_health_strip'),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
      decoration: BoxDecoration(
        color: PhantomColors.surface,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(
          color: paused
              ? PhantomColors.warning.withValues(alpha: 0.35)
              : PhantomColors.subtleBorder,
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Container(
                key: const Key('health_mode_badge'),
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                decoration: BoxDecoration(
                  color: (isLive
                          ? PhantomColors.negative
                          : const Color(0xFF3B82F6))
                      .withValues(alpha: isLive ? 0.22 : 0.16),
                  borderRadius: BorderRadius.circular(999),
                  border: Border.all(
                    color: (isLive
                            ? PhantomColors.negative
                            : const Color(0xFF3B82F6))
                        .withValues(alpha: 0.45),
                  ),
                ),
                child: Text(
                  summary.tradingMode.toUpperCase(),
                  style: theme.textTheme.labelSmall?.copyWith(
                    color: isLive
                        ? PhantomColors.negative
                        : const Color(0xFF60A5FA),
                    fontWeight: FontWeight.w800,
                    fontSize: 10.5,
                  ),
                ),
              ),
              const SizedBox(width: 8),
              Flexible(
                child: Text(
                  shortModel,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: theme.textTheme.labelSmall?.copyWith(
                    color: PhantomColors.textSecondary,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
              if (summary.hasRecentFailover) ...[
                const SizedBox(width: 6),
                Container(
                  key: const Key('health_failover_badge'),
                  padding: const EdgeInsets.symmetric(
                    horizontal: 6,
                    vertical: 2,
                  ),
                  decoration: BoxDecoration(
                    color: PhantomColors.warning.withValues(alpha: 0.16),
                    borderRadius: BorderRadius.circular(999),
                    border: Border.all(
                      color: PhantomColors.warning.withValues(alpha: 0.4),
                    ),
                  ),
                  child: Text(
                    'Failover',
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: PhantomColors.warning,
                      fontWeight: FontWeight.w800,
                      fontSize: 10,
                    ),
                  ),
                ),
              ],
              const Spacer(),
              InkWell(
                key: const Key('pause_entries_toggle'),
                onTap: isTogglingPause ? null : onTogglePause,
                borderRadius: BorderRadius.circular(999),
                child: Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 9,
                    vertical: 4,
                  ),
                  decoration: BoxDecoration(
                    color: (paused
                            ? PhantomColors.warning
                            : PhantomColors.positive)
                        .withValues(alpha: 0.15),
                    borderRadius: BorderRadius.circular(999),
                    border: Border.all(
                      color: (paused
                              ? PhantomColors.warning
                              : PhantomColors.positive)
                          .withValues(alpha: 0.4),
                    ),
                  ),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(
                        paused
                            ? Icons.pause_circle_outline_rounded
                            : Icons.play_circle_outline_rounded,
                        size: 13,
                        color: paused
                            ? PhantomColors.warning
                            : PhantomColors.positive,
                      ),
                      const SizedBox(width: 4),
                      Text(
                        paused ? 'Entradas Pausadas' : 'Ativo',
                        style: theme.textTheme.labelSmall?.copyWith(
                          color: paused
                              ? PhantomColors.warning
                              : PhantomColors.positive,
                          fontWeight: FontWeight.w700,
                          fontSize: 10.5,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 5),
          Wrap(
            spacing: 12,
            runSpacing: 2,
            children: [
              Text(
                _formatNextCycle(summary.nextCycleAt, paused),
                style: tabularStyle(
                  theme.textTheme.labelSmall,
                  color: PhantomColors.textSecondary,
                  fontSize: 10.5,
                ),
              ),
              Text(
                _formatMonitorAge(summary.lastMonitorAgeSeconds),
                style: tabularStyle(
                  theme.textTheme.labelSmall,
                  color: ageColor,
                  fontWeight: (summary.lastMonitorAgeSeconds ?? 0) > 150
                      ? FontWeight.w700
                      : FontWeight.w500,
                  fontSize: 10.5,
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}
