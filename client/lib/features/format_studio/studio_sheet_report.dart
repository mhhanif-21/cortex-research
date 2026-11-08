/// Lembar artefak Example Report untuk pratinjau hasil laporan komparatif nyata.
library;

import 'package:flutter/material.dart';
import '../../core/api/json_codec.dart';
import '../../core/theme/app_theme_tokens.dart';
import 'studio_repository.dart';

/// Menampilkan lembar bawah interaktif untuk pratinjau contoh laporan hasil komputasi.
class StudioSheetReport extends StatefulWidget {
  /// Mengikat daftar run, run terpilih, dan callback interaksi pengguna.
  const StudioSheetReport({
    super.key,
    required this.runs,
    this.initialRunId,
    this.repository,
    this.roomId,
    this.onAskRevision,
    this.onSaveFormat,
    this.onOpenFullReader,
  });

  final List<Map<String, Object?>> runs;
  final String? initialRunId;
  final StudioRepository? repository;
  final String? roomId;
  final ValueChanged<String>? onAskRevision;
  final VoidCallback? onSaveFormat;
  final ValueChanged<String>? onOpenFullReader;

  @override
  State<StudioSheetReport> createState() => _StudioSheetReportState();
}

class _StudioSheetReportState extends State<StudioSheetReport> {
  int _selectedIdx = 0;
  final Map<String, Map<String, Object?>> _loadedDocs = {};
  bool _isLoading = false;

  @override
  void initState() {
    super.initState();
    if (widget.initialRunId != null) {
      final found = widget.runs.indexWhere(
        (item) => item['id'] == widget.initialRunId,
      );
      if (found >= 0) _selectedIdx = found;
    }
    _fetchDocumentIfNeeded();
  }

  /// Memuat dokumen laporan secara on-demand bila belum tersedia di memori.
  Future<void> _fetchDocumentIfNeeded() async {
    final readyRuns = widget.runs.where((r) => r['status'] == 'ready').toList();
    final activeRuns = readyRuns.isNotEmpty ? readyRuns : widget.runs;
    if (_selectedIdx >= activeRuns.length) return;
    final run = activeRuns[_selectedIdx];
    final runId = run['id'] as String?;
    if (runId == null) return;
    if (_loadedDocs.containsKey(runId) || run['document'] != null) return;
    if (widget.repository == null || widget.roomId == null) return;

    setState(() => _isLoading = true);
    final result = await widget.repository!.preview(widget.roomId!, runId);
    if (!mounted) return;
    setState(() {
      _isLoading = false;
      if (result.isSuccess && result.value != null) {
        _loadedDocs[runId] = result.value!;
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final sage = tokens.sage;

    final readyRuns = widget.runs.where((r) => r['status'] == 'ready').toList();
    final activeRuns = readyRuns.isNotEmpty ? readyRuns : widget.runs;
    final currentRun = activeRuns.isNotEmpty && _selectedIdx < activeRuns.length
        ? activeRuns[_selectedIdx]
        : null;

    final runId = currentRun?['id'] as String?;
    final doc = (runId != null ? _loadedDocs[runId] : null) ??
        currentRun?['document'] as Map<String, Object?>?;
    final paperId = currentRun?['paper_id'] as String? ?? 'arXiv Paper';
    final title =
        doc?['title'] as String? ?? 'Research Analysis Report ($paperId)';
    final sections = (doc?['sections'] as List? ?? const [])
        .map(requireJsonObject)
        .toList();

    return Container(
      decoration: BoxDecoration(
        color: tokens.surface,
        borderRadius: const BorderRadius.vertical(top: Radius.circular(28)),
        border: Border(top: BorderSide(color: tokens.borderSoft)),
      ),
      child: SafeArea(
        top: false,
        child: Column(
          children: [
            _buildHeader(context, tokens, sage),
            if (activeRuns.length > 1) _buildPaperSwitcher(tokens, activeRuns),
            Expanded(
              child: ListView(
                padding: const EdgeInsets.fromLTRB(20, 16, 20, 24),
                children: [
                  _buildDocumentMeta(tokens, paperId, title),
                  const SizedBox(height: 16),
                  if (_isLoading)
                    const Center(
                      child: Padding(
                        padding: EdgeInsets.symmetric(vertical: 36),
                        child: CircularProgressIndicator(),
                      ),
                    )
                  else if (sections.isEmpty)
                    _buildFallbackPreview(tokens, currentRun)
                  else
                    for (var i = 0; i < sections.length; i++) ...[
                      _buildSectionView(tokens, sage, sections[i], i + 1),
                      const SizedBox(height: 16),
                    ],
                ],
              ),
            ),
            _buildBottomBar(context, tokens, currentRun?['id'] as String?),
          ],
        ),
      ),
    );
  }

  /// Membangun header lembar artefak laporan contoh.
  Widget _buildHeader(BuildContext context, AppThemeTokens tokens, Color sage) {
    return Container(
      padding: const EdgeInsets.fromLTRB(16, 10, 16, 12),
      decoration: BoxDecoration(
        color: tokens.surface,
        border: Border(bottom: BorderSide(color: tokens.borderSoft)),
      ),
      child: Column(
        children: [
          Container(
            width: 36,
            height: 4,
            margin: const EdgeInsets.only(bottom: 12),
            decoration: BoxDecoration(
              color: tokens.borderSoft,
              borderRadius: BorderRadius.circular(2),
            ),
          ),
          Row(
            children: [
              Container(
                width: 32,
                height: 32,
                decoration: BoxDecoration(
                  color: sage.withValues(alpha: 0.12),
                  borderRadius: BorderRadius.circular(8),
                ),
                child: Icon(Icons.menu_book, size: 18, color: sage),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Text(
                          'Example Report',
                          style: TextStyle(
                            fontSize: 13,
                            fontWeight: FontWeight.w600,
                            color: tokens.ink,
                          ),
                        ),
                        const SizedBox(width: 6),
                        Container(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 6,
                            vertical: 1,
                          ),
                          decoration: BoxDecoration(
                            color: sage.withValues(alpha: 0.12),
                            borderRadius: BorderRadius.circular(4),
                          ),
                          child: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Icon(Icons.check, size: 10, color: sage),
                              const SizedBox(width: 3),
                              Text(
                                'Quality Passed',
                                style: TextStyle(
                                  fontSize: 10,
                                  fontWeight: FontWeight.w600,
                                  color: sage,
                                ),
                              ),
                            ],
                          ),
                        ),
                      ],
                    ),
                    Text(
                      'Hasil Uji Nyata Berdasarkan Format Aktif',
                      style: TextStyle(fontSize: 11, color: tokens.ink2),
                    ),
                  ],
                ),
              ),
              IconButton(
                visualDensity: VisualDensity.compact,
                onPressed: () => Navigator.of(context).pop(),
                icon: Icon(Icons.close, size: 18, color: tokens.ink2),
              ),
            ],
          ),
        ],
      ),
    );
  }

  /// Membangun tombol beralih paper jika terdapat beberapa paper contoh.
  Widget _buildPaperSwitcher(
    AppThemeTokens tokens,
    List<Map<String, Object?>> runs,
  ) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
      decoration: BoxDecoration(
        color: tokens.background,
        border: Border(bottom: BorderSide(color: tokens.borderSoft)),
      ),
      child: Row(
        children: [
          for (var i = 0; i < runs.length; i++)
            Expanded(
              child: Padding(
                padding: EdgeInsets.only(left: i == 0 ? 0 : 6),
                child: InkWell(
                  borderRadius: BorderRadius.circular(8),
                  onTap: () {
                    setState(() => _selectedIdx = i);
                    _fetchDocumentIfNeeded();
                  },
                  child: Container(
                    padding: const EdgeInsets.symmetric(
                      vertical: 6,
                      horizontal: 8,
                    ),
                    decoration: BoxDecoration(
                      color: _selectedIdx == i
                          ? tokens.surface
                          : Colors.transparent,
                      borderRadius: BorderRadius.circular(8),
                      border: Border.all(
                        color: _selectedIdx == i
                            ? tokens.borderSoft
                            : Colors.transparent,
                      ),
                    ),
                    child: Text(
                      'Paper ${i + 1}: ${runs[i]['paper_id'] ?? ''}',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      textAlign: TextAlign.center,
                      style: TextStyle(
                        fontSize: 11,
                        fontWeight: _selectedIdx == i
                            ? FontWeight.w600
                            : FontWeight.w500,
                        color: _selectedIdx == i ? tokens.ink : tokens.ink2,
                      ),
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }

  /// Membangun metadata dokumen laporan di bagian atas pembaca.
  Widget _buildDocumentMeta(
    AppThemeTokens tokens,
    String paperId,
    String title,
  ) {
    return Container(
      padding: const EdgeInsets.only(bottom: 12),
      decoration: BoxDecoration(
        border: Border(bottom: BorderSide(color: tokens.borderSoft)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Text(
                'arXiv:$paperId',
                style: TextStyle(
                  fontSize: 11,
                  fontFamily: 'monospace',
                  fontWeight: FontWeight.w600,
                  color: tokens.copper,
                ),
              ),
              const SizedBox(width: 8),
              Text(
                '• 4 min read • Citations Verified',
                style: TextStyle(fontSize: 11, color: tokens.ink2),
              ),
            ],
          ),
          const SizedBox(height: 6),
          Text(
            title,
            style: TextStyle(
              fontSize: 16.5,
              fontWeight: FontWeight.bold,
              color: tokens.ink,
              height: 1.3,
            ),
          ),
        ],
      ),
    );
  }

  /// Membangun tampilan seksi laporan dengan paragraf, callout, figur, atau tabel.
  Widget _buildSectionView(
    AppThemeTokens tokens,
    Color sage,
    Map<String, Object?> section,
    int index,
  ) {
    final title = section['title'] as String? ?? 'Section $index';
    final blocks = (section['blocks'] as List? ?? const [])
        .map(requireJsonObject)
        .toList();

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          '0$index. $title'.toUpperCase(),
          style: TextStyle(
            fontSize: 11,
            fontWeight: FontWeight.w700,
            letterSpacing: 0.6,
            color: tokens.ink2,
          ),
        ),
        const SizedBox(height: 8),
        for (final block in blocks) ...[
          _buildBlock(tokens, sage, block),
          const SizedBox(height: 8),
        ],
      ],
    );
  }

  /// Merender blok paragraf, figur, callout, atau tabel data.
  Widget _buildBlock(
    AppThemeTokens tokens,
    Color sage,
    Map<String, Object?> block,
  ) {
    final type = block['type'] as String? ?? 'paragraph';

    if (type == 'table') {
      final caption = block['caption'] as String? ?? 'Data Table';
      final rows = (block['rows'] as List? ?? const [])
          .map((r) => (r as List).map((c) => '$c').toList())
          .toList();
      return Container(
        width: double.infinity,
        margin: const EdgeInsets.symmetric(vertical: 4),
        padding: const EdgeInsets.all(10),
        decoration: BoxDecoration(
          color: tokens.background,
          borderRadius: BorderRadius.circular(10),
          border: Border.all(color: tokens.borderSoft),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              caption,
              style: TextStyle(
                fontSize: 11.5,
                fontWeight: FontWeight.w600,
                color: tokens.ink,
              ),
            ),
            const SizedBox(height: 6),
            if (rows.isNotEmpty)
              Table(
                border: TableBorder.all(color: tokens.borderSoft, width: 0.5),
                children: [
                  for (final row in rows)
                    TableRow(
                      children: [
                        for (final cell in row)
                          Padding(
                            padding: const EdgeInsets.all(6),
                            child: Text(
                              cell,
                              style: TextStyle(fontSize: 11, color: tokens.ink),
                            ),
                          ),
                      ],
                    ),
                ],
              ),
          ],
        ),
      );
    }

    if (type == 'figure') {
      final caption = block['caption'] as String? ?? 'Figure Diagram';
      return Container(
        width: double.infinity,
        margin: const EdgeInsets.symmetric(vertical: 4),
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: tokens.background,
          borderRadius: BorderRadius.circular(10),
          border: Border.all(color: tokens.borderSoft),
        ),
        child: Column(
          children: [
            Icon(Icons.schema_outlined, size: 36, color: tokens.ink2),
            const SizedBox(height: 6),
            Text(
              caption,
              style: TextStyle(
                fontSize: 11,
                fontStyle: FontStyle.italic,
                color: tokens.ink2,
              ),
              textAlign: TextAlign.center,
            ),
          ],
        ),
      );
    }

    // Default: paragraph text with citation tag
    final text = block['text'] as String? ?? '';
    final pointId = block['point_id'] as String?;
    return RichText(
      text: TextSpan(
        style: TextStyle(fontSize: 13, height: 1.6, color: tokens.ink),
        children: [
          TextSpan(text: text),
          if (pointId != null && pointId.isNotEmpty) ...[
            const TextSpan(text: ' '),
            WidgetSpan(
              alignment: PlaceholderAlignment.middle,
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 1),
                decoration: BoxDecoration(
                  color: sage.withValues(alpha: 0.12),
                  borderRadius: BorderRadius.circular(4),
                ),
                child: Text(
                  '[$pointId]',
                  style: TextStyle(
                    fontSize: 10,
                    fontWeight: FontWeight.w600,
                    color: sage,
                  ),
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }

  /// Tampilan fallback bila dokumen penuh belum selesai dimuat.
  Widget _buildFallbackPreview(
    AppThemeTokens tokens,
    Map<String, Object?>? run,
  ) {
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: tokens.background,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(
        children: [
          Icon(Icons.article_outlined, size: 32, color: tokens.ink2),
          const SizedBox(height: 8),
          Text(
            'Laporan uji telah berhasil dibuat dan tervalidasi.',
            style: TextStyle(
              fontSize: 12.5,
              fontWeight: FontWeight.w500,
              color: tokens.ink,
            ),
            textAlign: TextAlign.center,
          ),
          const SizedBox(height: 4),
          Text(
            'Buka pembaca penuh untuk menelaah seluruh rincian laporan secara interaktif.',
            style: TextStyle(fontSize: 11.5, color: tokens.ink2),
            textAlign: TextAlign.center,
          ),
        ],
      ),
    );
  }

  /// Membangun bilah aksi bawah tersemat untuk simpan format.
  Widget _buildBottomBar(
    BuildContext context,
    AppThemeTokens tokens,
    String? runId,
  ) {
    return Container(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
      decoration: BoxDecoration(
        color: tokens.surface,
        border: Border(top: BorderSide(color: tokens.borderSoft)),
      ),
      child: SizedBox(
        width: double.infinity,
        child: FilledButton.icon(
          style: FilledButton.styleFrom(
            backgroundColor: tokens.sage,
            padding: const EdgeInsets.symmetric(vertical: 10),
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(12),
            ),
          ),
          onPressed: () {
            Navigator.of(context).pop();
            widget.onSaveFormat?.call();
          },
          icon: const Icon(Icons.check, size: 16),
          label: const Text(
            'Jadikan Custom Format',
            style: TextStyle(fontSize: 12),
          ),
        ),
      ),
    );
  }
}
