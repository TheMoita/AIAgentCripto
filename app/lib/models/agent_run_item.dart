import 'dart:convert';

import '../core/formatters.dart';

class AgentRunItem {
  const AgentRunItem({
    required this.id,
    required this.symbol,
    required this.timeframe,
    required this.provider,
    required this.modelName,
    required this.status,
    required this.latencyMs,
    this.promptTokens,
    this.outputTokens,
    this.thoughtsTokens,
    this.totalTokens,
    this.rawOutputText,
    this.errorMessage,
    this.signalId,
    this.triggerSource = 'scheduled',
    this.triggerReason,
    this.signalAction,
    this.signalStatus,
    this.createdAt,
  });

  final String id;
  final String symbol;
  final String timeframe;
  final String provider;
  final String modelName;
  final String status;
  final int latencyMs;
  final int? promptTokens;
  final int? outputTokens;
  final int? thoughtsTokens;
  final int? totalTokens;
  final String? rawOutputText;
  final String? errorMessage;
  final String? signalId;
  final String triggerSource;
  final String? triggerReason;
  final String? signalAction;
  final String? signalStatus;
  final DateTime? createdAt;

  bool get isHybridEvent => triggerSource == 'hybrid_event';

  bool get isError => status != 'SUCCESS' && status != 'SKIPPED';

  bool get isTrade {
    final normalizedAction = signalAction?.trim().toUpperCase();
    if (normalizedAction == 'BUY' || normalizedAction == 'SELL') {
      return true;
    }
    if (normalizedAction != null && normalizedAction.isNotEmpty) {
      return false;
    }
    final raw = rawOutputText?.trim();
    if (raw == null || raw.isEmpty) {
      return false;
    }
    try {
      final decoded = jsonDecode(raw);
      if (decoded is Map<String, dynamic>) {
        final action = decoded['action']?.toString().trim().toUpperCase();
        return action == 'BUY' || action == 'SELL';
      }
    } catch (_) {
      return false;
    }
    return false;
  }

  factory AgentRunItem.fromJson(Map<String, dynamic> json) {
    final rawCtx = json['input_context_json'];
    final ctxTrigger = rawCtx is Map<String, dynamic> &&
            rawCtx['trigger'] is Map<String, dynamic>
        ? rawCtx['trigger'] as Map<String, dynamic>
        : const <String, dynamic>{};

    final topSource = json['trigger_source']?.toString().trim();
    final ctxSource = ctxTrigger['source']?.toString().trim();
    final resolvedSource = (topSource != null && topSource.isNotEmpty)
        ? topSource
        : (ctxSource != null && ctxSource.isNotEmpty)
            ? ctxSource
            : 'scheduled';

    final topReason = json['trigger_reason']?.toString().trim();
    final ctxReason = ctxTrigger['reason']?.toString().trim();
    final resolvedReason = (topReason != null && topReason.isNotEmpty)
        ? topReason
        : (ctxReason != null && ctxReason.isNotEmpty)
            ? ctxReason
            : null;

    return AgentRunItem(
      id: (json['id'] ?? '').toString(),
      symbol: (json['symbol'] ?? '').toString(),
      timeframe: (json['timeframe'] ?? '').toString(),
      provider: (json['provider'] ?? '').toString(),
      modelName: (json['model_name'] ?? '').toString(),
      status: (json['status'] ?? '').toString(),
      latencyMs: (json['latency_ms'] as num?)?.toInt() ?? 0,
      promptTokens: (json['prompt_tokens'] as num?)?.toInt(),
      outputTokens: (json['output_tokens'] as num?)?.toInt(),
      thoughtsTokens: (json['thoughts_tokens'] as num?)?.toInt(),
      totalTokens: (json['total_tokens'] as num?)?.toInt(),
      rawOutputText: json['raw_output_text']?.toString(),
      errorMessage: json['error_message']?.toString(),
      signalId: json['signal_id']?.toString(),
      triggerSource: resolvedSource,
      triggerReason: resolvedReason,
      signalAction: json['signal_action']?.toString(),
      signalStatus: json['signal_status']?.toString(),
      createdAt: parseUtcDateTime(json['created_at']),
    );
  }
}

class AgentCycleTriggerResult {
  const AgentCycleTriggerResult({required this.status});

  final String status;

  bool get isStarted => status == 'started';
  bool get isAlreadyRunning => status == 'already_running';

  factory AgentCycleTriggerResult.fromJson(Map<String, dynamic> json) {
    return AgentCycleTriggerResult(
      status: (json['status'] ?? 'started').toString(),
    );
  }
}

class PaginatedAgentRuns {
  const PaginatedAgentRuns({
    required this.items,
    required this.total,
    required this.limit,
    required this.offset,
  });

  final List<AgentRunItem> items;
  final int total;
  final int limit;
  final int offset;

  bool get hasMore => offset + items.length < total;

  factory PaginatedAgentRuns.fromJson(Map<String, dynamic> json) {
    final rawItems = json['items'] as List<dynamic>? ?? const [];
    return PaginatedAgentRuns(
      items: rawItems
          .whereType<Map<String, dynamic>>()
          .map(AgentRunItem.fromJson)
          .toList(),
      total: (json['total'] as num?)?.toInt() ?? 0,
      limit: (json['limit'] as num?)?.toInt() ?? 20,
      offset: (json['offset'] as num?)?.toInt() ?? 0,
    );
  }
}

class AnalysisCycleOutcomeItem {
  const AnalysisCycleOutcomeItem({
    required this.agentRunId,
    required this.symbol,
    required this.status,
    this.signalStatus,
    this.errorMessage,
  });

  final String agentRunId;
  final String symbol;
  final String status;
  final String? signalStatus;
  final String? errorMessage;

  factory AnalysisCycleOutcomeItem.fromJson(Map<String, dynamic> json) {
    return AnalysisCycleOutcomeItem(
      agentRunId: (json['agent_run_id'] ?? '').toString(),
      symbol: (json['symbol'] ?? '').toString(),
      status: (json['status'] ?? '').toString(),
      signalStatus: json['signal_status']?.toString(),
      errorMessage: json['error_message']?.toString(),
    );
  }
}

class AnalysisCycleSummary {
  const AnalysisCycleSummary({
    required this.skippedLocked,
    required this.killSwitchActive,
    required this.timeframe,
    required this.items,
  });

  final bool skippedLocked;
  final bool killSwitchActive;
  final String timeframe;
  final List<AnalysisCycleOutcomeItem> items;

  factory AnalysisCycleSummary.fromJson(Map<String, dynamic> json) {
    final rawItems = json['items'] as List<dynamic>? ?? const [];
    return AnalysisCycleSummary(
      skippedLocked: json['skipped_locked'] == true,
      killSwitchActive: json['kill_switch_active'] == true,
      timeframe: (json['timeframe'] ?? '4h').toString(),
      items: rawItems
          .whereType<Map<String, dynamic>>()
          .map(AnalysisCycleOutcomeItem.fromJson)
          .toList(),
    );
  }
}

class MonitorCycleSummary {
  const MonitorCycleSummary({
    required this.skippedLocked,
    required this.expiredSignalsCount,
    required this.stopLossTriggered,
    required this.takeProfitTriggered,
    required this.killSwitchTriggered,
  });

  final bool skippedLocked;
  final int expiredSignalsCount;
  final int stopLossTriggered;
  final int takeProfitTriggered;
  final bool killSwitchTriggered;

  factory MonitorCycleSummary.fromJson(Map<String, dynamic> json) {
    final mtm = json['mark_to_market'] as Map<String, dynamic>?;
    return MonitorCycleSummary(
      skippedLocked: json['skipped_locked'] == true,
      expiredSignalsCount:
          (json['expired_signals_count'] as num?)?.toInt() ?? 0,
      stopLossTriggered:
          (mtm?['stop_loss_triggered'] as num?)?.toInt() ?? 0,
      takeProfitTriggered:
          (mtm?['take_profit_triggered'] as num?)?.toInt() ?? 0,
      killSwitchTriggered: mtm?['kill_switch_triggered'] == true,
    );
  }
}
