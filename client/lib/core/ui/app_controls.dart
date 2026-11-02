// Menyediakan kontrol dasar yang konsisten untuk seluruh layar UI v2.
// Seluruh warna diambil dari token tema agar tiga tema dan dua mode berlaku otomatis.

import 'package:flutter/material.dart';

import '../theme/app_theme_tokens.dart';

/// Menetapkan gaya visual tombol bersama.
enum AppButtonTone { primary, secondary, danger }

/// Tombol utama dengan tinggi, radius, dan warna sesuai token tema.
class AppPrimaryButton extends StatelessWidget {
  /// Membuat tombol dengan label, ikon opsional, dan state loading.
  const AppPrimaryButton({
    super.key,
    required this.label,
    this.onPressed,
    this.icon,
    this.loading = false,
    this.tone = AppButtonTone.primary,
    this.expand = false,
    this.compact = false,
  });

  final String label;
  final VoidCallback? onPressed;
  final IconData? icon;
  final bool loading;
  final AppButtonTone tone;
  final bool expand;
  final bool compact;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final (background, foreground) = switch (tone) {
      AppButtonTone.primary => (tokens.copper, tokens.onCopper),
      AppButtonTone.secondary => (tokens.surface, tokens.ink),
      AppButtonTone.danger => (tokens.terracotta, tokens.onTerracotta),
    };
    final style =
        (tone == AppButtonTone.secondary
                ? OutlinedButton.styleFrom(
                    side: BorderSide(color: tokens.borderStrong),
                    foregroundColor: foreground,
                    backgroundColor: tokens.transparent,
                  )
                : FilledButton.styleFrom(
                    backgroundColor: background,
                    foregroundColor: foreground,
                    disabledBackgroundColor: tokens.surface2,
                    disabledForegroundColor: tokens.inkFaint,
                  ))
            .copyWith(
              minimumSize: WidgetStatePropertyAll(Size(0, compact ? 44 : 52)),
              shape: WidgetStatePropertyAll(
                RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
              ),
              textStyle: WidgetStatePropertyAll(
                Theme.of(context).textTheme.labelLarge!.copyWith(
                  fontSize:
                      (compact ? 13 : 15) *
                      (Theme.of(context).textTheme.bodyMedium!.fontSize! / 13),
                  fontWeight: FontWeight.w600,
                ),
              ),
            );
    final child = Row(
      mainAxisSize: expand ? MainAxisSize.max : MainAxisSize.min,
      mainAxisAlignment: MainAxisAlignment.center,
      children: <Widget>[
        if (loading)
          const SizedBox(
            width: 18,
            height: 18,
            child: CircularProgressIndicator(strokeWidth: 2),
          )
        else if (icon != null)
          Icon(icon, size: 18),
        if (loading || icon != null) const SizedBox(width: 8),
        Flexible(child: Text(label, overflow: TextOverflow.ellipsis)),
      ],
    );
    final onTap = loading ? null : onPressed;
    return SizedBox(
      width: expand ? double.infinity : null,
      child: tone == AppButtonTone.secondary
          ? OutlinedButton(style: style, onPressed: onTap, child: child)
          : FilledButton(style: style, onPressed: onTap, child: child),
    );
  }
}

/// Tautan teks dengan area sentuh minimal sesuai pedoman aksesibilitas.
class AppTextLink extends StatelessWidget {
  /// Membuat tautan teks dengan aksi nyata.
  const AppTextLink({
    super.key,
    required this.label,
    this.onPressed,
    this.icon,
  });

  final String label;
  final VoidCallback? onPressed;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return TextButton.icon(
      onPressed: onPressed,
      style: TextButton.styleFrom(
        minimumSize: const Size(44, 44),
        foregroundColor: tokens.steelText,
        textStyle: Theme.of(
          context,
        ).textTheme.labelLarge?.copyWith(fontWeight: FontWeight.w600),
      ),
      icon: icon == null ? const SizedBox.shrink() : Icon(icon, size: 16),
      label: Text(label),
    );
  }
}

/// Tombol ikon persegi dengan area sentuh 44 piksel.
class AppIconButton extends StatelessWidget {
  /// Membuat tombol ikon dengan tooltip dan aksi.
  const AppIconButton({
    super.key,
    required this.icon,
    required this.tooltip,
    this.onPressed,
    this.selected = false,
  });

  final IconData icon;
  final String tooltip;
  final VoidCallback? onPressed;
  final bool selected;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return IconButton(
      tooltip: tooltip,
      onPressed: onPressed,
      icon: Icon(icon, size: 20),
      style: IconButton.styleFrom(
        minimumSize: const Size(44, 44),
        maximumSize: const Size(44, 44),
        backgroundColor: selected ? tokens.surface2 : tokens.transparent,
        foregroundColor: selected ? tokens.ink : tokens.inkSoft,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      ),
    );
  }
}

/// Menetapkan jenis chip yang dipakai pada filter, kategori, dan status.
enum AppChipTone { category, filter, format, status }

/// Chip ringkas dengan empat varian visual sesuai board desain.
class AppChip extends StatelessWidget {
  /// Membuat chip dengan label dan state terpilih.
  const AppChip({
    super.key,
    required this.label,
    this.tone = AppChipTone.category,
    this.selected = false,
    this.onTap,
    this.dotColor,
  });

  final String label;
  final AppChipTone tone;
  final bool selected;
  final VoidCallback? onTap;
  final Color? dotColor;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final (
      height,
      radius,
      padding,
      background,
      border,
      foreground,
    ) = switch (tone) {
      AppChipTone.category => (
        24.0,
        12.0,
        const EdgeInsets.symmetric(horizontal: 8),
        tokens.surface2,
        tokens.transparent,
        tokens.ink2,
      ),
      AppChipTone.filter => (
        36.0,
        18.0,
        const EdgeInsets.symmetric(horizontal: 14),
        selected ? tokens.copperTint : tokens.surface,
        selected ? tokens.copper : tokens.border,
        selected ? tokens.copper : tokens.ink2,
      ),
      AppChipTone.format => (
        40.0,
        20.0,
        const EdgeInsets.symmetric(horizontal: 14),
        selected ? tokens.surface2 : tokens.surface,
        selected ? tokens.inkSoft : tokens.border,
        selected ? tokens.ink : tokens.ink2,
      ),
      AppChipTone.status => (
        24.0,
        12.0,
        EdgeInsets.zero,
        tokens.transparent,
        tokens.transparent,
        tokens.inkSoft,
      ),
    };
    final content = Container(
      constraints: BoxConstraints(minHeight: height),
      padding: padding,
      decoration: BoxDecoration(
        color: background,
        borderRadius: BorderRadius.circular(radius),
        border: Border.all(color: border),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          if (dotColor != null) ...[
            Container(
              width: 6,
              height: 6,
              decoration: BoxDecoration(
                color: dotColor,
                shape: BoxShape.circle,
              ),
            ),
            const SizedBox(width: 6),
          ],
          Flexible(
            child: Text(
              label,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                fontSize: tone == AppChipTone.category ? 11.5 : 12.5,
                fontWeight: FontWeight.w600,
                color: foreground,
              ),
            ),
          ),
        ],
      ),
    );
    if (onTap == null) return content;
    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(radius),
      child: content,
    );
  }
}

/// Membungkus segmented control dengan gaya token tema.
class AppSegmentedControl<T> extends StatelessWidget {
  /// Membuat kontrol pilihan tunggal atau ganda.
  const AppSegmentedControl({
    super.key,
    required this.segments,
    required this.selected,
    required this.onSelectionChanged,
    this.multiSelectionEnabled = false,
  });

  final List<ButtonSegment<T>> segments;
  final Set<T> selected;
  final ValueChanged<Set<T>>? onSelectionChanged;
  final bool multiSelectionEnabled;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return SegmentedButton<T>(
      segments: segments,
      selected: selected,
      multiSelectionEnabled: multiSelectionEnabled,
      onSelectionChanged: onSelectionChanged,
      style: SegmentedButton.styleFrom(
        backgroundColor: tokens.surface,
        foregroundColor: tokens.ink2,
        selectedBackgroundColor: tokens.surface2,
        selectedForegroundColor: tokens.ink,
        side: BorderSide(color: tokens.border),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      ),
    );
  }
}
