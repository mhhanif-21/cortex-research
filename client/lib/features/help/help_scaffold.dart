// Menyediakan kerangka layar, label bagian, dan baris bersama layar bantuan.
// Seluruh warna diambil dari token tema agar tiga tema dan dua mode berlaku.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';

/// Kerangka layar bantuan dengan tombol kembali, judul, dan aksi bawah.
class HelpScaffold extends StatelessWidget {
  /// Membuat kerangka layar dengan judul, subjudul, isi, dan aksi bawah.
  const HelpScaffold({
    super.key,
    required this.title,
    this.subtitle,
    required this.child,
    this.bottom,
    this.onBack,
  });

  final String title;
  final String? subtitle;
  final Widget child;
  final Widget? bottom;
  final VoidCallback? onBack;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Scaffold(
      backgroundColor: tokens.background,
      body: SafeArea(
        child: Column(
          children: <Widget>[
            Padding(
              padding: const EdgeInsets.fromLTRB(8, 12, 12, 4),
              child: Row(
                children: <Widget>[
                  AppIconButton(
                    icon: Icons.arrow_back,
                    tooltip: 'Back',
                    onPressed: onBack ?? () => Navigator.of(context).maybePop(),
                  ),
                  const SizedBox(width: 4),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Text(
                          title,
                          style: TextStyle(
                            fontSize: 19,
                            fontWeight: FontWeight.w700,
                            color: tokens.ink,
                          ),
                        ),
                        if (subtitle != null)
                          Text(
                            subtitle!,
                            style: TextStyle(
                              fontSize: 12,
                              color: tokens.inkSoft,
                            ),
                          ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
            Expanded(child: child),
            if (bottom != null) bottom!,
          ],
        ),
      ),
    );
  }
}

/// Label bagian bantuan dengan gaya huruf kecil dan warna redup.
class HelpSectionLabel extends StatelessWidget {
  /// Membuat label bagian dengan jarak atas sesuai board.
  const HelpSectionLabel({super.key, required this.label});

  final String label;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Padding(
      padding: const EdgeInsets.fromLTRB(20, 22, 20, 4),
      child: Text(
        label,
        style: TextStyle(
          fontSize: 13,
          fontWeight: FontWeight.w600,
          color: tokens.inkSoft,
        ),
      ),
    );
  }
}

/// Baris bantuan dengan judul, subjudul, dan chevron di sisi kanan.
class HelpLinkRow extends StatelessWidget {
  /// Membuat baris tautan bantuan dengan aksi tap opsional.
  const HelpLinkRow({
    super.key,
    required this.title,
    this.subtitle,
    this.onTap,
    this.leading,
    this.danger = false,
    this.showChevron = true,
  });

  final String title;
  final String? subtitle;
  final VoidCallback? onTap;
  final Widget? leading;
  final bool danger;
  final bool showChevron;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final content = Container(
      constraints: const BoxConstraints(minHeight: 60),
      padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 8),
      decoration: BoxDecoration(
        border: Border(top: BorderSide(color: tokens.borderSoft)),
      ),
      child: Row(
        children: <Widget>[
          if (leading != null) ...<Widget>[leading!, const SizedBox(width: 12)],
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  title,
                  style: TextStyle(
                    fontSize: 14,
                    fontWeight: FontWeight.w600,
                    color: danger ? tokens.terracottaText : tokens.ink,
                  ),
                ),
                if (subtitle != null) ...<Widget>[
                  const SizedBox(height: 2),
                  Text(
                    subtitle!,
                    style: TextStyle(
                      fontSize: 13,
                      height: 1.4,
                      color: tokens.inkSoft,
                    ),
                  ),
                ],
              ],
            ),
          ),
          if (showChevron) ...<Widget>[
            const SizedBox(width: 8),
            Icon(Icons.chevron_right, size: 16, color: tokens.inkSoft),
          ],
        ],
      ),
    );
    if (onTap == null) return content;
    return Semantics(
      button: true,
      child: InkWell(onTap: onTap, child: content),
    );
  }
}
