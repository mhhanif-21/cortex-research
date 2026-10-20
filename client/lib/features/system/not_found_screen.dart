// Menyediakan layar NotFound aman tanpa membocorkan detail internal.
// Layar memakai state view core/ui dan hanya menawarkan jalan kembali ke Today.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_state_views.dart';

/// Layar halaman tidak ditemukan dengan satu aksi kembali ke Today.
class NotFoundScreen extends StatelessWidget {
  /// Membuat layar not found dengan aksi kembali opsional.
  const NotFoundScreen({super.key, this.onGoToToday});

  static const _message =
      'This link is invalid, or the paper or report is not part of your workspace.';

  /// Aksi menuju halaman Today yang disediakan lead.
  final VoidCallback? onGoToToday;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Scaffold(
      key: const ValueKey('system-not-found'),
      backgroundColor: tokens.background,
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            child: AppEmptyState(
              icon: Icons.search_off,
              title: 'Page not found',
              message: _message,
              actionLabel: 'Go to Today',
              onAction: onGoToToday,
            ),
          ),
        ),
      ),
    );
  }
}
