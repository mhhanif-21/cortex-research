// Menampilkan konfirmasi export data pribadi setelah permintaan berhasil.
// Pesan diambil dari hasil port nyata dan tidak pernah mengarang tautan surel.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_overlays.dart';
import '../help/account_data_port.dart';

/// Menampilkan sheet konfirmasi Export requested untuk hasil port yang siap.
Future<void> showExportRequestedSheet(
  BuildContext context, {
  required AccountDataSnapshot snapshot,
}) {
  final tokens = context.appThemeTokens;
  final message = snapshot.message.trim();
  return showAppSheet<void>(
    context,
    title: 'Export requested',
    builder: (sheetContext) => Column(
      key: const ValueKey('export-requested'),
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Text(
          message.isEmpty
              ? 'We will send a download link when your export is ready.'
              : message,
          style: TextStyle(fontSize: 14, height: 1.5, color: tokens.ink2),
        ),
        if (snapshot.exportUrl != null) ...<Widget>[
          const SizedBox(height: 10),
          SelectableText(
            snapshot.exportUrl!.toString(),
            style: TextStyle(fontSize: 13, color: tokens.steelText),
          ),
        ],
        const SizedBox(height: 18),
        AppPrimaryButton(
          key: const ValueKey('export-requested-ok'),
          label: 'OK',
          expand: true,
          onPressed: () => Navigator.of(sheetContext).pop(),
        ),
      ],
    ),
  );
}
