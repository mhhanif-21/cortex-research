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
            (figure) =>
                _buildSingleFigureCard(context, report, figure, state, tokens),
          )
          .toList(growable: false),
    );
  }

  Widget _buildSingleFigureCard(
    BuildContext context,
    ReaderReport report,
    ReaderFigure figure,
    ReaderViewState state,
    ReaderThemeTokens tokens,
  ) {
    final assetUri = _assetUri(report, figure.assetPath);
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
          if (figure.tableRows.isNotEmpty)
            _buildSourceTable(context, figure.tableRows, state, tokens),
          if (assetUri != null)
            GestureDetector(
              onTap: () => _showFullScreenImage(
                context,
                assetUri,
                report.assetRequestHeaders,
                figure.caption,
              ),
              child: ClipRRect(
                borderRadius: BorderRadius.circular(10),
                child: Image.network(
                  assetUri.toString(),
                  key: ValueKey('reader-figure-image-${figure.id}'),
                  fit: BoxFit.contain,
                  headers: report.assetRequestHeaders,
                  loadingBuilder: (context, child, progress) {
                    if (progress == null) return child;
                    return Padding(
                      padding: const EdgeInsets.all(24),
                      child: Center(
                        child: CircularProgressIndicator(color: tokens.accent),
                      ),
                    );
                  },
                  errorBuilder: (context, error, stackTrace) => Text(
                    'Figure unavailable or access denied: ${figure.caption}',
                    style: _bodyStyle(state, tokens),
                  ),
                ),
              ),
            ),
          if (!figure.available &&
              figure.tableRows.isEmpty &&
              assetUri == null) ...[
            Text(
              'Figure unavailable: ${figure.caption}',
              style: _bodyStyle(state, tokens),
            ),
          ],
          if (figure.caption.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(
                figure.caption,
                style: GoogleFonts.ibmPlexSans(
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
