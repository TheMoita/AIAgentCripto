import 'package:flutter/material.dart';

import '../core/formatters.dart';
import '../state/app_controller.dart';
import '../widgets/metric_card.dart';
import '../widgets/state_views.dart';
import '../widgets/status_badge.dart';

class DashboardScreen extends StatelessWidget {
  const DashboardScreen({
    super.key,
    required this.controller,
    required this.onOpenSettings,
  });

  final AppController controller;
  final VoidCallback onOpenSettings;

  Future<void> _confirmKillSwitch(
    BuildContext context, {
    required bool targetEnabled,
  }) async {
    final reasonController = TextEditingController();
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) {
        return AlertDialog(
          title: Text(
            targetEnabled
                ? 'Ativar Kill Switch?'
                : 'Desativar Kill Switch?',
          ),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                targetEnabled
                    ? 'Isto bloqueia imediatamente todas as novas ordens de compra (BUY). Posições abertas ainda podem ser fechadas manualmente.'
                    : 'Isto volta a permitir novas ordens de compra validadas pelo motor de risco.',
              ),
              const SizedBox(height: 12),
              TextField(
                controller: reasonController,
                decoration: const InputDecoration(
                  labelText: 'Motivo (opcional)',
                  border: OutlineInputBorder(),
                  isDense: true,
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
              style: FilledButton.styleFrom(
                backgroundColor: targetEnabled
                    ? const Color(0xFFDC2626)
                    : const Color(0xFF16A34A),
                foregroundColor: Colors.white,
              ),
              onPressed: () => Navigator.of(dialogContext).pop(true),
              child: Text(targetEnabled ? 'Ativar' : 'Desativar'),
            ),
          ],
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
        backgroundColor: feedback.success ? null : const Color(0xFFDC2626),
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
        backgroundColor: feedback.success ? null : const Color(0xFFDC2626),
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
        backgroundColor: feedback.success ? null : const Color(0xFFDC2626),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: controller,
      builder: (context, _) {
        if (controller.isInitializing && controller.portfolio == null) {
          return const LoadingView(message: 'A ligar ao backend...');
        }

        final theme = Theme.of(context);
        final health = controller.health;
        final config = controller.botConfig;
        final balance = controller.portfolio?.balance;
        final killSwitchActive =
            config?.killSwitch ?? health?.killSwitch ?? false;
        final tradingMode =
            config?.tradingMode ?? health?.tradingMode ?? 'PAPER';
        final executionMode =
            config?.riskConfig.executionMode ??
            health?.executionMode ??
            'COPILOT';
        final universeMode =
            config?.riskConfig.universeMode ??
            health?.universeMode ??
            'WHITELIST';
        final unrealizedRaw = balance?.unrealizedPnlQuote;
        final unrealizedColor = isNegativeDecimal(unrealizedRaw)
            ? const Color(0xFFDC2626)
            : isPositiveDecimal(unrealizedRaw)
                ? const Color(0xFF16A34A)
                : null;

        return RefreshIndicator(
          onRefresh: controller.refreshAll,
          child: ListView(
            padding: const EdgeInsets.all(16),
            children: [
              if (controller.updateCheck?.hasUpdate == true &&
                  controller.updateCheck?.latestRelease != null) ...[
                Card(
                  margin: EdgeInsets.zero,
                  color: const Color(0xFF16A34A).withValues(alpha: 0.12),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(12),
                    side: BorderSide(
                      color: const Color(0xFF16A34A).withValues(alpha: 0.5),
                    ),
                  ),
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Row(
                      children: [
                        const Icon(
                          Icons.system_update_outlined,
                          color: Color(0xFF16A34A),
                        ),
                        const SizedBox(width: 10),
                        Expanded(
                          child: Text(
                            'Atualização ${controller.updateCheck!.latestRelease!.tagName} disponível.',
                            style: theme.textTheme.bodySmall?.copyWith(
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                        ),
                        const SizedBox(width: 8),
                        TextButton(
                          onPressed: onOpenSettings,
                          child: const Text('Atualizar', softWrap: false),
                        ),
                      ],
                    ),
                  ),
                ),
                const SizedBox(height: 12),
              ],
              if (!controller.isConfigured) ...[
                EmptyStateView(
                  icon: Icons.vpn_key_outlined,
                  title: 'API Token não configurado',
                  subtitle:
                      'Configura a Base URL (${controller.connection.baseUrl}) e o Bearer Token nas Definições.',
                ),
                const SizedBox(height: 12),
                FilledButton.icon(
                  onPressed: onOpenSettings,
                  icon: const Icon(Icons.settings),
                  label: const Text('Abrir Definições'),
                ),
                const SizedBox(height: 16),
              ] else if (controller.errorMessage != null) ...[
                ErrorRetryView(
                  message: controller.errorMessage!,
                  onRetry: controller.refreshAll,
                  onOpenSettings: controller.isAuthError ? onOpenSettings : null,
                ),
                const SizedBox(height: 16),
              ],

              // Connection & Mode Status Card
              Card(
                margin: EdgeInsets.zero,
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Icon(
                            health?.isHealthy == true
                                ? Icons.cloud_done_outlined
                                : Icons.cloud_off_outlined,
                            size: 18,
                            color: health?.isHealthy == true
                                ? const Color(0xFF16A34A)
                                : theme.colorScheme.onSurfaceVariant,
                          ),
                          const SizedBox(width: 8),
                          Expanded(
                            child: Text(
                              health?.isHealthy == true
                                  ? 'Backend ligado (${health!.exchangeId.toUpperCase()})'
                                  : 'Estado do Backend',
                              style: theme.textTheme.titleSmall?.copyWith(
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 10),
                      Wrap(
                        spacing: 6,
                        runSpacing: 6,
                        children: [
                          StatusBadge(
                            label: tradingMode,
                            color: tradingMode == 'PAPER'
                                ? const Color(0xFF2563EB)
                                : const Color(0xFFD97706),
                          ),
                          StatusBadge(
                            label: config?.marketType ??
                                health?.marketType ??
                                'SPOT',
                            color: const Color(0xFF0D9488),
                          ),
                          StatusBadge(
                            label: executionMode,
                            color: executionMode == 'AUTONOMOUS'
                                ? const Color(0xFFEA580C)
                                : const Color(0xFF7C3AED),
                          ),
                          StatusBadge(
                            label: universeMode == 'DYNAMIC_SCANNER'
                                ? 'SCANNER'
                                : 'WHITELIST',
                            color: const Color(0xFF0284C7),
                          ),
                          StatusBadge(
                            label: killSwitchActive
                                ? 'KILL SWITCH ON'
                                : 'KILL SWITCH OFF',
                            color: killSwitchActive
                                ? const Color(0xFFDC2626)
                                : const Color(0xFF16A34A),
                            icon: killSwitchActive
                                ? Icons.gpp_bad_outlined
                                : Icons.verified_user_outlined,
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 12),

              // 2x2 Portfolio Metrics
              Row(
                children: [
                  Expanded(
                    child: MetricCard(
                      label: 'Equity Total',
                      value: formatUsdt(balance?.totalEquityQuote),
                      subtitle:
                          'Inicial: ${formatUsdt(balance?.initialBalanceQuote)}',
                    ),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: MetricCard(
                      label: 'Saldo Livre USDT',
                      value: formatUsdt(balance?.availableQuoteBalance),
                      subtitle:
                          'Alocado: ${formatUsdt(balance?.allocatedQuoteValue)}',
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 10),
              Row(
                children: [
                  Expanded(
                    child: MetricCard(
                      label: 'PnL Não Realizado',
                      value: formatSignedUsdt(unrealizedRaw),
                      valueColor: unrealizedColor,
                      subtitle:
                          'Realizado: ${formatSignedUsdt(balance?.realizedPnlQuote)}',
                    ),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: MetricCard(
                      label: 'Drawdown Diário',
                      value: formatPercent(balance?.dailyDrawdownPct),
                      valueColor: isPositiveDecimal(balance?.dailyDrawdownPct)
                          ? const Color(0xFFD97706)
                          : null,
                      subtitle:
                          'Limite: ${formatPercent(config?.riskConfig.maxDailyDrawdownPct)}',
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 14),

              // Prominent Kill Switch Card
              Card(
                margin: EdgeInsets.zero,
                color: killSwitchActive
                    ? const Color(0xFFDC2626).withValues(alpha: 0.10)
                    : null,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(12),
                  side: BorderSide(
                    color: killSwitchActive
                        ? const Color(0xFFDC2626)
                        : theme.colorScheme.outlineVariant,
                    width: killSwitchActive ? 1.5 : 1,
                  ),
                ),
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Icon(
                            Icons.power_settings_new,
                            color: killSwitchActive
                                ? const Color(0xFFDC2626)
                                : theme.colorScheme.primary,
                          ),
                          const SizedBox(width: 8),
                          Expanded(
                            child: Text(
                              'Kill Switch de Emergência',
                              style: theme.textTheme.titleSmall?.copyWith(
                                fontWeight: FontWeight.w800,
                              ),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 6),
                      Text(
                        killSwitchActive
                            ? 'Ativo${config?.killSwitchReason != null ? ': ${config!.killSwitchReason}' : '.'}'
                            : 'Desativado — o motor de risco permite sinais dentro dos limites.',
                        style: theme.textTheme.bodySmall,
                      ),
                      const SizedBox(height: 10),
                      SizedBox(
                        width: double.infinity,
                        child: FilledButton.icon(
                          key: const Key('kill_switch_action_button'),
                          onPressed: !controller.isConfigured ||
                                  controller.isTogglingKillSwitch
                              ? null
                              : () => _confirmKillSwitch(
                                    context,
                                    targetEnabled: !killSwitchActive,
                                  ),
                          style: FilledButton.styleFrom(
                            backgroundColor: killSwitchActive
                                ? const Color(0xFF16A34A)
                                : const Color(0xFFDC2626),
                            foregroundColor: Colors.white,
                            minimumSize: const Size(0, 44),
                          ),
                          icon: controller.isTogglingKillSwitch
                              ? const SizedBox(
                                  width: 16,
                                  height: 16,
                                  child: CircularProgressIndicator(
                                    strokeWidth: 2,
                                    color: Colors.white,
                                  ),
                                )
                              : Icon(
                                  killSwitchActive
                                      ? Icons.play_arrow
                                      : Icons.stop_circle_outlined,
                                ),
                          label: Text(
                            killSwitchActive
                                ? 'Desativar Kill Switch'
                                : 'Ativar Kill Switch',
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 14),

              // Local Controlled Actions
              Card(
                margin: EdgeInsets.zero,
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'Controlo Manual (Paper)',
                        style: theme.textTheme.titleSmall?.copyWith(
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        'Executa manualmente o monitor SL/TP ou um ciclo de análise AI.',
                        style: theme.textTheme.bodySmall?.copyWith(
                          color: theme.colorScheme.onSurfaceVariant,
                        ),
                      ),
                      const SizedBox(height: 10),
                      if (controller.isCycleRunning) ...[
                        Container(
                          key: const Key('cycle_running_indicator'),
                          padding: const EdgeInsets.symmetric(
                            horizontal: 10,
                            vertical: 8,
                          ),
                          decoration: BoxDecoration(
                            color: theme.colorScheme.primaryContainer
                                .withValues(alpha: 0.45),
                            borderRadius: BorderRadius.circular(8),
                          ),
                          child: Row(
                            children: [
                              const SizedBox(
                                width: 14,
                                height: 14,
                                child: CircularProgressIndicator(strokeWidth: 2),
                              ),
                              const SizedBox(width: 8),
                              Expanded(
                                child: Text(
                                  'Análise AI em curso em segundo plano...',
                                  style: theme.textTheme.bodySmall?.copyWith(
                                    fontWeight: FontWeight.w600,
                                  ),
                                ),
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(height: 10),
                      ],
                      Row(
                        children: [
                          Expanded(
                            child: OutlinedButton.icon(
                              key: const Key('run_monitor_button'),
                              onPressed: !controller.isConfigured ||
                                      controller.isRunningMonitor
                                  ? null
                                  : () => _runMonitor(context),
                              style: OutlinedButton.styleFrom(
                                minimumSize: const Size(0, 42),
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 10,
                                ),
                              ),
                              icon: controller.isRunningMonitor
                                  ? const SizedBox(
                                      width: 14,
                                      height: 14,
                                      child: CircularProgressIndicator(
                                        strokeWidth: 2,
                                      ),
                                    )
                                  : const Icon(Icons.monitor_heart_outlined,
                                      size: 18),
                              label: const Text(
                                'Monitor',
                                softWrap: false,
                              ),
                            ),
                          ),
                          const SizedBox(width: 8),
                          Expanded(
                            child: FilledButton.tonalIcon(
                              key: const Key('run_agent_cycle_button'),
                              onPressed: !controller.isConfigured ||
                                      controller.isRunningAgentCycle ||
                                      controller.isCycleRunning
                                  ? null
                                  : () => _runAgentCycle(context),
                              style: FilledButton.styleFrom(
                                minimumSize: const Size(0, 42),
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 10,
                                ),
                              ),
                              icon: controller.isRunningAgentCycle ||
                                      controller.isCycleRunning
                                  ? const SizedBox(
                                      width: 14,
                                      height: 14,
                                      child: CircularProgressIndicator(
                                        strokeWidth: 2,
                                      ),
                                    )
                                  : const Icon(Icons.smart_toy_outlined,
                                      size: 18),
                              label: const Text(
                                'Ciclo AI',
                                softWrap: false,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
              ),
            ],
          ),
        );
      },
    );
  }
}
