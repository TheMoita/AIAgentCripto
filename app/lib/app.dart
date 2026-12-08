import 'package:flutter/material.dart';

import 'screens/home_shell.dart';
import 'state/app_controller.dart';

class AIAgentCriptoApp extends StatelessWidget {
  const AIAgentCriptoApp({super.key, required this.controller});

  final AppController controller;

  @override
  Widget build(BuildContext context) {
    final colorScheme = ColorScheme.fromSeed(
      seedColor: const Color(0xFF0F766E),
      brightness: Brightness.dark,
    );

    return MaterialApp(
      title: 'AIAgentCripto',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        useMaterial3: true,
        colorScheme: colorScheme,
        cardTheme: CardThemeData(
          elevation: 0,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
            side: BorderSide(color: colorScheme.outlineVariant),
          ),
        ),
      ),
      home: HomeShell(controller: controller),
    );
  }
}
