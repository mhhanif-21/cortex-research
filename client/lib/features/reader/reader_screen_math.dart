// Purpose: penyorotan teks dan perenderan rumus matematika.
part of 'reader_screen.dart';

extension _ReaderScreenMath on _ReaderScreenState {
  // Math rendering with RepaintBoundary

  List<InlineSpan> _buildTextSpans(String text, TextStyle baseStyle) =>
      <InlineSpan>[TextSpan(text: text, style: baseStyle)];

  Widget _buildMathRichText(
    String text,
    TextStyle baseStyle, {
    Key? key,
    TextAlign textAlign = TextAlign.start,
    required ReaderThemeTokens tokens,
  }) {
    if (!text.contains(r'\(') && !text.contains(r'\[')) {
      final spans = _buildTextSpans(text, baseStyle);
      return Text.rich(
        TextSpan(children: spans),
        key: key,
        textAlign: textAlign,
      );
    }

    final mathRegex = RegExp(r'\\(\(([\s\S]*?)\\\)|\\\[([\s\S]*?)\\\])');
    final matches = mathRegex.allMatches(text).toList(growable: false);
    if (matches.isEmpty) {
      final spans = _buildTextSpans(text, baseStyle);
      return Text.rich(
        TextSpan(children: spans),
        key: key,
        textAlign: textAlign,
      );
    }

    bool isBlockFormula(RegExpMatch match) {
      final isDisplay = match.group(0)!.startsWith(r'\[');
      if (isDisplay) return true;
      final rawFormula = (match.group(2) ?? '').trim();
      return rawFormula.length > 28 ||
          rawFormula.contains(r'\sum') ||
          rawFormula.contains(r'\int') ||
          rawFormula.contains(r'\prod') ||
          rawFormula.contains(r'\frac') ||
          rawFormula.contains(r'\begin') ||
          rawFormula.contains(r'\\');
    }

    final hasBlock = matches.any(isBlockFormula);

    if (!hasBlock) {
      final spans = <InlineSpan>[];
      var lastIndex = 0;
      for (final match in matches) {
        if (match.start > lastIndex) {
          spans.addAll(
            _buildTextSpans(text.substring(lastIndex, match.start), baseStyle),
          );
        }
        final rawFormula = (match.group(2) ?? '').trim();
        final formatted = _formatMathLatex(rawFormula);
        spans.add(
          WidgetSpan(
            alignment: PlaceholderAlignment.baseline,
            baseline: TextBaseline.alphabetic,
            child: Math.tex(
              rawFormula,
              textStyle: baseStyle,
              mathStyle: MathStyle.text,
              onErrorFallback: (err) => Text(
                formatted,
                style: baseStyle.copyWith(
                  fontFamily: 'serif',
                  fontStyle: FontStyle.italic,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ),
          ),
        );
        lastIndex = match.end;
      }
      if (lastIndex < text.length) {
        spans.addAll(_buildTextSpans(text.substring(lastIndex), baseStyle));
      }
      return Text.rich(
        TextSpan(children: spans),
        key: key,
        textAlign: textAlign,
      );
    }

    // Display block formulas in .r-formula styled cards
    final widgets = <Widget>[];
    var currentInlineSpans = <InlineSpan>[];
    var lastIndex = 0;

    void flushInline() {
      if (currentInlineSpans.isNotEmpty) {
        widgets.add(
          Text.rich(
            TextSpan(children: List<InlineSpan>.from(currentInlineSpans)),
            textAlign: textAlign,
          ),
        );
        currentInlineSpans = <InlineSpan>[];
      }
    }

    for (final match in matches) {
      if (match.start > lastIndex) {
        currentInlineSpans.addAll(
          _buildTextSpans(text.substring(lastIndex, match.start), baseStyle),
        );
      }

      final isDisplay = match.group(0)!.startsWith(r'\[');
      final rawFormula = (isDisplay ? match.group(3) : match.group(2)) ?? '';
      final cleanFormula = rawFormula.trim();
      final formatted = _formatMathLatex(cleanFormula);

      if (isBlockFormula(match)) {
        flushInline();
        widgets.add(
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 8),
            child: Center(
              child: SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                physics: const ClampingScrollPhysics(),
                child: Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 18,
                    vertical: 12,
                  ),
                  decoration: BoxDecoration(
                    color: tokens.surface,
                    borderRadius: BorderRadius.circular(14),
                    border: Border.all(color: tokens.border),
                  ),
                  child: Math.tex(
                    cleanFormula,
                    textStyle: baseStyle.copyWith(
                      fontSize: (baseStyle.fontSize ?? 17) * 1.08,
                    ),
                    mathStyle: MathStyle.display,
                    onErrorFallback: (err) => Text(
                      formatted,
                      style: baseStyle.copyWith(
                        fontFamily: 'serif',
                        fontStyle: FontStyle.italic,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ),
        );
      } else {
        currentInlineSpans.add(
          WidgetSpan(
            alignment: PlaceholderAlignment.baseline,
            baseline: TextBaseline.alphabetic,
            child: Math.tex(
              cleanFormula,
              textStyle: baseStyle,
              mathStyle: MathStyle.text,
              onErrorFallback: (err) => Text(
                formatted,
                style: baseStyle.copyWith(
                  fontFamily: 'serif',
                  fontStyle: FontStyle.italic,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ),
          ),
        );
      }
      lastIndex = match.end;
    }

    if (lastIndex < text.length) {
      currentInlineSpans.addAll(
        _buildTextSpans(text.substring(lastIndex), baseStyle),
      );
    }
    flushInline();

    return Column(
      key: key,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: widgets,
    );
  }
}
