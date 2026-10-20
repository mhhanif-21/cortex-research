// Menyediakan layar Maintenance dari snapshot runtime gate nyata.
// Layar memakai state view core/ui dan menampilkan pesan gate apa adanya.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_state_views.dart';

/// Layar pemberitahuan pemeliharaan layanan dengan aksi coba lagi.
class MaintenanceScreen extends StatelessWidget {
  /// Membuat layar maintenance dari pesan snapshot dan aksi coba lagi.
  const MaintenanceScreen({super.key, this.message, this.onRetry});

  static const _defaultMessage =
      'Cortex Research is being updated. Your picks and reports are safe.';

  /// Pesan nyata dari snapshot runtime gate bila tersedia.
  final String? message;

  /// Aksi memeriksa ulang gate yang disediakan lead.
  final VoidCallback? onRetry;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Scaffold(
      key: const ValueKey('system-maintenance'),
      backgroundColor: tokens.background,
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            child: AppEmptyState(
              icon: Icons.handyman_outlined,
              title: 'Back soon',
              message: message ?? _defaultMessage,
              actionLabel: 'Try again',
              onAction: onRetry,
            ),
          ),
        ),
      ),
    );
  }
}
