// Purpose: provide the four-area responsive client shell and notification entry.
// Boundary: feature screens remain responsible for their own typed data state;
// this shell owns only allowlisted primary navigation.

import 'package:flutter/material.dart';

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
        return Scaffold(
          body: useRail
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
                              tooltip: 'Audit',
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
                            tooltip: 'Notifications',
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
                          label: Text('Today'),
                        ),
                        NavigationRailDestination(
                          icon: Icon(Icons.schedule_outlined),
                          selectedIcon: Icon(Icons.schedule),
                          label: Text('Pending'),
                        ),
                        NavigationRailDestination(
                          icon: Icon(Icons.local_library_outlined),
                          selectedIcon: Icon(Icons.local_library),
                          label: Text('Library'),
                        ),
                        NavigationRailDestination(
                          icon: Icon(Icons.settings_outlined),
                          selectedIcon: Icon(Icons.settings),
                          label: Text('Settings'),
                        ),
                      ],
                    ),
                    const VerticalDivider(width: 1),
                    Expanded(child: child),
                  ],
                )
              : child,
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
                      label: 'Today',
                    ),
                    NavigationDestination(
                      key: ValueKey('primary-tab-pending'),
                      icon: Icon(Icons.schedule_outlined),
                      selectedIcon: Icon(Icons.schedule),
                      label: 'Pending',
                    ),
                    NavigationDestination(
                      key: ValueKey('primary-tab-library'),
                      icon: Icon(Icons.local_library_outlined),
                      selectedIcon: Icon(Icons.local_library),
                      label: 'Library',
                    ),
                    NavigationDestination(
                      key: ValueKey('primary-tab-settings'),
                      icon: Icon(Icons.settings_outlined),
                      selectedIcon: Icon(Icons.settings),
                      label: 'Settings',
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
                        tooltip: 'Audit',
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
                      tooltip: 'Notifications',
                      onPressed: onNotificationsRequested,
                      child: const Icon(Icons.notifications_outlined),
                    ),
                  ],
                ),
        );
      },
    );
  }
}
