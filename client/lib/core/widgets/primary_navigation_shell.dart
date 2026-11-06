// Purpose: menyediakan shell utama empat tab dengan dock melayang dan pintasan utama.
// Empat tab utama tetap hidup dalam IndexedStack; Explore dan Notifications dibuka dari tombol shell.

import 'package:flutter/material.dart';
import '../ui/research_design.dart';
import '../branding/cortex_brand.dart';
import 'package:flutter/services.dart';

import '../../features/notifications/notification_badge.dart';
import '../navigation/app_routes.dart';
import '../theme/app_theme_tokens.dart';

class PrimaryNavigationShell extends StatefulWidget {
  const PrimaryNavigationShell({
    super.key,
    required this.currentPath,
    required this.tabs,
    required this.onNotificationsRequested,
    this.notificationBadge,
  });

  final String currentPath;

  /// Isi keempat tab utama dengan urutan sama seperti daftar path di shell.
  final List<Widget> tabs;
  final VoidCallback onNotificationsRequested;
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

  /// Menangani tombol kembali: kembali ke tab Home, atau keluar bila sudah di Home.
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
      0 => 'Home',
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
      0 => selected ? Icons.home_rounded : Icons.home_outlined,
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
                        const VerticalDivider(width: 1),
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
    final tokens = context.appThemeTokens;
    final hasUnread =
        NotificationBadgeScope.maybeOf(context)?.hasUnread ?? false;
    return NavigationRail(
      selectedIndex: _selectedIndex,
      onDestinationSelected: _select,
      leading: Column(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          const SizedBox(height: 8),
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
      backgroundColor: tokens.background,
      indicatorColor: tokens.copperTint,
      destinations: List.generate(4, (i) {
        return NavigationRailDestination(
          icon: Icon(_tabIcon(i, selected: false), color: tokens.inkSoft),
          selectedIcon: Icon(_tabIcon(i, selected: true), color: tokens.copper),
          label: Text(_tabDisplayLabel(i)),
        );
      }),
    );
  }

  Widget _buildBottomNav(BuildContext context) {
    final tokens = context.appThemeTokens;
    return SafeArea(
      top: false,
      minimum: const EdgeInsets.only(bottom: 8),
      child: Container(
        key: const ValueKey('primary-floating-dock'),
        margin: const EdgeInsets.symmetric(horizontal: 16),
        decoration: BoxDecoration(
          color: tokens.surface,
          borderRadius: BorderRadius.circular(24),
          border: Border.all(color: tokens.border),
          boxShadow: <BoxShadow>[
            BoxShadow(
              color: tokens.scrim.withValues(alpha: 0.18),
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
            backgroundColor: tokens.surface,
            indicatorColor: tokens.copperTint,
            surfaceTintColor: tokens.surface,
            shadowColor: tokens.scrim,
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
    final tokens = context.appThemeTokens;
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
            icon: Icon(icon, size: 22, color: tokens.inkSoft),
            style: IconButton.styleFrom(
              backgroundColor: tokens.surface2,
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
    final tokens = context.appThemeTokens;
    return Container(
      key: dotKey,
      width: 8,
      height: 8,
      decoration: BoxDecoration(
        color: tokens.terracotta,
        shape: BoxShape.circle,
        border: Border.all(color: tokens.surface, width: 1.5),
      ),
    );
  }
}

/// Bilah atas bersama yang menampilkan pintasan notifikasi secara konsisten.
class PrimaryTopBar extends StatelessWidget implements PreferredSizeWidget {
  const PrimaryTopBar({
    super.key,
    required this.title,
    this.onNotificationsRequested,
    this.hasUnreadNotification,
    this.bottom,
    this.eyebrow,
    this.showBrand = false,
    this.actions = const [],
  });

  final Widget title;
  final String? eyebrow;
  final bool showBrand;
  final VoidCallback? onNotificationsRequested;

  /// Bila null, status unread diambil dari NotificationBadgeScope terdekat.
  final bool? hasUnreadNotification;
  final PreferredSizeWidget? bottom;
  final List<Widget> actions;

  @override
  Size get preferredSize => Size.fromHeight(
    (showBrand || eyebrow == null ? kToolbarHeight : 104) +
        (bottom?.preferredSize.height ?? 0),
  );

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final hasUnread =
        hasUnreadNotification ??
        NotificationBadgeScope.maybeOf(context)?.hasUnread ??
        false;
    return AppBar(
      automaticallyImplyLeading: false,
      toolbarHeight: showBrand || eyebrow == null ? kToolbarHeight : 104,
      titleSpacing: 20,
      title: showBrand
          ? const CortexBrandHeader()
          : eyebrow == null
          ? title
          : Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                ResearchEyebrow(eyebrow!),
                const SizedBox(height: 8),
                DefaultTextStyle(
                  style: researchTitleStyle(context, size: 28, height: 1),
                  child: title,
                ),
              ],
            ),
      foregroundColor: tokens.ink,
      backgroundColor: tokens.background,
      surfaceTintColor: tokens.background,
      elevation: 0,
      scrolledUnderElevation: 0,
      bottom: bottom,
      actions: [
        ...actions,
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
