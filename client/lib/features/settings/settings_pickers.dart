// Menyediakan sheet pemilih font aplikasi.
// Sheet memakai token tema dan menampilkan pratinjau nyata tanpa warna mentah.

import 'package:flutter/material.dart';

import '../../core/theme/app_appearance.dart';
import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_overlays.dart';

/// Membuka sheet pemilih font dan mengembalikan font yang dipilih.
Future<AppFontFamily?> showFontPickerSheet(
  BuildContext context,
  AppFontFamily selected,
) {
  return showAppSheet<AppFontFamily>(
    context,
    title: 'Font',
    builder: (sheetContext) => _FontPickerContent(selected: selected),
  );
}

class _FontPickerContent extends StatelessWidget {
  const _FontPickerContent({required this.selected});

  final AppFontFamily selected;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Text(
          'Applies across the app.',
          style: TextStyle(fontSize: 12.5, height: 1.45, color: tokens.inkSoft),
        ),
        const SizedBox(height: 8),
        for (final family in AppFontFamily.values)
          _FontOption(
            family: family,
            selected: family == selected,
            onTap: () => Navigator.of(context).pop(family),
          ),
      ],
    );
  }
}

class _FontOption extends StatelessWidget {
  const _FontOption({
    required this.family,
    required this.selected,
    required this.onTap,
  });

  final AppFontFamily family;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final previewStyle = TextStyle(
      fontFamily: family.flutterFamily,
      fontSize: 16,
      fontWeight: FontWeight.w600,
      color: tokens.ink,
    );
    return InkWell(
      key: ValueKey('settings-font-option-${family.storageValue}'),
      onTap: onTap,
      child: Container(
        constraints: const BoxConstraints(minHeight: 64),
        padding: const EdgeInsets.symmetric(vertical: 10),
        decoration: BoxDecoration(
          border: Border(top: BorderSide(color: tokens.borderSoft)),
          color: selected ? tokens.copperTint : tokens.transparent,
        ),
        child: Row(
          children: <Widget>[
            Container(
              width: 22,
              height: 22,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                border: Border.all(
                  color: selected ? tokens.copper : tokens.borderStrong,
                  width: 2,
                ),
              ),
              child: selected
                  ? Center(
                      child: Container(
                        width: 10,
                        height: 10,
                        decoration: BoxDecoration(
                          shape: BoxShape.circle,
                          color: tokens.copper,
                        ),
                      ),
                    )
                  : null,
            ),
            const SizedBox(width: 14),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(family.label, style: previewStyle),
                  const SizedBox(height: 2),
                  Text(
                    'The quick brown fox jumps over the lazy dog.',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: previewStyle.copyWith(
                      fontSize: 13,
                      fontWeight: FontWeight.w400,
                      color: tokens.inkSoft,
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
