/// Pure decimal-safe string formatters for financial values and timestamps.
library;

String? _normalizeNumericString(String? raw) {
  if (raw == null) {
    return null;
  }
  final trimmed = raw.trim();
  if (trimmed.isEmpty) {
    return null;
  }
  return trimmed;
}

({bool negative, String intPart, String fracPart})? _splitDecimal(String? raw) {
  final cleaned = _normalizeNumericString(raw);
  if (cleaned == null) {
    return null;
  }

  var body = cleaned;
  var negative = false;
  if (body.startsWith('-')) {
    negative = true;
    body = body.substring(1);
  } else if (body.startsWith('+')) {
    body = body.substring(1);
  }

  if (body.isEmpty) {
    return null;
  }

  final parts = body.split('.');
  if (parts.length > 2) {
    return null;
  }
  final rawInt = parts[0].isEmpty ? '0' : parts[0];
  final rawFrac = parts.length == 2 ? parts[1] : '';

  if (!RegExp(r'^\d+$').hasMatch(rawInt)) {
    return null;
  }
  if (rawFrac.isNotEmpty && !RegExp(r'^\d+$').hasMatch(rawFrac)) {
    return null;
  }

  final trimmedInt = rawInt.replaceFirst(RegExp(r'^0+(?=\d)'), '');
  return (
    negative: negative && !(trimmedInt == '0' && !RegExp(r'[1-9]').hasMatch(rawFrac)),
    intPart: trimmedInt,
    fracPart: rawFrac,
  );
}

String formatDecimal(
  String? raw, {
  int minDecimals = 2,
  int maxDecimals = 4,
}) {
  final parsed = _splitDecimal(raw);
  if (parsed == null) {
    return '--';
  }

  var frac = parsed.fracPart.replaceFirst(RegExp(r'0+$'), '');
  if (frac.length > maxDecimals) {
    frac = frac.substring(0, maxDecimals);
    frac = frac.replaceFirst(RegExp(r'0+$'), '');
  }
  if (frac.length < minDecimals) {
    frac = frac.padRight(minDecimals, '0');
  }

  final sign = parsed.negative ? '-' : '';
  if (frac.isEmpty) {
    return '$sign${parsed.intPart}';
  }
  return '$sign${parsed.intPart}.$frac';
}

String? _roundDecimalString(String? raw, int decimals) {
  final parsed = _splitDecimal(raw);
  if (parsed == null) {
    return null;
  }
  final paddedFrac = parsed.fracPart.padRight(decimals + 1, '0');
  final keptFrac = paddedFrac.substring(0, decimals);
  final roundDigit = int.parse(paddedFrac[decimals]);
  final combinedDigits = '${parsed.intPart}$keptFrac';
  var scaled = BigInt.parse(combinedDigits);
  if (roundDigit >= 5) {
    scaled += BigInt.one;
  }
  if (scaled == BigInt.zero) {
    return decimals > 0 ? '0.${'0' * decimals}' : '0';
  }
  final sign = parsed.negative ? '-' : '';
  if (decimals == 0) {
    return '$sign$scaled';
  }
  final s = scaled.toString().padLeft(decimals + 1, '0');
  final splitAt = s.length - decimals;
  return '$sign${s.substring(0, splitAt)}.${s.substring(splitAt)}';
}

String formatUsdt(String? raw, {int decimals = 2}) {
  final formatted = formatDecimal(
    raw,
    minDecimals: decimals,
    maxDecimals: decimals < 4 ? 4 : decimals,
  );
  if (formatted == '--') {
    return '--';
  }
  return '$formatted USDT';
}

String formatSignedUsdt(String? raw) {
  final parsed = _splitDecimal(raw);
  if (parsed == null) {
    return '--';
  }
  final formatted = formatDecimal(raw, minDecimals: 2, maxDecimals: 4);
  if (formatted == '--') {
    return '--';
  }
  if (parsed.negative || formatted == '0.00') {
    return '$formatted USDT';
  }
  return '+$formatted USDT';
}

String formatUsdtFixed(String? raw, {int decimals = 2}) {
  final rounded = _roundDecimalString(raw, decimals);
  if (rounded == null) {
    return '--';
  }
  return '$rounded USDT';
}

String formatSignedUsdtFixed(String? raw, {int decimals = 2}) {
  final rounded = _roundDecimalString(raw, decimals);
  if (rounded == null) {
    return '--';
  }
  final zero = decimals > 0 ? '0.${'0' * decimals}' : '0';
  if (rounded.startsWith('-') || rounded == zero) {
    return '$rounded USDT';
  }
  return '+$rounded USDT';
}

/// Converts a ratio string like "0.03" into "3.00%" without floating-point drift.
String formatPercent(String? rawRatio, {int decimals = 2}) {
  final parsed = _splitDecimal(rawRatio);
  if (parsed == null) {
    return '--';
  }
  final paddedFrac = parsed.fracPart.padRight(2, '0');
  final shiftedInt = '${parsed.intPart}${paddedFrac.substring(0, 2)}';
  final shiftedFrac = paddedFrac.substring(2);
  final shiftedRaw =
      '${parsed.negative ? '-' : ''}$shiftedInt${shiftedFrac.isEmpty ? '' : '.$shiftedFrac'}';
  final formatted = formatDecimal(
    shiftedRaw,
    minDecimals: decimals,
    maxDecimals: decimals,
  );
  return formatted == '--' ? '--' : '$formatted%';
}

String formatRemainingTtl(DateTime? expiresAt, {DateTime? now}) {
  if (expiresAt == null) {
    return 'Sem TTL';
  }
  final ref = (now ?? DateTime.now().toUtc()).toUtc();
  final diff = expiresAt.toUtc().difference(ref);
  if (diff.isNegative || diff.inSeconds == 0) {
    return 'Expirado';
  }
  if (diff.inMinutes < 1) {
    return 'Expira em ${diff.inSeconds}s';
  }
  if (diff.inHours < 1) {
    return 'Expira em ${diff.inMinutes}m';
  }
  final remMinutes = diff.inMinutes % 60;
  return 'Expira em ${diff.inHours}h ${remMinutes}m';
}

DateTime? parseUtcDateTime(dynamic value) {
  if (value == null) {
    return null;
  }
  var raw = value.toString().trim();
  if (raw.isEmpty) {
    return null;
  }
  final hasTz = RegExp(
    r'(Z|[+-]\d{2}:?\d{2})$',
    caseSensitive: false,
  ).hasMatch(raw);
  if (!hasTz) {
    raw = '${raw.replaceFirst(' ', 'T')}Z';
  }
  return DateTime.tryParse(raw)?.toUtc();
}

String formatTokenCount(int? totalTokens) {
  if (totalTokens == null) {
    return '--';
  }
  if (totalTokens >= 1000) {
    final k = totalTokens / 1000.0;
    final raw = k >= 10 ? k.toStringAsFixed(0) : k.toStringAsFixed(1);
    final compact = raw.endsWith('.0')
        ? raw.substring(0, raw.length - 2)
        : raw;
    return '${compact}k tok';
  }
  return '$totalTokens tok';
}

String formatShortDateTime(DateTime? dt) {
  if (dt == null) {
    return '--';
  }
  final local = dt.toLocal();
  final day = local.day.toString().padLeft(2, '0');
  final month = local.month.toString().padLeft(2, '0');
  final hour = local.hour.toString().padLeft(2, '0');
  final min = local.minute.toString().padLeft(2, '0');
  return '$day/$month $hour:$min';
}

bool isNegativeDecimal(String? raw) {
  final parsed = _splitDecimal(raw);
  return parsed?.negative ?? false;
}

bool isPositiveDecimal(String? raw) {
  final parsed = _splitDecimal(raw);
  if (parsed == null || parsed.negative) {
    return false;
  }
  return parsed.intPart != '0' || RegExp(r'[1-9]').hasMatch(parsed.fracPart);
}

String formatLatency(int latencyMs) {
  if (latencyMs >= 1000) {
    return '${(latencyMs / 1000.0).toStringAsFixed(1)}s';
  }
  return '$latencyMs ms';
}

String formatQuantity(String? raw) {
  final parsed = _splitDecimal(raw);
  if (parsed == null) {
    return '--';
  }
  final numeric = double.tryParse(raw!.trim())?.abs() ?? 0.0;
  final maxDecimals = numeric > 0 && numeric < 0.01 ? 6 : 4;
  return formatDecimal(raw, minDecimals: 0, maxDecimals: maxDecimals);
}

String formatTradeCount(int count) {
  return count == 1 ? '1 trade' : '$count trades';
}
