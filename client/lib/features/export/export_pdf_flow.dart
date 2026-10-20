// Menampilkan alur export PDF: opsi, progres, siap, gagal, dan belum tersedia.
// Seluruh aksi berkas hanya aktif ketika port mengembalikan unduhan nyata.

import 'dart:async';

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_overlays.dart';
import '../../core/ui/app_state_views.dart';
import 'export_options_view.dart';
import 'export_port.dart';
import 'export_report_context.dart';

/// Menetapkan langkah tampilan alur export PDF.
enum ExportPdfStep { options, progress, ready, failed, unavailable }

/// Menampilkan alur export PDF sebagai konten sheet atau layar mandiri.
class ExportPdfFlow extends StatefulWidget {
  /// Membuat alur export dengan konteks laporan, port, dan aksi berkas.
  const ExportPdfFlow({
    super.key,
    required this.port,
    this.report,
    this.jobId,
    this.onSave,
    this.onShare,
    this.onOpen,
    this.onClose,
  });

  final ExportPort port;
  final ExportReportContext? report;
  final String? jobId;
  final VoidCallback? onSave;
  final VoidCallback? onShare;
  final VoidCallback? onOpen;
  final VoidCallback? onClose;

  @override
  State<ExportPdfFlow> createState() => _ExportPdfFlowState();
}

class _ExportPdfFlowState extends State<ExportPdfFlow> {
  late ExportOptions _options;
  ExportJobSnapshot? _snapshot;
  ExportPdfStep _step = ExportPdfStep.options;
  Timer? _poll;

  @override
  void initState() {
    super.initState();
    _options =
        widget.report?.initialOptions() ??
        const ExportOptions(
          pipelineVersion: 'legacy',
          appearance: ExportAppearance.cleanWhite,
          pageSize: ExportPageSize.a4,
          includeHighlights: false,
        );
    if (widget.jobId != null) {
      _step = ExportPdfStep.progress;
      unawaited(_refresh());
    }
  }

  @override
  void dispose() {
    _poll?.cancel();
    super.dispose();
  }

  /// Mengirim permintaan export lalu menyesuaikan langkah tampilan.
  Future<void> _create() async {
    setState(() {
      _step = ExportPdfStep.progress;
      _snapshot = null;
    });
    final snapshot = await widget.port.requestExport(
      reportId: widget.report?.reportId ?? '',
      options: _options,
    );
    _applySnapshot(snapshot);
  }

  /// Memuat status job yang sedang berjalan atau selesai.
  Future<void> _refresh() async {
    final jobId = widget.jobId ?? _snapshot?.jobId;
    if (jobId == null) {
      _applySnapshot(
        const ExportJobSnapshot(state: ExportJobState.unavailable),
      );
      return;
    }
    _applySnapshot(await widget.port.loadStatus(jobId: jobId));
  }

  /// Menyesuaikan langkah dan menjadwalkan polling selama job berjalan.
  void _applySnapshot(ExportJobSnapshot snapshot) {
    if (!mounted) return;
    _poll?.cancel();
    setState(() {
      _snapshot = snapshot;
      _step = switch (snapshot.state) {
        ExportJobState.unavailable => ExportPdfStep.unavailable,
        ExportJobState.queued ||
        ExportJobState.running => ExportPdfStep.progress,
        ExportJobState.ready => ExportPdfStep.ready,
        ExportJobState.failed => ExportPdfStep.failed,
      };
    });
    if (snapshot.isRunning) {
      _poll = Timer.periodic(
        const Duration(milliseconds: 1200),
        (_) => unawaited(_refresh()),
      );
    }
  }

  /// Menutup sheet dan menghentikan polling yang masih berjalan.
  void _close() {
    _poll?.cancel();
    if (widget.onClose != null) {
      widget.onClose!();
      return;
    }
    Navigator.of(context).maybePop();
  }

  /// Menyusun ulang permintaan memakai opsi terbaru setelah kegagalan.
  Future<void> _retry({bool? includeFigures}) async {
    if (includeFigures != null) {
      _options = ExportOptions(
        pipelineVersion: _options.pipelineVersion,
        appearance: _options.appearance,
        pageSize: _options.pageSize,
        includeHighlights: _options.includeHighlights,
        includeFigures: includeFigures,
      );
    }
    await _create();
  }

  @override
  Widget build(BuildContext context) {
    return switch (_step) {
      ExportPdfStep.options => _buildOptions(context),
      ExportPdfStep.progress => _buildProgress(context),
      ExportPdfStep.ready => _buildReady(context),
      ExportPdfStep.failed => _buildFailed(context),
      ExportPdfStep.unavailable => _buildUnavailable(context),
    };
  }

  Widget _buildOptions(BuildContext context) {
    return ExportOptionsView(
      report: widget.report,
      options: _options,
      onChanged: (options) => setState(() => _options = options),
      onCreate: _create,
    );
  }

  Widget _buildProgress(BuildContext context) {
    final tokens = context.appThemeTokens;
    final snapshot = _snapshot;
    final progress = snapshot?.progress;
    final steps = const <String>[
      'Preparing text',
      'Laying out tables and figures',
      'Building the file',
    ];
    final index = progress == null
        ? 0
        : (progress * steps.length).floor().clamp(0, steps.length - 1);
    return Column(
      key: const ValueKey('export-progress'),
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Text(
          'Creating PDF',
          style: TextStyle(
            fontSize: 20,
            fontWeight: FontWeight.w700,
            color: tokens.ink,
          ),
        ),
        const SizedBox(height: 14),
        AppProgressSteps(steps: steps, currentIndex: index),
        const SizedBox(height: 10),
        Text(
          'This takes a few seconds. You can keep reading.',
          style: TextStyle(fontSize: 12.5, color: tokens.inkSoft),
        ),
        const SizedBox(height: 16),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 20),
          child: AppPrimaryButton(
            key: const ValueKey('export-progress-cancel'),
            label: 'Cancel',
            tone: AppButtonTone.secondary,
            expand: true,
            onPressed: _close,
          ),
        ),
      ],
    );
  }

  Widget _buildReady(BuildContext context) {
    final snapshot = _snapshot;
    final tokens = context.appThemeTokens;
    final fileName = snapshot?.fileName;
    final hasDownload = snapshot?.downloadUrl != null;
    return Column(
      key: const ValueKey('export-ready'),
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Text(
          'PDF ready',
          style: TextStyle(
            fontSize: 20,
            fontWeight: FontWeight.w700,
            color: tokens.ink,
          ),
        ),
        const SizedBox(height: 12),
        Container(
          margin: const EdgeInsets.symmetric(horizontal: 20),
          padding: const EdgeInsets.all(14),
          decoration: BoxDecoration(
            color: tokens.surface2,
            borderRadius: BorderRadius.circular(14),
            border: Border.all(color: tokens.borderSoft),
          ),
          child: Row(
            children: <Widget>[
              Icon(Icons.picture_as_pdf_outlined, color: tokens.steelText),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(
                      fileName ?? 'PDF document',
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        fontSize: 14,
                        fontWeight: FontWeight.w600,
                        color: tokens.ink,
                      ),
                    ),
                    if (snapshot?.pageCount != null)
                      Padding(
                        padding: const EdgeInsets.only(top: 3),
                        child: Text(
                          '${snapshot!.pageCount} pages · '
                          '${exportPageSizeLabel(_options.pageSize)} · '
                          '${exportAppearanceLabel(_options.appearance)}',
                          style: TextStyle(fontSize: 12, color: tokens.inkSoft),
                        ),
                      ),
                  ],
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 16),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 20),
          child: Row(
            children: <Widget>[
              Expanded(
                child: AppPrimaryButton(
                  key: const ValueKey('export-ready-save'),
                  label: 'Save to Files',
                  tone: AppButtonTone.secondary,
                  expand: true,
                  onPressed: hasDownload ? widget.onSave : null,
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: AppPrimaryButton(
                  key: const ValueKey('export-ready-share'),
                  label: 'Share',
                  tone: AppButtonTone.secondary,
                  expand: true,
                  onPressed: hasDownload ? widget.onShare : null,
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 10),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 20),
          child: AppPrimaryButton(
            key: const ValueKey('export-ready-open'),
            label: 'Open PDF',
            expand: true,
            onPressed: hasDownload ? widget.onOpen : null,
          ),
        ),
      ],
    );
  }

  Widget _buildFailed(BuildContext context) {
    final tokens = context.appThemeTokens;
    final message = _snapshot?.message.trim();
    return Column(
      key: const ValueKey('export-failed'),
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Text(
          "Couldn't create the PDF",
          style: TextStyle(
            fontSize: 20,
            fontWeight: FontWeight.w700,
            color: tokens.ink,
          ),
        ),
        const SizedBox(height: 8),
        Text(
          message == null || message.isEmpty
              ? 'A figure took too long to prepare, so the file was not '
                    'finished. Your report is unchanged.'
              : message,
          style: TextStyle(fontSize: 13.5, color: tokens.ink2),
        ),
        const SizedBox(height: 16),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 20),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              AppPrimaryButton(
                key: const ValueKey('export-failed-retry'),
                label: 'Try again',
                expand: true,
                onPressed: _retry,
              ),
              const SizedBox(height: 10),
              AppPrimaryButton(
                key: const ValueKey('export-failed-no-figures'),
                label: 'Export without figures',
                tone: AppButtonTone.secondary,
                expand: true,
                onPressed: () => _retry(includeFigures: false),
              ),
              const SizedBox(height: 6),
              Center(
                child: AppTextLink(
                  key: const ValueKey('export-failed-cancel'),
                  label: 'Cancel',
                  onPressed: _close,
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _buildUnavailable(BuildContext context) {
    final tokens = context.appThemeTokens;
    final message = _snapshot?.message.trim();
    return Column(
      key: const ValueKey('export-unavailable'),
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Text(
          'PDF export',
          style: TextStyle(
            fontSize: 20,
            fontWeight: FontWeight.w700,
            color: tokens.ink,
          ),
        ),
        const SizedBox(height: 12),
        AppStatusBanner(
          message: message == null || message.isEmpty
              ? 'PDF export is not available yet.'
              : message,
          tone: AppStatusTone.info,
        ),
        const SizedBox(height: 16),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 20),
          child: AppPrimaryButton(
            key: const ValueKey('export-unavailable-close'),
            label: 'Close',
            tone: AppButtonTone.secondary,
            expand: true,
            onPressed: _close,
          ),
        ),
      ],
    );
  }
}

/// Menampilkan alur export PDF sebagai bottom sheet dengan konteks laporan.
Future<void> showExportPdfSheet(
  BuildContext context, {
  required ExportPort port,
  required ExportReportContext report,
  VoidCallback? onSave,
  VoidCallback? onShare,
  VoidCallback? onOpen,
}) {
  return showAppSheet<void>(
    context,
    title: 'Export PDF: options',
    builder: (sheetContext) => ExportPdfFlow(
      port: port,
      report: report,
      onSave: onSave,
      onShare: onShare,
      onOpen: onOpen,
    ),
  );
}
