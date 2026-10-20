// Menyediakan layar AccessRevoked dari snapshot runtime gate nyata.
// Layar memakai state view core/ui dan menawarkan aksi keluar yang disediakan lead.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_state_views.dart';

/// Layar akses ruang kerja yang dicabut dengan aksi keluar.
class AccessRevokedScreen extends StatelessWidget {
  /// Membuat layar access revoked dari pesan snapshot dan aksi keluar.
  const AccessRevokedScreen({super.key, this.message, this.onSignOut});

  static const _defaultMessage =
      'Your access to this workspace is no longer available. '
      'If you think this is a mistake, contact your workspace owner.';

  /// Pesan nyata dari snapshot runtime gate bila tersedia.
  final String? message;

  /// Aksi keluar dari sesi yang disediakan lead.
  final VoidCallback? onSignOut;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Scaffold(
      key: const ValueKey('system-access-revoked'),
      backgroundColor: tokens.background,
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            child: AppEmptyState(
              icon: Icons.lock_outline,
              title: 'Access revoked',
              message: message ?? _defaultMessage,
              actionLabel: 'Sign out',
              onAction: onSignOut,
            ),
          ),
        ),
      ),
    );
  }
}
