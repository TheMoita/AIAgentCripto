import 'dart:async';

import 'package:flutter/foundation.dart';

import '../core/formatters.dart';
import '../core/network/api_exceptions.dart';
import '../models/models.dart';
import '../services/app_update_service.dart';
import '../services/config_storage.dart';
import '../services/trading_api_service.dart';

enum SignalHistoryFilter {
  all('Todos', null),
  pending('Pendentes', 'PENDING_APPROVAL'),
  executed('Executados', 'EXECUTED'),
  blocked(
    'Bloqueados',
    'BLOCKED_BY_RISK,REJECTED_BY_USER,EXPIRED,EXECUTION_FAILED',
  );

  const SignalHistoryFilter(this.label, this.queryStatus);

  final String label;
  final String? queryStatus;
}

class ActionFeedback {
  const ActionFeedback({
    required this.success,
    required this.message,
  });

  final bool success;
  final String message;
}

class AppController extends ChangeNotifier {
  AppController({
    required this._storage,
    required this._apiService,
    AppUpdateService? updateService,
    Duration cyclePollInterval = const Duration(seconds: 3),
    DateTime Function()? clock,
  })  : _updateService = updateService ?? GitHubAppUpdateService(),
        _pollInterval = cyclePollInterval,
        _clock = clock ?? DateTime.now {
    final initialNow = _clock();
    _calendarYear = initialNow.year;
    _calendarMonth = initialNow.month;
  }

  static const int _pageSize = 20;

  final ConfigStorage _storage;
  final TradingApiService _apiService;
  final AppUpdateService _updateService;
  final Duration _pollInterval;
  final DateTime Function() _clock;

  Timer? _cyclePollTimer;
  bool _isPollingCycle = false;
  bool _isDisposed = false;

  AppConnectionConfig _connection = const AppConnectionConfig(
    baseUrl: AppConnectionConfig.defaultBaseUrl,
    apiToken: '',
  );
  AppConnectionConfig get connection => _connection;
  bool get isConfigured => _connection.hasToken;

  HealthStatus? _health;
  HealthStatus? get health => _health;

  BotConfig? _botConfig;
  BotConfig? get botConfig => _botConfig;

  PortfolioSummary? _portfolio;
  PortfolioSummary? get portfolio => _portfolio;

  late int _calendarYear;
  int get calendarYear => _calendarYear;

  late int _calendarMonth;
  int get calendarMonth => _calendarMonth;

  PnlCalendarData? _pnlCalendar;
  PnlCalendarData? get pnlCalendar => _pnlCalendar;

  bool _isLoadingCalendar = false;
  bool get isLoadingCalendar => _isLoadingCalendar;

  String? _calendarErrorMessage;
  String? get calendarErrorMessage => _calendarErrorMessage;

  DateTime get currentLocalDate => _clock();

  bool get canGoToNextCalendarMonth {
    final now = _clock();
    return _calendarYear < now.year ||
        (_calendarYear == now.year && _calendarMonth < now.month);
  }

  List<SignalItem> _pendingSignals = const [];
  List<SignalItem> get pendingSignals => _pendingSignals;

  List<SignalItem> _historySignals = const [];
  List<SignalItem> get historySignals => _historySignals;
  SignalHistoryFilter _signalFilter = SignalHistoryFilter.all;
  SignalHistoryFilter get signalFilter => _signalFilter;

  List<OrderItem> _orders = const [];
  List<OrderItem> get orders => _orders;
  int _ordersTotal = 0;
  bool get hasMoreOrders => _orders.length < _ordersTotal;

  List<AgentRunItem> _agentRuns = const [];
  List<AgentRunItem> get agentRuns => _agentRuns;
  int _agentRunsTotal = 0;
  bool get hasMoreAgentRuns => _agentRuns.length < _agentRunsTotal;

  AgentStatusData? _agentStatus;
  AgentStatusData? get agentStatus => _agentStatus;

  SystemHealthSummary? _systemHealth;
  SystemHealthSummary? get systemHealth => _systemHealth;

  PortfolioAnalyticsData? _portfolioAnalytics;
  PortfolioAnalyticsData? get portfolioAnalytics => _portfolioAnalytics;

  int? _analyticsDays = 30;
  int? get analyticsDays => _analyticsDays;

  bool _isLoadingAnalytics = false;
  bool get isLoadingAnalytics => _isLoadingAnalytics;

  bool _isTogglingPause = false;
  bool get isTogglingPause => _isTogglingPause;

  String? _closingPositionId;
  String? get closingPositionId => _closingPositionId;

  bool get isEntriesPaused =>
      _systemHealth?.pauseNewEntries ?? _botConfig?.pauseNewEntries ?? false;

  bool _isInitializing = true;
  bool get isInitializing => _isInitializing;

  bool _isRefreshing = false;
  bool get isRefreshing => _isRefreshing;

  bool _isTogglingKillSwitch = false;
  bool get isTogglingKillSwitch => _isTogglingKillSwitch;

  bool _isRunningMonitor = false;
  bool get isRunningMonitor => _isRunningMonitor;

  bool _isRunningAgentCycle = false;
  bool get isRunningAgentCycle => _isRunningAgentCycle;

  bool _cycleRunning = false;
  bool get isCycleRunning => _cycleRunning;

  bool _isTestingConnection = false;
  bool get isTestingConnection => _isTestingConnection;

  bool _isSavingBotConfig = false;
  bool get isSavingBotConfig => _isSavingBotConfig;

  bool _isLoadingMoreOrders = false;
  bool get isLoadingMoreOrders => _isLoadingMoreOrders;

  bool _isLoadingMoreAgentRuns = false;
  bool get isLoadingMoreAgentRuns => _isLoadingMoreAgentRuns;

  String? _processingSignalId;
  String? get processingSignalId => _processingSignalId;

  String? _errorMessage;
  String? get errorMessage => _errorMessage;

  bool _isAuthError = false;
  bool get isAuthError => _isAuthError;

  InstalledAppVersion _installedVersion = const InstalledAppVersion(
    versionName: '1.0.0',
    buildNumber: 1,
  );
  InstalledAppVersion get installedVersion => _installedVersion;

  UpdateCheckResult? _updateCheck;
  UpdateCheckResult? get updateCheck => _updateCheck;

  bool _isCheckingUpdate = false;
  bool get isCheckingUpdate => _isCheckingUpdate;

  bool _isDownloadingUpdate = false;
  bool get isDownloadingUpdate => _isDownloadingUpdate;

  double? _downloadProgress;
  double? get downloadProgress => _downloadProgress;

  String? _updateStatusMessage;
  String? get updateStatusMessage => _updateStatusMessage;

  bool _updateCheckFailed = false;
  bool get updateCheckFailed => _updateCheckFailed;

  Future<void> initialize() async {
    _isInitializing = true;
    notifyListeners();

    try {
      _installedVersion = await _updateService.getInstalledVersion();
      _connection = await _storage.load();
      _apiService.updateConnection(
        baseUrl: _connection.baseUrl,
        bearerToken: _connection.apiToken,
      );
      if (_connection.hasToken) {
        await refreshAll();
      }
    } finally {
      _isInitializing = false;
      notifyListeners();
    }
  }

  Future<void> refreshAll({bool refreshPrices = false}) async {
    _isRefreshing = true;
    _errorMessage = null;
    _isAuthError = false;
    notifyListeners();

    try {
      final healthResult = await _apiService.getHealth();
      _health = healthResult;

      if (!_connection.hasToken) {
        _errorMessage =
            'Configura o API Bearer Token nas Definições para aceder aos endpoints protegidos.';
        _isAuthError = true;
        return;
      }

      final tzOffset = _clock().timeZoneOffset.inMinutes;
      final statusFuture = _fetchAgentStatusSafely();
      final healthSummaryFuture = _fetchSystemHealthSafely();
      final analyticsFuture = _fetchPortfolioAnalyticsSafely(_analyticsDays);
      final results = await Future.wait<dynamic>([
        _apiService.getConfig(),
        _apiService.getPortfolio(
          refreshPrices: refreshPrices,
          tzOffsetMinutes: tzOffset,
        ),
        _apiService.getSignals(
          limit: 50,
          offset: 0,
          status: 'PENDING_APPROVAL',
        ),
        _apiService.getSignals(
          limit: _pageSize,
          offset: 0,
          status: _signalFilter.queryStatus,
        ),
        _apiService.getOrders(limit: _pageSize, offset: 0),
        _apiService.getAgentRuns(limit: _pageSize, offset: 0),
        _apiService.getPnlCalendar(
          year: _calendarYear,
          month: _calendarMonth,
          tzOffsetMinutes: tzOffset,
        ),
      ]);
      final statusResult = await statusFuture;
      final healthSummaryResult = await healthSummaryFuture;
      final analyticsResult = await analyticsFuture;

      _botConfig = results[0] as BotConfig;
      _portfolio = results[1] as PortfolioSummary;
      _pendingSignals = (results[2] as PaginatedSignals).items;
      _historySignals = (results[3] as PaginatedSignals).items;
      final ordersPage = results[4] as PaginatedOrders;
      _orders = ordersPage.items;
      _ordersTotal = ordersPage.total;
      final runsPage = results[5] as PaginatedAgentRuns;
      _agentRuns = runsPage.items;
      _agentRunsTotal = runsPage.total;
      _pnlCalendar = results[6] as PnlCalendarData;
      if (statusResult != null) {
        _agentStatus = statusResult;
      }
      if (healthSummaryResult != null) {
        _systemHealth = healthSummaryResult;
      }
      if (analyticsResult != null) {
        _portfolioAnalytics = analyticsResult;
      }
      _calendarErrorMessage = null;
      _syncCycleRunning(
        healthResult.cycleRunning || (_botConfig?.cycleRunning ?? false),
      );
    } on UnauthorizedException catch (exc) {
      _isAuthError = true;
      _errorMessage = exc.message;
    } on ApiException catch (exc) {
      _errorMessage = exc.message;
    } finally {
      _isRefreshing = false;
      notifyListeners();
    }
  }

  Future<AgentStatusData?> _fetchAgentStatusSafely() async {
    try {
      return await _apiService.getAgentStatus();
    } catch (_) {
      return null;
    }
  }

  Future<SystemHealthSummary?> _fetchSystemHealthSafely() async {
    try {
      return await _apiService.getSystemHealthSummary();
    } catch (_) {
      return null;
    }
  }

  Future<PortfolioAnalyticsData?> _fetchPortfolioAnalyticsSafely(
    int? days,
  ) async {
    try {
      return await _apiService.getPortfolioAnalytics(days: days);
    } catch (_) {
      return null;
    }
  }

  Future<void> loadPortfolioAnalytics({int? days}) async {
    _analyticsDays = days;
    _isLoadingAnalytics = true;
    notifyListeners();

    if (!_connection.hasToken) {
      _isLoadingAnalytics = false;
      notifyListeners();
      return;
    }

    try {
      final data = await _fetchPortfolioAnalyticsSafely(days);
      if (_analyticsDays == days && data != null) {
        _portfolioAnalytics = data;
      }
    } finally {
      _isLoadingAnalytics = false;
      notifyListeners();
    }
  }

  Future<ActionFeedback> togglePauseNewEntries({required bool paused}) async {
    if (_isTogglingPause) {
      return const ActionFeedback(
        success: false,
        message: 'Operação de pausa já em curso.',
      );
    }
    _isTogglingPause = true;
    notifyListeners();
    try {
      final res = await _apiService.setPauseNewEntries(paused: paused);
      if (_systemHealth != null) {
        _systemHealth = _systemHealth!.copyWith(
          pauseNewEntries: res.pauseNewEntries,
        );
      }
      await refreshAll();
      return ActionFeedback(
        success: true,
        message: res.pauseNewEntries
            ? 'Novas entradas pausadas. Monitor SL/TP continua ativo.'
            : 'Novas entradas retomadas.',
      );
    } on ApiException catch (exc) {
      return ActionFeedback(success: false, message: exc.message);
    } finally {
      _isTogglingPause = false;
      notifyListeners();
    }
  }

  Future<ActionFeedback> closePosition(String positionId) async {
    if (_closingPositionId != null) {
      return const ActionFeedback(
        success: false,
        message: 'Já existe um fecho manual em curso.',
      );
    }
    _closingPositionId = positionId;
    notifyListeners();
    try {
      final result = await _apiService.closePosition(positionId);
      await refreshAll(refreshPrices: true);
      final pnlLabel = formatSignedUsdtFixed(result.realizedPnlQuote);
      final pxLabel = formatDecimal(result.exitPrice);
      return ActionFeedback(
        success: true,
        message: '${result.symbol} fechado a $pxLabel ($pnlLabel).',
      );
    } on ApiException catch (exc) {
      await refreshAll(refreshPrices: true);
      return ActionFeedback(success: false, message: exc.message);
    } finally {
      _closingPositionId = null;
      notifyListeners();
    }
  }

  Future<void> loadPnlCalendar({int? year, int? month}) async {
    final targetYear = year ?? _calendarYear;
    final targetMonth = month ?? _calendarMonth;
    _calendarYear = targetYear;
    _calendarMonth = targetMonth;
    _isLoadingCalendar = true;
    _calendarErrorMessage = null;
    notifyListeners();

    if (!_connection.hasToken) {
      _isLoadingCalendar = false;
      notifyListeners();
      return;
    }

    try {
      final data = await _apiService.getPnlCalendar(
        year: targetYear,
        month: targetMonth,
        tzOffsetMinutes: _clock().timeZoneOffset.inMinutes,
      );
      if (_calendarYear == targetYear && _calendarMonth == targetMonth) {
        _pnlCalendar = data;
      }
    } on UnauthorizedException catch (exc) {
      _isAuthError = true;
      _calendarErrorMessage = exc.message;
    } on ApiException catch (exc) {
      _calendarErrorMessage = exc.message;
    } finally {
      _isLoadingCalendar = false;
      notifyListeners();
    }
  }

  Future<void> goToPreviousCalendarMonth() {
    var year = _calendarYear;
    var month = _calendarMonth - 1;
    if (month < 1) {
      month = 12;
      year -= 1;
    }
    return loadPnlCalendar(year: year, month: month);
  }

  Future<void> goToNextCalendarMonth() {
    if (!canGoToNextCalendarMonth) {
      return Future.value();
    }
    var year = _calendarYear;
    var month = _calendarMonth + 1;
    if (month > 12) {
      month = 1;
      year += 1;
    }
    return loadPnlCalendar(year: year, month: month);
  }

  Future<void> setSignalFilter(SignalHistoryFilter filter) async {
    if (_signalFilter == filter) {
      return;
    }
    _signalFilter = filter;
    notifyListeners();
    await refreshSignals();
  }

  Future<void> refreshSignals() async {
    if (!_connection.hasToken) {
      return;
    }
    try {
      final results = await Future.wait<PaginatedSignals>([
        _apiService.getSignals(
          limit: 50,
          offset: 0,
          status: 'PENDING_APPROVAL',
        ),
        _apiService.getSignals(
          limit: _pageSize,
          offset: 0,
          status: _signalFilter.queryStatus,
        ),
      ]);
      _pendingSignals = results[0].items;
      _historySignals = results[1].items;
      _errorMessage = null;
    } on ApiException catch (exc) {
      _errorMessage = exc.message;
    }
    notifyListeners();
  }

  Future<void> loadMoreOrders() async {
    if (_isLoadingMoreOrders || !hasMoreOrders) {
      return;
    }
    _isLoadingMoreOrders = true;
    notifyListeners();
    try {
      final nextPage = await _apiService.getOrders(
        limit: _pageSize,
        offset: _orders.length,
      );
      _orders = [..._orders, ...nextPage.items];
      _ordersTotal = nextPage.total;
    } on ApiException catch (exc) {
      _errorMessage = exc.message;
    } finally {
      _isLoadingMoreOrders = false;
      notifyListeners();
    }
  }

  Future<void> loadMoreAgentRuns() async {
    if (_isLoadingMoreAgentRuns || !hasMoreAgentRuns) {
      return;
    }
    _isLoadingMoreAgentRuns = true;
    notifyListeners();
    try {
      final nextPage = await _apiService.getAgentRuns(
        limit: _pageSize,
        offset: _agentRuns.length,
      );
      _agentRuns = [..._agentRuns, ...nextPage.items];
      _agentRunsTotal = nextPage.total;
    } on ApiException catch (exc) {
      _errorMessage = exc.message;
    } finally {
      _isLoadingMoreAgentRuns = false;
      notifyListeners();
    }
  }

  Future<ActionFeedback> toggleKillSwitch({
    required bool enabled,
    String? reason,
  }) async {
    _isTogglingKillSwitch = true;
    notifyListeners();
    try {
      final updated = await _apiService.setKillSwitch(
        enabled: enabled,
        reason: reason,
      );
      _botConfig = updated;
      _health = await _apiService.getHealth();
      return ActionFeedback(
        success: true,
        message: enabled
            ? 'Kill Switch ativado. Novas compras bloqueadas.'
            : 'Kill Switch desativado.',
      );
    } on ApiException catch (exc) {
      return ActionFeedback(success: false, message: exc.message);
    } finally {
      _isTogglingKillSwitch = false;
      notifyListeners();
    }
  }

  Future<ActionFeedback> updateBotConfig({
    List<String>? pairWhitelist,
    String? executionMode,
    String? universeMode,
    int? maxOpenPositions,
    int? slCooldownHours,
    int? scannerMaxCandidates,
  }) async {
    _isSavingBotConfig = true;
    notifyListeners();
    try {
      final updated = await _apiService.updateConfig(
        pairWhitelist: pairWhitelist,
        executionMode: executionMode,
        universeMode: universeMode,
        maxOpenPositions: maxOpenPositions,
        slCooldownHours: slCooldownHours,
        scannerMaxCandidates: scannerMaxCandidates,
      );
      _botConfig = updated;
      _health = await _apiService.getHealth();
      return ActionFeedback(
        success: true,
        message:
            'Configuração guardada: ${updated.riskConfig.executionMode} · ${updated.riskConfig.universeMode}.',
      );
    } on ApiException catch (exc) {
      return ActionFeedback(success: false, message: exc.message);
    } finally {
      _isSavingBotConfig = false;
      notifyListeners();
    }
  }

  Future<ActionFeedback> runMonitor() async {
    _isRunningMonitor = true;
    notifyListeners();
    try {
      final summary = await _apiService.runMonitor();
      await refreshAll();
      if (summary.skippedLocked) {
        return const ActionFeedback(
          success: true,
          message: 'Monitor já estava em execução (lock ativo).',
        );
      }
      return ActionFeedback(
        success: true,
        message:
            'Monitor concluído: ${summary.stopLossTriggered} SL, ${summary.takeProfitTriggered} TP, ${summary.expiredSignalsCount} sinais expirados.',
      );
    } on ApiException catch (exc) {
      return ActionFeedback(success: false, message: exc.message);
    } finally {
      _isRunningMonitor = false;
      notifyListeners();
    }
  }

  void _syncCycleRunning(bool running) {
    _cycleRunning = running;
    if (running) {
      _startCyclePolling();
    } else {
      _stopCyclePolling();
    }
  }

  void _startCyclePolling() {
    if (_isDisposed || _cyclePollTimer != null) {
      return;
    }
    _cyclePollTimer = Timer.periodic(_pollInterval, (_) {
      unawaited(_pollCycleStatus());
    });
  }

  void _stopCyclePolling() {
    _cyclePollTimer?.cancel();
    _cyclePollTimer = null;
  }

  Future<void> _pollCycleStatus() async {
    if (_isDisposed || _isPollingCycle || !_cycleRunning) {
      return;
    }
    _isPollingCycle = true;
    try {
      final latestHealth = await _apiService.getHealth();
      if (_isDisposed) {
        return;
      }
      _health = latestHealth;
      if (!latestHealth.cycleRunning) {
        _cycleRunning = false;
        _stopCyclePolling();
        await refreshAll();
      } else {
        notifyListeners();
      }
    } on ApiException {
      // Keep polling silently on transient poll errors until manual refresh or completion.
    } finally {
      _isPollingCycle = false;
    }
  }

  Future<ActionFeedback> runAgentCycle({String? symbol}) async {
    _isRunningAgentCycle = true;
    notifyListeners();
    try {
      final trigger = await _apiService.runAgentCycle(symbol: symbol);
      _syncCycleRunning(true);
      if (trigger.isAlreadyRunning) {
        return const ActionFeedback(
          success: true,
          message: 'Ciclo já em curso.',
        );
      }
      return const ActionFeedback(
        success: true,
        message: 'Ciclo AI iniciado em segundo plano.',
      );
    } on ApiException catch (exc) {
      return ActionFeedback(success: false, message: exc.message);
    } finally {
      _isRunningAgentCycle = false;
      if (!_isDisposed) {
        notifyListeners();
      }
    }
  }

  @override
  void dispose() {
    _isDisposed = true;
    _stopCyclePolling();
    super.dispose();
  }

  Future<ActionFeedback> approveSignal(String signalId) async {
    _processingSignalId = signalId;
    notifyListeners();
    try {
      final result = await _apiService.approveSignal(signalId);
      await refreshAll();
      if (result.signal.status == 'EXECUTED') {
        return ActionFeedback(
          success: true,
          message:
              'Ordem ${result.signal.symbol} (${result.signal.action}) executada.',
        );
      }
      return ActionFeedback(
        success: false,
        message: result.error ??
            'Execução falhou (${result.signal.status}).',
      );
    } on ConflictException catch (exc) {
      await refreshAll();
      return ActionFeedback(success: false, message: exc.message);
    } on ApiException catch (exc) {
      return ActionFeedback(success: false, message: exc.message);
    } finally {
      _processingSignalId = null;
      notifyListeners();
    }
  }

  Future<ActionFeedback> rejectSignal(
    String signalId, {
    String? reason,
  }) async {
    _processingSignalId = signalId;
    notifyListeners();
    try {
      await _apiService.rejectSignal(signalId, reason: reason);
      await refreshAll();
      return const ActionFeedback(
        success: true,
        message: 'Sinal rejeitado pelo utilizador.',
      );
    } on ConflictException catch (exc) {
      await refreshAll();
      return ActionFeedback(success: false, message: exc.message);
    } on ApiException catch (exc) {
      return ActionFeedback(success: false, message: exc.message);
    } finally {
      _processingSignalId = null;
      notifyListeners();
    }
  }

  Future<ActionFeedback> saveConnection({
    required String baseUrl,
    required String apiToken,
  }) async {
    _connection = await _storage.save(baseUrl: baseUrl, apiToken: apiToken);
    _apiService.updateConnection(
      baseUrl: _connection.baseUrl,
      bearerToken: _connection.apiToken,
    );
    if (_connection.hasToken) {
      await refreshAll();
    } else {
      _botConfig = null;
      _portfolio = null;
      _pendingSignals = const [];
      _historySignals = const [];
      _orders = const [];
      _agentRuns = const [];
      notifyListeners();
    }
    return const ActionFeedback(
      success: true,
      message: 'Configuração guardada localmente.',
    );
  }

  Future<ActionFeedback> testConnection({
    required String baseUrl,
    required String apiToken,
  }) async {
    _isTestingConnection = true;
    notifyListeners();
    try {
      _connection = await _storage.save(baseUrl: baseUrl, apiToken: apiToken);
      _apiService.updateConnection(
        baseUrl: _connection.baseUrl,
        bearerToken: _connection.apiToken,
      );

      final healthResult = await _apiService.getHealth();
      _health = healthResult;

      if (!_connection.hasToken) {
        return ActionFeedback(
          success: false,
          message:
              'Health OK (${healthResult.tradingMode}), mas falta preencher o API Bearer Token.',
        );
      }

      final configResult = await _apiService.getConfig();
      _botConfig = configResult;
      await refreshAll();
      return ActionFeedback(
        success: true,
        message:
            'Ligação OK: ${healthResult.tradingMode} · ${healthResult.marketType} · ${configResult.riskConfig.executionMode}',
      );
    } on ApiException catch (exc) {
      return ActionFeedback(success: false, message: exc.message);
    } finally {
      _isTestingConnection = false;
      notifyListeners();
    }
  }

  Future<ActionFeedback> checkForAppUpdate() async {
    _isCheckingUpdate = true;
    _updateStatusMessage = null;
    _updateCheckFailed = false;
    notifyListeners();

    try {
      final result = await _updateService.checkForUpdate();
      _installedVersion = result.installedVersion;
      _updateCheck = result;
      if (result.hasUpdate && result.latestRelease != null) {
        _updateStatusMessage =
            'Nova versão disponível: ${result.latestRelease!.tagName} (local: ${result.installedVersion.displayLabel}).';
        return ActionFeedback(
          success: true,
          message: _updateStatusMessage!,
        );
      }
      final remoteLabel = result.latestRelease?.tagName ?? 'N/A';
      _updateStatusMessage =
          'Já tens a versão mais recente — local: ${result.installedVersion.displayLabel} · remota: $remoteLabel.';
      return ActionFeedback(
        success: true,
        message: _updateStatusMessage!,
      );
    } on UpdateException catch (exc) {
      _updateCheckFailed = true;
      _updateStatusMessage = exc.message;
      return ActionFeedback(success: false, message: exc.message);
    } finally {
      _isCheckingUpdate = false;
      notifyListeners();
    }
  }

  Future<ActionFeedback> downloadAndInstallUpdate() async {
    final release = _updateCheck?.latestRelease;
    if (release == null) {
      return const ActionFeedback(
        success: false,
        message: 'Procura primeiro por atualizações.',
      );
    }

    _isDownloadingUpdate = true;
    _downloadProgress = 0.0;
    _updateStatusMessage = 'A transferir ${release.apkName}...';
    notifyListeners();

    try {
      final status = await _updateService.downloadAndInstall(
        release,
        onProgress: (progress) {
          _downloadProgress = progress;
          notifyListeners();
        },
      );

      final message = switch (status) {
        ApkInstallStatus.launched =>
          'Instalador Android aberto para ${release.tagName}.',
        ApkInstallStatus.permissionRequired =>
          'Autoriza "Instalar apps desconhecidas" nas definições do Android e volta a tocar para instalar.',
        ApkInstallStatus.unsupported =>
          'Instalação direta de APK disponível apenas no Android.',
      };
      _updateStatusMessage = message;
      return ActionFeedback(
        success: status == ApkInstallStatus.launched,
        message: message,
      );
    } on UpdateException catch (exc) {
      _updateStatusMessage = exc.message;
      return ActionFeedback(success: false, message: exc.message);
    } finally {
      _isDownloadingUpdate = false;
      _downloadProgress = null;
      notifyListeners();
    }
  }
}
