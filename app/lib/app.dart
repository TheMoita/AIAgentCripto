import 'package:flutter/material.dart';

import 'core/theme/phantom_theme.dart';
import 'screens/home_shell.dart';
import 'state/app_controller.dart';

class AIAgentCriptoApp extends StatelessWidget {
  const AIAgentCriptoApp({super.key, required this.controller});

  final AppController controller;

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'CAIA',
      debugShowCheckedModeBanner: false,
      theme: buildPhantomTheme(),
      home: HomeShell(controller: controller),
    );
  }
}
