import 'package:flutter/material.dart';

import '../core/formatters.dart';
import '../state/app_controller.dart';
import '../widgets/state_views.dart';
import '../widgets/status_badge.dart';

class SettingsScreen extends StatefulWidget {
  const SettingsScreen({super.key, required this.controller});

  final AppController controller;

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  late final TextEditingController _urlController;
  late final TextEditingController _tokenController;
  bool _obscureToken = true;
  String? _connectionFeedback;
  bool _connectionSuccess = false;

  @override
  void initState() {
    super.initState();
    _urlController = TextEditingController(
      text: widget.controller.connection.baseUrl,
    );
    _tokenController = TextEditingController(
      text: widget.controller.connection.apiToken,
    );
  }

  @override
  void didUpdateWidget(covariant SettingsScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (_urlController.text.isEmpty &&
        widget.controller.connection.baseUrl.isNotEmpty) {
      _urlController.text = widget.controller.connection.baseUrl;
    }
    if (_tokenController.text.isEmpty &&
        widget.controller.connection.apiToken.isNotEmpty) {
      _tokenController.text = widget.controller.connection.apiToken;
    }
  }

  @override
  void dispose() {
    _urlController.dispose();
    _tokenController.dispose();
    super.dispose();
  }

  Future<void> _saveOnly() async {
    final feedback = await widget.controller.saveConnection(
      baseUrl: _urlController.text,
      apiToken: _tokenController.text,
    );
    if (!mounted) {
      return;
    }
    setState(() {
      _connectionFeedback = feedback.message;
      _connectionSuccess = feedback.success;
    });
  }

  Future<void> _testConnection() async {
    final feedback = await widget.controller.testConnection(
      baseUrl: _urlController.text,
      apiToken: _tokenController.text,
    );
    if (!mounted) {
      return;
    }
    setState(() {
      _connectionFeedback = feedback.message;
      _connectionSuccess = feedback.success;
    });
  }

  Future<void> _checkForUpdate() async {
    final feedback = await widget.controller.checkForAppUpdate();
    if (!mounted) {
      return;
    }
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(feedback.message),
        backgroundColor: feedback.success ? null : const Color(0xFFDC2626),
      ),
    );
  }

  Future<void> _downloadAndInstallUpdate() async {
    final feedback = await widget.controller.downloadAndInstallUpdate();
    if (!mounted) {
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
      listenable: widget.controller,
      builder: (context, _) {
        final theme = Theme.of(context);
        final risk = widget.controller.botConfig?.riskConfig;
        final updateCheck = widget.controller.updateCheck;
        final latestRelease = updateCheck?.latestRelease;
        final hasUpdate = updateCheck?.hasUpdate == true && latestRelease != null;

        return ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Card(
              margin: EdgeInsets.zero,
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Ligação ao Backend FastAPI',
                      style: theme.textTheme.titleSmall?.copyWith(
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      'A app comunica apenas com a API do backend. Chaves de exchange/LLM nunca são guardadas aqui.',
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: theme.colorScheme.onSurfaceVariant,
                      ),
                    ),
                    const SizedBox(height: 12),
                    TextField(
                      key: const Key('settings_base_url_field'),
                      controller: _urlController,
                      keyboardType: TextInputType.url,
                      decoration: const InputDecoration(
                        labelText: 'Base URL do Backend',
                        hintText: 'http://10.0.2.2:8000',
                        border: OutlineInputBorder(),
                        isDense: true,
                      ),
                    ),
                    const SizedBox(height: 12),
                    TextField(
                      key: const Key('settings_api_token_field'),
                      controller: _tokenController,
                      obscureText: _obscureToken,
                      decoration: InputDecoration(
                        labelText: 'API Bearer Token',
                        border: const OutlineInputBorder(),
                        isDense: true,
                        suffixIcon: IconButton(
                          onPressed: () {
                            setState(() {
                              _obscureToken = !_obscureToken;
                            });
                          },
                          icon: Icon(
                            _obscureToken
                                ? Icons.visibility_outlined
                                : Icons.visibility_off_outlined,
                          ),
                        ),
                      ),
                    ),
                    const SizedBox(height: 12),
                    Row(
                      children: [
                        Expanded(
                          flex: 2,
                          child: OutlinedButton(
                            key: const Key('settings_save_button'),
                            onPressed: _saveOnly,
                            style: OutlinedButton.styleFrom(
                              minimumSize: const Size(0, 42),
                              padding: const EdgeInsets.symmetric(horizontal: 10),
                            ),
                            child: const Text('Guardar', softWrap: false),
                          ),
                        ),
                        const SizedBox(width: 8),
                        Expanded(
                          flex: 3,
                          child: FilledButton.icon(
                            key: const Key('settings_test_button'),
                            onPressed: widget.controller.isTestingConnection
                                ? null
                                : _testConnection,
                            style: FilledButton.styleFrom(
                              minimumSize: const Size(0, 42),
                              padding: const EdgeInsets.symmetric(horizontal: 12),
                            ),
                            icon: widget.controller.isTestingConnection
                                ? const SizedBox(
                                    width: 14,
                                    height: 14,
                                    child: CircularProgressIndicator(
                                      strokeWidth: 2,
                                      color: Colors.white,
                                    ),
                                  )
                                : const Icon(Icons.wifi_tethering, size: 18),
                            label: const Text(
                              'Testar Ligação',
                              softWrap: false,
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                        ),
                      ],
                    ),
                    if (_connectionFeedback != null) ...[
                      const SizedBox(height: 10),
                      Container(
                        width: double.infinity,
                        padding: const EdgeInsets.all(10),
                        decoration: BoxDecoration(
                          color: (_connectionSuccess
                                  ? const Color(0xFF16A34A)
                                  : const Color(0xFFDC2626))
                              .withValues(alpha: 0.10),
                          borderRadius: BorderRadius.circular(8),
                        ),
                        child: Text(
                          _connectionFeedback!,
                          style: theme.textTheme.bodySmall?.copyWith(
                            color: _connectionSuccess
                                ? const Color(0xFF16A34A)
                                : const Color(0xFFDC2626),
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ),
                    ],
                  ],
                ),
              ),
            ),
            const SizedBox(height: 14),
            Card(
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
                        Text(
                          'Atualização da App (GitHub)',
                          style: theme.textTheme.titleSmall?.copyWith(
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                        StatusBadge(
                          label: widget.controller.installedVersion.displayLabel,
                          color: theme.colorScheme.primary,
                        ),
                      ],
                    ),
                    const SizedBox(height: 6),
                    Text(
                      'Verifica novas releases APK em GitHub Releases com validação SHA-256 antes de instalar.',
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: theme.colorScheme.onSurfaceVariant,
                      ),
                    ),
                    const SizedBox(height: 10),
                    SizedBox(
                      width: double.infinity,
                      child: OutlinedButton.icon(
                        key: const Key('check_update_button'),
                        onPressed: widget.controller.isCheckingUpdate ||
                                widget.controller.isDownloadingUpdate
                            ? null
                            : _checkForUpdate,
                        style: OutlinedButton.styleFrom(
                          minimumSize: const Size(0, 42),
                        ),
                        icon: widget.controller.isCheckingUpdate
                            ? const SizedBox(
                                width: 14,
                                height: 14,
                                child: CircularProgressIndicator(strokeWidth: 2),
                              )
                            : const Icon(Icons.system_update_outlined, size: 18),
                        label: const Text(
                          'Procurar Atualização',
                          softWrap: false,
                        ),
                      ),
                    ),
                    if (hasUpdate) ...[
                      const SizedBox(height: 10),
                      Container(
                        width: double.infinity,
                        padding: const EdgeInsets.all(10),
                        decoration: BoxDecoration(
                          color: const Color(0xFF16A34A).withValues(alpha: 0.10),
                          borderRadius: BorderRadius.circular(8),
                          border: Border.all(
                            color: const Color(0xFF16A34A).withValues(alpha: 0.4),
                          ),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Wrap(
                              spacing: 6,
                              runSpacing: 6,
                              children: [
                                StatusBadge(
                                  label: 'Nova versão ${latestRelease.tagName}',
                                  color: const Color(0xFF16A34A),
                                ),
                                StatusBadge(
                                  label: latestRelease.apkName,
                                  color: theme.colorScheme.secondary,
                                ),
                              ],
                            ),
                            if (latestRelease.releaseNotes.isNotEmpty) ...[
                              const SizedBox(height: 6),
                              Text(
                                latestRelease.releaseNotes,
                                style: theme.textTheme.bodySmall,
                              ),
                            ],
                            if (widget.controller.isDownloadingUpdate) ...[
                              const SizedBox(height: 8),
                              LinearProgressIndicator(
                                value: widget.controller.downloadProgress,
                              ),
                            ],
                            const SizedBox(height: 8),
                            SizedBox(
                              width: double.infinity,
                              child: FilledButton.icon(
                                key: const Key('install_update_button'),
                                onPressed: widget.controller.isDownloadingUpdate
                                    ? null
                                    : _downloadAndInstallUpdate,
                                style: FilledButton.styleFrom(
                                  backgroundColor: const Color(0xFF16A34A),
                                  foregroundColor: Colors.white,
                                  minimumSize: const Size(0, 42),
                                ),
                                icon: widget.controller.isDownloadingUpdate
                                    ? const SizedBox(
                                        width: 14,
                                        height: 14,
                                        child: CircularProgressIndicator(
                                          strokeWidth: 2,
                                          color: Colors.white,
                                        ),
                                      )
                                    : const Icon(Icons.download_outlined, size: 18),
                                label: const Text(
                                  'Transferir e Instalar APK',
                                  softWrap: false,
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                    if (widget.controller.updateStatusMessage != null) ...[
                      const SizedBox(height: 8),
                      Text(
                        widget.controller.updateStatusMessage!,
                        style: theme.textTheme.bodySmall?.copyWith(
                          color: theme.colorScheme.onSurfaceVariant,
                        ),
                      ),
                    ],
                  ],
                ),
              ),
            ),
            const SizedBox(height: 14),
            Text(
              'Parâmetros de Risco Ativos (Read-Only)',
              style: theme.textTheme.titleSmall?.copyWith(
                fontWeight: FontWeight.w800,
              ),
            ),
            const SizedBox(height: 8),
            if (risk == null)
              const EmptyStateView(
                icon: Icons.shield_outlined,
                title: 'Configuração indisponível',
                subtitle: 'Testa a ligação com token válido para carregar bot_config.',
              )
            else
              Card(
                margin: EdgeInsets.zero,
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    children: [
                      _ParamRow(
                        label: 'Whitelist',
                        value: risk.pairWhitelist.join(', '),
                      ),
                      const Divider(height: 16),
                      _ParamRow(
                        label: 'Max Position Size',
                        value: formatPercent(risk.maxPositionSizePct),
                      ),
                      const Divider(height: 16),
                      _ParamRow(
                        label: 'Max Posições Abertas',
                        value: risk.maxOpenPositions.toString(),
                      ),
                      const Divider(height: 16),
                      _ParamRow(
                        label: 'Limites Stop-Loss',
                        value:
                            '${formatPercent(risk.minStopLossPct)} – ${formatPercent(risk.maxStopLossPct)}',
                      ),
                      const Divider(height: 16),
                      _ParamRow(
                        label: 'Min Risk/Reward',
                        value: '${formatDecimal(risk.minRiskRewardRatio)}x',
                      ),
                      const Divider(height: 16),
                      _ParamRow(
                        label: 'Max Drawdown Diário',
                        value: formatPercent(risk.maxDailyDrawdownPct),
                      ),
                      const Divider(height: 16),
                      _ParamRow(
                        label: 'Cooldown por Par',
                        value: '${risk.symbolCooldownMinutes} min',
                      ),
                      const Divider(height: 16),
                      _ParamRow(
                        label: 'Confiança Mínima',
                        value: formatPercent(risk.minConfidence),
                      ),
                      const Divider(height: 16),
                      _ParamRow(
                        label: 'Modo Execução / TTL',
                        value:
                            '${risk.executionMode} · ${risk.signalTtlMinutes} min',
                      ),
                    ],
                  ),
                ),
              ),
          ],
        );
      },
    );
  }
}

class _ParamRow extends StatelessWidget {
  const _ParamRow({required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Expanded(
          flex: 5,
          child: Text(
            label,
            style: theme.textTheme.bodySmall?.copyWith(
              color: theme.colorScheme.onSurfaceVariant,
            ),
          ),
        ),
        const SizedBox(width: 8),
        Expanded(
          flex: 6,
          child: Text(
            value,
            textAlign: TextAlign.right,
            style: theme.textTheme.bodySmall?.copyWith(
              fontWeight: FontWeight.w700,
            ),
          ),
        ),
      ],
    );
  }
}
