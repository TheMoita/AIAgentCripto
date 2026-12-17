import 'package:flutter/material.dart';

import '../core/formatters.dart';
import '../core/theme/phantom_theme.dart';
import '../models/bot_config.dart';
import '../state/app_controller.dart';
import '../widgets/phantom_segmented_control.dart';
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
  late final TextEditingController _whitelistInputController;
  late final TextEditingController _maxOpenPositionsController;
  late final TextEditingController _slCooldownHoursController;
  late final TextEditingController _scannerMaxCandidatesController;

  bool _obscureToken = true;
  String? _connectionFeedback;
  bool _connectionSuccess = false;

  String _executionMode = 'COPILOT';
  String _universeMode = 'WHITELIST';
  List<String> _editingWhitelist = const ['BTC/USDT', 'ETH/USDT', 'SOL/USDT'];
  bool _hasUnsavedBotEdits = false;
  String? _lastSyncedSignature;
  String? _botConfigFeedback;
  bool _botConfigSuccess = false;

  @override
  void initState() {
    super.initState();
    _urlController = TextEditingController(
      text: widget.controller.connection.baseUrl,
    );
    _tokenController = TextEditingController(
      text: widget.controller.connection.apiToken,
    );
    _whitelistInputController = TextEditingController();
    _maxOpenPositionsController = TextEditingController(text: '3');
    _slCooldownHoursController = TextEditingController(text: '8');
    _scannerMaxCandidatesController = TextEditingController(text: '4');
    _syncFromRiskConfig(widget.controller.botConfig?.riskConfig);
  }

  void _syncFromRiskConfig(RiskConfigData? risk) {
    if (risk == null || _hasUnsavedBotEdits) {
      return;
    }
    final sig =
        '${risk.executionMode}|${risk.universeMode}|${risk.pairWhitelist.join(',')}|'
        '${risk.maxOpenPositions}|${risk.slCooldownHours}|${risk.scannerMaxCandidates}';
    if (sig == _lastSyncedSignature) {
      return;
    }
    _lastSyncedSignature = sig;
    _executionMode = risk.executionMode;
    _universeMode = risk.universeMode;
    _editingWhitelist = List<String>.from(risk.pairWhitelist);
    _maxOpenPositionsController.text = risk.maxOpenPositions.toString();
    _slCooldownHoursController.text = risk.slCooldownHours.toString();
    _scannerMaxCandidatesController.text = risk.scannerMaxCandidates.toString();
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
    _whitelistInputController.dispose();
    _maxOpenPositionsController.dispose();
    _slCooldownHoursController.dispose();
    _scannerMaxCandidatesController.dispose();
    super.dispose();
  }

  void _addWhitelistSymbol() {
    var raw = _whitelistInputController.text.trim().toUpperCase();
    if (raw.isEmpty) {
      return;
    }
    if (!raw.contains('/')) {
      raw = '$raw/USDT';
    }
    final parts = raw.split('/');
    if (parts.length != 2 || parts[0].isEmpty || parts[1] != 'USDT') {
      setState(() {
        _botConfigFeedback = 'Usa o formato BASE/USDT (ex.: BNB/USDT).';
        _botConfigSuccess = false;
      });
      return;
    }
    if (!_editingWhitelist.contains(raw)) {
      setState(() {
        _editingWhitelist = [..._editingWhitelist, raw];
        _hasUnsavedBotEdits = true;
        _botConfigFeedback = null;
      });
    }
    _whitelistInputController.clear();
  }

  Future<void> _saveBotConfig() async {
    final maxPos = int.tryParse(_maxOpenPositionsController.text.trim());
    final slCooldown = int.tryParse(_slCooldownHoursController.text.trim());
    final maxCand = int.tryParse(_scannerMaxCandidatesController.text.trim());

    if (maxPos == null || maxPos < 1 || maxPos > 20) {
      setState(() {
        _botConfigFeedback = 'Máx. posições deve estar entre 1 e 20.';
        _botConfigSuccess = false;
      });
      return;
    }
    if (slCooldown == null || slCooldown < 0 || slCooldown > 168) {
      setState(() {
        _botConfigFeedback = 'Cooldown SL (h) deve estar entre 0 e 168.';
        _botConfigSuccess = false;
      });
      return;
    }
    if (maxCand == null || maxCand < 1 || maxCand > 20) {
      setState(() {
        _botConfigFeedback = 'Máx. candidatos scanner deve estar entre 1 e 20.';
        _botConfigSuccess = false;
      });
      return;
    }
    if (_editingWhitelist.isEmpty) {
      setState(() {
        _botConfigFeedback = 'A Whitelist precisa de pelo menos 1 par USDT.';
        _botConfigSuccess = false;
      });
      return;
    }

    final feedback = await widget.controller.updateBotConfig(
      pairWhitelist: _editingWhitelist,
      executionMode: _executionMode,
      universeMode: _universeMode,
      maxOpenPositions: maxPos,
      slCooldownHours: slCooldown,
      scannerMaxCandidates: maxCand,
    );
    if (!mounted) {
      return;
    }
    setState(() {
      if (feedback.success) {
        _hasUnsavedBotEdits = false;
        _lastSyncedSignature = null;
        _syncFromRiskConfig(widget.controller.botConfig?.riskConfig);

        final health = widget.controller.health;
        final updatedRisk = widget.controller.botConfig?.riskConfig;
        if (_connectionFeedback != null &&
            _connectionSuccess &&
            health != null &&
            updatedRisk != null &&
            _connectionFeedback!.startsWith('Ligação OK:')) {
          _connectionFeedback =
              'Ligação OK: ${health.tradingMode} · ${health.marketType} · ${updatedRisk.executionMode}';
        }
      }
      _botConfigFeedback = feedback.message;
      _botConfigSuccess = feedback.success;
    });
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(feedback.message),
        backgroundColor: feedback.success ? null : PhantomColors.negative,
      ),
    );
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
        backgroundColor: feedback.success ? null : PhantomColors.negative,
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
        backgroundColor: feedback.success ? null : PhantomColors.negative,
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
        _syncFromRiskConfig(risk);
        final updateCheck = widget.controller.updateCheck;
        final latestRelease = updateCheck?.latestRelease;
        final hasUpdate = updateCheck?.hasUpdate == true && latestRelease != null;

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
                'Definições',
                style: TextStyle(
                  fontSize: 22,
                  fontWeight: FontWeight.w800,
                  color: PhantomColors.textPrimary,
                ),
              ),
              const SizedBox(height: 14),
              Card(
                margin: EdgeInsets.zero,
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'Ligação ao Backend FastAPI',
                        style: theme.textTheme.titleSmall?.copyWith(
                          fontWeight: FontWeight.w800,
                          color: PhantomColors.textPrimary,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        'A app comunica apenas com a API do backend. Chaves de exchange/LLM nunca são guardadas aqui.',
                        style: theme.textTheme.bodySmall?.copyWith(
                          color: PhantomColors.textSecondary,
                        ),
                      ),
                      const SizedBox(height: 14),
                      TextField(
                        key: const Key('settings_base_url_field'),
                        controller: _urlController,
                        keyboardType: TextInputType.url,
                        decoration: const InputDecoration(
                          labelText: 'Base URL do Backend',
                          hintText: 'http://10.0.2.2:8000',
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
                              color: PhantomColors.textSecondary,
                            ),
                          ),
                        ),
                      ),
                      const SizedBox(height: 14),
                      Row(
                        children: [
                          Expanded(
                            flex: 2,
                            child: OutlinedButton(
                              key: const Key('settings_save_button'),
                              onPressed: _saveOnly,
                              style: OutlinedButton.styleFrom(
                                minimumSize: const Size(0, 44),
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 10,
                                ),
                              ),
                              child: const Text('Guardar', softWrap: false),
                            ),
                          ),
                          const SizedBox(width: 10),
                          Expanded(
                            flex: 3,
                            child: FilledButton.icon(
                              key: const Key('settings_test_button'),
                              onPressed: widget.controller.isTestingConnection
                                  ? null
                                  : _testConnection,
                              style: FilledButton.styleFrom(
                                backgroundColor: PhantomColors.accent,
                                foregroundColor: PhantomColors.background,
                                minimumSize: const Size(0, 44),
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 12,
                                ),
                              ),
                              icon: widget.controller.isTestingConnection
                                  ? const SizedBox(
                                      width: 14,
                                      height: 14,
                                      child: CircularProgressIndicator(
                                        strokeWidth: 2,
                                        color: PhantomColors.background,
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
                        const SizedBox(height: 12),
                        Container(
                          width: double.infinity,
                          padding: const EdgeInsets.all(10),
                          decoration: BoxDecoration(
                            color: (_connectionSuccess
                                    ? PhantomColors.positive
                                    : PhantomColors.negative)
                                .withValues(alpha: 0.12),
                            borderRadius: BorderRadius.circular(12),
                          ),
                          child: Text(
                            _connectionFeedback!,
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: _connectionSuccess
                                  ? PhantomColors.positive
                                  : PhantomColors.negative,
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
                  padding: const EdgeInsets.all(16),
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
                              color: PhantomColors.textPrimary,
                            ),
                          ),
                          StatusBadge(
                            label:
                                widget.controller.installedVersion.displayLabel,
                            color: PhantomColors.accent,
                          ),
                        ],
                      ),
                      const SizedBox(height: 6),
                      Text(
                        'Verifica novas releases APK em GitHub Releases com validação SHA-256 antes de instalar.',
                        style: theme.textTheme.bodySmall?.copyWith(
                          color: PhantomColors.textSecondary,
                        ),
                      ),
                      const SizedBox(height: 12),
                      SizedBox(
                        width: double.infinity,
                        child: OutlinedButton.icon(
                          key: const Key('check_update_button'),
                          onPressed: widget.controller.isCheckingUpdate ||
                                  widget.controller.isDownloadingUpdate
                              ? null
                              : _checkForUpdate,
                          style: OutlinedButton.styleFrom(
                            minimumSize: const Size(0, 44),
                          ),
                          icon: widget.controller.isCheckingUpdate
                              ? const SizedBox(
                                  width: 14,
                                  height: 14,
                                  child: CircularProgressIndicator(
                                    strokeWidth: 2,
                                    color: PhantomColors.accent,
                                  ),
                                )
                              : const Icon(
                                  Icons.system_update_outlined,
                                  size: 18,
                                ),
                          label: const Text(
                            'Procurar Atualização',
                            softWrap: false,
                          ),
                        ),
                      ),
                      if (hasUpdate) ...[
                        const SizedBox(height: 12),
                        Container(
                          width: double.infinity,
                          padding: const EdgeInsets.all(12),
                          decoration: BoxDecoration(
                            color:
                                PhantomColors.positive.withValues(alpha: 0.10),
                            borderRadius: BorderRadius.circular(14),
                            border: Border.all(
                              color:
                                  PhantomColors.positive.withValues(alpha: 0.4),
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
                                    color: PhantomColors.positive,
                                  ),
                                  StatusBadge(
                                    label: latestRelease.apkName,
                                    color: PhantomColors.accent,
                                  ),
                                ],
                              ),
                              if (latestRelease.releaseNotes.isNotEmpty) ...[
                                const SizedBox(height: 8),
                                Text(
                                  latestRelease.releaseNotes,
                                  style: theme.textTheme.bodySmall?.copyWith(
                                    color: PhantomColors.textPrimary,
                                  ),
                                ),
                              ],
                              if (widget.controller.isDownloadingUpdate) ...[
                                const SizedBox(height: 8),
                                LinearProgressIndicator(
                                  value: widget.controller.downloadProgress,
                                  color: PhantomColors.accent,
                                  backgroundColor:
                                      PhantomColors.surfaceElevated,
                                ),
                              ],
                              const SizedBox(height: 10),
                              SizedBox(
                                width: double.infinity,
                                child: FilledButton.icon(
                                  key: const Key('install_update_button'),
                                  onPressed:
                                      widget.controller.isDownloadingUpdate
                                          ? null
                                          : _downloadAndInstallUpdate,
                                  style: FilledButton.styleFrom(
                                    backgroundColor: PhantomColors.accent,
                                    foregroundColor: PhantomColors.background,
                                    minimumSize: const Size(0, 44),
                                  ),
                                  icon: widget.controller.isDownloadingUpdate
                                      ? const SizedBox(
                                          width: 14,
                                          height: 14,
                                          child: CircularProgressIndicator(
                                            strokeWidth: 2,
                                            color: PhantomColors.background,
                                          ),
                                        )
                                      : const Icon(
                                          Icons.download_outlined,
                                          size: 18,
                                        ),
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
                        const SizedBox(height: 10),
                        if (widget.controller.updateCheckFailed)
                          Container(
                            key: const Key('update_check_error_box'),
                            width: double.infinity,
                            padding: const EdgeInsets.all(10),
                            decoration: BoxDecoration(
                              color: PhantomColors.negative.withValues(
                                alpha: 0.12,
                              ),
                              borderRadius: BorderRadius.circular(12),
                              border: Border.all(
                                color: PhantomColors.negative.withValues(
                                  alpha: 0.35,
                                ),
                              ),
                            ),
                            child: Text(
                              widget.controller.updateStatusMessage!,
                              style: theme.textTheme.bodySmall?.copyWith(
                                color: PhantomColors.negative,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          )
                        else
                          Text(
                            widget.controller.updateStatusMessage!,
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: PhantomColors.textSecondary,
                            ),
                          ),
                      ],
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 14),
              if (risk != null) ...[
                Card(
                  margin: EdgeInsets.zero,
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'Modo Autónomo & Scanner',
                          style: theme.textTheme.titleSmall?.copyWith(
                            fontWeight: FontWeight.w800,
                            color: PhantomColors.textPrimary,
                          ),
                        ),
                        const SizedBox(height: 12),
                        Text(
                          'Modo de Execução',
                          style: theme.textTheme.labelMedium?.copyWith(
                            fontWeight: FontWeight.w700,
                            color: PhantomColors.textSecondary,
                          ),
                        ),
                        const SizedBox(height: 6),
                        PhantomSegmentedControl<String>(
                          key: const Key('execution_mode_selector'),
                          backgroundColor: PhantomColors.surfaceElevated,
                          options: const [
                            PhantomSegmentOption(
                              key: Key('exec_mode_copilot'),
                              value: 'COPILOT',
                              label: 'Copiloto',
                            ),
                            PhantomSegmentOption(
                              key: Key('exec_mode_autonomous'),
                              value: 'AUTONOMOUS',
                              label: 'Autónomo',
                            ),
                          ],
                          selectedValue: _executionMode,
                          onChanged: (mode) {
                            setState(() {
                              _executionMode = mode;
                              _hasUnsavedBotEdits = true;
                            });
                          },
                        ),
                        const SizedBox(height: 14),
                        Text(
                          'Universo de Moedas',
                          style: theme.textTheme.labelMedium?.copyWith(
                            fontWeight: FontWeight.w700,
                            color: PhantomColors.textSecondary,
                          ),
                        ),
                        const SizedBox(height: 6),
                        PhantomSegmentedControl<String>(
                          key: const Key('universe_mode_selector'),
                          backgroundColor: PhantomColors.surfaceElevated,
                          options: const [
                            PhantomSegmentOption(
                              key: Key('universe_mode_whitelist'),
                              value: 'WHITELIST',
                              label: 'Whitelist',
                            ),
                            PhantomSegmentOption(
                              key: Key('universe_mode_scanner'),
                              value: 'DYNAMIC_SCANNER',
                              label: 'Scanner',
                            ),
                          ],
                          selectedValue: _universeMode,
                          onChanged: (mode) {
                            setState(() {
                              _universeMode = mode;
                              _hasUnsavedBotEdits = true;
                            });
                          },
                        ),
                        const SizedBox(height: 14),
                        Text(
                          'Whitelist (${_editingWhitelist.length})',
                          style: theme.textTheme.labelMedium?.copyWith(
                            fontWeight: FontWeight.w700,
                            color: PhantomColors.textSecondary,
                          ),
                        ),
                        const SizedBox(height: 8),
                        Wrap(
                          spacing: 6,
                          runSpacing: 6,
                          children: _editingWhitelist.map((pair) {
                            return InputChip(
                              backgroundColor: PhantomColors.surfaceElevated,
                              side: const BorderSide(
                                color: PhantomColors.subtleBorder,
                              ),
                              labelStyle: const TextStyle(
                                color: PhantomColors.textPrimary,
                                fontWeight: FontWeight.w600,
                                fontSize: 12,
                              ),
                              deleteIconColor: PhantomColors.textSecondary,
                              label: Text(pair, softWrap: false),
                              onDeleted: _editingWhitelist.length > 1
                                  ? () {
                                      setState(() {
                                        _editingWhitelist = _editingWhitelist
                                            .where((item) => item != pair)
                                            .toList();
                                        _hasUnsavedBotEdits = true;
                                      });
                                    }
                                  : null,
                            );
                          }).toList(),
                        ),
                        const SizedBox(height: 10),
                        Row(
                          children: [
                            Expanded(
                              child: TextField(
                                key: const Key('whitelist_add_field'),
                                controller: _whitelistInputController,
                                textCapitalization:
                                    TextCapitalization.characters,
                                decoration: const InputDecoration(
                                  labelText: 'Adicionar par (ex.: BNB/USDT)',
                                  isDense: true,
                                ),
                                onSubmitted: (_) => _addWhitelistSymbol(),
                              ),
                            ),
                            const SizedBox(width: 8),
                            FilledButton(
                              key: const Key('whitelist_add_button'),
                              onPressed: _addWhitelistSymbol,
                              style: FilledButton.styleFrom(
                                backgroundColor: PhantomColors.segmentActive,
                                foregroundColor: PhantomColors.accent,
                                minimumSize: const Size(0, 44),
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 14,
                                ),
                              ),
                              child: const Text('Adicionar', softWrap: false),
                            ),
                          ],
                        ),
                        const SizedBox(height: 12),
                        Row(
                          children: [
                            Expanded(
                              child: TextField(
                                key: const Key(
                                  'config_max_open_positions_field',
                                ),
                                controller: _maxOpenPositionsController,
                                keyboardType: TextInputType.number,
                                onChanged: (_) => _hasUnsavedBotEdits = true,
                                decoration: const InputDecoration(
                                  labelText: 'Máx. Posições',
                                  isDense: true,
                                ),
                              ),
                            ),
                            const SizedBox(width: 8),
                            Expanded(
                              child: TextField(
                                key: const Key(
                                  'config_sl_cooldown_hours_field',
                                ),
                                controller: _slCooldownHoursController,
                                keyboardType: TextInputType.number,
                                onChanged: (_) => _hasUnsavedBotEdits = true,
                                decoration: const InputDecoration(
                                  labelText: 'Cooldown SL (h)',
                                  isDense: true,
                                ),
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 10),
                        TextField(
                          key: const Key('config_scanner_max_candidates_field'),
                          controller: _scannerMaxCandidatesController,
                          keyboardType: TextInputType.number,
                          onChanged: (_) => _hasUnsavedBotEdits = true,
                          decoration: const InputDecoration(
                            labelText: 'Máx. candidatos do scanner',
                            isDense: true,
                          ),
                        ),
                        const SizedBox(height: 14),
                        SizedBox(
                          width: double.infinity,
                          child: FilledButton.icon(
                            key: const Key('save_bot_config_button'),
                            onPressed: widget.controller.isSavingBotConfig
                                ? null
                                : _saveBotConfig,
                            style: FilledButton.styleFrom(
                              backgroundColor: PhantomColors.accent,
                              foregroundColor: PhantomColors.background,
                              minimumSize: const Size(0, 46),
                            ),
                            icon: widget.controller.isSavingBotConfig
                                ? const SizedBox(
                                    width: 14,
                                    height: 14,
                                    child: CircularProgressIndicator(
                                      strokeWidth: 2,
                                      color: PhantomColors.background,
                                    ),
                                  )
                                : const Icon(Icons.save_outlined, size: 18),
                            label: const Text(
                              'Guardar Configuração',
                              softWrap: false,
                            ),
                          ),
                        ),
                        if (_botConfigFeedback != null) ...[
                          const SizedBox(height: 10),
                          Text(
                            _botConfigFeedback!,
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: _botConfigSuccess
                                  ? PhantomColors.positive
                                  : PhantomColors.negative,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                        ],
                      ],
                    ),
                  ),
                ),
                const SizedBox(height: 16),
              ],
              Text(
                'Parâmetros de Risco Ativos (Read-Only)',
                style: theme.textTheme.titleSmall?.copyWith(
                  fontWeight: FontWeight.w800,
                  color: PhantomColors.textPrimary,
                ),
              ),
              const SizedBox(height: 10),
              if (risk == null)
                const EmptyStateView(
                  icon: Icons.shield_outlined,
                  title: 'Configuração indisponível',
                  subtitle:
                      'Testa a ligação com token válido para carregar bot_config.',
                )
              else
                Card(
                  margin: EdgeInsets.zero,
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Column(
                      children: [
                        _WhitelistParamRow(pairs: risk.pairWhitelist),
                        const Divider(height: 18),
                        _ParamRow(
                          label: 'Universo / Scanner',
                          value:
                              '${risk.universeMode} (Top ${risk.scannerMaxCandidates})',
                        ),
                        const Divider(height: 18),
                        _ParamRow(
                          label: 'Max Position Size',
                          value: formatPercent(risk.maxPositionSizePct),
                        ),
                        const Divider(height: 18),
                        _ParamRow(
                          label: 'Max Posições Abertas',
                          value: risk.maxOpenPositions.toString(),
                        ),
                        const Divider(height: 18),
                        _ParamRow(
                          label: 'Limites Stop-Loss',
                          value:
                              '${formatPercent(risk.minStopLossPct)} – ${formatPercent(risk.maxStopLossPct)}',
                        ),
                        const Divider(height: 18),
                        _ParamRow(
                          label: 'Min Risk/Reward',
                          value: '${formatDecimal(risk.minRiskRewardRatio)}x',
                        ),
                        const Divider(height: 18),
                        _ParamRow(
                          label: 'Max Drawdown Diário',
                          value: formatPercent(risk.maxDailyDrawdownPct),
                        ),
                        const Divider(height: 18),
                        _ParamRow(
                          label: 'Cooldown (Normal / SL)',
                          value:
                              '${risk.symbolCooldownMinutes} min · ${risk.slCooldownHours} h',
                        ),
                        const Divider(height: 18),
                        _ParamRow(
                          label: 'Confiança Mínima',
                          value: formatPercent(risk.minConfidence),
                        ),
                        const Divider(height: 18),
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
          ),
        );
      },
    );
  }
}

class _WhitelistParamRow extends StatelessWidget {
  const _WhitelistParamRow({required this.pairs});

  final List<String> pairs;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(
          padding: const EdgeInsets.only(top: 3),
          child: Text(
            'Whitelist',
            style: theme.textTheme.bodySmall?.copyWith(
              color: PhantomColors.textSecondary,
            ),
          ),
        ),
        const SizedBox(width: 12),
        Expanded(
          child: Wrap(
            alignment: WrapAlignment.end,
            spacing: 6,
            runSpacing: 6,
            children: pairs
                .map(
                  (pair) => Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 8,
                      vertical: 3,
                    ),
                    decoration: BoxDecoration(
                      color: PhantomColors.surfaceElevated,
                      borderRadius: BorderRadius.circular(8),
                    ),
                    child: Text(
                      pair,
                      softWrap: false,
                      maxLines: 1,
                      style: tabularStyle(
                        theme.textTheme.bodySmall,
                        fontSize: 11.5,
                        fontWeight: FontWeight.w700,
                        color: PhantomColors.textPrimary,
                      ),
                    ),
                  ),
                )
                .toList(),
          ),
        ),
      ],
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
          flex: 6,
          child: Text(
            label,
            style: theme.textTheme.bodySmall?.copyWith(
              color: PhantomColors.textSecondary,
            ),
          ),
        ),
        const SizedBox(width: 8),
        Expanded(
          flex: 5,
          child: Text(
            value,
            textAlign: TextAlign.right,
            style: tabularStyle(
              theme.textTheme.bodySmall,
              fontWeight: FontWeight.w700,
              color: PhantomColors.textPrimary,
            ),
          ),
        ),
      ],
    );
  }
}
