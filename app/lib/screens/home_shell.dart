import 'package:flutter/material.dart';

import '../core/theme/phantom_theme.dart';
import '../state/app_controller.dart';
import '../widgets/floating_nav_island.dart';
import 'calendar_screen.dart';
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
  PortfolioAuditTab _portfolioTab = PortfolioAuditTab.positions;

  void _openPortfolioPositions() {
    setState(() {
      _portfolioTab = PortfolioAuditTab.positions;
      _currentIndex = 2;
    });
  }

  void _openSettings() {
    setState(() {
      _currentIndex = 4;
    });
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: widget.controller,
      builder: (context, _) {
        final pendingCount = widget.controller.pendingSignals.length;
        final pages = [
          DashboardScreen(
            controller: widget.controller,
            onOpenSettings: _openSettings,
            onOpenPortfolio: _openPortfolioPositions,
          ),
          SignalsScreen(
            controller: widget.controller,
            onOpenSettings: _openSettings,
          ),
          PortfolioAuditScreen(
            controller: widget.controller,
            onOpenSettings: _openSettings,
            selectedTab: _portfolioTab,
            onTabChanged: (tab) {
              setState(() {
                _portfolioTab = tab;
              });
            },
          ),
          CalendarScreen(
            controller: widget.controller,
            onOpenSettings: _openSettings,
          ),
          SettingsScreen(controller: widget.controller),
        ];

        return Scaffold(
          backgroundColor: PhantomColors.background,
          extendBody: true,
          body: Stack(
            children: [
              Positioned.fill(
                child: IndexedStack(
                  index: _currentIndex,
                  children: pages,
                ),
              ),
              Align(
                alignment: Alignment.bottomCenter,
                child: FloatingNavIsland(
                  selectedIndex: _currentIndex,
                  pendingSignalsCount: pendingCount,
                  cycleRunning: widget.controller.isCycleRunning,
                  onSelected: (index) {
                    setState(() {
                      _currentIndex = index;
                    });
                  },
                ),
              ),
            ],
          ),
        );
      },
    );
  }
}
