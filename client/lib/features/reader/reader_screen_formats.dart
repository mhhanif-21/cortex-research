// Sheet format reader bergaya tema baca dengan status ready dan not generated.

import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

import '../../core/api/api_models.dart';
import '../report_pipeline/report_pipeline_api.dart';
import '../report_pipeline/report_pipeline_models.dart';
import 'reader_preferences.dart';

/// Menampilkan daftar format tersimpan dan format yang belum dibuat secara jujur.
class ReaderFormatsSheet extends StatefulWidget {
  /// Menerima api format, metadata, tema baca, dan aksi buka atau buat format.
  const ReaderFormatsSheet({
    super.key,
    required this.paperId,
    required this.api,
    required this.metadataFactory,
    required this.tokens,
    required this.currentVersion,
    this.currentFormatId,
    required this.onOpenReport,
    required this.onGenerateFormat,
    this.generateOnly = false,
  });

  final bool generateOnly;
  final String paperId;
  final ReportFormatsApi api;
  final ReportRequestMetadataFactory metadataFactory;
  final ReaderThemeTokens tokens;
  final String currentVersion;
  final String? currentFormatId;
  final ValueChanged<ReportFormatItem> onOpenReport;
  final ValueChanged<String> onGenerateFormat;

  @override
  State<ReaderFormatsSheet> createState() => _ReaderFormatsSheetState();
}

class _ReaderFormatsSheetState extends State<ReaderFormatsSheet> {
  late Future<ApiResult<ReportFormats>> _formatsFuture;

  @override
  void initState() {
    super.initState();
    _loadFormats();
  }

  /// Memuat format tersimpan milik paper aktif.
  void _loadFormats() {
    _formatsFuture = widget.api.listFormatsForPaper(
      paperId: widget.paperId,
      metadata: widget.metadataFactory(),
    );
  }

  @override
  Widget build(BuildContext context) {
    final tokens = widget.tokens;
    return SafeArea(
      child: ConstrainedBox(
        constraints: BoxConstraints(
          maxHeight: MediaQuery.of(context).size.height * 0.86,
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: <Widget>[
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 18, 20, 0),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    widget.generateOnly ? 'Generate another format' : 'Formats',
                    style: GoogleFonts.sourceSerif4(
                      fontSize: 18,
                      fontWeight: FontWeight.w600,
                      color: tokens.text,
                    ),
                  ),
                  const SizedBox(height: 4),
                  Text(
                    widget.generateOnly
                        ? 'Choose a format you have not generated yet.'
                        : 'Readable formats generated for this paper.',
                    style: GoogleFonts.ibmPlexSans(
                      fontSize: 13,
                      color: tokens.textSoft,
                    ),
                  ),
                ],
              ),
            ),
            Flexible(
              child: FutureBuilder<ApiResult<ReportFormats>>(
                future: _formatsFuture,
                builder: (context, snapshot) {
                  if (snapshot.connectionState != ConnectionState.done) {
                    return const Padding(
                      padding: EdgeInsets.all(32),
                      child: Center(
                        child: CircularProgressIndicator(
                          key: ValueKey('reader-formats-loading'),
                        ),
                      ),
                    );
                  }
                  final result = snapshot.data;
                  if (result == null ||
                      !result.isSuccess ||
                      result.value == null) {
                    return _failure(tokens);
                  }
                  return _formatList(tokens, result.value!.items);
                },
              ),
            ),
          ],
        ),
      ),
    );
  }

  /// Menampilkan kegagalan endpoint format dengan pemuatan ulang.
  Widget _failure(ReaderThemeTokens tokens) => Padding(
    key: const ValueKey('reader-formats-error'),
    padding: const EdgeInsets.all(32),
    child: Column(
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        Text(
          'Formats could not be loaded.',
          style: GoogleFonts.ibmPlexSans(fontSize: 13, color: tokens.text),
        ),
        const SizedBox(height: 12),
        OutlinedButton(
          onPressed: () => setState(_loadFormats),
          child: const Text('Try again'),
        ),
      ],
    ),
  );

  /// Menyusun bagian ready dan not generated tanpa klaim status palsu.
  Widget _formatList(ReaderThemeTokens tokens, List<ReportFormatItem> formats) {
    final generatedVersions = formats
        .map((format) => format.pipelineVersion)
        .toSet();
    final pendingVersions = supportedPipelineVersions
        .where((version) => !generatedVersions.contains(version))
        .toList(growable: false);
    return ListView(
      shrinkWrap: true,
      padding: const EdgeInsets.fromLTRB(20, 12, 20, 24),
      children: <Widget>[
        if (!widget.generateOnly) ...[
          _sectionLabel('READY', tokens),
          const SizedBox(height: 8),
          if (formats.isEmpty) _emptyNote('No formats are ready yet.', tokens),
          ...formats.map(
            (format) => _formatRow(
              tokens: tokens,
              key: ValueKey(
                'reader-format-open-${format.formatId ?? format.pipelineVersion}',
              ),
              label: format.formatLabel,
              subtitle: 'Generated ${format.generatedAt.toLocal()}',
              isCurrent: format.formatId != null
                  ? format.formatId == widget.currentFormatId
                  : format.pipelineVersion == widget.currentVersion,
              trailing: 'Open now',
              onTap: () {
                Navigator.of(context).pop();
                widget.onOpenReport(format);
              },
            ),
          ),
        ],
        if (widget.generateOnly && pendingVersions.isEmpty)
          _emptyNote('All formats have already been generated.', tokens),
        if (widget.generateOnly && pendingVersions.isNotEmpty) ...<Widget>[
          const SizedBox(height: 18),
          _sectionLabel('NOT GENERATED', tokens),
          const SizedBox(height: 8),
          ...pendingVersions.map(
            (version) => _formatRow(
              tokens: tokens,
              key: ValueKey('generate-format-$version'),
              label: reportFormatLabels[version] ?? version,
              subtitle: 'Create this format from the same paper.',
              isCurrent: false,
              trailing: 'Generate',
              onTap: () {
                Navigator.of(context).pop();
                widget.onGenerateFormat(version);
              },
            ),
          ),
        ],
        if (widget.generateOnly) ...[
          const SizedBox(height: 14),
          Text(
            'Generating takes a few minutes. We will notify you when it is '
            'ready.',
            style: GoogleFonts.ibmPlexMono(
              fontSize: 11,
              color: tokens.textSoft,
            ),
          ),
        ],
      ],
    );
  }

  Widget _sectionLabel(String text, ReaderThemeTokens tokens) => Text(
    text,
    style: GoogleFonts.ibmPlexMono(
      fontSize: 10.5,
      fontWeight: FontWeight.w600,
      letterSpacing: 0.8,
      color: tokens.textSoft,
    ),
  );

  Widget _emptyNote(String text, ReaderThemeTokens tokens) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 8),
    child: Text(
      text,
      key: const ValueKey('reader-formats-empty'),
      style: GoogleFonts.ibmPlexSans(fontSize: 13, color: tokens.textSoft),
    ),
  );

  /// Menyusun baris format dengan badge Ready atau aksi Generate.
  Widget _formatRow({
    required ReaderThemeTokens tokens,
    required Key key,
    required String label,
    required String subtitle,
    required bool isCurrent,
    required String trailing,
    required VoidCallback onTap,
  }) {
    return InkWell(
      key: key,
      onTap: onTap,
      borderRadius: BorderRadius.circular(12),
      child: Container(
        margin: const EdgeInsets.only(bottom: 8),
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
        decoration: BoxDecoration(
          color: tokens.background,
          borderRadius: BorderRadius.circular(12),
          border: Border.all(color: isCurrent ? tokens.accent : tokens.border),
        ),
        child: Row(
          children: <Widget>[
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Row(
                    children: <Widget>[
                      Flexible(
                        child: Text(
                          label,
                          overflow: TextOverflow.ellipsis,
                          style: GoogleFonts.sourceSerif4(
                            fontSize: 15,
                            fontWeight: FontWeight.w600,
                            color: tokens.text,
                          ),
                        ),
                      ),
                      if (isCurrent)
                        Padding(
                          padding: const EdgeInsets.only(left: 8),
                          child: Text(
                            'CURRENT',
                            style: GoogleFonts.ibmPlexMono(
                              fontSize: 9.5,
                              fontWeight: FontWeight.w600,
                              letterSpacing: 0.6,
                              color: tokens.accent,
                            ),
                          ),
                        ),
                    ],
                  ),
                  const SizedBox(height: 2),
                  Text(
                    subtitle,
                    style: GoogleFonts.ibmPlexMono(
                      fontSize: 11,
                      color: tokens.textSoft,
                    ),
                  ),
                ],
              ),
            ),
            Text(
              trailing,
              style: GoogleFonts.ibmPlexSans(
                fontSize: 13,
                fontWeight: FontWeight.w600,
                color: tokens.accent,
              ),
            ),
          ],
        ),
      ),
    );
  }
}
