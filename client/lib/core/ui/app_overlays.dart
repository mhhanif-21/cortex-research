// Menyediakan sheet dan dialog bersama dengan scrim, grabber, dan fokus aman.
// Pada layar lebar, sheet berubah menjadi dialog terpusat maksimal 560 piksel.

import 'package:flutter/material.dart';

import '../theme/app_theme_tokens.dart';
import 'app_controls.dart';

/// Menampilkan sheet pilihan atau form singkat dengan judul dan tombol tutup.
Future<T?> showAppSheet<T>(
  BuildContext context, {
  required Widget Function(BuildContext context) builder,
  String? title,
}) {
  final tokens = context.appThemeTokens;
  final wide = MediaQuery.sizeOf(context).width >= 600;
  if (wide) {
    return showDialog<T>(
      context: context,
      barrierColor: tokens.scrim.withValues(alpha: 0.62),
      builder: (dialogContext) => Dialog(
        backgroundColor: tokens.surface,
        insetPadding: const EdgeInsets.all(24),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(20)),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 560),
          child: _AppSheetContent(title: title, child: builder(dialogContext)),
        ),
      ),
    );
  }
  return showModalBottomSheet<T>(
    context: context,
    isScrollControlled: true,
    backgroundColor: Colors.transparent,
    barrierColor: tokens.scrim.withValues(alpha: 0.62),
    builder: (sheetContext) {
      final sheetTokens = sheetContext.appThemeTokens;
      return SafeArea(
        top: false,
        child: Container(
          decoration: BoxDecoration(
            color: sheetTokens.surface,
            borderRadius: const BorderRadius.vertical(top: Radius.circular(24)),
          ),
          child: _AppSheetContent(title: title, child: builder(sheetContext)),
        ),
      );
    },
  );
}

class _AppSheetContent extends StatelessWidget {
  const _AppSheetContent({required this.title, required this.child});

  final String? title;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Padding(
      padding: EdgeInsets.fromLTRB(
        20,
        12,
        20,
        20 + MediaQuery.viewInsetsOf(context).bottom,
      ),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Center(
            child: Container(
              width: 36,
              height: 4,
              decoration: BoxDecoration(
                color: tokens.borderStrong,
                borderRadius: BorderRadius.circular(2),
              ),
            ),
          ),
          if (title != null) ...<Widget>[
            const SizedBox(height: 12),
            Row(
              children: <Widget>[
                Expanded(
                  child: Text(
                    title!,
                    style: TextStyle(
                      fontSize: 19,
                      fontWeight: FontWeight.w700,
                      color: tokens.ink,
                    ),
                  ),
                ),
                AppIconButton(
                  icon: Icons.close,
                  tooltip: 'Close',
                  onPressed: () => Navigator.of(context).pop(),
                ),
              ],
            ),
          ],
          Flexible(child: SingleChildScrollView(child: child)),
        ],
      ),
    );
  }
}

/// Menampilkan dialog konfirmasi dan mengembalikan keputusan pengguna.
Future<bool> showAppConfirmDialog(
  BuildContext context, {
  required String title,
  required String message,
  String confirmLabel = 'Confirm',
  String cancelLabel = 'Cancel',
  bool destructive = false,
}) async {
  final tokens = context.appThemeTokens;
  final result = await showDialog<bool>(
    context: context,
    barrierColor: tokens.scrim.withValues(alpha: 0.7),
    builder: (dialogContext) {
      final dialogTokens = dialogContext.appThemeTokens;
      return AlertDialog(
        backgroundColor: dialogTokens.surface,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(20)),
        title: Text(
          title,
          style: TextStyle(
            fontSize: 20,
            fontWeight: FontWeight.w700,
            color: dialogTokens.ink,
          ),
        ),
        content: Text(
          message,
          style: TextStyle(
            fontSize: 14,
            height: 1.55,
            color: dialogTokens.ink2,
          ),
        ),
        actionsPadding: const EdgeInsets.fromLTRB(20, 0, 20, 16),
        actions: <Widget>[
          OutlinedButton(
            autofocus: true,
            onPressed: () => Navigator.of(dialogContext).pop(false),
            style: OutlinedButton.styleFrom(
              foregroundColor: dialogTokens.ink,
              side: BorderSide(color: dialogTokens.borderStrong),
              minimumSize: const Size(0, 48),
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(12),
              ),
            ),
            child: Text(cancelLabel),
          ),
          FilledButton(
            onPressed: () => Navigator.of(dialogContext).pop(true),
            style: FilledButton.styleFrom(
              backgroundColor: destructive
                  ? dialogTokens.terracotta
                  : dialogTokens.copper,
              foregroundColor: destructive
                  ? dialogTokens.onTerracotta
                  : dialogTokens.onCopper,
              minimumSize: const Size(0, 48),
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(12),
              ),
            ),
            child: Text(confirmLabel),
          ),
        ],
      );
    },
  );
  return result ?? false;
}
