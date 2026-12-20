import 'dart:ui';

import 'package:flutter/material.dart';

import '../core/theme/phantom_theme.dart';

class _NavItemSpec {
  const _NavItemSpec({
    required this.key,
    required this.icon,
    required this.label,
  });

  final Key key;
  final IconData icon;
  final String label;
}

class FloatingNavIsland extends StatelessWidget {
  const FloatingNavIsland({
    super.key,
    required this.selectedIndex,
    required this.onSelected,
    this.pendingSignalsCount = 0,
    this.cycleRunning = false,
  });

  final int selectedIndex;
  final ValueChanged<int> onSelected;
  final int pendingSignalsCount;
  final bool cycleRunning;

  static const List<_NavItemSpec> _items = [
    _NavItemSpec(
      key: Key('nav_tab_dashboard'),
      icon: Icons.dashboard_rounded,
      label: 'Dashboard',
    ),
    _NavItemSpec(
      key: Key('nav_tab_signals'),
      icon: Icons.bolt_rounded,
      label: 'Sinais',
    ),
    _NavItemSpec(
      key: Key('nav_tab_portfolio'),
      icon: Icons.account_balance_wallet_rounded,
      label: 'Portfólio',
    ),
    _NavItemSpec(
      key: Key('nav_tab_calendar'),
      icon: Icons.calendar_month_rounded,
      label: 'Calendário',
    ),
    _NavItemSpec(
      key: Key('nav_tab_settings'),
      icon: Icons.tune_rounded,
      label: 'Definições',
    ),
  ];

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      top: false,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(10, 0, 10, 12),
        child: DecoratedBox(
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(32),
            boxShadow: [
              BoxShadow(
                color: Colors.black.withValues(alpha: 0.45),
                blurRadius: 20,
                offset: const Offset(0, 8),
              ),
            ],
          ),
          child: ClipRRect(
            borderRadius: BorderRadius.circular(32),
            child: BackdropFilter(
              filter: ImageFilter.blur(sigmaX: 14, sigmaY: 14),
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 6),
                decoration: BoxDecoration(
                  color: PhantomColors.islandBackground.withValues(alpha: 0.88),
                  borderRadius: BorderRadius.circular(32),
                  border: Border.all(color: PhantomColors.islandBorder),
                ),
                child: FittedBox(
                  fit: BoxFit.scaleDown,
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: List.generate(_items.length, (index) {
                      final item = _items[index];
                      final isSelected = index == selectedIndex;
                      final showPendingBadge =
                          index == 1 && pendingSignalsCount > 0;
                      final showCycleDot = index == 0 && cycleRunning;

                      return Semantics(
                        label: item.label,
                        button: true,
                        selected: isSelected,
                        child: Tooltip(
                          message: item.label,
                          child: InkWell(
                            key: item.key,
                            borderRadius: BorderRadius.circular(24),
                            onTap: () => onSelected(index),
                            child: AnimatedContainer(
                              duration: const Duration(milliseconds: 220),
                              curve: Curves.easeOutCubic,
                              padding: EdgeInsets.symmetric(
                                horizontal: isSelected ? 10 : 8,
                                vertical: 9,
                              ),
                            decoration: BoxDecoration(
                              color: isSelected
                                  ? PhantomColors.accent.withValues(alpha: 0.18)
                                  : Colors.transparent,
                              borderRadius: BorderRadius.circular(24),
                            ),
                            child: AnimatedSize(
                              duration: const Duration(milliseconds: 200),
                              curve: Curves.easeOutCubic,
                              child: Row(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  Stack(
                                    clipBehavior: Clip.none,
                                    children: [
                                      Icon(
                                        item.icon,
                                        size: isSelected ? 19 : 20,
                                        color: isSelected
                                            ? PhantomColors.accent
                                            : PhantomColors.inactiveIcon,
                                      ),
                                      if (showPendingBadge)
                                        Positioned(
                                          top: -4,
                                          right: -6,
                                          child: Container(
                                            padding: const EdgeInsets.symmetric(
                                              horizontal: 4,
                                              vertical: 1,
                                            ),
                                            decoration: BoxDecoration(
                                              color: PhantomColors.accentStrong,
                                              borderRadius:
                                                  BorderRadius.circular(999),
                                            ),
                                            child: Text(
                                              pendingSignalsCount > 9
                                                  ? '9+'
                                                  : '$pendingSignalsCount',
                                              style: const TextStyle(
                                                fontSize: 9,
                                                fontWeight: FontWeight.w800,
                                                color: Colors.white,
                                              ),
                                            ),
                                          ),
                                        ),
                                      if (showCycleDot)
                                        const Positioned(
                                          top: -3,
                                          right: -4,
                                          child: _PulsingCycleDot(
                                            key: Key('island_cycle_dot'),
                                          ),
                                        ),
                                    ],
                                  ),
                                  if (isSelected) ...[
                                    const SizedBox(width: 6),
                                    Text(
                                      item.label,
                                      maxLines: 1,
                                      softWrap: false,
                                      style: const TextStyle(
                                        fontSize: 12,
                                        fontWeight: FontWeight.w700,
                                        color: PhantomColors.accent,
                                      ),
                                    ),
                                  ],
                                ],
                              ),
                            ),
                          ),
                        ),
                      ),
                    );
                  }),
                ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _PulsingCycleDot extends StatefulWidget {
  const _PulsingCycleDot({super.key});

  @override
  State<_PulsingCycleDot> createState() => _PulsingCycleDotState();
}

class _PulsingCycleDotState extends State<_PulsingCycleDot>
    with SingleTickerProviderStateMixin {
  late final AnimationController _controller;

  @override
  void initState() {
    super.initState();
    _controller = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 900),
    )..repeat(reverse: true);
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return FadeTransition(
      opacity: Tween<double>(begin: 0.45, end: 1.0).animate(_controller),
      child: Container(
        width: 8,
        height: 8,
        decoration: BoxDecoration(
          shape: BoxShape.circle,
          color: PhantomColors.accent,
          boxShadow: [
            BoxShadow(
              color: PhantomColors.accent.withValues(alpha: 0.7),
              blurRadius: 6,
            ),
          ],
        ),
      ),
    );
  }
}
