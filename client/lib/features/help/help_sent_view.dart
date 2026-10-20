// Menyediakan tampilan konfirmasi terkirim bersama untuk feedback dan report.
// Tampilan ini hanya dipakai setelah port mengembalikan hasil sukses nyata.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';

/// Menampilkan konfirmasi terkirim dengan ikon, pesan, dan tombol tindakan.
class HelpSentView extends StatelessWidget {
  /// Membuat tampilan konfirmasi dengan aksi utama dan aksi kedua opsional.
  const HelpSentView({
    super.key,
    required this.title,
    required this.message,
    required this.primaryLabel,
    this.onPrimary,
    this.secondaryLabel,
    this.onSecondary,
  });

  final String title;
  final String message;
  final String primaryLabel;
  final VoidCallback? onPrimary;
  final String? secondaryLabel;
  final VoidCallback? onSecondary;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Scaffold(
      backgroundColor: tokens.background,
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 28),
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              Align(
                alignment: Alignment.centerLeft,
                child: Container(
                  width: 64,
                  height: 64,
                  decoration: BoxDecoration(
                    color: tokens.sageTint,
                    shape: BoxShape.circle,
                  ),
                  child: Icon(Icons.check, size: 30, color: tokens.sageText),
                ),
              ),
              const SizedBox(height: 24),
              Text(
                title,
                style: TextStyle(
                  fontSize: 30,
                  height: 1.15,
                  fontWeight: FontWeight.w700,
                  color: tokens.ink,
                ),
              ),
              const SizedBox(height: 12),
              Text(
                message,
                style: TextStyle(
                  fontSize: 15,
                  height: 1.55,
                  color: tokens.ink2,
                ),
              ),
              const SizedBox(height: 28),
              AppPrimaryButton(
                label: primaryLabel,
                expand: true,
                onPressed: onPrimary,
              ),
              if (secondaryLabel != null) ...<Widget>[
                const SizedBox(height: 10),
                AppPrimaryButton(
                  label: secondaryLabel!,
                  tone: AppButtonTone.secondary,
                  expand: true,
                  onPressed: onSecondary,
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}
