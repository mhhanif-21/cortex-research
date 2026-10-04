// Purpose: pembangun node markdown dan tipografi paragraf.
part of 'reader_screen.dart';

extension _ReaderScreenNodes on _ReaderScreenState {
  // ─── Typography & Node Builders ────────────────────────────────────────────

  TextStyle _bodyStyle(ReaderViewState state, ReaderThemeTokens tokens) =>
      GoogleFonts.sourceSerif4(
        fontSize: 17 * state.fontScale,
        height: state.lineHeight.value,
        letterSpacing: 0.01,
        color: tokens.text,
      );

  Widget _buildDropCapParagraph(
    String text,
    TextStyle baseStyle,
    ReaderThemeTokens tokens,
    ReaderViewState state, {
    Key? key,
  }) {
    final clean = text.trim();
    if (clean.isEmpty) return const SizedBox.shrink();
    final firstLetter = clean.substring(0, 1);
    final rest = clean.substring(1);

    return Padding(
      key: key,
      padding: EdgeInsets.symmetric(
        vertical: 7,
        horizontal: state.contentWidth.horizontalPadding,
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.only(right: 8, top: 2),
            child: Text(
              firstLetter,
              style: GoogleFonts.sourceSerif4(
                fontSize: (baseStyle.fontSize ?? 17) * 2.8,
                fontWeight: FontWeight.bold,
                color: tokens.accent,
                height: 0.9,
              ),
            ),
          ),
          Expanded(
            child: _buildMathRichText(
              rest,
              baseStyle,
              tokens: tokens,
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildNode(
    BuildContext context,
    ReaderReport report,
    int index,
    SafeMarkdownNode node,
    ReaderViewState state,
    ReaderThemeTokens tokens,
    List<SafeMarkdownNode> nodes,
  ) {
    final textStyle = _bodyStyle(state, tokens);
    final pad = state.contentWidth.horizontalPadding;
    switch (node.type) {
      case SafeMarkdownNodeType.heading:
        if (node.level == 1 && index == 0) return const SizedBox.shrink();
        final hSize = switch (node.level) {
          1 => 24.0,
          2 => 20.0,
          3 => 17.0,
          _ => 15.0,
        };

        return Padding(
          padding: EdgeInsets.only(
            top: node.level <= 2 ? 32 : 22,
            bottom: 8,
            left: pad,
            right: pad,
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              // 26px x 2.5px copper bar before h2 (like prototype .r-article h2::before)
              if (node.level <= 2)
                Container(
                  width: 26,
                  height: 2.5,
                  margin: const EdgeInsets.only(bottom: 12),
                  decoration: BoxDecoration(
                    color: tokens.accent,
                    borderRadius: BorderRadius.circular(1),
                  ),
                ),
              Text(
                node.text,
                key: ValueKey('reader-heading-$index'),
                style: GoogleFonts.sourceSerif4(
                  fontSize: hSize * state.fontScale,
                  fontWeight: FontWeight.w600,
                  color: tokens.text,
                  height: 1.3,
                  letterSpacing: -0.2,
                ),
              ),
            ],
          ),
        );

      case SafeMarkdownNodeType.paragraph:
        // Mockup .r-lead drop cap on the first paragraph of report
        final isFirstParagraph =
            !nodes.take(index).any((n) => n.type == SafeMarkdownNodeType.paragraph);
        if (isFirstParagraph && node.text.trim().isNotEmpty) {
          return _buildDropCapParagraph(
            node.text,
            textStyle,
            tokens,
            state,
            key: ValueKey('reader-paragraph-$index'),
          );
        }
        return Padding(
          padding: EdgeInsets.symmetric(vertical: 7, horizontal: pad),
          child: _buildMathRichText(
            node.text,
            textStyle,
            key: ValueKey('reader-paragraph-$index'),
            tokens: tokens,
          ),
        );

      case SafeMarkdownNodeType.bullet:
        return Padding(
          padding: EdgeInsets.symmetric(vertical: 4, horizontal: pad),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Padding(
                padding: const EdgeInsets.only(top: 4, right: 12),
                child: Text(
                  '•',
                  style: GoogleFonts.sourceSerif4(
                    fontSize: 16 * state.fontScale,
                    color: tokens.accent,
                    height: 1.6,
                  ),
                ),
              ),
              Expanded(
                child: _buildMathRichText(
                  node.text,
                  textStyle,
                  tokens: tokens,
                ),
              ),
            ],
          ),
        );

      case SafeMarkdownNodeType.numbered:
        return Padding(
          padding: EdgeInsets.symmetric(vertical: 4, horizontal: pad),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Padding(
                padding: const EdgeInsets.only(top: 3, right: 10),
                child: Text(
                  '${index + 1}.',
                  style: GoogleFonts.ibmPlexMono(
                    fontSize: 12 * state.fontScale,
                    fontWeight: FontWeight.w600,
                    color: tokens.accent,
                  ),
                ),
              ),
              Expanded(
                child: _buildMathRichText(
                  node.text,
                  textStyle,
                  tokens: tokens,
                ),
              ),
            ],
          ),
        );

      case SafeMarkdownNodeType.code:
        return Container(
          key: ValueKey('reader-code-$index'),
          margin: EdgeInsets.symmetric(vertical: 12, horizontal: pad),
          padding: const EdgeInsets.all(14),
          decoration: BoxDecoration(
            color: tokens.surface,
            borderRadius: BorderRadius.circular(12),
            border: Border.all(color: tokens.border),
          ),
          child: SelectableText(
            node.text,
            style: GoogleFonts.ibmPlexMono(
              fontSize: 13 * state.fontScale,
              color: tokens.text,
              height: 1.6,
            ),
          ),
        );

      case SafeMarkdownNodeType.table:
        return Padding(
          padding: EdgeInsets.symmetric(vertical: 12, horizontal: pad),
          child: SingleChildScrollView(
            key: ValueKey('reader-table-$index'),
            scrollDirection: Axis.horizontal,
            physics: const ClampingScrollPhysics(),
            child: Table(
              defaultColumnWidth: const IntrinsicColumnWidth(),
              border: TableBorder.all(
                color: tokens.border,
                borderRadius: BorderRadius.circular(8),
              ),
              children: node.rows
                  .asMap()
                  .entries
                  .map(
                    (entry) {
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
                    },
                  )
                  .toList(growable: false),
            ),
          ),
        );

      case SafeMarkdownNodeType.visual:
        final figure = _findFigure(report, node.text);
        if (figure == null) return const SizedBox.shrink();
        return _buildSingleFigureCard(context, report, figure, state, tokens);

      case SafeMarkdownNodeType.link:
        if (!node.safe) {
          return ListTile(
            key: ValueKey('reader-blocked-link-$index'),
            leading: Icon(Icons.link_off, color: AppColors.terracotta),
            title: Text(
              'Blocked link: ${node.text}',
              style: TextStyle(color: tokens.textSoft),
            ),
          );
        }
        return Padding(
          padding: EdgeInsets.symmetric(horizontal: pad, vertical: 4),
          child: TextButton(
            key: ValueKey('reader-link-$index'),
            onPressed: () => widget.externalLinkOpener.open(node.uri!),
            style: TextButton.styleFrom(
              foregroundColor: tokens.accent,
              padding: EdgeInsets.zero,
              alignment: Alignment.centerLeft,
            ),
            child: Text(
              node.text,
              style: TextStyle(decoration: TextDecoration.underline),
            ),
          ),
        );

      case SafeMarkdownNodeType.notice:
        return Semantics(
          liveRegion: true,
          child: Container(
            key: ValueKey('reader-safety-notice-$index'),
            margin: EdgeInsets.symmetric(vertical: 8, horizontal: pad),
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(
              color: tokens.surface,
              borderRadius: BorderRadius.circular(10),
              border: Border.all(color: AppColors.terracotta.withAlpha(120)),
            ),
            child: Row(
              children: [
                Icon(Icons.shield_outlined, color: AppColors.terracotta, size: 20),
                const SizedBox(width: 12),
                Expanded(
                  child: Text(
                    node.text,
                    style: TextStyle(color: tokens.text),
                  ),
                ),
              ],
            ),
          ),
        );
    }
  }

}
