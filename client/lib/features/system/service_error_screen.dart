// Menyediakan layar ServiceError aman dengan aksi coba lagi.
// Layar memakai state error core/ui tanpa menampilkan pesan mentah aplikasi.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_state_views.dart';

/// Layar kegagalan memuat layanan dengan satu aksi coba lagi.
class ServiceErrorScreen extends StatelessWidget {
  /// Membuat layar service error dengan aksi coba lagi opsional.
  const ServiceErrorScreen({super.key, this.onRetry});

  static const _message =
      'Cortex could not be reached. Check your connection and try again. '
      'Your papers and reports are safe.';

  /// Aksi memuat ulang data yang disediakan lead.
  final VoidCallback? onRetry;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Scaffold(
      key: const ValueKey('system-service-error'),
      backgroundColor: tokens.background,
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            child: AppErrorState(
              title: 'Cannot load',
              message: _message,
              retryLabel: 'Try again',
              onRetry: onRetry,
            ),
          ),
        ),
      ),
    );
  }
}
