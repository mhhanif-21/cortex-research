// Menampilkan state sesi kedaluwarsa sesuai board SessionExpired.
// Layar mengarahkan pengguna kembali ke alur masuk tanpa detail internal.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import 'auth_widgets.dart';

/// Layar sesi kedaluwarsa dengan aksi masuk kembali.
class SessionExpiredScreen extends StatelessWidget {
  /// Membuat layar dengan aksi masuk kembali.
  const SessionExpiredScreen({super.key, required this.onSignInAgain});

  final VoidCallback onSignInAgain;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Scaffold(
      backgroundColor: tokens.background,
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(28, 180, 28, 32),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              const AuthIconBadge(
                icon: Icons.schedule_outlined,
                tone: AuthBadgeTone.steel,
              ),
              const SizedBox(height: 24),
              const AuthPageHeading(
                title: 'Session expired',
                message:
                    'For your security you were signed out. Sign in again to pick up where you left off. Reports in progress keep running.',
                titleFontSize: 30,
              ),
              const SizedBox(height: 32),
              AppPrimaryButton(
                key: const ValueKey('session-expired-sign-in'),
                label: 'Sign in again',
                expand: true,
                onPressed: onSignInAgain,
              ),
            ],
          ),
        ),
      ),
    );
  }
}
