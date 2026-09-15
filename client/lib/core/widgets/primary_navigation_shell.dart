// Purpose: provide the four-area responsive client shell and notification entry.
// Boundary: feature screens remain responsible for their own typed data state;
// this shell owns only allowlisted primary navigation.

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../navigation/app_routes.dart';

class PrimaryNavigationShell extends StatelessWidget {
  const PrimaryNavigationShell({
    super.key,
    required this.currentPath,
    required this.child,
    required this.onNotificationsRequested,
    this.onManualArxivRequested,
    this.onAuditRequested,
    this.onExploreRequested,
  });

  final String currentPath;
  final Widget child;
  final VoidCallback onNotificationsRequested;
  final VoidCallback? onManualArxivRequested;
  final VoidCallback? onAuditRequested;
  final VoidCallback? onExploreRequested;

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
    final target = _paths[index];
    if (target == currentPath) return;
    Navigator.of(context).pushReplacementNamed(target);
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
            body: SafeArea(
              bottom: false,
              child: useRail
                  ? Row(
                      children: <Widget>[
                        NavigationRail(
                          selectedIndex: _selectedIndex,
                          onDestinationSelected: (index) => _select(context, index),
                          leading: Column(
                            mainAxisSize: MainAxisSize.min,
                            children: <Widget>[
                              if (onManualArxivRequested != null)
                                IconButton(
                                  key: const ValueKey('manual-arxiv-entry'),
                                  tooltip: 'Tambah Arxiv',
                                  onPressed: onManualArxivRequested,
                                  icon: const Icon(Icons.add_link),
                                ),
                              if (onAuditRequested != null)
                                IconButton(
                                  key: const ValueKey('audit-entry'),
                                  tooltip: 'Riwayat Aktivitas',
                                  onPressed: onAuditRequested,
                                  icon: const Icon(Icons.history),
                                ),
                              if (onExploreRequested != null)
                                IconButton(
                                  key: const ValueKey('explore-entry'),
                                  tooltip: 'Jelajahi Paper',
                                  onPressed: onExploreRequested,
                                  icon: const Icon(Icons.explore),
                                ),
                              IconButton(
                                key: const ValueKey('notification-bell'),
                                tooltip: 'Notifikasi',
                                onPressed: onNotificationsRequested,
                                icon: const Icon(Icons.notifications_outlined),
                              ),
                            ],
                          ),
                          labelType: NavigationRailLabelType.all,
                          destinations: const <NavigationRailDestination>[
                            NavigationRailDestination(
                              icon: Icon(Icons.today_outlined),
                              selectedIcon: Icon(Icons.today),
                              label: Text('Hari Ini'),
                            ),
                            NavigationRailDestination(
                              icon: Icon(Icons.schedule_outlined),
                              selectedIcon: Icon(Icons.schedule),
                              label: Text('Tertunda'),
                            ),
                            NavigationRailDestination(
                              icon: Icon(Icons.local_library_outlined),
                              selectedIcon: Icon(Icons.local_library),
                              label: Text('Pustaka'),
                            ),
                            NavigationRailDestination(
                              icon: Icon(Icons.settings_outlined),
                              selectedIcon: Icon(Icons.settings),
                              label: Text('Pengaturan'),
                            ),
                          ],
                        ),
                        const VerticalDivider(width: 1),
                        Expanded(child: child),
                      ],
                    )
                  : child,
            ),
            bottomNavigationBar: useRail
                ? null
                : NavigationBar(
                    selectedIndex: _selectedIndex,
                    onDestinationSelected: (index) => _select(context, index),
                    destinations: const <NavigationDestination>[
                      NavigationDestination(
                        key: ValueKey('primary-tab-today'),
                        icon: Icon(Icons.today_outlined),
                        selectedIcon: Icon(Icons.today),
                        label: 'Hari Ini',
                      ),
                      NavigationDestination(
                        key: ValueKey('primary-tab-pending'),
                        icon: Icon(Icons.schedule_outlined),
                        selectedIcon: Icon(Icons.schedule),
                        label: 'Tertunda',
                      ),
                      NavigationDestination(
                        key: ValueKey('primary-tab-library'),
                        icon: Icon(Icons.local_library_outlined),
                        selectedIcon: Icon(Icons.local_library),
                        label: 'Pustaka',
                      ),
                      NavigationDestination(
                        key: ValueKey('primary-tab-settings'),
                        icon: Icon(Icons.settings_outlined),
                        selectedIcon: Icon(Icons.settings),
                        label: 'Pengaturan',
                      ),
                    ],
                  ),
            floatingActionButton: useRail
                ? null
                : Column(
                    mainAxisSize: MainAxisSize.min,
                    children: <Widget>[
                      if (onManualArxivRequested != null)
                        FloatingActionButton.small(
                          key: const ValueKey('manual-arxiv-entry'),
                          heroTag: 'manual-arxiv-entry',
                          tooltip: 'Tambah Arxiv',
                          onPressed: onManualArxivRequested,
                          child: const Icon(Icons.add_link),
                        ),
                      if (onAuditRequested != null)
                        FloatingActionButton.small(
                          key: const ValueKey('audit-entry'),
                          heroTag: 'audit-entry',
                          tooltip: 'Riwayat Aktivitas',
                          onPressed: onAuditRequested,
                          child: const Icon(Icons.history),
                        ),
                      if (onExploreRequested != null)
                        FloatingActionButton.small(
                          key: const ValueKey('explore-entry'),
                          heroTag: 'explore-entry',
                          tooltip: 'Jelajahi Paper',
                          onPressed: onExploreRequested,
                          child: const Icon(Icons.explore),
                        ),
                      FloatingActionButton.small(
                        key: const ValueKey('notification-bell'),
                        heroTag: 'notification-bell',
                        tooltip: 'Notifikasi',
                        onPressed: onNotificationsRequested,
                        child: const Icon(Icons.notifications_outlined),
                      ),
                    ],
                  ),
          ),
        );
      },
    );
  }
}
