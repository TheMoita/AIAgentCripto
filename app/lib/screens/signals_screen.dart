import 'package:flutter/material.dart';

import '../core/theme/phantom_theme.dart';
import '../models/signal_item.dart';
import '../state/app_controller.dart';
import '../widgets/signal_card.dart';
import '../widgets/state_views.dart';
import '../widgets/status_badge.dart';

class SignalsScreen extends StatelessWidget {
  const SignalsScreen({
    super.key,
    required this.controller,
    required this.onOpenSettings,
  });

  final AppController controller;
  final VoidCallback onOpenSettings;

  Future<void> _confirmApprove(BuildContext context, SignalItem signal) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: Text('Aprovar ${signal.action} ${signal.symbol}?'),
        content: const Text(
          'O backend vai revalidar TTL, price drift, kill switch e regras de risco antes de executar no broker.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('Cancelar'),
          ),
          FilledButton(
            style: FilledButton.styleFrom(
              backgroundColor: PhantomColors.positive,
              foregroundColor: PhantomColors.background,
            ),
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text('Confirmar'),
          ),
        ],
      ),
    );

    if (confirmed != true || !context.mounted) {
      return;
    }

    final feedback = await controller.approveSignal(signal.id);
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

  Future<void> _confirmReject(BuildContext context, SignalItem signal) async {
    final reasonController = TextEditingController();
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: Text('Rejeitar ${signal.action} ${signal.symbol}?'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Text('O sinal será marcado como REJECTED_BY_USER.'),
            const SizedBox(height: 12),
            TextField(
              controller: reasonController,
              decoration: const InputDecoration(
                labelText: 'Motivo (opcional)',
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
              backgroundColor: PhantomColors.negative,
              foregroundColor: Colors.white,
            ),
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text('Rejeitar'),
          ),
        ],
      ),
    );

    final reason = reasonController.text.trim();
    reasonController.dispose();

    if (confirmed != true || !context.mounted) {
      return;
    }

    final feedback = await controller.rejectSignal(
      signal.id,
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
                  'Sinais',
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

        final theme = Theme.of(context);
        final pending = controller.pendingSignals;
        final history = controller.historySignals;
        final executionMode =
            controller.botConfig?.riskConfig.executionMode ??
            controller.health?.executionMode ??
            'COPILOT';
        final isAutonomous = executionMode == 'AUTONOMOUS';
        final showPendingSection = !isAutonomous || pending.isNotEmpty;

        return SafeArea(
          bottom: false,
          child: RefreshIndicator(
            color: PhantomColors.accent,
            backgroundColor: PhantomColors.surfaceElevated,
            onRefresh: controller.refreshSignals,
            child: ListView(
              physics: const AlwaysScrollableScrollPhysics(),
              padding: const EdgeInsets.fromLTRB(
                16,
                12,
                16,
                kFloatingNavBottomPadding,
              ),
              children: [
                Row(
                  children: [
                    const Expanded(
                      child: Text(
                        'Sinais',
                        style: TextStyle(
                          fontSize: 22,
                          fontWeight: FontWeight.w800,
                          color: PhantomColors.textPrimary,
                        ),
                      ),
                    ),
                    StatusBadge(
                      label: isAutonomous ? 'AUTÓNOMO' : 'COPILOTO',
                      color: isAutonomous
                          ? PhantomColors.warning
                          : PhantomColors.accent,
                    ),
                  ],
                ),
                const SizedBox(height: 6),
                Text(
                  isAutonomous
                      ? 'Modo Autónomo: sinais válidos executam diretamente no PaperBroker.'
                      : 'Modo Copiloto: aprova ou rejeita propostas antes da execução.',
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: PhantomColors.textSecondary,
                  ),
                ),
                const SizedBox(height: 14),
                if (controller.errorMessage != null) ...[
                  ErrorRetryView(
                    message: controller.errorMessage!,
                    onRetry: controller.refreshSignals,
                    onOpenSettings:
                        controller.isAuthError ? onOpenSettings : null,
                  ),
                  const SizedBox(height: 14),
                ],
                if (showPendingSection) ...[
                  Row(
                    children: [
                      const Icon(
                        Icons.pending_actions_rounded,
                        size: 18,
                        color: PhantomColors.warning,
                      ),
                      const SizedBox(width: 6),
                      Expanded(
                        child: Text(
                          'Pendentes de Aprovação (${pending.length})',
                          style: theme.textTheme.titleSmall?.copyWith(
                            fontWeight: FontWeight.w800,
                            color: PhantomColors.textPrimary,
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 10),
                  if (pending.isEmpty)
                    const EmptyStateView(
                      icon: Icons.inbox_outlined,
                      title: 'Sem sinais pendentes',
                      subtitle:
                          'Novas propostas geradas pelo agente em modo COPILOT aparecem aqui.',
                    )
                  else
                    ...pending.map(
                      (signal) => Padding(
                        padding: const EdgeInsets.only(bottom: 12),
                        child: PendingSignalCard(
                          signal: signal,
                          isProcessing: controller.processingSignalId == signal.id,
                          onApprove: () => _confirmApprove(context, signal),
                          onReject: () => _confirmReject(context, signal),
                        ),
                      ),
                    ),
                  const SizedBox(height: 18),
                ],
                Text(
                  'Histórico de Sinais',
                  style: theme.textTheme.titleSmall?.copyWith(
                    fontWeight: FontWeight.w800,
                    color: PhantomColors.textPrimary,
                  ),
                ),
                const SizedBox(height: 10),
                SingleChildScrollView(
                  key: const Key('signal_filters_scroll'),
                  scrollDirection: Axis.horizontal,
                  child: Row(
                    children: [
                      for (var i = 0; i < SignalHistoryFilter.values.length; i++) ...[
                        if (i > 0) const SizedBox(width: 8),
                        _FilterPill(
                          label: SignalHistoryFilter.values[i].label,
                          selected:
                              controller.signalFilter ==
                              SignalHistoryFilter.values[i],
                          onTap: () => controller.setSignalFilter(
                            SignalHistoryFilter.values[i],
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
                const SizedBox(height: 12),
                if (history.isEmpty)
                  const EmptyStateView(
                    icon: Icons.history_rounded,
                    title: 'Sem histórico para este filtro',
                    subtitle: 'Tenta outro filtro ou corre um ciclo de análise.',
                  )
                else
                  ...history.map(
                    (signal) => Padding(
                      padding: const EdgeInsets.only(bottom: 10),
                      child: HistorySignalCard(signal: signal),
                    ),
                  ),
              ],
            ),
          ),
        );
      },
    );
  }
}

class _FilterPill extends StatelessWidget {
  const _FilterPill({
    required this.label,
    required this.selected,
    required this.onTap,
  });

  final String label;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      onTap: onTap,
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 180),
        curve: Curves.easeOutCubic,
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
        decoration: BoxDecoration(
          color: selected
              ? PhantomColors.accent.withValues(alpha: 0.20)
              : PhantomColors.surfaceElevated,
          borderRadius: BorderRadius.circular(999),
          border: Border.all(
            color: selected
                ? PhantomColors.accent.withValues(alpha: 0.55)
                : PhantomColors.subtleBorder,
          ),
        ),
        child: Text(
          label,
          softWrap: false,
          style: TextStyle(
            fontSize: 12.5,
            fontWeight: selected ? FontWeight.w700 : FontWeight.w500,
            color: selected
                ? PhantomColors.accent
                : PhantomColors.textSecondary,
          ),
        ),
      ),
    );
  }
}
