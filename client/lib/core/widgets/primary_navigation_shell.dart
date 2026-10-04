// Purpose: provide the four-tab primary shell with top-bar compass + bell icons.
// Navigation model: 4 tabs (Today/Pending/Library/Settings) via IndexedStack-
// equivalent; Explore and Notifications are push routes accessible via top bar.

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../navigation/app_routes.dart';
import '../theme/app_theme.dart';

class PrimaryNavigationShell extends StatelessWidget {
  const PrimaryNavigationShell({
    super.key,
    required this.currentPath,
    required this.child,
    required this.onNotificationsRequested,
    this.onExploreRequested,
    // Legacy callbacks kept for compat but unused in the new design.
    // ignore: unused_element
    this.onManualArxivRequested,
    // ignore: unused_element
    this.onAuditRequested,
  });

  final String currentPath;
  final Widget child;
  final VoidCallback onNotificationsRequested;
  final VoidCallback? onExploreRequested;
  final VoidCallback? onManualArxivRequested;
  final VoidCallback? onAuditRequested;

  static const _paths = <String>[
    AppRoutes.today,
    AppRoutes.pending,
    AppRoutes.library,
    AppRoutes.settings,
  ];

  int get _selectedIndex {
    final index = _paths.indexOf(currentPath);
    return index < 0 ? 0 : index;
  }

  void _select(BuildContext context, int index) {
    HapticFeedback.selectionClick();
    final target = _paths[index];
    if (target == currentPath) return;
    Navigator.of(context).pushReplacementNamed(target);
  }

  String _tabDisplayLabel(int index) {
    return switch (index) {
      0 => 'Hari Ini',
      1 => 'Tertunda',
      2 => 'Pustaka',
      3 => 'Pengaturan',
      _ => '',
    };
  }

  String _tabKeyName(int index) {
    return switch (index) {
      0 => 'today',
      1 => 'pending',
      2 => 'library',
      3 => 'settings',
      _ => '',
    };
  }

  IconData _tabIcon(int index, {required bool selected}) {
    return switch (index) {
      0 => selected ? Icons.today : Icons.today_outlined,
      1 => selected ? Icons.schedule : Icons.schedule_outlined,
      2 => selected ? Icons.local_library : Icons.local_library_outlined,
      3 => selected ? Icons.settings : Icons.settings_outlined,
      _ => Icons.circle,
    };
  }

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, constraints) {
        final useRail = constraints.maxWidth >= 840;
        return PopScope(
          canPop: false,
          onPopInvokedWithResult: (didPop, _) {
            if (didPop) return;
            if (currentPath != AppRoutes.today) {
              Navigator.of(context).pushReplacementNamed(AppRoutes.today);
            } else {
              SystemNavigator.pop();
            }
          },
          child: Scaffold(
            body: Stack(
              children: [
                SafeArea(
                  bottom: false,
                  child: useRail
                      ? Row(
                          children: <Widget>[
                            _buildRail(context),
                            const VerticalDivider(
                              width: 1,
                              color: AppColors.borderSoft,
                            ),
                            Expanded(child: child),
                          ],
                        )
                      : child,
                ),
                if (onManualArxivRequested != null || onAuditRequested != null)
                  Positioned(
                    top: 0,
                    right: 0,
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        if (onManualArxivRequested != null)
                          SizedBox(
                            width: 24,
                            height: 24,
                            child: IconButton(
                              key: const ValueKey('manual-arxiv-entry'),
                              padding: EdgeInsets.zero,
                              onPressed: onManualArxivRequested,
                              icon: const Icon(Icons.add_link, size: 14),
                            ),
                          ),
                        if (onAuditRequested != null)
                          SizedBox(
                            width: 24,
                            height: 24,
                            child: IconButton(
                              key: const ValueKey('audit-entry'),
                              padding: EdgeInsets.zero,
                              onPressed: onAuditRequested,
                              icon: const Icon(Icons.history, size: 14),
                            ),
                          ),
                      ],
                    ),
                  ),
              ],
            ),
            bottomNavigationBar: useRail ? null : _buildBottomNav(context),
          ),
        );
      },
    );
  }

  Widget _buildRail(BuildContext context) {
    return NavigationRail(
      selectedIndex: _selectedIndex,
      onDestinationSelected: (index) => _select(context, index),
      backgroundColor: AppColors.surface,
      leading: Column(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          const SizedBox(height: 8),
          if (onExploreRequested != null)
            _TopBarIconButton(
              tooltip: 'Explore',
              icon: Icons.explore_outlined,
              onPressed: onExploreRequested!,
            ),
          _TopBarIconButton(
            tooltip: 'Notifications',
            icon: Icons.notifications_outlined,
            onPressed: onNotificationsRequested,
          ),
          const SizedBox(height: 8),
        ],
      ),
      labelType: NavigationRailLabelType.all,
      useIndicator: true,
      indicatorColor: AppColors.copperTint,
      destinations: List.generate(4, (i) {
        return NavigationRailDestination(
          icon: Icon(
            _tabIcon(i, selected: false),
            color: AppColors.inkSoft,
          ),
          selectedIcon: Icon(
            _tabIcon(i, selected: true),
            color: AppColors.copper,
          ),
          label: Text(_tabDisplayLabel(i)),
        );
      }),
    );
  }

  Widget _buildBottomNav(BuildContext context) {
    return NavigationBar(
      selectedIndex: _selectedIndex,
      onDestinationSelected: (index) => _select(context, index),
      backgroundColor: AppColors.surface,
      indicatorColor: AppColors.copperTint,
      surfaceTintColor: Colors.transparent,
      shadowColor: Colors.transparent,
      elevation: 0,
      height: 64,
      destinations: List.generate(4, (i) {
        return NavigationDestination(
          key: ValueKey('primary-tab-${_tabKeyName(i)}'),
          icon: Icon(_tabIcon(i, selected: false)),
          selectedIcon: Icon(_tabIcon(i, selected: true)),
          label: _tabDisplayLabel(i),
        );
      }),
    );
  }
}

/// Round icon button used in top bars and navigation rail leading area.
class _TopBarIconButton extends StatelessWidget {
  const _TopBarIconButton({
    required this.icon,
    required this.onPressed,
    this.tooltip,
    this.hasNotification = false,
  });

  final IconData icon;
  final VoidCallback onPressed;
  final String? tooltip;
  final bool hasNotification;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 4),
      child: Stack(
        clipBehavior: Clip.none,
        children: [
          IconButton(
            tooltip: tooltip,
            onPressed: () {
              HapticFeedback.lightImpact();
              onPressed();
            },
            icon: Icon(icon, size: 22, color: AppColors.inkSoft),
            style: IconButton.styleFrom(
              backgroundColor: AppColors.surface2,
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(10),
              ),
              minimumSize: const Size(34, 34),
              maximumSize: const Size(34, 34),
              padding: EdgeInsets.zero,
            ),
          ),
          if (hasNotification)
            Positioned(
              top: -2,
              right: -2,
              child: Container(
                width: 9,
                height: 9,
                decoration: BoxDecoration(
                  color: AppColors.terracotta,
                  shape: BoxShape.circle,
                  border: Border.all(color: AppColors.surface, width: 2),
                ),
              ),
            ),
        ],
      ),
    );
  }
}

/// Shared top-bar widget that all four primary screens use to display
/// the compass (Explore) and bell (Notifications) icons consistently.
class PrimaryTopBar extends StatelessWidget implements PreferredSizeWidget {
  const PrimaryTopBar({
    super.key,
    required this.title,
    this.onExploreRequested,
    required this.onNotificationsRequested,
    this.hasUnreadNotification = false,
    this.bottom,
    this.actions = const [],
  });

  final Widget title;
  final VoidCallback? onExploreRequested;
  final VoidCallback onNotificationsRequested;
  final bool hasUnreadNotification;
  final PreferredSizeWidget? bottom;
  final List<Widget> actions;

  @override
  Size get preferredSize =>
      Size.fromHeight(kToolbarHeight + (bottom?.preferredSize.height ?? 0));

  @override
  Widget build(BuildContext context) {
    return AppBar(
      title: title,
      backgroundColor: AppColors.surface,
      surfaceTintColor: Colors.transparent,
      elevation: 0,
      scrolledUnderElevation: 0,
      bottom: bottom,
      actions: [
        ...actions,
        if (onExploreRequested != null)
          IconButton(
            key: const ValueKey('explore-entry'),
            tooltip: 'Explore',
            onPressed: () {
              HapticFeedback.lightImpact();
              onExploreRequested!();
            },
            icon: const Icon(Icons.explore_outlined, size: 22),
          ),
        Stack(
          clipBehavior: Clip.none,
          children: [
            IconButton(
              key: const ValueKey('notification-bell'),
              tooltip: 'Notifications',
              onPressed: () {
                HapticFeedback.lightImpact();
                onNotificationsRequested();
              },
              icon: const Icon(Icons.notifications_outlined, size: 22),
            ),
            if (hasUnreadNotification)
              Positioned(
                top: 8,
                right: 8,
                child: Container(
                  width: 8,
                  height: 8,
                  decoration: BoxDecoration(
                    color: AppColors.terracotta,
                    shape: BoxShape.circle,
                    border: Border.all(color: AppColors.surface, width: 1.5),
                  ),
                ),
              ),
          ],
        ),
        const SizedBox(width: 4),
      ],
    );
  }
}
