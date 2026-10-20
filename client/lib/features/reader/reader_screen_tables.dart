// Membangun tabel reader dengan label, mode kartu, tampilan penuh, dan salin.
part of 'reader_screen.dart';

extension _ReaderScreenTables on _ReaderScreenState {
  /// Menyusun kartu tabel dengan label kolom, petunjuk geser, dan aksi tabel.
  Widget _buildReaderTable(
    BuildContext context,
    int index,
    SafeMarkdownNode node,
    ReaderViewState state,
    ReaderThemeTokens tokens,
  ) {
    final bodyStyle = _bodyStyle(state, tokens);
    return _ReaderTableCard(
      index: index,
      rows: node.rows,
      state: state,
      tokens: tokens,
      bodyStyle: bodyStyle,
      cellBuilder: (cell, style) =>
          _buildMathRichText(cell, style, tokens: tokens),
    );
  }

  /// Menyalin isi tabel sebagai teks terpisah tab agar aman ditempel.
  static Future<void> _copyTableRows(List<List<String>> rows) {
    final text = rows
        .map((row) => row.map((cell) => cell.trim()).join('\t'))
        .join('\n');
    return Clipboard.setData(ClipboardData(text: text));
  }
}

/// Kartu tabel dengan mode tabel dan kartu serta perluasan layar penuh.
class _ReaderTableCard extends StatefulWidget {
  const _ReaderTableCard({
    required this.index,
    required this.rows,
    required this.state,
    required this.tokens,
    required this.bodyStyle,
    required this.cellBuilder,
  });

  final int index;
  final List<List<String>> rows;
  final ReaderViewState state;
  final ReaderThemeTokens tokens;
  final TextStyle bodyStyle;
  final Widget Function(String cell, TextStyle style) cellBuilder;

  @override
  State<_ReaderTableCard> createState() => _ReaderTableCardState();
}

class _ReaderTableCardState extends State<_ReaderTableCard> {
  var _cardMode = false;

  @override
  Widget build(BuildContext context) {
    final tokens = widget.tokens;
    final state = widget.state;
    final pad = state.contentWidth.horizontalPadding;
    final hasRows = widget.rows.isNotEmpty;
    return Padding(
      key: ValueKey('reader-table-${widget.index}'),
      padding: EdgeInsets.symmetric(vertical: 12, horizontal: pad),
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
                'TABLE',
                key: ValueKey('reader-table-label-${widget.index}'),
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 10.5,
                  fontWeight: FontWeight.w600,
                  letterSpacing: 0.8,
                  color: tokens.textSoft,
                ),
              ),
              Wrap(
                spacing: 6,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: <Widget>[
                  _modeButton(tokens, card: false, label: 'Table'),
                  _modeButton(tokens, card: true, label: 'Cards'),
                  _iconAction(
                    key: ValueKey('reader-table-copy-${widget.index}'),
                    icon: Icons.copy_all_rounded,
                    tooltip: 'Copy table',
                    tokens: tokens,
                    onTap: () =>
                        _ReaderScreenTables._copyTableRows(widget.rows),
                  ),
                  _iconAction(
                    key: ValueKey('reader-table-expand-${widget.index}'),
                    icon: Icons.open_in_full_rounded,
                    tooltip: 'Expand table',
                    tokens: tokens,
                    onTap: hasRows
                        ? () => Navigator.of(context).push(
                            MaterialPageRoute<void>(
                              builder: (_) => _ReaderTableViewer(
                                rows: widget.rows,
                                state: state,
                                tokens: tokens,
                              ),
                            ),
                          )
                        : null,
                  ),
                ],
              ),
            ],
          ),
          const SizedBox(height: 8),
          if (_cardMode) _cardList(tokens) else _tableView(tokens, state),
          const SizedBox(height: 6),
          if (!_cardMode)
            Text(
              'Swipe to see more columns.',
              style: GoogleFonts.ibmPlexMono(
                fontSize: 10.5,
                color: tokens.textSoft,
              ),
            ),
        ],
      ),
    );
  }

  Widget _modeButton(
    ReaderThemeTokens tokens, {
    required bool card,
    required String label,
  }) {
    final selected = _cardMode == card;
    return InkWell(
      key: ValueKey(
        'reader-table-mode-${card ? 'cards' : 'table'}-${widget.index}',
      ),
      onTap: () => setState(() => _cardMode = card),
      borderRadius: BorderRadius.circular(8),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
        decoration: BoxDecoration(
          color: selected ? tokens.accent : Colors.transparent,
          borderRadius: BorderRadius.circular(8),
          border: Border.all(color: tokens.border),
        ),
        child: Text(
          label,
          style: GoogleFonts.ibmPlexSans(
            fontSize: 11.5,
            fontWeight: FontWeight.w600,
            color: selected ? tokens.surface : tokens.textSoft,
          ),
        ),
      ),
    );
  }

  Widget _iconAction({
    required Key key,
    required IconData icon,
    required String tooltip,
    required ReaderThemeTokens tokens,
    required VoidCallback? onTap,
  }) {
    return IconButton(
      key: key,
      tooltip: tooltip,
      onPressed: onTap,
      iconSize: 18,
      visualDensity: VisualDensity.compact,
      icon: Icon(icon, color: onTap == null ? tokens.border : tokens.textSoft),
    );
  }

  /// Menyusun tampilan tabel dengan baris header tetap menonjol.
  Widget _tableView(ReaderThemeTokens tokens, ReaderViewState state) {
    return SingleChildScrollView(
      key: ValueKey('reader-table-scroll-${widget.index}'),
      scrollDirection: Axis.horizontal,
      physics: const ClampingScrollPhysics(),
      child: Table(
        defaultColumnWidth: const IntrinsicColumnWidth(),
        border: TableBorder.all(
          color: tokens.border,
          borderRadius: BorderRadius.circular(8),
        ),
        children: widget.rows
            .asMap()
            .entries
            .map((entry) {
              final rowIndex = entry.key;
              final isHeader = rowIndex == 0;
              return TableRow(
                decoration: BoxDecoration(
                  color: isHeader
                      ? tokens.surface
                      : (rowIndex.isEven ? tokens.surface.withAlpha(70) : null),
                ),
                children: entry.value
                    .map(
                      (cell) => Padding(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 14,
                          vertical: 10,
                        ),
                        child: widget.cellBuilder(
                          cell,
                          isHeader
                              ? GoogleFonts.ibmPlexMono(
                                  fontSize: 12 * state.fontScale,
                                  fontWeight: FontWeight.w600,
                                  color: tokens.textSoft,
                                )
                              : widget.bodyStyle,
                        ),
                      ),
                    )
                    .toList(growable: false),
              );
            })
            .toList(growable: false),
      ),
    );
  }

  /// Menyusun pasangan atribut dan nilai dari header dan setiap baris.
  Widget _cardList(ReaderThemeTokens tokens) {
    if (widget.rows.isEmpty) return const SizedBox.shrink();
    final header = widget.rows.first;
    final body = widget.rows.skip(1).toList(growable: false);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: body
          .asMap()
          .entries
          .map((entry) {
            final rowIndex = entry.key + 1;
            return Container(
              key: ValueKey('reader-table-card-${widget.index}-$rowIndex'),
              margin: const EdgeInsets.only(bottom: 10),
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: tokens.surface,
                borderRadius: BorderRadius.circular(10),
                border: Border.all(color: tokens.border),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: entry.value
                    .asMap()
                    .entries
                    .map((cell) {
                      final labelIndex = cell.key;
                      final label = labelIndex < header.length
                          ? header[labelIndex]
                          : 'Column ${labelIndex + 1}';
                      return Padding(
                        padding: const EdgeInsets.only(bottom: 6),
                        child: Row(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            SizedBox(
                              width: 110,
                              child: Text(
                                label,
                                style: GoogleFonts.ibmPlexMono(
                                  fontSize: 11,
                                  fontWeight: FontWeight.w600,
                                  color: tokens.textSoft,
                                ),
                              ),
                            ),
                            Expanded(
                              child: Text(
                                cell.value,
                                style: GoogleFonts.sourceSerif4(
                                  fontSize: 13.5,
                                  color: tokens.text,
                                ),
                              ),
                            ),
                          ],
                        ),
                      );
                    })
                    .toList(growable: false),
              ),
            );
          })
          .toList(growable: false),
    );
  }
}

/// Layar penuh tabel dengan zoom, pan, fit width, dan salin isi.
class _ReaderTableViewer extends StatefulWidget {
  const _ReaderTableViewer({
    required this.rows,
    required this.state,
    required this.tokens,
  });

  final List<List<String>> rows;
  final ReaderViewState state;
  final ReaderThemeTokens tokens;

  @override
  State<_ReaderTableViewer> createState() => _ReaderTableViewerState();
}

class _ReaderTableViewerState extends State<_ReaderTableViewer> {
  var _scale = 1.0;

  @override
  Widget build(BuildContext context) {
    final tokens = widget.tokens;
    return Scaffold(
      backgroundColor: tokens.background,
      appBar: AppBar(
        key: const ValueKey('reader-table-viewer'),
        backgroundColor: tokens.surface,
        title: Text(
          'Table',
          style: GoogleFonts.sourceSerif4(
            fontSize: 16,
            fontWeight: FontWeight.w600,
            color: tokens.text,
          ),
        ),
        iconTheme: IconThemeData(color: tokens.text),
      ),
      body: Column(
        children: <Widget>[
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
            child: Row(
              children: <Widget>[
                IconButton(
                  key: const ValueKey('reader-table-zoom-out'),
                  onPressed: () =>
                      setState(() => _scale = (_scale - 0.25).clamp(0.5, 3.0)),
                  icon: const Icon(Icons.zoom_out_rounded),
                  color: tokens.text,
                ),
                IconButton(
                  key: const ValueKey('reader-table-zoom-in'),
                  onPressed: () =>
                      setState(() => _scale = (_scale + 0.25).clamp(0.5, 3.0)),
                  icon: const Icon(Icons.zoom_in_rounded),
                  color: tokens.text,
                ),
                TextButton(
                  key: const ValueKey('reader-table-fit'),
                  onPressed: () => setState(() => _scale = 1.0),
                  child: Text(
                    'Fit width',
                    style: GoogleFonts.ibmPlexSans(color: tokens.accent),
                  ),
                ),
                const Spacer(),
                IconButton(
                  key: const ValueKey('reader-table-viewer-copy'),
                  tooltip: 'Copy table',
                  onPressed: () =>
                      _ReaderScreenTables._copyTableRows(widget.rows),
                  icon: const Icon(Icons.copy_all_rounded),
                  color: tokens.text,
                ),
              ],
            ),
          ),
          Expanded(
            child: InteractiveViewer(
              minScale: 0.5,
              maxScale: 3,
              scaleEnabled: false,
              child: Transform.scale(
                scale: _scale,
                alignment: Alignment.topLeft,
                child: SingleChildScrollView(
                  scrollDirection: Axis.horizontal,
                  padding: const EdgeInsets.all(12),
                  child: _viewerTable(tokens),
                ),
              ),
            ),
          ),
          Padding(
            padding: const EdgeInsets.only(bottom: 16),
            child: Text(
              'Zoom ${(_scale * 100).round()}%',
              key: const ValueKey('reader-table-zoom-value'),
              style: GoogleFonts.ibmPlexMono(
                fontSize: 11,
                color: tokens.textSoft,
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _viewerTable(ReaderThemeTokens tokens) {
    return Table(
      defaultColumnWidth: const IntrinsicColumnWidth(),
      border: TableBorder.all(
        color: tokens.border,
        borderRadius: BorderRadius.circular(8),
      ),
      children: widget.rows
          .asMap()
          .entries
          .map((entry) {
            final isHeader = entry.key == 0;
            return TableRow(
              decoration: BoxDecoration(
                color: isHeader ? tokens.surface : null,
              ),
              children: entry.value
                  .map(
                    (cell) => Padding(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 14,
                        vertical: 10,
                      ),
                      child: Text(
                        cell,
                        style: isHeader
                            ? GoogleFonts.ibmPlexMono(
                                fontSize: 12,
                                fontWeight: FontWeight.w600,
                                color: tokens.textSoft,
                              )
                            : GoogleFonts.sourceSerif4(
                                fontSize: 13.5,
                                color: tokens.text,
                              ),
                      ),
                    ),
                  )
                  .toList(growable: false),
            );
          })
          .toList(growable: false),
    );
  }
}
