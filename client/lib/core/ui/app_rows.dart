// Menyediakan row daftar dan header bagian yang dipakai lintas layar.
// Anatomi mengikuti board handoff: gutter, hairline, kontrol awal, teks, dan trailing.

import 'package:flutter/material.dart';

import '../theme/app_theme_tokens.dart';

/// Header bagian dengan aksi opsional di sisi kanan.
class AppSectionHeader extends StatelessWidget {
  /// Membuat header dengan judul dan aksi teks.
  const AppSectionHeader({
    super.key,
    required this.title,
    this.actionLabel,
    this.onAction,
  });

  final String title;
  final String? actionLabel;
  final VoidCallback? onAction;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: Row(
        children: <Widget>[
          Expanded(
            child: Text(
              title,
              style: TextStyle(
                fontSize: 16,
                fontWeight: FontWeight.w700,
                color: tokens.ink,
              ),
            ),
          ),
          if (actionLabel != null)
            TextButton(
              onPressed: onAction,
              style: TextButton.styleFrom(
                foregroundColor: tokens.steelText,
                minimumSize: const Size(44, 44),
              ),
              child: Text(actionLabel!),
            ),
        ],
      ),
    );
  }
}

/// Baris daftar dengan kontrol awal, teks, metadata, dan trailing.
class AppListRow extends StatelessWidget {
  /// Membuat baris dengan state terpilih dan aksi tap opsional.
  const AppListRow({
    super.key,
    required this.title,
    this.subtitle,
    this.meta,
    this.leading,
    this.trailing,
    this.onTap,
    this.selected = false,
    this.showHairline = true,
  });

  final String title;
  final String? subtitle;
  final Widget? meta;
  final Widget? leading;
  final Widget? trailing;
  final VoidCallback? onTap;
  final bool selected;
  final bool showHairline;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final content = Container(
      constraints: const BoxConstraints(minHeight: 56),
      padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 12),
      decoration: BoxDecoration(
        color: selected
            ? tokens.copper.withValues(alpha: 0.07)
            : tokens.transparent,
        border: showHairline
            ? Border(top: BorderSide(color: tokens.borderSoft))
            : null,
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          if (leading != null) ...<Widget>[leading!, const SizedBox(width: 12)],
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  title,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w600,
                    height: 1.3,
                    color: tokens.ink,
                  ),
                ),
                if (subtitle != null) ...<Widget>[
                  const SizedBox(height: 3),
                  Text(
                    subtitle!,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      fontSize: 13,
                      height: 1.45,
                      color: tokens.ink2,
                    ),
                  ),
                ],
                if (meta != null) ...<Widget>[
                  const SizedBox(height: 8),
                  DefaultTextStyle(
                    style: TextStyle(fontSize: 12, color: tokens.inkSoft),
                    child: meta!,
                  ),
                ],
              ],
            ),
          ),
          if (trailing != null) ...<Widget>[
            const SizedBox(width: 8),
            trailing!,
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

/// Baris label dan nilai ringkas untuk pengaturan.
class AppValueRow extends StatelessWidget {
  /// Membuat baris label dengan nilai dan aksi opsional.
  const AppValueRow({
    super.key,
    required this.label,
    required this.value,
    this.onTap,
    this.trailing,
  });

  final String label;
  final String value;
  final VoidCallback? onTap;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return AppListRow(
      title: label,
      subtitle: value,
      onTap: onTap,
      trailing:
          trailing ??
          Icon(Icons.chevron_right, size: 20, color: tokens.inkFaint),
    );
  }
}
