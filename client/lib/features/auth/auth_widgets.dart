// Menyediakan potongan tampilan bersama untuk layar autentikasi.
// Seluruh warna diambil dari token tema agar enam kombinasi tema berlaku otomatis.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';

/// Menetapkan nada warna badge ikon layar autentikasi.
enum AuthBadgeTone { sage, steel, copper, terracotta }

/// Header dengan tombol kembali dan judul sesuai board autentikasi.
class AuthBackHeader extends StatelessWidget {
  /// Membuat header dengan aksi kembali opsional.
  const AuthBackHeader({super.key, required this.title, this.onBack});

  final String title;
  final VoidCallback? onBack;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Padding(
      padding: const EdgeInsets.fromLTRB(8, 12, 12, 4),
      child: Row(
        children: <Widget>[
          if (onBack != null)
            AppIconButton(
              icon: Icons.arrow_back,
              tooltip: 'Back',
              onPressed: onBack,
            )
          else
            const SizedBox(width: 4),
          const SizedBox(width: 4),
          Expanded(
            child: Text(
              title,
              style: TextStyle(
                fontSize: 19,
                fontWeight: FontWeight.w700,
                color: tokens.ink,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// Badge ikon bulat untuk state terpusat layar autentikasi.
class AuthIconBadge extends StatelessWidget {
  /// Membuat badge dengan ikon dan nada warna yang dipilih.
  const AuthIconBadge({
    super.key,
    required this.icon,
    this.tone = AuthBadgeTone.sage,
  });

  final IconData icon;
  final AuthBadgeTone tone;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final (background, foreground) = switch (tone) {
      AuthBadgeTone.sage => (tokens.sageTint, tokens.sageText),
      AuthBadgeTone.steel => (tokens.steelTint, tokens.steelText),
      AuthBadgeTone.copper => (tokens.copperTint, tokens.copper),
      AuthBadgeTone.terracotta => (
        tokens.terracottaTint,
        tokens.terracottaText,
      ),
    };
    return Container(
      width: 64,
      height: 64,
      decoration: BoxDecoration(color: background, shape: BoxShape.circle),
      child: Icon(icon, size: 30, color: foreground),
    );
  }
}

/// Judul besar dan deskripsi untuk bagian utama layar autentikasi.
class AuthPageHeading extends StatelessWidget {
  /// Membuat judul dengan deskripsi opsional di bawahnya.
  const AuthPageHeading({
    super.key,
    required this.title,
    this.message,
    this.titleFontSize = 28,
  });

  final String title;
  final String? message;
  final double titleFontSize;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(
          title,
          style: TextStyle(
            fontSize: titleFontSize,
            height: 1.15,
            fontWeight: FontWeight.w700,
            letterSpacing: -0.3,
            color: tokens.ink,
          ),
        ),
        if (message != null) ...<Widget>[
          const SizedBox(height: 12),
          Text(
            message!,
            style: TextStyle(fontSize: 15, height: 1.55, color: tokens.ink2),
          ),
        ],
      ],
    );
  }
}

/// Baris syarat kata sandi dengan status terpenuhi atau belum.
class AuthRequirement extends StatelessWidget {
  /// Membuat baris syarat dengan tanda centang sesuai status.
  const AuthRequirement({super.key, required this.label, required this.met});

  final String label;
  final bool met;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Row(
      children: <Widget>[
        Icon(
          met ? Icons.check_circle : Icons.circle_outlined,
          size: 16,
          color: met ? tokens.sageText : tokens.inkFaint,
        ),
        const SizedBox(width: 8),
        Expanded(
          child: Text(
            label,
            style: TextStyle(
              fontSize: 13,
              color: met ? tokens.sageText : tokens.inkSoft,
            ),
          ),
        ),
      ],
    );
  }
}
