// Menampilkan status job export PDF untuk rute deep link /export/:jobId.
// Status diambil dari port nyata dan tidak menampilkan berkas tanpa unduhan.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import 'export_pdf_flow.dart';
import 'export_port.dart';

/// Layar mandiri pemantau status job export PDF berdasarkan id job.
class ExportJobScreen extends StatelessWidget {
  /// Membuat layar status dengan port export dan id job yang diminta.
  const ExportJobScreen({
    super.key,
    required this.jobId,
    this.port = const UnavailableExportPort(),
    this.onSave,
    this.onShare,
    this.onOpen,
    this.onBack,
  });

  final String jobId;
  final ExportPort port;
  final VoidCallback? onSave;
  final VoidCallback? onShare;
  final VoidCallback? onOpen;
  final VoidCallback? onBack;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Scaffold(
      backgroundColor: tokens.background,
      appBar: AppBar(
        backgroundColor: tokens.background,
        foregroundColor: tokens.ink,
        title: const Text('Export PDF'),
      ),
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(20, 16, 20, 32),
          child: ExportPdfFlow(
            port: port,
            jobId: jobId,
            onSave: onSave,
            onShare: onShare,
            onOpen: onOpen,
            onClose: onBack ?? () => Navigator.of(context).maybePop(),
          ),
        ),
      ),
    );
  }
}
