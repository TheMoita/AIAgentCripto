import 'package:ai_agent_cripto_app/models/models.dart';
import 'package:ai_agent_cripto_app/services/trading_api_service.dart';

class FakeTradingApiService implements TradingApiService {
  FakeTradingApiService({
    HealthStatus? initialHealth,
    BotConfig? initialConfig,
    PortfolioSummary? initialPortfolio,
    Map<String, PnlCalendarData>? calendarByMonth,
    List<SignalItem>? initialSignals,
    List<OrderItem>? initialOrders,
    List<AgentRunItem>? initialAgentRuns,
    AgentStatusData? initialAgentStatus,
    SystemHealthSummary? initialSystemHealth,
    PortfolioAnalyticsData? initialAnalytics,
  })  : health = initialHealth ?? defaultHealth(),
        botConfig = initialConfig ?? defaultBotConfig(),
        portfolio = initialPortfolio ?? defaultPortfolio(),
        calendarByMonth = calendarByMonth ?? <String, PnlCalendarData>{},
        signals = initialSignals ?? defaultSignals(),
        orders = initialOrders ?? defaultOrders(),
        agentRuns = initialAgentRuns ?? defaultAgentRuns(),
        agentStatus = initialAgentStatus ?? defaultAgentStatus(),
        systemHealth = initialSystemHealth ?? defaultSystemHealth(),
        analytics = initialAnalytics ?? defaultAnalytics();

  HealthStatus health;
  BotConfig botConfig;
  PortfolioSummary portfolio;
  Map<String, PnlCalendarData> calendarByMonth;
  List<SignalItem> signals;
  List<OrderItem> orders;
  List<AgentRunItem> agentRuns;
  AgentStatusData? agentStatus;
  SystemHealthSummary? systemHealth;
  PortfolioAnalyticsData? analytics;

  Object? approveError;
  Object? rejectError;
  Object? killSwitchError;
  Object? portfolioError;
  Object? agentStatusError;
  Object? systemHealthError;
  Object? analyticsError;
  Object? closePositionError;
  int? lastAnalyticsDays;
  String? lastClosedPositionId;
  String nextCycleTriggerStatus = 'started';

  final List<String> calls = [];
  bool? lastKillSwitchValue;
  bool? lastPortfolioRefreshPrices;
  int portfolioRefreshCalls = 0;
  int? lastCalendarYear;
  int? lastCalendarMonth;
  int? lastCalendarTzOffsetMinutes;
  String? lastApprovedSignalId;
  String? lastRejectedSignalId;

  static HealthStatus defaultHealth({
    String executionMode = 'COPILOT',
    String universeMode = 'WHITELIST',
  }) =>
      HealthStatus(
        status: 'ok',
        tradingMode: 'PAPER',
        marketType: 'SPOT',
        exchangeId: 'binance',
        executionMode: executionMode,
        universeMode: universeMode,
        killSwitch: false,
        schedulerEnabled: false,
        llmProvider: 'mock',
        databaseDialect: 'sqlite',
      );

  static BotConfig defaultBotConfig({
    bool killSwitch = false,
    String executionMode = 'COPILOT',
    String universeMode = 'WHITELIST',
    List<String> pairWhitelist = const ['BTC/USDT', 'ETH/USDT', 'SOL/USDT'],
    int maxOpenPositions = 3,
    int slCooldownHours = 8,
    int scannerMaxCandidates = 4,
  }) =>
      BotConfig(
        tradingMode: 'PAPER',
        marketType: 'SPOT',
        exchangeId: 'binance',
        killSwitch: killSwitch,
        killSwitchReason: killSwitch ? 'Ativado manualmente' : null,
        riskConfig: RiskConfigData(
          pairWhitelist: pairWhitelist,
          maxPositionSizePct: '0.10000000',
          maxPositionSizeQuote: null,
          maxOpenPositions: maxOpenPositions,
          requireStopLoss: true,
          minStopLossPct: '0.01000000',
          maxStopLossPct: '0.08000000',
          minRiskRewardRatio: '1.50000000',
          maxDailyDrawdownPct: '0.03000000',
          symbolCooldownMinutes: 240,
          minConfidence: '0.65000000',
          executionMode: executionMode,
          signalTtlMinutes: 30,
          slCooldownHours: slCooldownHours,
          universeMode: universeMode,
          scannerMaxCandidates: scannerMaxCandidates,
          scannerMinVolumeUsdt: '50000000.00000000',
          killSwitch: killSwitch,
        ),
      );

  static PortfolioSummary defaultPortfolio() => PortfolioSummary(
        balance: const BalanceData(
          quoteCurrency: 'USDT',
          initialBalanceQuote: '1000.00000000',
          availableQuoteBalance: '949.95000000',
          allocatedQuoteValue: '51.50000000',
          totalEquityQuote: '1001.45000000',
          dailyStartEquityQuote: '1000.00000000',
          dailyPnlQuote: '1.45000000',
          dailyDrawdownPct: '0.00000000',
          realizedPnlQuote: '0.00000000',
          unrealizedPnlQuote: '1.45000000',
        ),
        openPositions: [
          OpenPositionItem(
            positionId: 'pos-1',
            symbol: 'BTC/USDT',
            quantity: '0.00100000',
            entryPrice: '50025.00000000',
            costBasisQuote: '50.05000000',
            currentPrice: '51500.00000000',
            marketValueQuote: '51.50000000',
            unrealizedPnlQuote: '1.45000000',
            stopLossPrice: '48500.00000000',
            takeProfitPrice: '53500.00000000',
            openedAt: DateTime.utc(2026, 12, 8, 12, 0),
          ),
        ],
      );

  static List<SignalItem> defaultSignals() => [
        SignalItem(
          id: 'sig-pending-1',
          symbol: 'ETH/USDT',
          action: 'BUY',
          timeframe: '4h',
          status: 'PENDING_APPROVAL',
          riskStatus: 'APPROVED',
          confidence: '0.78000000',
          entryPrice: '3000.00000000',
          referencePrice: '3000.00000000',
          stopLossPct: '0.03000000',
          takeProfitPct: '0.07000000',
          requestedSizePct: '0.05000000',
          reasoning:
              'EMA20 acima da EMA50 em velas 4h com RSI 58 e risco/retorno 2.33x.',
          riskRejectionReasons: const [],
          expiresAt: DateTime.now().toUtc().add(const Duration(minutes: 25)),
          createdAt: DateTime.utc(2026, 12, 8, 16, 0),
        ),
        SignalItem(
          id: 'sig-hold-1',
          symbol: 'SOL/USDT',
          action: 'HOLD',
          timeframe: '4h',
          status: 'APPROVED',
          riskStatus: 'APPROVED',
          confidence: '0.52000000',
          reasoning: 'Mercado lateral sem confirmação de volume.',
          riskRejectionReasons: const [],
          createdAt: DateTime.utc(2026, 12, 8, 12, 0),
        ),
        SignalItem(
          id: 'sig-blocked-1',
          symbol: 'BTC/USDT',
          action: 'BUY',
          timeframe: '4h',
          status: 'BLOCKED_BY_RISK',
          riskStatus: 'REJECTED',
          confidence: '0.60000000',
          reasoning: 'Entrada especulativa.',
          rejectionReason: 'Signal confidence 0.60 is below minimum 0.65.',
          riskRejectionReasons: const ['CONFIDENCE_TOO_LOW'],
          createdAt: DateTime.utc(2026, 12, 8, 8, 0),
        ),
      ];

  static List<OrderItem> defaultOrders() => [
        OrderItem(
          id: 'ord-1',
          signalId: 'sig-exec-1',
          triggerSource: 'SIGNAL',
          tradingMode: 'PAPER',
          marketType: 'SPOT',
          exchangeId: 'binance',
          clientOrderId: 'paper-btc-001',
          symbol: 'BTC/USDT',
          side: 'BUY',
          orderType: 'MARKET',
          status: 'FILLED',
          quantity: '0.00100000',
          filledQuantity: '0.00100000',
          averageFillPrice: '50025.00000000',
          stopLossPrice: '48500.00000000',
          takeProfitPrice: '53500.00000000',
          notionalQuote: '50.00000000',
          fee: '0.05000000',
          feeCurrency: 'USDT',
          filledAt: DateTime.utc(2026, 12, 8, 12, 0),
          createdAt: DateTime.utc(2026, 12, 8, 12, 0),
        ),
      ];

  static List<AgentRunItem> defaultAgentRuns() => [
        AgentRunItem(
          id: 'run-1',
          symbol: 'ETH/USDT',
          timeframe: '4h',
          provider: 'mock',
          modelName: 'mock-deterministic-v1',
          status: 'SUCCESS',
          latencyMs: 14,
          promptTokens: 820,
          outputTokens: 210,
          thoughtsTokens: 390,
          totalTokens: 1420,
          signalId: 'sig-pending-1',
          createdAt: DateTime.utc(2026, 12, 8, 16, 0),
        ),
        AgentRunItem(
          id: 'run-2',
          symbol: 'BTC/USDT',
          timeframe: '4h',
          provider: 'mock',
          modelName: 'mock-deterministic-v1',
          status: 'VALIDATION_ERROR',
          latencyMs: 9,
          errorMessage: 'Agent output symbol DOGE/USDT does not match BTC/USDT.',
          createdAt: DateTime.utc(2026, 12, 8, 12, 0),
        ),
      ];

  static AgentStatusData defaultAgentStatus() => const AgentStatusData(
        hybridTrigger: HybridTriggerStatus(
          enabled: true,
          triggersUsedToday: 0,
          maxTriggersPerDay: 8,
          priceChangePctThreshold: 3.0,
          windowMinutes: 60,
          cooldownMinutes: 120,
        ),
        slCooldowns: [],
      );

  static SystemHealthSummary defaultSystemHealth({
    String tradingMode = 'PAPER',
    bool pauseNewEntries = false,
    bool hasRecentFailover = false,
    int? lastMonitorAgeSeconds = 22,
  }) =>
      SystemHealthSummary(
        tradingMode: tradingMode,
        pauseNewEntries: pauseNewEntries,
        nextCycleAt: DateTime.utc(2026, 12, 21, 12, 1),
        lastMonitorTickAt: DateTime.utc(2026, 12, 21, 10, 0),
        lastMonitorAgeSeconds: lastMonitorAgeSeconds,
        activeLlmProvider: 'gemini',
        activeLlmModel: hasRecentFailover
            ? 'gemini-4-hydrogen'
            : 'gemini-3.5-flash-lite',
        hasRecentFailover: hasRecentFailover,
        recentFailover: hasRecentFailover
            ? RecentFailoverInfo(
                primaryModel: 'gemini-3.5-flash-lite',
                fallbackModel: 'gemini-4-hydrogen',
                occurredAt: DateTime.utc(2026, 12, 21, 9, 30),
              )
            : null,
      );

  static PortfolioAnalyticsData defaultAnalytics() =>
      const PortfolioAnalyticsData(
        days: 30,
        totalClosedTrades: 0,
        winCount: 0,
        lossCount: 0,
        totalRealizedPnlQuote: '0.00000000',
        winRatePct: '0.00',
        profitFactor: null,
        totalFeesQuote: '0.00000000',
        avgSlippagePct: null,
        avgSlippageBps: null,
        bySymbol: [],
        bySource: [
          SourceAnalyticsItem(
            source: 'WHITELIST',
            tradeCount: 0,
            winCount: 0,
            lossCount: 0,
            winRatePct: '0.00',
            totalPnlQuote: '0.00000000',
          ),
          SourceAnalyticsItem(
            source: 'SCANNER',
            tradeCount: 0,
            winCount: 0,
            lossCount: 0,
            winRatePct: '0.00',
            totalPnlQuote: '0.00000000',
          ),
        ],
        byExitReason: [],
      );

  @override
  void updateConnection({
    required String baseUrl,
    required String bearerToken,
  }) {
    calls.add('updateConnection:$baseUrl');
  }

  @override
  Future<HealthStatus> getHealth() async {
    calls.add('getHealth');
    return health;
  }

  @override
  Future<BotConfig> getConfig() async {
    calls.add('getConfig');
    return botConfig;
  }

  @override
  Future<BotConfig> updateConfig({
    List<String>? pairWhitelist,
    String? executionMode,
    String? universeMode,
    int? maxOpenPositions,
    int? slCooldownHours,
    int? scannerMaxCandidates,
  }) async {
    calls.add('updateConfig');
    final nextExec = executionMode ?? botConfig.riskConfig.executionMode;
    final nextUniverse = universeMode ?? botConfig.riskConfig.universeMode;
    botConfig = defaultBotConfig(
      killSwitch: botConfig.killSwitch,
      executionMode: nextExec,
      universeMode: nextUniverse,
      pairWhitelist: pairWhitelist ?? botConfig.riskConfig.pairWhitelist,
      maxOpenPositions:
          maxOpenPositions ?? botConfig.riskConfig.maxOpenPositions,
      slCooldownHours: slCooldownHours ?? botConfig.riskConfig.slCooldownHours,
      scannerMaxCandidates:
          scannerMaxCandidates ?? botConfig.riskConfig.scannerMaxCandidates,
    );
    health = HealthStatus(
      status: health.status,
      tradingMode: health.tradingMode,
      marketType: health.marketType,
      exchangeId: health.exchangeId,
      executionMode: nextExec,
      universeMode: nextUniverse,
      killSwitch: health.killSwitch,
      schedulerEnabled: health.schedulerEnabled,
      cycleRunning: health.cycleRunning,
      llmProvider: health.llmProvider,
      databaseDialect: health.databaseDialect,
    );
    return botConfig;
  }

  @override
  Future<BotConfig> setKillSwitch({
    required bool enabled,
    String? reason,
  }) async {
    calls.add('setKillSwitch:$enabled');
    if (killSwitchError != null) {
      throw killSwitchError!;
    }
    lastKillSwitchValue = enabled;
    botConfig = defaultBotConfig(killSwitch: enabled);
    health = HealthStatus(
      status: health.status,
      tradingMode: health.tradingMode,
      marketType: health.marketType,
      exchangeId: health.exchangeId,
      executionMode: health.executionMode,
      killSwitch: enabled,
      schedulerEnabled: health.schedulerEnabled,
      llmProvider: health.llmProvider,
      databaseDialect: health.databaseDialect,
    );
    return botConfig;
  }

  @override
  Future<PortfolioSummary> getPortfolio({
    bool refreshPrices = false,
    int? tzOffsetMinutes,
  }) async {
    calls.add('getPortfolio');
    lastPortfolioRefreshPrices = refreshPrices;
    if (refreshPrices) {
      portfolioRefreshCalls += 1;
    }
    if (portfolioError != null) {
      throw portfolioError!;
    }
    return portfolio;
  }

  @override
  Future<PnlCalendarData> getPnlCalendar({
    required int year,
    required int month,
    required int tzOffsetMinutes,
  }) async {
    calls.add('getPnlCalendar:$year-$month');
    lastCalendarYear = year;
    lastCalendarMonth = month;
    lastCalendarTzOffsetMinutes = tzOffsetMinutes;
    final key = '$year-${month.toString().padLeft(2, '0')}';
    return calendarByMonth[key] ?? PnlCalendarData.empty(year, month);
  }

  @override
  Future<PaginatedSignals> getSignals({
    int limit = 20,
    int offset = 0,
    String? status,
  }) async {
    calls.add('getSignals:${status ?? 'ALL'}');
    Iterable<SignalItem> filtered = signals;
    if (status != null && status.isNotEmpty) {
      final allowed = status.split(',').map((s) => s.trim()).toSet();
      filtered = signals.where((item) => allowed.contains(item.status));
    }
    final list = filtered.toList();
    return PaginatedSignals(
      items: list.skip(offset).take(limit).toList(),
      total: list.length,
      limit: limit,
      offset: offset,
    );
  }

  @override
  Future<SignalActionResult> approveSignal(String signalId) async {
    calls.add('approveSignal:$signalId');
    lastApprovedSignalId = signalId;
    if (approveError != null) {
      throw approveError!;
    }
    final idx = signals.indexWhere((s) => s.id == signalId);
    final original = signals[idx];
    final updated = SignalItem(
      id: original.id,
      symbol: original.symbol,
      action: original.action,
      timeframe: original.timeframe,
      status: 'EXECUTED',
      riskStatus: 'APPROVED',
      confidence: original.confidence,
      entryPrice: original.entryPrice,
      referencePrice: original.referencePrice,
      stopLossPct: original.stopLossPct,
      takeProfitPct: original.takeProfitPct,
      requestedSizePct: original.requestedSizePct,
      reasoning: original.reasoning,
      riskRejectionReasons: const [],
      createdAt: original.createdAt,
    );
    signals = [
      for (var i = 0; i < signals.length; i++) i == idx ? updated : signals[i],
    ];
    return SignalActionResult(
      signal: updated,
      execution: ExecutionSummary(
        orderId: 'ord-new-1',
        symbol: updated.symbol,
        side: updated.action,
        status: 'FILLED',
        quantity: '0.01666667',
        fillPrice: '3001.50000000',
        notionalQuote: '50.00000000',
        fee: '0.05000000',
        feeCurrency: 'USDT',
      ),
    );
  }

  @override
  Future<SignalActionResult> rejectSignal(
    String signalId, {
    String? reason,
  }) async {
    calls.add('rejectSignal:$signalId');
    lastRejectedSignalId = signalId;
    if (rejectError != null) {
      throw rejectError!;
    }
    final idx = signals.indexWhere((s) => s.id == signalId);
    final original = signals[idx];
    final updated = SignalItem(
      id: original.id,
      symbol: original.symbol,
      action: original.action,
      timeframe: original.timeframe,
      status: 'REJECTED_BY_USER',
      riskStatus: original.riskStatus,
      confidence: original.confidence,
      reasoning: original.reasoning,
      rejectionReason: reason ?? 'Rejected manually by user.',
      riskRejectionReasons: const [],
      createdAt: original.createdAt,
    );
    signals = [
      for (var i = 0; i < signals.length; i++) i == idx ? updated : signals[i],
    ];
    return SignalActionResult(signal: updated);
  }

  @override
  Future<PaginatedOrders> getOrders({int limit = 20, int offset = 0}) async {
    calls.add('getOrders');
    return PaginatedOrders(
      items: orders.skip(offset).take(limit).toList(),
      total: orders.length,
      limit: limit,
      offset: offset,
    );
  }

  @override
  Future<PaginatedAgentRuns> getAgentRuns({
    int limit = 20,
    int offset = 0,
  }) async {
    calls.add('getAgentRuns');
    return PaginatedAgentRuns(
      items: agentRuns.skip(offset).take(limit).toList(),
      total: agentRuns.length,
      limit: limit,
      offset: offset,
    );
  }

  @override
  Future<AgentStatusData> getAgentStatus() async {
    calls.add('getAgentStatus');
    final err = agentStatusError;
    if (err != null) {
      throw err;
    }
    return agentStatus ?? defaultAgentStatus();
  }

  @override
  Future<PauseControlResult> setPauseNewEntries({required bool paused}) async {
    calls.add('setPauseNewEntries:$paused');
    if (systemHealth != null) {
      systemHealth = systemHealth!.copyWith(pauseNewEntries: paused);
    }
    botConfig = BotConfig(
      tradingMode: botConfig.tradingMode,
      marketType: botConfig.marketType,
      exchangeId: botConfig.exchangeId,
      killSwitch: botConfig.killSwitch,
      killSwitchReason: botConfig.killSwitchReason,
      pauseNewEntries: paused,
      cycleRunning: botConfig.cycleRunning,
      riskConfig: botConfig.riskConfig,
    );
    return PauseControlResult(
      pauseNewEntries: paused,
      tradingMode: botConfig.tradingMode,
      updatedAt: DateTime.utc(2026, 12, 21, 10, 5),
    );
  }

  @override
  Future<ManualClosePositionResult> closePosition(String positionId) async {
    calls.add('closePosition:$positionId');
    lastClosedPositionId = positionId;
    final err = closePositionError;
    if (err != null) {
      throw err;
    }
    final remaining = portfolio.openPositions
        .where((p) => p.positionId != positionId)
        .toList();
    final closed = portfolio.openPositions.firstWhere(
      (p) => p.positionId == positionId,
    );
    portfolio = PortfolioSummary(
      balance: portfolio.balance,
      openPositions: remaining,
    );
    return ManualClosePositionResult(
      positionId: positionId,
      symbol: closed.symbol,
      status: 'CLOSED',
      closeReason: 'MANUAL',
      orderId: 'ord-manual-1',
      quantity: closed.quantity,
      exitPrice: closed.currentPrice,
      fee: '0.05000000',
      realizedPnlQuote: closed.unrealizedPnlQuote,
      realizedPnlPct: '2.90',
      closedAt: DateTime.utc(2026, 12, 21, 10, 10),
      balance: portfolio.balance,
    );
  }

  @override
  Future<SystemHealthSummary> getSystemHealthSummary() async {
    calls.add('getSystemHealthSummary');
    final err = systemHealthError;
    if (err != null) {
      throw err;
    }
    return systemHealth ?? defaultSystemHealth();
  }

  @override
  Future<PortfolioAnalyticsData> getPortfolioAnalytics({int? days}) async {
    calls.add('getPortfolioAnalytics:${days ?? "all"}');
    lastAnalyticsDays = days;
    final err = analyticsError;
    if (err != null) {
      throw err;
    }
    return analytics ?? defaultAnalytics();
  }

  @override
  Future<MonitorCycleSummary> runMonitor() async {
    calls.add('runMonitor');
    return const MonitorCycleSummary(
      skippedLocked: false,
      expiredSignalsCount: 0,
      stopLossTriggered: 0,
      takeProfitTriggered: 0,
      killSwitchTriggered: false,
    );
  }

  void setCycleRunning(bool running) {
    health = HealthStatus(
      status: health.status,
      tradingMode: health.tradingMode,
      marketType: health.marketType,
      exchangeId: health.exchangeId,
      executionMode: health.executionMode,
      killSwitch: health.killSwitch,
      schedulerEnabled: health.schedulerEnabled,
      cycleRunning: running,
      llmProvider: health.llmProvider,
      databaseDialect: health.databaseDialect,
    );
    botConfig = BotConfig(
      tradingMode: botConfig.tradingMode,
      marketType: botConfig.marketType,
      exchangeId: botConfig.exchangeId,
      killSwitch: botConfig.killSwitch,
      killSwitchReason: botConfig.killSwitchReason,
      cycleRunning: running,
      riskConfig: botConfig.riskConfig,
    );
  }

  @override
  Future<AgentCycleTriggerResult> runAgentCycle({String? symbol}) async {
    calls.add('runAgentCycle');
    setCycleRunning(true);
    return AgentCycleTriggerResult(status: nextCycleTriggerStatus);
  }
}
