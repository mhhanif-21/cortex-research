// Purpose: menampilkan format laporan tersimpan dan opsi pembuatan format lain.

import 'package:flutter/material.dart';

import '../../core/api/api_models.dart';
import '../report_pipeline/report_pipeline_api.dart';
import '../report_pipeline/report_pipeline_models.dart';

/// Memisahkan pemilihan format tersimpan dan pembuatan format yang belum tersedia.
class ReportFormatPicker extends StatefulWidget {
  /// Menyiapkan pemilih format berbasis daftar format server.
  const ReportFormatPicker({
    super.key,
    required this.paperId,
    required this.api,
    required this.metadataFactory,
    required this.onOpenReport,
    required this.onGenerateFormat,
    this.generateOnly = false,
    this.initialResult,
  });

  final bool generateOnly;
  final ApiResult<ReportFormats>? initialResult;
  final String paperId;
  final ReportFormatsApi api;
  final ReportRequestMetadataFactory metadataFactory;
  final ValueChanged<ReportFormatItem> onOpenReport;
  final ValueChanged<String> onGenerateFormat;

  @override
  State<ReportFormatPicker> createState() => _ReportFormatPickerState();
}

class _ReportFormatPickerState extends State<ReportFormatPicker> {
  /// Memuat hanya format yang telah dikomit untuk paper terpilih.
  late Future<ApiResult<ReportFormats>> _formatsFuture;

  @override
  void initState() {
    super.initState();
    _formatsFuture = widget.initialResult == null
        ? widget.api.listFormatsForPaper(
            paperId: widget.paperId,
            metadata: widget.metadataFactory(),
          )
        : Future.value(widget.initialResult);
  }

  @override
  void didUpdateWidget(covariant ReportFormatPicker oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.paperId != widget.paperId || oldWidget.api != widget.api) {
      _loadFormats();
    }
  }

  /// Memperbarui permintaan format setelah kegagalan muat.
  void _loadFormats() {
    _formatsFuture = widget.api.listFormatsForPaper(
      paperId: widget.paperId,
      metadata: widget.metadataFactory(),
    );
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<ApiResult<ReportFormats>>(
    future: _formatsFuture,
    builder: (context, snapshot) {
      final result = snapshot.data;
      if (snapshot.connectionState != ConnectionState.done) {
        return const Center(child: CircularProgressIndicator());
      }
      if (result == null || !result.isSuccess || result.value == null) {
        return _loadFailure(context);
      }
      return _formatList(context, result.value!.items);
    },
  );

  /// Menampilkan tombol pemuatan ulang saat endpoint format gagal.
  Widget _loadFailure(BuildContext context) => Padding(
    padding: const EdgeInsets.all(24),
    child: Column(
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        const Text('Formats could not be loaded.'),
        const SizedBox(height: 12),
        OutlinedButton(
          onPressed: () => setState(_loadFormats),
          child: const Text('Try again'),
        ),
      ],
    ),
  );

  /// Menyusun pilihan format tersimpan dan format yang belum dibuat.
  Widget _formatList(BuildContext context, List<ReportFormatItem> formats) {
    final generatedVersions = formats
        .map((format) => format.pipelineVersion)
        .toSet();
    final availableVersions = supportedPipelineVersions
        .where((version) => !generatedVersions.contains(version))
        .toList(growable: false);
    return ListView(
      shrinkWrap: true,
      padding: const EdgeInsets.fromLTRB(20, 12, 20, 24),
      children: <Widget>[
        Text(
          widget.generateOnly ? 'Generate another format' : 'Available formats',
          style: Theme.of(context).textTheme.titleLarge,
        ),
        const SizedBox(height: 8),
        if (!widget.generateOnly && formats.isEmpty)
          const Padding(
            padding: EdgeInsets.symmetric(vertical: 12),
            child: Text('No generated formats are available yet.'),
          ),
        if (!widget.generateOnly)
          ...formats.map(
            (format) => ListTile(
              key: ValueKey(
                'report-format-${format.formatId ?? format.pipelineVersion}',
              ),
              leading: const Icon(Icons.article_outlined),
              title: Text(format.formatLabel),
              subtitle: const Text('Ready to read'),
              onTap: () {
                Navigator.of(context).pop();
                widget.onOpenReport(format);
              },
            ),
          ),
        if (widget.generateOnly && availableVersions.isEmpty)
          const Text('All formats have already been generated.'),
        if (widget.generateOnly && availableVersions.isNotEmpty) ...<Widget>[
          ...availableVersions.map(
            (version) => ListTile(
              key: ValueKey('generate-format-$version'),
              leading: const Icon(Icons.add_circle_outline),
              title: Text(reportFormatLabels[version] ?? version),
              onTap: () {
                Navigator.of(context).pop();
                widget.onGenerateFormat(version);
              },
            ),
          ),
        ],
      ],
    );
  }
}
