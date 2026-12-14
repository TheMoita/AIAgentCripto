import 'package:flutter/material.dart';

import '../state/app_controller.dart';
import 'dashboard_screen.dart';
import 'portfolio_audit_screen.dart';
import 'settings_screen.dart';
import 'signals_screen.dart';

class HomeShell extends StatefulWidget {
  const HomeShell({super.key, required this.controller});

  final AppController controller;

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  int _currentIndex = 0;

  String _titleForIndex(int index, String executionMode) {
    return switch (index) {
      0 => 'Dashboard',
      1 => executionMode == 'AUTONOMOUS' ? 'Sinais · Autónomo' : 'Sinais · Copiloto',
      2 => 'Portfólio & Auditoria',
      _ => 'Definições',
    };
  }

  void _openSettings() {
    setState(() {
      _currentIndex = 3;
    });
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: widget.controller,
      builder: (context, _) {
        final pendingCount = widget.controller.pendingSignals.length;
        final executionMode =
            widget.controller.botConfig?.riskConfig.executionMode ??
            widget.controller.health?.executionMode ??
            'COPILOT';
        final pages = [
          DashboardScreen(
            controller: widget.controller,
            onOpenSettings: _openSettings,
          ),
          SignalsScreen(
            controller: widget.controller,
            onOpenSettings: _openSettings,
          ),
          PortfolioAuditScreen(
            controller: widget.controller,
            onOpenSettings: _openSettings,
          ),
          SettingsScreen(controller: widget.controller),
        ];

        return Scaffold(
          appBar: AppBar(
            title: Text(_titleForIndex(_currentIndex, executionMode)),
            centerTitle: false,
            automaticallyImplyLeading: false,
          ),
          body: IndexedStack(
            index: _currentIndex,
            children: pages,
          ),
          bottomNavigationBar: BottomNavigationBar(
            type: BottomNavigationBarType.fixed,
            currentIndex: _currentIndex,
            onTap: (index) {
              setState(() {
                _currentIndex = index;
              });
            },
            items: [
              const BottomNavigationBarItem(
                icon: Icon(Icons.dashboard_outlined),
                activeIcon: Icon(Icons.dashboard),
                label: 'Dashboard',
              ),
              BottomNavigationBarItem(
                icon: Badge(
                  isLabelVisible: pendingCount > 0,
                  label: Text(pendingCount.toString()),
                  child: const Icon(Icons.bolt_outlined),
                ),
                activeIcon: Badge(
                  isLabelVisible: pendingCount > 0,
                  label: Text(pendingCount.toString()),
                  child: const Icon(Icons.bolt),
                ),
                label: 'Sinais',
              ),
              const BottomNavigationBarItem(
                icon: Icon(Icons.account_balance_wallet_outlined),
                activeIcon: Icon(Icons.account_balance_wallet),
                label: 'Portfólio',
              ),
              const BottomNavigationBarItem(
                icon: Icon(Icons.settings_outlined),
                activeIcon: Icon(Icons.settings),
                label: 'Definições',
              ),
            ],
          ),
        );
      },
    );
  }
}
