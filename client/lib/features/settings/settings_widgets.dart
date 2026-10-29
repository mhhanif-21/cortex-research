// Menyediakan baris pengaturan dan kerangka layar turunan Settings.
// Seluruh warna diambil dari token tema agar tiga tema dan dua mode berlaku.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';

/// Baris pengaturan dengan label, nilai opsional, dan aksi tap.
class SettingsRow extends StatelessWidget {
  /// Membuat baris label dengan nilai dan chevron di sisi kanan.
  const SettingsRow({
    super.key,
    required this.title,
    this.value,
    this.subtitle,
    this.onTap,
    this.trailing,
    this.enabled = true,
  });

  final String title;
  final String? value;
  final String? subtitle;
  final VoidCallback? onTap;
  final Widget? trailing;
  final bool enabled;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final canTap = enabled && onTap != null;
    final content = Container(
      constraints: const BoxConstraints(minHeight: 56),
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
      decoration: BoxDecoration(
        border: Border(top: BorderSide(color: tokens.borderSoft)),
      ),
      child: Row(
        children: <Widget>[
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  title,
                  style: TextStyle(
                    fontSize: 14,
                    fontWeight: FontWeight.w600,
                    color: enabled ? tokens.ink : tokens.inkFaint,
                  ),
                ),
                if (subtitle != null) ...<Widget>[
                  const SizedBox(height: 2),
                  Text(
                    subtitle!,
                    style: TextStyle(fontSize: 13, color: tokens.inkSoft),
                  ),
                ],
              ],
            ),
          ),
          if (trailing != null)
            trailing!
          else if (value != null)
            Row(
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                const SizedBox(width: 12),
                ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 180),
                  child: Text(
                    value!,
                    textAlign: TextAlign.right,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 14, color: tokens.inkSoft),
                  ),
                ),
                const SizedBox(width: 6),
                if (canTap)
                  Icon(Icons.chevron_right, size: 16, color: tokens.inkSoft),
              ],
            ),
          if (canTap && value == null && trailing == null)
            Icon(Icons.chevron_right, size: 16, color: tokens.inkSoft),
        ],
      ),
    );
    if (!canTap) return content;
    return Semantics(
      button: true,
      child: InkWell(onTap: onTap, child: content),
    );
  }
}

/// Label bagian pengaturan dengan gaya huruf kecil dan warna redup.
class SettingsSectionLabel extends StatelessWidget {
  /// Membuat label bagian dengan jarak atas sesuai board.
  const SettingsSectionLabel({super.key, required this.label});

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

/// Kerangka layar turunan Settings dengan tombol kembali dan judul.
class SettingsSubScaffold extends StatelessWidget {
  /// Membuat kerangka layar dengan judul, subjudul, dan aksi opsional.
  const SettingsSubScaffold({
    super.key,
    required this.title,
    this.subtitle,
    required this.child,
    this.trailing,
  });

  final String title;
  final String? subtitle;
  final Widget child;
  final Widget? trailing;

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
                    onPressed: () => Navigator.of(context).maybePop(),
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
                  if (trailing != null) trailing!,
                ],
              ),
            ),
            Expanded(child: child),
          ],
        ),
      ),
    );
  }
}

/// Mengelompokkan pengaturan terkait dalam satu kartu dengan batas visual yang konsisten.
class SettingsGroup extends StatelessWidget {
  /// Mengikat isi pengaturan tanpa mengubah state atau perilaku penyimpanannya.
  const SettingsGroup({super.key, required this.child});
  final Widget child;

  /// Menampilkan satu kelompok dengan jarak dan border dari tema aktif.
  @override
  Widget build(BuildContext context) => Container(
    margin: const EdgeInsets.only(top: 12),
    padding: const EdgeInsets.only(bottom: 8),
    clipBehavior: Clip.antiAlias,
    decoration: BoxDecoration(
      color: context.appThemeTokens.surface,
      border: Border.all(color: context.appThemeTokens.border),
      borderRadius: BorderRadius.circular(14),
    ),
    child: child,
  );
}
