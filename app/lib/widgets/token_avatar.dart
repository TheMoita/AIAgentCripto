import 'package:flutter/material.dart';

class TokenAvatar extends StatelessWidget {
  const TokenAvatar({
    super.key,
    required this.symbol,
    this.size = 38,
  });

  final String symbol;
  final double size;

  static const Map<String, Color> _knownColors = {
    'BTC': Color(0xFFF7931A),
    'ETH': Color(0xFF627EEA),
    'SOL': Color(0xFF9945FF),
    'BNB': Color(0xFFF0B90B),
    'HYPE': Color(0xFF2DD4BF),
    'XRP': Color(0xFF38BDF8),
    'ADA': Color(0xFF60A5FA),
    'AVAX': Color(0xFFE84142),
    'DOGE': Color(0xFFC2A633),
    'LINK': Color(0xFF3B82F6),
    'SUI': Color(0xFF4DA2FF),
  };

  static const List<Color> _palette = [
    Color(0xFFAB9FF2),
    Color(0xFF38BDF8),
    Color(0xFF2DD4BF),
    Color(0xFFF472B6),
    Color(0xFFFBBF24),
    Color(0xFFA78BFA),
    Color(0xFF34D399),
  ];

  String get _baseAsset {
    final base = symbol.split('/').first.trim().toUpperCase();
    return base.isEmpty ? '?' : base;
  }

  String get _initials {
    final base = _baseAsset;
    if (base.length <= 2) {
      return base;
    }
    return base.substring(0, 2);
  }

  Color get _tokenColor {
    final base = _baseAsset;
    final exact = _knownColors[base];
    if (exact != null) {
      return exact;
    }
    var hash = 0;
    for (final unit in base.codeUnits) {
      hash = (hash * 31 + unit) & 0x7fffffff;
    }
    return _palette[hash % _palette.length];
  }

  @override
  Widget build(BuildContext context) {
    final color = _tokenColor;
    return Container(
      width: size,
      height: size,
      alignment: Alignment.center,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        color: color.withValues(alpha: 0.18),
        border: Border.all(color: color.withValues(alpha: 0.40)),
      ),
      child: Text(
        _initials,
        style: TextStyle(
          color: color,
          fontSize: size * 0.34,
          fontWeight: FontWeight.w800,
          letterSpacing: -0.3,
        ),
      ),
    );
  }
}
