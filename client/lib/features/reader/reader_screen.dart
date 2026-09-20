// Purpose: render the report reader using the safe Markdown subset and typed actions.
// Security boundary: only allowlisted links receive an action; Markdown is never interpreted as HTML.

import 'package:flutter/material.dart';
import 'package:flutter_math_fork/flutter_math.dart';

import 'reader_models.dart';
import 'reader_preferences.dart';
import 'reader_view_model.dart';
import 'safe_markdown.dart';

abstract interface class ExternalLinkOpener {
  Future<void> open(String uri);
}

class NoopExternalLinkOpener implements ExternalLinkOpener {
  const NoopExternalLinkOpener();

  @override
  Future<void> open(String uri) async {}
}

class ReaderScreen extends StatefulWidget {
  const ReaderScreen({
    super.key,
    required this.viewModel,
    this.externalLinkOpener = const NoopExternalLinkOpener(),
  });

  final ReaderViewModel viewModel;
  final ExternalLinkOpener externalLinkOpener;

  @override
  State<ReaderScreen> createState() => _ReaderScreenState();
}

class _ReaderScreenState extends State<ReaderScreen> {
  ReaderViewModel get viewModel => widget.viewModel;

  String? _lastParsedMarkdown;
  List<SafeMarkdownNode> _cachedNodes = const [];
  bool _deleteConfirmPending = false;

  List<SafeMarkdownNode> _getNodes(String markdown) {
    if (_lastParsedMarkdown != markdown) {
      _lastParsedMarkdown = markdown;
      _cachedNodes = SafeMarkdownParser.parse(markdown);
    }
    return _cachedNodes;
  }

  @override
  void initState() {
    super.initState();
    viewModel.addListener(_onStateChanged);
    viewModel.load();
  }

  @override
  void dispose() {
    viewModel.removeListener(_onStateChanged);
    super.dispose();
  }

  void _onStateChanged() {
    if (mounted) setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    final state = viewModel.state;
    if (state.syncState == ReaderSyncState.loading) {
      return const Scaffold(body: Center(child: Text('Loading report...')));
    }
    if (state.syncState == ReaderSyncState.notFound ||
        state.syncState == ReaderSyncState.deleted) {
      return Scaffold(
        appBar: AppBar(title: const Text('Research Report')),
        body: Center(
          child: Text(state.message, key: const ValueKey('reader-status')),
        ),
      );
    }

    final report = state.report;
    if (report == null) {
      return Scaffold(
        body: Center(
          child: Text(state.message, key: const ValueKey('reader-status')),
        ),
      );
    }
    return Theme(
      data: _themeData(state.theme),
      child: Scaffold(
        appBar: AppBar(
          title: Text(report.title, maxLines: 1, overflow: TextOverflow.ellipsis),
          actions: <Widget>[
            IconButton(
              key: const ValueKey('reader-theme'),
              tooltip: 'Change reading theme',
              onPressed: _cycleTheme,
              icon: const Icon(Icons.palette_outlined),
            ),
            _deleteButton(state),
          ],
        ),
        body: ListView(
          key: const ValueKey('reader-scroll'),
          addAutomaticKeepAlives: false,
          padding: EdgeInsets.only(left: 20, right: 20, top: 16, bottom: 16 + MediaQuery.of(context).padding.bottom),
          physics: const AlwaysScrollableScrollPhysics(),
          children: <Widget>[
            Semantics(
              header: true,
              child: Text(
                report.title,
                style: TextStyle(
                  fontSize: 24 * state.fontScale,
                  fontWeight: FontWeight.w800,
                  letterSpacing: -0.3,
                  height: 1.3,
                ),
              ),
            ),
            const SizedBox(height: 8),
            Row(
              children: [
                Icon(Icons.person_outline, size: 16, color: Colors.grey.shade600),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    report.authors,
                    style: TextStyle(
                      fontSize: 14 * state.fontScale,
                      color: Colors.grey.shade700,
                      fontWeight: FontWeight.w500,
                    ),
                  ),
                ),
              ],
            ),
            if (state.message.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text(
                  state.message,
                  key: const ValueKey('reader-status'),
                  semanticsLabel: state.message,
                  style: TextStyle(
                    fontSize: 13 * state.fontScale,
                    color: Theme.of(context).colorScheme.primary,
                  ),
                ),
              )
            else
              Text(
                '',
                key: const ValueKey('reader-status'),
                style: const TextStyle(fontSize: 0),
              ),
            _buildPipelineMetadata(report, state),
            _buildReaderControls(context, state),
            const Divider(),
            ..._buildMarkdown(context, report, state),
            _buildFigures(context, report, state),
            _buildSignal(report, state),
            _buildEvidence(context, report, state),
            if (report.sourceUri.isNotEmpty || report.pdfUri.isNotEmpty)
              _buildSourceActions(context, report),
            _buildRatingAction(context, report),
          ],
        ),
      ),
    );
  }

  ThemeData _themeData(ReaderTheme theme) {
    return ReaderThemeTokens.forTheme(theme).apply();
  }

  TextStyle _bodyStyle(ReaderViewState state) =>
      TextStyle(fontSize: 16 * state.fontScale, height: 1.5);

  Widget _buildPipelineMetadata(ReaderReport report, ReaderViewState state) {
    if (report.pipelineVersion == 'legacy') return const SizedBox.shrink();
    return Container(
      key: const ValueKey('reader-pipeline-metadata'),
      margin: const EdgeInsets.symmetric(vertical: 8),
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
      decoration: BoxDecoration(
        color: Theme.of(context).colorScheme.surfaceContainerHighest.withAlpha(80),
        borderRadius: BorderRadius.circular(10),
        border: Border.all(
          color: Theme.of(context).colorScheme.outlineVariant.withAlpha(70),
          width: 1,
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Row(
            children: [
              Icon(Icons.verified, size: 15, color: Theme.of(context).colorScheme.primary),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  'Report version: ${_humanizePipelineVersion(report.pipelineVersion)}',
                  style: TextStyle(
                    fontSize: 13 * state.fontScale,
                    fontWeight: FontWeight.w600,
                    color: Theme.of(context).colorScheme.primary,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 4),
          Row(
            children: [
              Icon(
                report.offlineMathAvailable ? Icons.check_circle_outline : Icons.info_outline,
                size: 14,
                color: report.offlineMathAvailable ? Colors.green.shade700 : Colors.amber.shade800,
              ),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  report.offlineMathAvailable
                      ? 'Offline formulas available.'
                      : 'Offline formulas not available.',
                  key: const ValueKey('reader-offline-math-status'),
                  style: TextStyle(
                    fontSize: 12 * state.fontScale,
                    color: Theme.of(context).textTheme.bodySmall?.color,
                  ),
                ),
              ),
            ],
          ),
          if (report.renderedHtmlHash != null) ...[
            const SizedBox(height: 4),
            Row(
              children: [
                Icon(Icons.check_circle, size: 13, color: Colors.green.shade600),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    'Render integrity verified',
                    style: TextStyle(
                      fontSize: 12 * state.fontScale,
                      color: Colors.green.shade700,
                      fontWeight: FontWeight.w500,
                    ),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
              ],
            ),
          ],
        ],
      ),
    );
  }

  Widget _buildReaderControls(BuildContext context, ReaderViewState state) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Wrap(
        key: const ValueKey('reader-controls'),
        crossAxisAlignment: WrapCrossAlignment.center,
        spacing: 8,
        runSpacing: 4,
        children: <Widget>[
          OutlinedButton(
            key: const ValueKey('reader-font-decrease'),
            style: OutlinedButton.styleFrom(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
              minimumSize: const Size(34, 30),
            ),
            onPressed: () => viewModel.setFontScale(state.fontScale - 0.25),
            child: const Text('A-'),
          ),
          OutlinedButton(
            key: const ValueKey('reader-font-increase'),
            style: OutlinedButton.styleFrom(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
              minimumSize: const Size(34, 30),
            ),
            onPressed: () => viewModel.setFontScale(state.fontScale + 0.25),
            child: const Text('A+'),
          ),
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
            decoration: BoxDecoration(
              color: Theme.of(context).colorScheme.surfaceContainerHighest.withAlpha(90),
              borderRadius: BorderRadius.circular(6),
            ),
            child: Text(
              'Theme: ${_humanizeTheme(state.theme)}',
              style: TextStyle(fontSize: 12 * state.fontScale),
            ),
          ),
        ],
      ),
    );
  }

  List<Widget> _buildMarkdown(
    BuildContext context,
    ReaderReport report,
    ReaderViewState state,
  ) {
    return _getNodes(report.markdown)
        .asMap()
        .entries
        .map(
          (entry) => _buildNode(context, report, entry.key, entry.value, state),
        )
        .toList(growable: false);
  }

  Widget _buildNode(
    BuildContext context,
    ReaderReport report,
    int index,
    SafeMarkdownNode node,
    ReaderViewState state,
  ) {
    final textStyle = _bodyStyle(state);
    switch (node.type) {
      case SafeMarkdownNodeType.heading:
        // Skip first H1 to avoid duplicate with body header
        if (node.level == 1 && index == 0) return const SizedBox.shrink();
        return Padding(
          padding: const EdgeInsets.only(top: 12, bottom: 4),
          child: Text(
            node.text,
            key: ValueKey('reader-heading-$index'),
            style: TextStyle(
              fontSize: (22 - node.level).clamp(16, 22) * state.fontScale,
              fontWeight: FontWeight.bold,
            ),
          ),
        );
      case SafeMarkdownNodeType.paragraph:
        return Padding(
          padding: const EdgeInsets.symmetric(vertical: 5),
          child: _buildMathRichText(
            node.text,
            textStyle,
            key: ValueKey('reader-paragraph-$index'),
          ),
        );
      case SafeMarkdownNodeType.bullet:
        return ListTile(
          dense: true,
          leading: const Text('•'),
          title: _buildMathRichText(node.text, textStyle),
        );
      case SafeMarkdownNodeType.numbered:
        return ListTile(
          dense: true,
          leading: const Icon(Icons.format_list_numbered),
          title: _buildMathRichText(node.text, textStyle),
        );
      case SafeMarkdownNodeType.code:
        return Card(
          key: ValueKey('reader-code-$index'),
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: SelectableText(
              node.text,
              style: const TextStyle(fontFamily: 'monospace'),
            ),
          ),
        );
      case SafeMarkdownNodeType.table:
        return SingleChildScrollView(
          key: ValueKey('reader-table-$index'),
          scrollDirection: Axis.horizontal,
          physics: const ClampingScrollPhysics(),
          child: Table(
            defaultColumnWidth: const IntrinsicColumnWidth(),
            border: TableBorder.all(color: Theme.of(context).dividerColor),
            children: node.rows
                .map(
                  (row) => TableRow(
                    children: row
                        .map(
                          (cell) => Padding(
                            padding: const EdgeInsets.all(8),
                            child: _buildMathRichText(cell, textStyle),
                          ),
                        )
                        .toList(growable: false),
                  ),
                )
                .toList(growable: false),
          ),
        );
      case SafeMarkdownNodeType.visual:
        final figure = _findFigure(report, node.text);
        if (figure == null) return const SizedBox.shrink();
        return _buildSingleFigureCard(context, report, figure, state);
      case SafeMarkdownNodeType.link:
        if (!node.safe) {
          return ListTile(
            key: ValueKey('reader-blocked-link-$index'),
            leading: const Icon(Icons.link_off),
            title: Text('Blocked link: ${node.text}'),
          );
        }
        return TextButton(
          key: ValueKey('reader-link-$index'),
          onPressed: () => widget.externalLinkOpener.open(node.uri!),
          child: Text(node.text),
        );
      case SafeMarkdownNodeType.notice:
        return Semantics(
          liveRegion: true,
          child: Card(
            key: ValueKey('reader-safety-notice-$index'),
            child: ListTile(
              leading: const Icon(Icons.shield_outlined),
              title: Text(node.text),
            ),
          ),
        );
    }
  }

  ReaderFigure? _findFigure(ReaderReport report, String id) {
    final cleanId = id.trim().toLowerCase();
    for (final figure in report.figures) {
      final figId = figure.id.trim().toLowerCase();
      if (figId == cleanId ||
          figId.endsWith(cleanId) ||
          cleanId.endsWith(figId)) {
        return figure;
      }
    }
    return null;
  }

  Widget _buildSingleFigureCard(
    BuildContext context,
    ReaderReport report,
    ReaderFigure figure,
    ReaderViewState state,
  ) {
    final assetUri = _assetUri(report, figure.assetPath);
    return Card(
      key: ValueKey('reader-figure-${figure.id}'),
      margin: const EdgeInsets.symmetric(vertical: 8),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            if (figure.tableRows.isNotEmpty)
              _buildSourceTable(context, figure.tableRows, state),
            if (assetUri != null)
              GestureDetector(
                onTap: () => _showFullScreenImage(context, assetUri, report.assetRequestHeaders, figure.caption),
                child: Image.network(
                  assetUri.toString(),
                  key: ValueKey('reader-figure-image-${figure.id}'),
                  fit: BoxFit.contain,
                  headers: report.assetRequestHeaders,
                  loadingBuilder: (context, child, progress) {
                    if (progress == null) return child;
                    return Semantics(
                      label: 'Loading image...',
                      child: const Padding(
                        padding: EdgeInsets.all(16),
                        child: Center(child: CircularProgressIndicator()),
                      ),
                    );
                  },
                  errorBuilder: (context, error, stackTrace) => Text(
                    'Image unavailable or access denied: ${figure.caption}',
                    style: _bodyStyle(state),
                  ),
                ),
              ),
            if (!figure.available &&
                figure.tableRows.isEmpty &&
                assetUri == null)
              Text(
                'Image unavailable: ${figure.caption}',
                style: _bodyStyle(state),
              ),
            if (figure.caption.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: _buildMathRichText(
                  figure.caption,
                  _bodyStyle(state).copyWith(
                    fontWeight: FontWeight.w600,
                    fontSize: 14 * state.fontScale,
                  ),
                ),
              ),
          ],
        ),
      ),
    );
  }

  Widget _buildFigures(
    BuildContext context,
    ReaderReport report,
    ReaderViewState state,
  ) {
    if (report.figures.isEmpty) return const SizedBox.shrink();

    final inlineVisualIds = _getNodes(report.markdown)
        .where((node) => node.type == SafeMarkdownNodeType.visual)
        .map((node) => node.text.trim().toLowerCase())
        .toSet();

    final unplacedFigures = report.figures
        .where((fig) => !inlineVisualIds.contains(fig.id.trim().toLowerCase()))
        .toList(growable: false);

    if (unplacedFigures.isEmpty) return const SizedBox.shrink();

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: unplacedFigures
          .map(
            (figure) =>
                _buildSingleFigureCard(context, report, figure, state),
          )
          .toList(growable: false),
    );
  }

  Uri? _assetUri(ReaderReport report, String? assetPath) {
    if (assetPath == null ||
        !RegExp(
          '^/v1/reports/${RegExp.escape(report.id)}/assets/[0-9a-fA-F-]{36}\$',
        ).hasMatch(assetPath) ||
        assetPath.contains('..') ||
        assetPath.contains('\\')) {
      return null;
    }
    final base = report.assetBaseUri;
    if (base == null || base.scheme.toLowerCase() != 'https') return null;
    return base.resolve(assetPath.substring(1));
  }

  Widget _buildSourceTable(
    BuildContext context,
    List<List<String>> rows,
    ReaderViewState state,
  ) {
    if (rows.isEmpty) return const SizedBox.shrink();
    final theme = Theme.of(context);
    final textStyle = _bodyStyle(state);

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(
          padding: const EdgeInsets.only(bottom: 6),
          child: Row(
            children: [
              Icon(
                Icons.table_chart_outlined,
                size: 16,
                color: theme.colorScheme.primary,
              ),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  'Source Table (scroll horizontally for full data ↔)',
                  style: theme.textTheme.labelSmall?.copyWith(
                    color: theme.colorScheme.outline,
                    fontStyle: FontStyle.italic,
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
              color: theme.dividerColor,
              borderRadius: BorderRadius.circular(6),
            ),
            children: rows.asMap().entries.map((entry) {
              final rowIndex = entry.key;
              final row = entry.value;
              final isHeader = rowIndex == 0;
              final rowStyle = isHeader
                  ? textStyle.copyWith(
                      fontWeight: FontWeight.bold,
                      color: theme.colorScheme.onSurfaceVariant,
                    )
                  : textStyle;

              return TableRow(
                decoration: isHeader
                    ? BoxDecoration(
                        color: theme.colorScheme.surfaceContainerHighest,
                      )
                    : (rowIndex.isEven
                        ? BoxDecoration(
                            color: theme.colorScheme.surfaceContainerLowest.withAlpha(50),
                          )
                        : null),
                children: row.map((cell) {
                  return Padding(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 14,
                      vertical: 10,
                    ),
                    child: _buildMathRichText(cell, rowStyle),
                  );
                }).toList(growable: false),
              );
            }).toList(growable: false),
          ),
        ),
      ],
    );
  }

  Widget _buildMathRichText(
    String text,
    TextStyle baseStyle, {
    Key? key,
    TextAlign textAlign = TextAlign.start,
  }) {
    if (!text.contains(r'\(') && !text.contains(r'\[')) {
      return Text(text, key: key, style: baseStyle, textAlign: textAlign);
    }

    final mathRegex = RegExp(r'\\(\(([\s\S]*?)\\\)|\\\[([\s\S]*?)\\\])');
    final matches = mathRegex.allMatches(text).toList(growable: false);
    if (matches.isEmpty) {
      return Text(text, key: key, style: baseStyle, textAlign: textAlign);
    }

    // Check if there are display formulas or long/complex equations
    bool isBlockFormula(RegExpMatch match) {
      final isDisplay = match.group(0)!.startsWith(r'\[');
      if (isDisplay) return true;
      final rawFormula = (match.group(2) ?? '').trim();
      return rawFormula.length > 28 ||
          rawFormula.contains(r'\sum') ||
          rawFormula.contains(r'\int') ||
          rawFormula.contains(r'\prod') ||
          rawFormula.contains(r'\frac') ||
          rawFormula.contains(r'\qquad') ||
          rawFormula.contains(r'\begin') ||
          rawFormula.contains(r'\\');
    }

    final hasBlock = matches.any(isBlockFormula);

    if (!hasBlock) {
      // Purely inline with short formulas
      final spans = <InlineSpan>[];
      var lastIndex = 0;
      for (final match in matches) {
        if (match.start > lastIndex) {
          spans.add(
            TextSpan(
              text: text.substring(lastIndex, match.start),
              style: baseStyle,
            ),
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
        spans.add(
          TextSpan(text: text.substring(lastIndex), style: baseStyle),
        );
      }
      return Text.rich(
        TextSpan(children: spans),
        key: key,
        textAlign: textAlign,
      );
    }

    // Contains block/long formulas: build a Column of inline text segments and scrollable formula cards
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
        currentInlineSpans.add(
          TextSpan(
            text: text.substring(lastIndex, match.start),
            style: baseStyle,
          ),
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
            padding: const EdgeInsets.symmetric(vertical: 6),
            child: Center(
              child: SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                physics: const ClampingScrollPhysics(),
                child: Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 14,
                    vertical: 8,
                  ),
                  decoration: BoxDecoration(
                    color: Colors.grey.withAlpha(20),
                    borderRadius: BorderRadius.circular(8),
                    border: Border.all(color: Colors.grey.withAlpha(40)),
                  ),
                  child: Math.tex(
                    cleanFormula,
                    textStyle: baseStyle.copyWith(
                      fontSize: (baseStyle.fontSize ?? 14) * 1.05,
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
      currentInlineSpans.add(
        TextSpan(text: text.substring(lastIndex), style: baseStyle),
      );
    }
    flushInline();

    return Column(
      key: key,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: widgets,
    );
  }

  static String _formatMathLatex(String formula) {
    var result = formula.trim();

    // 1. Text wrappers (\text{...}, \mathrm{...}, \mathbf{...}, etc.)
    result = result.replaceAllMapped(
      RegExp(r'\\(?:text|mathrm|mathbf|mathit|operatorname|textbf|textit)\{([^}]*)\}'),
      (m) => m.group(1) ?? '',
    );

    // 2. Blackboard bold
    result = result
        .replaceAll(r'\mathbb{R}', 'ℝ')
        .replaceAll(r'\mathbb{N}', 'ℕ')
        .replaceAll(r'\mathbb{Z}', 'ℤ')
        .replaceAll(r'\mathbb{C}', 'ℂ')
        .replaceAll(r'\mathbb{Q}', 'ℚ')
        .replaceAll(r'\mathbb{E}', '𝔼');

    // 3. Greek Uppercase
    result = result
        .replaceAll(r'\Delta', 'Δ')
        .replaceAll(r'\Gamma', 'Γ')
        .replaceAll(r'\Theta', 'Θ')
        .replaceAll(r'\Lambda', 'Λ')
        .replaceAll(r'\Xi', 'Ξ')
        .replaceAll(r'\Pi', 'Π')
        .replaceAll(r'\Sigma', 'Σ')
        .replaceAll(r'\Upsilon', 'Υ')
        .replaceAll(r'\Phi', 'Φ')
        .replaceAll(r'\Psi', 'Ψ')
        .replaceAll(r'\Omega', 'Ω');

    // 4. Greek Lowercase
    result = result
        .replaceAll(r'\alpha', 'α')
        .replaceAll(r'\beta', 'β')
        .replaceAll(r'\gamma', 'γ')
        .replaceAll(r'\delta', 'δ')
        .replaceAll(r'\varepsilon', 'ε')
        .replaceAll(r'\epsilon', 'ε')
        .replaceAll(r'\zeta', 'ζ')
        .replaceAll(r'\eta', 'η')
        .replaceAll(r'\vartheta', 'θ')
        .replaceAll(r'\theta', 'θ')
        .replaceAll(r'\iota', 'ι')
        .replaceAll(r'\kappa', 'κ')
        .replaceAll(r'\lambda', 'λ')
        .replaceAll(r'\mu', 'μ')
        .replaceAll(r'\nu', 'ν')
        .replaceAll(r'\xi', 'ξ')
        .replaceAll(r'\pi', 'π')
        .replaceAll(r'\varrho', 'ρ')
        .replaceAll(r'\rho', 'ρ')
        .replaceAll(r'\sigma', 'σ')
        .replaceAll(r'\tau', 'τ')
        .replaceAll(r'\upsilon', 'υ')
        .replaceAll(r'\varphi', 'φ')
        .replaceAll(r'\phi', 'φ')
        .replaceAll(r'\chi', 'χ')
        .replaceAll(r'\psi', 'ψ')
        .replaceAll(r'\omega', 'ω')
        .replaceAll(r'\ell', 'ℓ');

    // 5. Fractions & Roots
    result = result.replaceAllMapped(
      RegExp(r'\\frac\{([^}]*)\}\{([^}]*)\}'),
      (m) => '(${m.group(1)} / ${m.group(2)})',
    );
    result = result.replaceAllMapped(
      RegExp(r'\\sqrt\{([^}]*)\}'),
      (m) => '√(${m.group(1)})',
    );

    // 6. Delimiters & Operators
    result = result
        .replaceAll(r'\left(', '(')
        .replaceAll(r'\right)', ')')
        .replaceAll(r'\left[', '[')
        .replaceAll(r'\right]', ']')
        .replaceAll(r'\left\{', '{')
        .replaceAll(r'\right\}', '}')
        .replaceAll(r'\left|', '|')
        .replaceAll(r'\right|', '|')
        .replaceAll(r'\langle', '⟨')
        .replaceAll(r'\rangle', '⟩')
        .replaceAll(r'\sum', '∑')
        .replaceAll(r'\prod', '∏')
        .replaceAll(r'\int', '∫')
        .replaceAll(r'\partial', '∂')
        .replaceAll(r'\nabla', '∇')
        .replaceAll(r'\infty', '∞')
        .replaceAll(r'\approx', ' ≈ ')
        .replaceAll(r'\sim', ' ~ ')
        .replaceAll(r'\neq', ' ≠ ')
        .replaceAll(r'\leq', ' ≤ ')
        .replaceAll(r'\le', ' ≤ ')
        .replaceAll(r'\geq', ' ≥ ')
        .replaceAll(r'\ge', ' ≥ ')
        .replaceAll(r'\ll', ' ≪ ')
        .replaceAll(r'\gg', ' ≫ ')
        .replaceAll(r'\notin', ' ∉ ')
        .replaceAll(r'\in', ' ∈ ')
        .replaceAll(r'\times', ' × ')
        .replaceAll(r'\cdot', ' · ')
        .replaceAll(r'\pm', ' ± ')
        .replaceAll(r'\mp', ' ∓ ')
        .replaceAll(r'\div', ' ÷ ')
        .replaceAll(r'\to', ' → ')
        .replaceAll(r'\rightarrow', ' → ')
        .replaceAll(r'\leftarrow', ' ← ')
        .replaceAll(r'\Rightarrow', ' ⇒ ')
        .replaceAll(r'\forall', ' ∀ ')
        .replaceAll(r'\exists', ' ∃ ')
        .replaceAll(r'\%', '%')
        .replaceAll(RegExp(r'\\[,;!]|\\quad|\\qquad'), ' ');

    // 7. Superscripts
    const superscripts = {
      '0': '⁰', '1': '¹', '2': '²', '3': '³', '4': '⁴',
      '5': '⁵', '6': '⁶', '7': '⁷', '8': '⁸', '9': '⁹',
      '+': '⁺', '-': '⁻', '=': '⁼', '(': '⁽', ')': '⁾',
      'a': 'ᵃ', 'b': 'ᵇ', 'c': 'ᶜ', 'd': 'ᵈ', 'e': 'ᵉ',
      'i': 'ⁱ', 'j': 'ʲ', 'k': 'ᵏ', 'm': 'ᵐ', 'n': 'ⁿ',
      'p': 'ᵖ', 'r': 'ʳ', 's': 'ˢ', 't': 'ᵗ', 'x': 'ˣ',
      'y': 'ʸ', 'z': 'ᶻ', 'T': 'ᵀ', 'A': 'ᴬ', 'B': 'ᴮ',
    };
    result = result.replaceAllMapped(
      RegExp(r'\^\{([^}]+)\}|\^([0-9a-zA-Z+-])'),
      (match) {
        final content = match.group(1) ?? match.group(2) ?? '';
        final converted = content.split('').map((c) => superscripts[c] ?? c).join();
        return converted;
      },
    );

    // 8. Subscripts
    const subscripts = {
      '0': '₀', '1': '₁', '2': '₂', '3': '₃', '4': '₄',
      '5': '₅', '6': '₆', '7': '₇', '8': '₈', '9': '₉',
      '+': '₊', '-': '₋', '=': '₌', '(': '₍', ')': '₎',
      'a': 'ₐ', 'e': 'ₑ', 'h': 'ₕ', 'i': 'ᵢ', 'j': 'ⱼ',
      'k': 'ₖ', 'l': 'ₗ', 'm': 'ₘ', 'n': 'ₙ', 'o': 'ₒ',
      'p': 'ₚ', 'r': 'ᵣ', 's': 'ₛ', 't': 'ₜ', 'u': 'ᵤ',
      'v': 'ᵥ', 'x': 'ₓ',
    };
    result = result.replaceAllMapped(
      RegExp(r'_\{([^}]+)\}|_([0-9a-zA-Z+-])'),
      (match) {
        final content = match.group(1) ?? match.group(2) ?? '';
        final converted = content.split('').map((c) => subscripts[c] ?? c).join();
        if (content.split('').any((c) => !subscripts.containsKey(c))) {
          return '_$content';
        }
        return converted;
      },
    );

    // 9. Remove stray curly braces
    result = result.replaceAll(RegExp(r'[{}]'), '');

    // 10. Clean spaces
    return result.replaceAll(RegExp(r' +'), ' ').trim();
  }

  String _signalKeyTitle(String key) {
    switch (key.toLowerCase()) {
      case 'problem_statement':
      case 'problem':
        return 'Core Research Problem';
      case 'approach':
      case 'methodology':
        return 'Approach & Methodology';
      case 'findings':
      case 'key_findings':
      case 'results':
        return 'Results & Key Findings';
      case 'limitations':
      case 'gaps':
        return 'Gaps & Limitations';
      case 'contribution':
      case 'core_contribution':
        return 'Core Contribution';
      default:
        return key.replaceAll('_', ' ').split(' ').map((w) => w.isEmpty ? '' : '${w[0].toUpperCase()}${w.substring(1)}').join(' ');
    }
  }

  Widget _buildSignal(ReaderReport report, ReaderViewState state) {
    if (report.signal.isEmpty) return const SizedBox.shrink();
    final entries = report.signal.entries.toList(growable: false)
      ..sort((left, right) => left.key.compareTo(right.key));
    return Card(
      key: const ValueKey('reader-signal'),
      elevation: 0,
      margin: const EdgeInsets.symmetric(vertical: 12),
      color: Theme.of(context).colorScheme.primaryContainer.withAlpha(25),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(color: Theme.of(context).colorScheme.primary.withAlpha(50)),
      ),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Row(
              children: [
                Icon(Icons.auto_awesome, size: 18, color: Theme.of(context).colorScheme.primary),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    'Research Signals & Summary',
                    style: TextStyle(
                      fontSize: 16 * state.fontScale,
                      fontWeight: FontWeight.bold,
                      color: Theme.of(context).colorScheme.primary,
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            ...entries.map(
              (entry) => Padding(
                padding: const EdgeInsets.only(bottom: 10),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      _signalKeyTitle(entry.key),
                      style: TextStyle(
                        fontSize: 13 * state.fontScale,
                        fontWeight: FontWeight.w700,
                        color: Theme.of(context).colorScheme.onSurfaceVariant,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      _safeSignalValue(entry.value),
                      style: _bodyStyle(state).copyWith(height: 1.45),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  String _safeSignalValue(Object? value) {
    final rendered = switch (value) {
      String text => text,
      num number => number.toString(),
      bool flag => flag.toString(),
      List<Object?> values => '${values.length} item',
      Map<Object?, Object?> _ => 'available',
      _ => 'unavailable',
    };
    return rendered.length > 160 ? '${rendered.substring(0, 160)}…' : rendered;
  }

  Widget _buildEvidence(
    BuildContext context,
    ReaderReport report,
    ReaderViewState state,
  ) {
    if (report.evidence.isEmpty) return const SizedBox.shrink();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Padding(
          padding: const EdgeInsets.only(top: 20, bottom: 8),
          child: Row(
            children: [
              Icon(Icons.menu_book_outlined, size: 20, color: Theme.of(context).colorScheme.primary),
              const SizedBox(width: 8),
              const Expanded(
                child: Text(
                  'Evidence & Reference Quotes',
                  style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold),
                ),
              ),
            ],
          ),
        ),
        ...report.evidence.map((evidence) {
          final expanded = state.expandedEvidenceId == evidence.id;
          final cleanId = evidence.id.replaceAll(RegExp(r'^(evidence-|e)'), '');
          return Card(
            margin: const EdgeInsets.only(bottom: 8),
            child: Column(
              children: <Widget>[
                ListTile(
                  key: ValueKey('reader-evidence-${evidence.id}'),
                  leading: Icon(
                    Icons.format_quote_rounded,
                    color: Theme.of(context).colorScheme.primary.withAlpha(180),
                  ),
                  title: Text(
                    'Rujukan #$cleanId (${evidence.relationLabel})',
                    style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 14),
                  ),
                  subtitle: Text(
                    'Original text quote · Section ${evidence.sourceId}',
                    style: TextStyle(fontSize: 12, color: Colors.grey.shade600),
                  ),
                  trailing: Icon(
                    expanded ? Icons.expand_less : Icons.expand_more,
                  ),
                  onTap: () => viewModel.toggleEvidence(evidence.id),
                ),
                if (expanded)
                  Padding(
                    padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                    child: Container(
                      width: double.infinity,
                      padding: const EdgeInsets.all(12),
                      decoration: BoxDecoration(
                        color: Theme.of(context).colorScheme.surfaceContainerHighest.withAlpha(50),
                        borderRadius: BorderRadius.circular(8),
                        border: Border(
                          left: BorderSide(
                            color: Theme.of(context).colorScheme.primary,
                            width: 3,
                          ),
                        ),
                      ),
                      child: Text(
                        evidence.available
                            ? '"${evidence.quote}"'
                            : 'Quote unavailable or expired.',
                        key: ValueKey('reader-evidence-content-${evidence.id}'),
                        style: _bodyStyle(state).copyWith(
                          fontStyle: FontStyle.italic,
                          fontSize: 14 * state.fontScale,
                        ),
                      ),
                    ),
                  ),
              ],
            ),
          );
        }),
      ],
    );
  }

  Widget _buildSourceActions(BuildContext context, ReaderReport report) {
    final sourceAllowed = SafeUriPolicy.isAllowed(report.sourceUri);
    final pdfAllowed = SafeUriPolicy.isAllowed(report.pdfUri);
    return Wrap(
      key: const ValueKey('reader-source-actions'),
      spacing: 8,
      children: <Widget>[
        TextButton.icon(
          key: const ValueKey('reader-open-source'),
          onPressed: sourceAllowed
              ? () => widget.externalLinkOpener.open(report.sourceUri)
              : null,
          icon: const Icon(Icons.link),
          label: Text(sourceAllowed ? 'Open source' : 'Source blocked'),
        ),
        TextButton.icon(
          key: const ValueKey('reader-open-pdf'),
          onPressed: pdfAllowed
              ? () => widget.externalLinkOpener.open(report.pdfUri)
              : null,
          icon: const Icon(Icons.picture_as_pdf),
          label: Text(pdfAllowed ? 'Open PDF' : 'PDF blocked'),
        ),
      ],
    );
  }

  Widget _buildRatingAction(BuildContext context, ReaderReport report) {
    return OutlinedButton.icon(
      key: const ValueKey('reader-rate'),
      onPressed: () => _showRatingDialog(context),
      icon: const Icon(Icons.star_border),
      label: Text('Rating: ${report.rating ?? '-'} / 10'),
    );
  }

  void _cycleTheme() {
    final next = switch (viewModel.state.theme) {
      ReaderTheme.light => ReaderTheme.dark,
      ReaderTheme.dark => ReaderTheme.sepia,
      ReaderTheme.sepia => ReaderTheme.light,
    };
    viewModel.setTheme(next);
  }

  Future<void> _showRatingDialog(BuildContext context) async {
    final rating = await showDialog<int>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Rate 1–10'),
        content: Wrap(
          spacing: 4,
          children: List<int>.generate(10, (index) => index + 1)
              .map(
                (value) => TextButton(
                  key: ValueKey('reader-rating-$value'),
                  onPressed: () => Navigator.of(dialogContext).pop(value),
                  child: Text('$value'),
                ),
              )
              .toList(growable: false),
        ),
      ),
    );
    if (rating != null) await viewModel.rateReport(rating);
  }

  /// Two-tap inline delete: first tap shows confirmation label,
  /// second tap executes. Resets after 4 seconds if not confirmed.
  Widget _deleteButton(ReaderViewState state) {
    return AnimatedSwitcher(
      duration: const Duration(milliseconds: 200),
      child: _deleteConfirmPending
          ? TextButton(
              key: const ValueKey('reader-delete-confirm'),
              onPressed: () async {
                setState(() => _deleteConfirmPending = false);
                await viewModel.deleteReport();
              },
              style: TextButton.styleFrom(foregroundColor: Colors.red.shade400),
              child: const Text('Confirm delete?'),
            )
          : IconButton(
              key: const ValueKey('reader-delete'),
              tooltip: 'Delete report',
              onPressed: () {
                setState(() => _deleteConfirmPending = true);
                Future.delayed(const Duration(seconds: 4), () {
                  if (mounted) setState(() => _deleteConfirmPending = false);
                });
              },
              icon: const Icon(Icons.delete_outline),
            ),
    );
  }

  Future<void> _confirmDelete(BuildContext context) async {
    // Legacy — kept for external callers. Two-tap pattern is preferred.
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Delete report?'),
        content: const Text('The report will be removed from your local library.'),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            key: const ValueKey('reader-confirm-delete'),
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text('Delete'),
          ),
        ],
      ),
    );
    if (confirmed == true) await viewModel.deleteReport();
  }


  String _humanizePipelineVersion(String v) => switch (v) {
        'html_single_paper_v2' => 'HTML Analysis v2',
        'legacy' => 'Legacy',
        _ => v,
      };

  String _humanizeTheme(ReaderTheme t) => switch (t) {
        ReaderTheme.light => 'Light',
        ReaderTheme.dark => 'Dark',
        ReaderTheme.sepia => 'Sepia',
      };

  void _showFullScreenImage(BuildContext context, Uri imageUri, Map<String, String>? headers, String caption) {
    showDialog<void>(
      context: context,
      builder: (ctx) => Dialog.fullscreen(
        child: Scaffold(
          backgroundColor: Colors.black,
          appBar: AppBar(
            backgroundColor: Colors.transparent,
            foregroundColor: Colors.white,
            title: Text(caption, maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 14)),
          ),
          body: InteractiveViewer(
            minScale: 0.5,
            maxScale: 5.0,
            child: Center(
              child: Image.network(
                imageUri.toString(),
                headers: headers,
                fit: BoxFit.contain,
              ),
            ),
          ),
        ),
      ),
    );
  }
}
