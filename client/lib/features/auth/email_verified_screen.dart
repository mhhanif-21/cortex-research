// Menampilkan konfirmasi email berhasil sesuai board EmailVerified.
// Layar hanya menampilkan pesan sukses dan satu aksi lanjut.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import 'auth_widgets.dart';

/// Layar email terkonfirmasi dengan aksi lanjut.
class EmailVerifiedScreen extends StatelessWidget {
  /// Membuat layar dengan aksi lanjut setelah verifikasi.
  const EmailVerifiedScreen({super.key, required this.onContinue});

  final VoidCallback onContinue;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Scaffold(
      backgroundColor: tokens.background,
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(28, 170, 28, 32),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              const AuthIconBadge(icon: Icons.check),
              const SizedBox(height: 24),
              const AuthPageHeading(
                title: 'Email confirmed',
                message:
                    'Your account is ready. Next, choose what you want to read.',
                titleFontSize: 30,
              ),
              const SizedBox(height: 32),
              AppPrimaryButton(
                key: const ValueKey('email-verified-continue'),
                label: 'Continue',
                expand: true,
                onPressed: onContinue,
              ),
            ],
          ),
        ),
      ),
    );
  }
}
