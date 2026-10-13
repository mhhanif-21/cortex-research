// Purpose: menyediakan shell utama empat tab dengan dock melayang dan pintasan utama.
// Empat tab utama tetap hidup dalam IndexedStack; Explore dan Notifications dibuka dari tombol shell.

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../features/notifications/notification_badge.dart';
import '../navigation/app_routes.dart';
import '../theme/app_theme.dart';

class PrimaryNavigationShell extends StatefulWidget {
  const PrimaryNavigationShell({
    super.key,
    required this.currentPath,
    required this.tabs,
    required this.onNotificationsRequested,
    this.onExploreRequested,
    this.notificationBadge,
  });

  final String currentPath;

  /// Isi keempat tab utama dengan urutan sama seperti daftar path di shell.
  final List<Widget> tabs;
  final VoidCallback onNotificationsRequested;
  final VoidCallback? onExploreRequested;
  final NotificationBadgeController? notificationBadge;

  @override
  State<PrimaryNavigationShell> createState() => _PrimaryNavigationShellState();
}

class _PrimaryNavigationShellState extends State<PrimaryNavigationShell> {
  static const _paths = <String>[
    AppRoutes.today,
    AppRoutes.pending,
    AppRoutes.library,
    AppRoutes.settings,
  ];

  late int _selectedIndex;
  late List<Widget?> _mountedTabs;

  @override
  void initState() {
    super.initState();
    assert(
      widget.tabs.length == _paths.length,
      'PrimaryNavigationShell memerlukan tepat empat tab.',
    );
    final initial = _paths.indexOf(widget.currentPath);
    _selectedIndex = initial < 0 ? 0 : initial;
    _mountedTabs = List<Widget?>.filled(widget.tabs.length, null);
    _mountedTabs[_selectedIndex] = widget.tabs[_selectedIndex];
  }

  /// Mengaktifkan tab tujuan tanpa push rute; tab yang belum pernah dibuka dibangun saat itu juga.
  void _select(int index) {
    if (index == _selectedIndex) return;
    HapticFeedback.selectionClick();
    setState(() {
      _selectedIndex = index;
      _mountedTabs[index] ??= widget.tabs[index];
    });
  }

  /// Menangani tombol kembali: kembali ke tab Today, atau keluar bila sudah di Today.
  void _handleBack() {
    if (_selectedIndex != 0) {
      _select(0);
      return;
    }
    SystemNavigator.pop();
  }

  /// Menyusun IndexedStack lazy: tab yang belum dibuka tetap kosong agar tidak memuat data lebih awal.
  Widget _buildTabStack() {
    return IndexedStack(
      index: _selectedIndex,
      children: <Widget>[
        for (var i = 0; i < widget.tabs.length; i++)
          _mountedTabs[i] ?? const SizedBox.shrink(),
      ],
    );
  }

  String _tabDisplayLabel(int index) {
    return switch (index) {
      0 => 'Today',
      1 => 'Activity',
      2 => 'Library',
      3 => 'Settings',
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
    return NotificationBadgeScope(
      controller: widget.notificationBadge,
      child: _buildShell(context),
    );
  }

  Widget _buildShell(BuildContext context) {
    return LayoutBuilder(
      builder: (context, constraints) {
        final useRail = constraints.maxWidth >= 840;
        return PopScope(
          canPop: false,
          onPopInvokedWithResult: (didPop, _) {
            if (didPop) return;
            _handleBack();
          },
          child: Scaffold(
            body: SafeArea(
              bottom: false,
              child: useRail
                  ? Row(
                      children: <Widget>[
                        _buildRail(context),
                        const VerticalDivider(
                          width: 1,
                          color: AppColors.borderSoft,
                        ),
                        Expanded(child: _buildTabStack()),
                      ],
                    )
                  : _buildTabStack(),
            ),
            bottomNavigationBar: useRail ? null : _buildBottomNav(context),
          ),
        );
      },
    );
  }

  Widget _buildRail(BuildContext context) {
    final hasUnread =
        NotificationBadgeScope.maybeOf(context)?.hasUnread ?? false;
    return NavigationRail(
      selectedIndex: _selectedIndex,
      onDestinationSelected: _select,
      backgroundColor: AppColors.surface,
      leading: Column(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          const SizedBox(height: 8),
          if (widget.onExploreRequested != null)
            _TopBarIconButton(
              tooltip: 'Explore',
              icon: Icons.explore_outlined,
              onPressed: widget.onExploreRequested!,
            ),
          _TopBarIconButton(
            tooltip: 'Notifications',
            icon: Icons.notifications_outlined,
            showBadge: hasUnread,
            badgeKey: const ValueKey('notification-unread-badge-rail'),
            onPressed: widget.onNotificationsRequested,
          ),
          const SizedBox(height: 8),
        ],
      ),
      labelType: NavigationRailLabelType.all,
      useIndicator: true,
      indicatorColor: AppColors.copperTint,
      destinations: List.generate(4, (i) {
        return NavigationRailDestination(
          icon: Icon(_tabIcon(i, selected: false), color: AppColors.inkSoft),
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
    return SafeArea(
      top: false,
      minimum: const EdgeInsets.only(bottom: 8),
      child: Container(
        key: const ValueKey('primary-floating-dock'),
        margin: const EdgeInsets.symmetric(horizontal: 16),
        decoration: BoxDecoration(
          color: AppColors.surface,
          borderRadius: BorderRadius.circular(24),
          boxShadow: <BoxShadow>[
            BoxShadow(
              color: AppColors.ink.withValues(alpha: 0.12),
              blurRadius: 20,
              offset: const Offset(0, 6),
            ),
          ],
        ),
        child: ClipRRect(
          borderRadius: BorderRadius.circular(24),
          child: NavigationBar(
            selectedIndex: _selectedIndex,
            onDestinationSelected: _select,
            backgroundColor: AppColors.surface,
            indicatorColor: AppColors.copperTint,
            surfaceTintColor: AppColors.transparent,
            shadowColor: AppColors.transparent,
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
          ),
        ),
      ),
    );
  }
}

/// Round icon button used in top bars and navigation rail leading area.
class _TopBarIconButton extends StatelessWidget {
  const _TopBarIconButton({
    required this.icon,
    required this.onPressed,
    this.tooltip,
    this.showBadge = false,
    this.badgeKey,
  });

  final IconData icon;
  final VoidCallback onPressed;
  final String? tooltip;
  final bool showBadge;
  final Key? badgeKey;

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
          if (showBadge)
            Positioned(top: -2, right: -2, child: _UnreadDot(dotKey: badgeKey)),
        ],
      ),
    );
  }
}

/// Titik penanda notifikasi belum dibaca yang dipakai ulang lintas header.
class _UnreadDot extends StatelessWidget {
  const _UnreadDot({this.dotKey});

  final Key? dotKey;

  @override
  Widget build(BuildContext context) {
    return Container(
      key: dotKey,
      width: 8,
      height: 8,
      decoration: BoxDecoration(
        color: AppColors.terracotta,
        shape: BoxShape.circle,
        border: Border.all(color: AppColors.surface, width: 1.5),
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
    this.onNotificationsRequested,
    this.hasUnreadNotification,
    this.bottom,
    this.actions = const [],
  });

  final Widget title;
  final VoidCallback? onExploreRequested;
  final VoidCallback? onNotificationsRequested;

  /// Bila null, status unread diambil dari NotificationBadgeScope terdekat.
  final bool? hasUnreadNotification;
  final PreferredSizeWidget? bottom;
  final List<Widget> actions;

  @override
  Size get preferredSize =>
      Size.fromHeight(kToolbarHeight + (bottom?.preferredSize.height ?? 0));

  @override
  Widget build(BuildContext context) {
    final hasUnread =
        hasUnreadNotification ??
        NotificationBadgeScope.maybeOf(context)?.hasUnread ??
        false;
    return AppBar(
      title: title,
      backgroundColor: AppColors.surface,
      surfaceTintColor: AppColors.transparent,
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
        if (onNotificationsRequested != null)
          Stack(
            clipBehavior: Clip.none,
            children: [
              IconButton(
                key: const ValueKey('notification-bell'),
                tooltip: 'Notifications',
                onPressed: () {
                  HapticFeedback.lightImpact();
                  onNotificationsRequested!();
                },
                icon: const Icon(Icons.notifications_outlined, size: 22),
              ),
              if (hasUnread)
                const Positioned(
                  top: 8,
                  right: 8,
                  child: _UnreadDot(
                    dotKey: ValueKey('notification-unread-badge'),
                  ),
                ),
            ],
          ),
        const SizedBox(width: 4),
      ],
    );
  }
}
