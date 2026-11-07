// Purpose: kartu figur, tabel sumber, dan pembesaran gambar.
part of 'reader_screen.dart';

extension _ReaderScreenFigures on _ReaderScreenState {
  // Figures & Zoom (.r-figure)

  Widget _buildFigures(
    BuildContext context,
    ReaderReport report,
    ReaderViewState state,
    ReaderThemeTokens tokens,
  ) {
    if (report.figures.isEmpty) return const SizedBox.shrink();

    final unplacedFigures = report.figures
        .where((figure) {
          final cleanId = figure.id.trim().toLowerCase();
          final inMarkdown = _getNodes(report.markdown).any(
            (node) =>
                node.type == SafeMarkdownNodeType.visual &&
                (node.text.trim().toLowerCase() == cleanId ||
                    cleanId.endsWith(node.text.trim().toLowerCase()) ||
                    node.text.trim().toLowerCase().endsWith(cleanId)),
          );
          return !inMarkdown;
        })
        .toList(growable: false);

    if (unplacedFigures.isEmpty) return const SizedBox.shrink();

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: unplacedFigures
          .map(
            (figure) => _buildSingleFigureCard(
              context,
              report,
              figure,
              state,
              tokens,
              index: report.figures.indexOf(figure) + 1,
              total: report.figures.length,
            ),
          )
          .toList(growable: false),
    );
  }

  Widget _buildSingleFigureCard(
    BuildContext context,
    ReaderReport report,
    ReaderFigure figure,
    ReaderViewState state,
    ReaderThemeTokens tokens, {
    int index = 1,
    int total = 1,
  }) {
    final assetUri = _assetUri(report, figure.assetPath);
    return _ReaderFigureCard(
      figure: figure,
      state: state,
      tokens: tokens,
      index: index,
      total: total,
      assetUri: assetUri,
      loader: report.assetLoader,
      bodyStyle: _bodyStyle(state, tokens),
      inlineText: (text, style) =>
          _buildMathRichText(text, style, tokens: tokens),
      sourceTable: figure.tableRows.isEmpty
          ? null
          : _buildSourceTable(context, figure.tableRows, state, tokens),
      openInPaper: widget.previewMode || report.pdfUri.isEmpty
          ? null
          : () => widget.externalLinkOpener.open(report.pdfUri),
      onOpenViewer: (uri) => _showFullScreenImage(
        context,
        uri,
        report.assetLoader,
        figure.caption,
        index: index,
        total: total,
        openInPaper: widget.previewMode || report.pdfUri.isEmpty
            ? null
            : () => widget.externalLinkOpener.open(report.pdfUri),
      ),
    );
  }

  Widget _buildSourceTable(
    BuildContext context,
    List<List<String>> rows,
    ReaderViewState state,
    ReaderThemeTokens tokens,
  ) {
    if (rows.isEmpty) return const SizedBox.shrink();
    final textStyle = _bodyStyle(state, tokens);

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(
          padding: const EdgeInsets.only(bottom: 6),
          child: Row(
            children: [
              Icon(Icons.table_chart_outlined, size: 16, color: tokens.accent),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  'Source Table (scroll horizontally ↔)',
                  style: GoogleFonts.ibmPlexMono(
                    fontSize: 11,
                    color: tokens.textSoft,
                  ),
                ),
              ),
            ],
          ),
        ),
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: Table(
            key: const ValueKey('reader-v2-source-table'),
            defaultColumnWidth: const IntrinsicColumnWidth(),
            border: TableBorder.all(
              color: tokens.border,
              borderRadius: BorderRadius.circular(8),
            ),
            children: rows
                .asMap()
                .entries
                .map((entry) {
                  final rowIndex = entry.key;
                  final isHeader = rowIndex == 0;
                  return TableRow(
                    decoration: BoxDecoration(
                      color: isHeader
                          ? tokens.surface
                          : (rowIndex.isEven
                                ? tokens.surface.withAlpha(70)
                                : null),
                    ),
                    children: entry.value
                        .map(
                          (cell) => Padding(
                            padding: const EdgeInsets.symmetric(
                              horizontal: 14,
                              vertical: 10,
                            ),
                            child: _buildMathRichText(
                              cell,
                              isHeader
                                  ? GoogleFonts.ibmPlexMono(
                                      fontSize: 12 * state.fontScale,
                                      fontWeight: FontWeight.w600,
                                      color: tokens.textSoft,
                                    )
                                  : textStyle,
                              tokens: tokens,
                            ),
                          ),
                        )
                        .toList(growable: false),
                  );
                })
                .toList(growable: false),
          ),
        ),
      ],
    );
  }
}

/// Kartu figur dengan label nomor, aksi jujur, dan retry saat gagal.
class _ReaderFigureCard extends StatefulWidget {
  const _ReaderFigureCard({
    required this.figure,
    required this.state,
    required this.tokens,
    required this.index,
    required this.total,
    required this.assetUri,
    required this.loader,
    required this.bodyStyle,
    required this.inlineText,
    required this.sourceTable,
    required this.openInPaper,
    required this.onOpenViewer,
  });

  final ReaderFigure figure;
  final ReaderViewState state;
  final ReaderThemeTokens tokens;
  final int index;
  final int total;
  final Uri? assetUri;
  final ReaderAssetLoader? loader;
  final TextStyle bodyStyle;
  final Widget Function(String text, TextStyle style) inlineText;
  final Widget? sourceTable;
  final VoidCallback? openInPaper;
  final void Function(Uri uri) onOpenViewer;

  @override
  State<_ReaderFigureCard> createState() => _ReaderFigureCardState();
}

class _ReaderFigureCardState extends State<_ReaderFigureCard> {
  var _attempt = 0;

  @override
  Widget build(BuildContext context) {
    final figure = widget.figure;
    final tokens = widget.tokens;
    final state = widget.state;
    final assetUri = widget.assetUri;
    final hasImage = assetUri != null;
    return Container(
      key: ValueKey('reader-figure-${figure.id}'),
      margin: const EdgeInsets.symmetric(vertical: 12, horizontal: 20),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: tokens.surface,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: tokens.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Wrap(
            crossAxisAlignment: WrapCrossAlignment.center,
            spacing: 8,
            runSpacing: 6,
            alignment: WrapAlignment.spaceBetween,
            children: <Widget>[
              Text(
                'FIGURE ${widget.index}',
                key: ValueKey('reader-figure-label-${figure.id}'),
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 10.5,
                  fontWeight: FontWeight.w600,
                  letterSpacing: 0.8,
                  color: tokens.textSoft,
                ),
              ),
              Wrap(
                crossAxisAlignment: WrapCrossAlignment.center,
                children: <Widget>[
                  if (widget.assetUri != null)
                    IconButton(
                      key: ValueKey('reader-figure-zoom-${figure.id}'),
                      tooltip: 'Open figure',
                      onPressed: () => widget.onOpenViewer(widget.assetUri!),
                      iconSize: 18,
                      visualDensity: VisualDensity.compact,
                      icon: Icon(Icons.zoom_in_rounded, color: tokens.textSoft),
                    ),
                  TextButton(
                    key: ValueKey('reader-figure-open-${figure.id}'),
                    onPressed: widget.openInPaper,
                    child: Text(
                      'Open in paper',
                      style: GoogleFonts.ibmPlexSans(
                        fontSize: 12,
                        color: widget.openInPaper == null
                            ? tokens.textSoft
                            : tokens.accent,
                      ),
                    ),
                  ),
                  IconButton(
                    key: ValueKey('reader-figure-save-${figure.id}'),
                    tooltip: 'Saving images is not available yet.',
                    onPressed: null,
                    iconSize: 18,
                    icon: Icon(Icons.download_outlined, color: tokens.border),
                  ),
                ],
              ),
            ],
          ),
          if (widget.sourceTable != null) widget.sourceTable!,
          if (hasImage)
            GestureDetector(
              key: ValueKey('reader-figure-view-${figure.id}'),
              onTap: () => widget.onOpenViewer(assetUri),
              child: ClipRRect(
                borderRadius: BorderRadius.circular(10),
                child: ReaderAssetImage(
                  uri: assetUri,
                  key: ValueKey('reader-figure-image-${figure.id}-$_attempt'),
                  loader: widget.loader,
                  loadingBuilder: (context, child, progress) {
                    if (progress == null) return child;
                    return Padding(
                      padding: const EdgeInsets.all(24),
                      child: Center(
                        child: CircularProgressIndicator(color: tokens.accent),
                      ),
                    );
                  },
                  errorBuilder: (context, error, stackTrace) =>
                      _failure(tokens, figure),
                ),
              ),
            ),
          if (!figure.available &&
              figure.tableRows.isEmpty &&
              !hasImage) ...<Widget>[
            Text(
              'Figure unavailable: ${figure.caption}',
              style: widget.bodyStyle,
            ),
            _retry(tokens, figure),
          ],
          if (figure.caption.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: widget.inlineText(
                figure.caption,
                GoogleFonts.ibmPlexSans(
                  fontSize: 12.5 * state.fontScale,
                  color: tokens.textSoft,
                  height: 1.4,
                ),
              ),
            ),
        ],
      ),
    );
  }

  /// Menampilkan kegagalan gambar tanpa menghentikan pembacaan report.
  Widget _failure(ReaderThemeTokens tokens, ReaderFigure figure) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: <Widget>[
      Text(
        'Figure unavailable: ${figure.caption}',
        key: ValueKey('reader-figure-error-${figure.id}'),
        style: GoogleFonts.ibmPlexSans(fontSize: 13, color: tokens.textSoft),
      ),
      _retry(tokens, figure),
    ],
  );

  Widget _retry(ReaderThemeTokens tokens, ReaderFigure figure) => TextButton(
    key: ValueKey('reader-figure-retry-${figure.id}'),
    onPressed: () => setState(() => _attempt += 1),
    child: Text(
      'Retry',
      style: GoogleFonts.ibmPlexSans(fontSize: 12.5, color: tokens.accent),
    ),
  );
}
