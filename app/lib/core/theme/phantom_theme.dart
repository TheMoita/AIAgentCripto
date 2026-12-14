import 'package:flutter/material.dart';

abstract final class PhantomColors {
  static const Color background = Color(0xFF111116);
  static const Color surface = Color(0xFF1C1C24);
  static const Color surfaceElevated = Color(0xFF252532);
  static const Color segmentActive = Color(0xFF2D2D3D);
  static const Color islandBackground = Color(0xFF1E1E2A);
  static const Color accent = Color(0xFFAB9FF2);
  static const Color accentStrong = Color(0xFF7C6AF6);
  static const Color textPrimary = Color(0xFFF8F8FC);
  static const Color textSecondary = Color(0xFF9494A6);
  static const Color inactiveIcon = Color(0xFF8E8EA0);
  static const Color positive = Color(0xFF22C55E);
  static const Color negative = Color(0xFFEF4444);
  static const Color warning = Color(0xFFF59E0B);
  static const Color subtleBorder = Color(0x0FFFFFFF);
  static const Color islandBorder = Color(0x14FFFFFF);
}

const double kFloatingNavBottomPadding = 104.0;

TextStyle tabularStyle(
  TextStyle? base, {
  Color? color,
  double? fontSize,
  FontWeight? fontWeight,
}) {
  return (base ?? const TextStyle()).copyWith(
    color: color,
    fontSize: fontSize,
    fontWeight: fontWeight,
    fontFeatures: const [FontFeature.tabularFigures()],
  );
}

ThemeData buildPhantomTheme() {
  const colorScheme = ColorScheme.dark(
    primary: PhantomColors.accent,
    onPrimary: PhantomColors.background,
    secondary: PhantomColors.accentStrong,
    onSecondary: PhantomColors.textPrimary,
    surface: PhantomColors.surface,
    onSurface: PhantomColors.textPrimary,
    onSurfaceVariant: PhantomColors.textSecondary,
    error: PhantomColors.negative,
    onError: Colors.white,
    outlineVariant: PhantomColors.subtleBorder,
  );

  final inputBorder = OutlineInputBorder(
    borderRadius: BorderRadius.circular(14),
    borderSide: const BorderSide(color: PhantomColors.subtleBorder),
  );

  return ThemeData(
    useMaterial3: true,
    brightness: Brightness.dark,
    colorScheme: colorScheme,
    scaffoldBackgroundColor: PhantomColors.background,
    cardTheme: CardThemeData(
      color: PhantomColors.surface,
      surfaceTintColor: Colors.transparent,
      elevation: 0,
      margin: EdgeInsets.zero,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(20),
        side: const BorderSide(color: PhantomColors.subtleBorder),
      ),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: PhantomColors.surfaceElevated,
      border: inputBorder,
      enabledBorder: inputBorder,
      focusedBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(14),
        borderSide: const BorderSide(color: PhantomColors.accent, width: 1.5),
      ),
      labelStyle: const TextStyle(color: PhantomColors.textSecondary),
      hintStyle: const TextStyle(color: PhantomColors.textSecondary),
      contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        backgroundColor: PhantomColors.accent,
        foregroundColor: PhantomColors.background,
        disabledBackgroundColor: PhantomColors.surfaceElevated,
        disabledForegroundColor: PhantomColors.textSecondary,
        textStyle: const TextStyle(fontWeight: FontWeight.w700),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
        ),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        foregroundColor: PhantomColors.textPrimary,
        side: const BorderSide(color: PhantomColors.subtleBorder),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
        ),
      ),
    ),
    textButtonTheme: TextButtonThemeData(
      style: TextButton.styleFrom(
        foregroundColor: PhantomColors.accent,
      ),
    ),
    snackBarTheme: SnackBarThemeData(
      behavior: SnackBarBehavior.floating,
      backgroundColor: PhantomColors.surfaceElevated,
      contentTextStyle: const TextStyle(color: PhantomColors.textPrimary),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(14),
        side: const BorderSide(color: PhantomColors.subtleBorder),
      ),
    ),
    bottomSheetTheme: const BottomSheetThemeData(
      backgroundColor: PhantomColors.surface,
      surfaceTintColor: Colors.transparent,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
    ),
    dialogTheme: DialogThemeData(
      backgroundColor: PhantomColors.surface,
      surfaceTintColor: Colors.transparent,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(22),
        side: const BorderSide(color: PhantomColors.subtleBorder),
      ),
    ),
    dividerTheme: const DividerThemeData(
      color: PhantomColors.subtleBorder,
      thickness: 1,
      space: 1,
    ),
  );
}
