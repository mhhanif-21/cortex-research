/// Lembar artefak Example Report untuk pratinjau hasil laporan komparatif nyata.
library;

import 'package:flutter/material.dart';
import '../../core/api/json_codec.dart';
import '../../core/api/reader_asset_loader.dart';
import '../../core/theme/app_theme_tokens.dart';
import '../reader/reader_asset_image.dart';
import 'studio_repository.dart';

const _w600 = FontWeight.w600;
const _w700 = FontWeight.w700;

/// Menampilkan lembar bawah interaktif untuk pratinjau contoh laporan hasil komputasi.
class StudioSheetReport extends StatefulWidget {
  /// Mengikat daftar run, run terpilih, dan callback interaksi pengguna.
  const StudioSheetReport({
    super.key,
    required this.runs,
    this.initialRunId,
    this.repository,
    this.roomId,
    this.assetBaseUri,
    this.assetLoader,
    this.onAskRevision,
    this.onSaveFormat,
    this.onOpenFullReader,
  });

  final List<Map<String, Object?>> runs;
  final String? initialRunId;
  final StudioRepository? repository;
  final String? roomId;
  final Uri? assetBaseUri;
  final ReaderAssetLoader? assetLoader;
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
  bool _fetchFailed = false;

  /// Menyusun daftar run siap baca yang konsisten untuk indeks pemilih dan pemuatan dokumen.
  List<Map<String, Object?>> get _activeRuns {
    final ready = widget.runs.where((r) => r['status'] == 'ready').toList();
    final id = widget.initialRunId;
    if (id != null && !ready.any((r) => r['id'] == id)) {
      final target = widget.runs.where((r) => r['id'] == id).toList();
      if (target.isNotEmpty) return [...ready, ...target];
    }
    return ready.isNotEmpty ? ready : widget.runs;
  }

  @override
  void initState() {
    super.initState();
    final runs = _activeRuns;
    if (widget.initialRunId != null) {
      final idx = runs.indexWhere((r) => r['id'] == widget.initialRunId);
      if (idx >= 0) _selectedIdx = idx;
    } else if (runs.isNotEmpty) {
      _selectedIdx = runs.length - 1;
    }
    _fetchDocumentIfNeeded();
  }

  @override
  void dispose() {
    widget.assetLoader?.close();
    super.dispose();
  }

  /// Memuat dokumen laporan secara on-demand bila belum tersedia di memori.
  Future<void> _fetchDocumentIfNeeded() async {
    final runs = _activeRuns;
    final run = runs.isNotEmpty && _selectedIdx < runs.length
        ? runs[_selectedIdx]
        : null;
    final runId = (run?['id'] as String?) ?? widget.initialRunId;
    if (runId == null || _loadedDocs.containsKey(runId)) return;
    if (run?['document'] != null || widget.repository == null) return;
    if (widget.roomId == null) return;

    setState(() {
      _isLoading = true;
      _fetchFailed = false;
    });
    final res = await widget.repository!.preview(widget.roomId!, runId);
    if (!mounted) return;
    setState(() {
      _isLoading = false;
      if (res.isSuccess && res.value != null) {
        _loadedDocs[runId] = res.value!;
      } else {
        _fetchFailed = true;
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final t = context.appThemeTokens;
    final sage = t.sage;
    final runs = _activeRuns;
    final run = runs.isNotEmpty && _selectedIdx < runs.length
        ? runs[_selectedIdx]
        : null;
    final runId = (run?['id'] as String?) ?? widget.initialRunId;
    final doc =
        (runId != null ? _loadedDocs[runId] : null) ??
        run?['document'] as Map<String, Object?>?;
    final paperId =
        run?['paper_id'] as String? ??
        doc?['source_identifier'] as String? ??
        'arXiv Paper';
    final title =
        doc?['title'] as String? ?? 'Research Analysis Report ($paperId)';
    final rawSecs = doc?['sections'] as List? ?? const [];
    final sections = rawSecs.map(requireJsonObject).toList();

    return Container(
      decoration: BoxDecoration(
        color: t.surface,
        borderRadius: const BorderRadius.vertical(top: Radius.circular(28)),
        border: Border(top: BorderSide(color: t.borderSoft)),
      ),
      child: SafeArea(
        top: false,
        child: Column(
          children: [
            _buildHeader(context, t, sage, runId),
            if (runs.length > 1) _buildPaperSwitcher(t, runs),
            Expanded(
              child: ListView(
                padding: const EdgeInsets.fromLTRB(20, 16, 20, 24),
                children: [
                  _buildDocumentMeta(t, paperId, title),
                  const SizedBox(height: 16),
                  if (_isLoading)
                    const Center(child: CircularProgressIndicator())
                  else if (sections.isEmpty)
                    _buildFallbackPreview(context, t, runId)
                  else
                    for (var i = 0; i < sections.length; i++) ...[
                      _buildSectionView(context, t, sage, sections[i], i + 1),
                      const SizedBox(height: 16),
                    ],
                ],
              ),
            ),
            _buildBottomBar(context, t),
          ],
        ),
      ),
    );
  }

  /// Membangun header lembar artefak laporan contoh.
  Widget _buildHeader(
    BuildContext context,
    AppThemeTokens t,
    Color sage,
    String? runId,
  ) {
    final softSage = sage.withValues(alpha: 0.12);
    final titleStyle = TextStyle(fontSize: 13, fontWeight: _w600, color: t.ink);
    return Container(
      padding: const EdgeInsets.fromLTRB(16, 10, 16, 12),
      decoration: BoxDecoration(
        color: t.surface,
        border: Border(bottom: BorderSide(color: t.borderSoft)),
      ),
      child: Column(
        children: [
          Container(
            width: 36,
            height: 4,
            margin: const EdgeInsets.only(bottom: 12),
            decoration: BoxDecoration(
              color: t.borderSoft,
              borderRadius: BorderRadius.circular(2),
            ),
          ),
          Row(
            children: [
              Container(
                width: 32,
                height: 32,
                decoration: BoxDecoration(
                  color: softSage,
                  borderRadius: BorderRadius.circular(8),
                ),
                child: Icon(Icons.menu_book, size: 18, color: sage),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Wrap(
                      spacing: 6,
                      runSpacing: 2,
                      children: [
                        Text('Example Report', style: titleStyle),
                        _citationBadge(sage, 'Quality Passed'),
                      ],
                    ),
                    Text(
                      'Hasil Uji Nyata Berdasarkan Format Aktif',
                      style: TextStyle(fontSize: 11, color: t.ink2),
                    ),
                  ],
                ),
              ),
              if (widget.onOpenFullReader != null && runId != null)
                IconButton(
                  visualDensity: VisualDensity.compact,
                  tooltip: 'Buka tampilan pembaca penuh',
                  onPressed: () {
                    Navigator.of(context).pop();
                    widget.onOpenFullReader!(runId);
                  },
                  icon: Icon(
                    Icons.open_in_full_outlined,
                    size: 17,
                    color: t.ink2,
                  ),
                ),
              IconButton(
                visualDensity: VisualDensity.compact,
                onPressed: Navigator.of(context).pop,
                icon: Icon(Icons.close, size: 18, color: t.ink2),
              ),
            ],
          ),
        ],
      ),
    );
  }

  /// Membangun tombol beralih paper jika terdapat beberapa paper contoh.
  Widget _buildPaperSwitcher(
    AppThemeTokens t,
    List<Map<String, Object?>> runs,
  ) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
      decoration: BoxDecoration(
        color: t.background,
        border: Border(bottom: BorderSide(color: t.borderSoft)),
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
                    padding: const EdgeInsets.symmetric(vertical: 6),
                    decoration: BoxDecoration(
                      color: _selectedIdx == i ? t.surface : Colors.transparent,
                      borderRadius: BorderRadius.circular(8),
                      border: Border.all(
                        color: _selectedIdx == i
                            ? t.borderSoft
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
                        fontWeight: _selectedIdx == i ? _w600 : FontWeight.w500,
                        color: _selectedIdx == i ? t.ink : t.ink2,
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
  Widget _buildDocumentMeta(AppThemeTokens t, String paperId, String title) {
    final idStyle = TextStyle(fontSize: 11, fontWeight: _w600, color: t.copper);
    final ts = TextStyle(fontSize: 16.5, fontWeight: _w700, color: t.ink);
    return Container(
      padding: const EdgeInsets.only(bottom: 12),
      decoration: BoxDecoration(
        border: Border(bottom: BorderSide(color: t.borderSoft)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Wrap(
            spacing: 8,
            runSpacing: 2,
            children: [
              Text('arXiv:$paperId', style: idStyle),
              Text(
                '• 4 min read • Citations Verified',
                style: TextStyle(fontSize: 11, color: t.ink2),
              ),
            ],
          ),
          const SizedBox(height: 6),
          Text(title, style: ts),
        ],
      ),
    );
  }

  /// Membangun tampilan seksi laporan dengan paragraf, callout, figur, atau tabel.
  Widget _buildSectionView(
    BuildContext context,
    AppThemeTokens t,
    Color sage,
    Map<String, Object?> section,
    int index,
  ) {
    final title = section['title'] as String? ?? 'Section $index';
    final rawBlocks = section['blocks'] as List? ?? const [];
    final blocks = rawBlocks.map(requireJsonObject).toList();
    final secStyle = TextStyle(fontSize: 11, fontWeight: _w700, color: t.ink2);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text('0$index. $title'.toUpperCase(), style: secStyle),
        const SizedBox(height: 8),
        for (final b in blocks) ...[
          _buildBlock(context, t, sage, b),
          const SizedBox(height: 8),
        ],
      ],
    );
  }

  /// Merender blok paragraf, figur, callout, atau tabel data.
  Widget _buildBlock(
    BuildContext context,
    AppThemeTokens t,
    Color sage,
    Map<String, Object?> block,
  ) {
    final type = block['type'] as String? ?? 'paragraph';
    if (type == 'table') return _buildTableBlock(t, block);
    if (type == 'figure') return _buildFigureBlock(t, block);

    final text = block['text'] as String? ?? '';
    final rawEv = block['evidence'] as List? ?? const [];
    final evidenceList = rawEv.map(requireJsonObject).toList();
    final pointId = block['point_id'] as String?;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(text, style: TextStyle(fontSize: 13, height: 1.6, color: t.ink)),
        if (evidenceList.isNotEmpty || (pointId != null && pointId.isNotEmpty))
          Padding(
            padding: const EdgeInsets.only(top: 6),
            child: Wrap(
              spacing: 6,
              runSpacing: 4,
              children: [
                for (var i = 0; i < evidenceList.length; i++)
                  InkWell(
                    borderRadius: BorderRadius.circular(4),
                    onTap: () =>
                        _showEvidenceDialog(context, t, evidenceList[i], i + 1),
                    child: _citationBadge(sage, '[Kutipan ${i + 1}]'),
                  ),
                if (evidenceList.isEmpty && pointId != null)
                  _citationBadge(sage, '[$pointId]'),
              ],
            ),
          ),
      ],
    );
  }

  /// Merender blok tabel terstruktur dengan dukungan gulir horizontal.
  Widget _buildTableBlock(AppThemeTokens t, Map<String, Object?> block) {
    final caption = block['caption'] as String? ?? 'Data Table';
    final rows = (block['rows'] as List? ?? const [])
        .map((r) => (r as List).map((c) => '$c').toList())
        .toList();
    final cellStyle = TextStyle(fontSize: 11, color: t.ink);
    final capStyle = TextStyle(fontSize: 11.5, fontWeight: _w600, color: t.ink);
    return Container(
      width: double.infinity,
      margin: const EdgeInsets.symmetric(vertical: 4),
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: t.background,
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: t.borderSoft),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(caption, style: capStyle),
          const SizedBox(height: 6),
          if (rows.isNotEmpty)
            SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: Table(
                defaultColumnWidth: const IntrinsicColumnWidth(),
                border: TableBorder.all(color: t.borderSoft, width: 0.5),
                children: [
                  for (final row in rows)
                    TableRow(
                      children: [
                        for (final c in row)
                          Padding(
                            padding: const EdgeInsets.all(6),
                            child: Text(c, style: cellStyle),
                          ),
                      ],
                    ),
                ],
              ),
            ),
        ],
      ),
    );
  }

  /// Merender blok gambar paper atau ikon diagram beserta keterangannya.
  Widget _buildFigureBlock(AppThemeTokens t, Map<String, Object?> block) {
    final caption = block['caption'] as String? ?? 'Figure Diagram';
    final path = block['asset_path'] as String?;
    final hasImg =
        path != null && path.isNotEmpty && widget.assetBaseUri != null;
    final capStyle = TextStyle(
      fontSize: 11,
      fontStyle: FontStyle.italic,
      color: t.ink2,
    );
    return Container(
      width: double.infinity,
      margin: const EdgeInsets.symmetric(vertical: 4),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: t.background,
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: t.borderSoft),
      ),
      child: Column(
        children: [
          if (hasImg)
            ConstrainedBox(
              constraints: const BoxConstraints(maxHeight: 240),
              child: ReaderAssetImage(
                uri: widget.assetBaseUri!.resolve(path),
                loader: widget.assetLoader,
                errorBuilder: (_, _, _) =>
                    Icon(Icons.broken_image_outlined, size: 32, color: t.ink2),
              ),
            )
          else
            Icon(Icons.schema_outlined, size: 36, color: t.ink2),
          const SizedBox(height: 6),
          Text(caption, style: capStyle, textAlign: TextAlign.center),
        ],
      ),
    );
  }

  /// Membangun chip kutipan bukti di bawah paragraf laporan.
  Widget _citationBadge(Color sage, String label) {
    final bg = sage.withValues(alpha: 0.12);
    final style = TextStyle(fontSize: 10, fontWeight: _w600, color: sage);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(4),
      ),
      child: Text(label, style: style),
    );
  }

  /// Menampilkan dialog kutipan bukti sumber paper saat badge kutipan ditekan.
  void _showEvidenceDialog(
    BuildContext context,
    AppThemeTokens t,
    Map<String, Object?> ev,
    int index,
  ) {
    final quote = ev['quote'] as String? ?? '';
    final secId = ev['source_section_id'] as String? ?? 'Source';
    final ts = TextStyle(fontSize: 13.5, fontWeight: _w700, color: t.ink);
    final bs = TextStyle(fontSize: 12.5, height: 1.5, color: t.ink2);
    showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        backgroundColor: t.surface,
        title: Text('Kutipan $index ($secId)', style: ts),
        content: Text('"$quote"', style: bs),
        actions: [
          TextButton(
            onPressed: Navigator.of(ctx).pop,
            child: const Text('Tutup'),
          ),
        ],
      ),
    );
  }

  /// Tampilan fallback bila dokumen penuh belum selesai dimuat.
  Widget _buildFallbackPreview(
    BuildContext context,
    AppThemeTokens t,
    String? runId,
  ) {
    final msg = _fetchFailed
        ? 'Gagal memuat isi laporan contoh dari server.'
        : 'Laporan uji telah berhasil dibuat dan tervalidasi.';
    final ms = TextStyle(fontSize: 12.5, fontWeight: _w600, color: t.ink);
    const bs = TextStyle(fontSize: 11.5);
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: t.background,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(
        children: [
          Icon(Icons.article_outlined, size: 32, color: t.ink2),
          const SizedBox(height: 8),
          Text(msg, style: ms, textAlign: TextAlign.center),
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            runSpacing: 6,
            alignment: WrapAlignment.center,
            children: [
              OutlinedButton(
                onPressed: _fetchDocumentIfNeeded,
                child: const Text('Muat Ulang Isi Laporan', style: bs),
              ),
              if (widget.onOpenFullReader != null && runId != null)
                FilledButton(
                  onPressed: () {
                    Navigator.of(context).pop();
                    widget.onOpenFullReader!(runId);
                  },
                  child: const Text('Buka di Pembaca Penuh', style: bs),
                ),
            ],
          ),
        ],
      ),
    );
  }

  /// Membangun bilah aksi bawah tersemat untuk simpan format.
  Widget _buildBottomBar(BuildContext context, AppThemeTokens t) {
    const lbl = Text('Jadikan Custom Format', style: TextStyle(fontSize: 12));
    return Container(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
      decoration: BoxDecoration(
        color: t.surface,
        border: Border(top: BorderSide(color: t.borderSoft)),
      ),
      child: SizedBox(
        width: double.infinity,
        child: FilledButton.icon(
          style: FilledButton.styleFrom(backgroundColor: t.sage),
          onPressed: () {
            Navigator.of(context).pop();
            widget.onSaveFormat?.call();
          },
          icon: const Icon(Icons.check, size: 16),
          label: lbl,
        ),
      ),
    );
  }
}
