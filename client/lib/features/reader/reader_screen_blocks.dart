// Membangun blok terstruktur reader: istilah, pro dan kontra, callout, list, dan persamaan.
part of 'reader_screen.dart';

extension _ReaderScreenBlocks on _ReaderScreenState {
  /// Merender satu blok list utuh agar kartu tidak terpecah per item.
  Widget _buildListRun(
    int index,
    List<SafeMarkdownNode> nodes,
    ReaderViewState state,
    ReaderThemeTokens tokens,
  ) {
    final node = nodes[index];
    if (index > 0 && nodes[index - 1].type == node.type) {
      return const SizedBox.shrink();
    }
    final items = <SafeMarkdownNode>[];
    var cursor = index;
    while (cursor < nodes.length && nodes[cursor].type == node.type) {
      items.add(nodes[cursor]);
      cursor++;
    }
    final hasMarkers = items.any((item) => item.level < 0);
    final isNumbered = node.type == SafeMarkdownNodeType.numbered;
    final title = _precedingHeading(nodes, index);
    return _ReaderListBlock(
      index: index,
      items: items,
      numbered: isNumbered,
      hasMarkers: hasMarkers,
      title: title,
      state: state,
      tokens: tokens,
      bodyStyle: _bodyStyle(state, tokens),
      richText: (text, style) =>
          _buildMathRichText(text, style, tokens: tokens),
    );
  }

  /// Mengambil judul terdekat di atas blok untuk label kartu.
  String _precedingHeading(List<SafeMarkdownNode> nodes, int index) {
    for (var cursor = index - 1; cursor >= 0; cursor--) {
      final node = nodes[cursor];
      if (node.type == SafeMarkdownNodeType.heading) return node.text;
      if (node.type == SafeMarkdownNodeType.paragraph &&
          node.text.trim().isNotEmpty) {
        break;
      }
    }
    return '';
  }

  /// Merender blok istilah dengan nama tebal dan definisinya.
  Widget _buildDefinition(
    int index,
    SafeMarkdownNode node,
    ReaderViewState state,
    ReaderThemeTokens tokens,
  ) {
    final definition = node.rows.isEmpty || node.rows.first.isEmpty
        ? ''
        : node.rows.first.first;
    return Container(
      key: ValueKey('reader-term-$index'),
      margin: EdgeInsets.symmetric(
        vertical: 6,
        horizontal: state.contentWidth.horizontalPadding,
      ),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: tokens.surface,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: tokens.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          _buildInlineText(
            tokens,
            node.text,
            style: GoogleFonts.sourceSerif4(
              fontSize: 15 * state.fontScale,
              fontWeight: FontWeight.w700,
              color: tokens.text,
            ),
          ),
          if (definition.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 4),
              child: _buildInlineText(
                tokens,
                definition,
                style: GoogleFonts.ibmPlexSans(
                  fontSize: 13 * state.fontScale,
                  color: tokens.textSoft,
                  height: 1.45,
                ),
              ),
            ),
        ],
      ),
    );
  }

  /// Merender callout kritikal atau kutipan biasa dengan judul opsional.
  Widget _buildCallout(
    int index,
    SafeMarkdownNode node,
    ReaderViewState state,
    ReaderThemeTokens tokens,
  ) {
    final body = node.rows.isEmpty || node.rows.first.isEmpty
        ? ''
        : node.rows.first.first;
    return Container(
      key: ValueKey('reader-callout-$index'),
      margin: EdgeInsets.symmetric(
        vertical: 10,
        horizontal: state.contentWidth.horizontalPadding,
      ),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: tokens.surface,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: tokens.accent.withAlpha(140)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          if (node.text.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(bottom: 6),
              child: _buildInlineText(
                tokens,
                node.text.toUpperCase(),
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 10.5,
                  fontWeight: FontWeight.w600,
                  letterSpacing: 0.8,
                  color: tokens.accent,
                ),
              ),
            ),
          if (body.isNotEmpty)
            _buildInlineText(
              tokens,
              body,
              style: GoogleFonts.ibmPlexSans(
                fontSize: 13.5 * state.fontScale,
                color: tokens.text,
                height: 1.5,
              ),
            ),
          if (node.text.isEmpty && body.isEmpty)
            Text(
              'Kutipan tidak dapat ditampilkan.',
              style: GoogleFonts.ibmPlexSans(
                fontSize: 13,
                color: tokens.textSoft,
              ),
            ),
        ],
      ),
    );
  }

  /// Merender persamaan memakai renderer matematika dengan nomor bila ada.
  Widget _buildEquation(
    int index,
    SafeMarkdownNode node,
    ReaderViewState state,
    ReaderThemeTokens tokens,
  ) {
    return Padding(
      key: ValueKey('reader-equation-$index'),
      padding: EdgeInsets.symmetric(
        vertical: 8,
        horizontal: state.contentWidth.horizontalPadding,
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.center,
        children: <Widget>[
          Expanded(
            child: _buildMathRichText(
              r'\[' + node.text.trim() + r'\]',
              _bodyStyle(state, tokens),
              tokens: tokens,
            ),
          ),
          if (node.level > 0)
            Padding(
              padding: const EdgeInsets.only(left: 10),
              child: Text(
                '(${node.level})',
                key: ValueKey('reader-equation-number-$index'),
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 12 * state.fontScale,
                  color: tokens.textSoft,
                ),
              ),
            ),
        ],
      ),
    );
  }
}

/// Kartu list dengan penanda pro, kontra, atau langkah bernomor.
class _ReaderListBlock extends StatelessWidget {
  const _ReaderListBlock({
    required this.index,
    required this.items,
    required this.numbered,
    required this.hasMarkers,
    required this.title,
    required this.state,
    required this.tokens,
    required this.bodyStyle,
    required this.richText,
  });

  final int index;
  final List<SafeMarkdownNode> items;
  final bool numbered;
  final bool hasMarkers;
  final String title;
  final ReaderViewState state;
  final ReaderThemeTokens tokens;
  final TextStyle bodyStyle;
  final Widget Function(String text, TextStyle style) richText;

  /// Menentukan warna penanda plus atau minus pro dan kontra.
  Color _markerColor(int level) {
    if (level == -1) return tokens.accent;
    if (level == -2) return AppColors.terracotta;
    return tokens.accent;
  }

  String _markerLabel(int level, int position) {
    if (level == -1) return '+';
    if (level == -2) return '\u2212';
    if (numbered) return '${position + 1}';
    return '\u2022';
  }

  @override
  Widget build(BuildContext context) {
    return Container(
      key: ValueKey('${hasMarkers ? 'reader-proscons' : 'reader-list'}-$index'),
      margin: EdgeInsets.symmetric(
        vertical: 8,
        horizontal: state.contentWidth.horizontalPadding,
      ),
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
      decoration: BoxDecoration(
        color: tokens.surface,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: tokens.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          if (title.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Text(
                title,
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 10.5,
                  fontWeight: FontWeight.w600,
                  letterSpacing: 0.8,
                  color: tokens.textSoft,
                ),
              ),
            ),
          ...items.asMap().entries.map((entry) {
            final item = entry.value;
            final depth = item.level < 0 ? 0 : item.level.clamp(0, 3);
            return Padding(
              key: ValueKey('reader-list-item-$index-${entry.key}'),
              padding: EdgeInsets.only(
                left: depth * 16.0,
                bottom: entry.key == items.length - 1 ? 0 : 6,
              ),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Padding(
                    padding: const EdgeInsets.only(right: 10, top: 2),
                    child: Text(
                      _markerLabel(item.level, entry.key),
                      style: GoogleFonts.ibmPlexMono(
                        fontSize: 13 * state.fontScale,
                        fontWeight: FontWeight.w600,
                        color: _markerColor(item.level),
                      ),
                    ),
                  ),
                  Expanded(child: richText(item.text, bodyStyle)),
                ],
              ),
            );
          }),
        ],
      ),
    );
  }
}
