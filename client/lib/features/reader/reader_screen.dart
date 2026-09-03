// Purpose: render the report reader using the safe Markdown subset and typed actions.
// Security boundary: only allowlisted links receive an action; Markdown is never interpreted as HTML.

import 'package:flutter/material.dart';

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
      return const Scaffold(body: Center(child: Text('Memuat report...')));
    }
    if (state.syncState == ReaderSyncState.notFound ||
        state.syncState == ReaderSyncState.deleted) {
      return Scaffold(
        appBar: AppBar(title: const Text('Reader')),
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
          title: Text(report.title),
          actions: <Widget>[
            IconButton(
              key: const ValueKey('reader-theme'),
              tooltip: 'Ganti tema reader',
              onPressed: _cycleTheme,
              icon: const Icon(Icons.palette_outlined),
            ),
            IconButton(
              key: const ValueKey('reader-delete'),
              tooltip: 'Hapus report',
              onPressed: () => _confirmDelete(context),
              icon: const Icon(Icons.delete_outline),
            ),
          ],
        ),
        body: ListView(
          key: const ValueKey('reader-scroll'),
          padding: const EdgeInsets.all(16),
          children: <Widget>[
            Semantics(
              header: true,
              child: Text(
                report.title,
                style: TextStyle(
                  fontSize: 24 * state.fontScale,
                  fontWeight: FontWeight.bold,
                ),
              ),
            ),
            Text(report.authors, style: _bodyStyle(state)),
            Text(
              state.message,
              key: const ValueKey('reader-status'),
              semanticsLabel: state.message,
              style: TextStyle(
                fontSize: 14 * state.fontScale,
                color: Theme.of(context).colorScheme.primary,
              ),
            ),
            _buildPipelineMetadata(report, state),
            _buildReaderControls(context, state),
            const Divider(),
            ..._buildMarkdown(context, report.markdown, state),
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
    return Card(
      key: const ValueKey('reader-pipeline-metadata'),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(
              'Versi report: ${report.pipelineVersion}',
              style: _bodyStyle(state),
            ),
            Text(
              report.offlineMathAvailable
                  ? 'Formula offline tersedia.'
                  : 'Formula offline tidak tersedia.',
              key: const ValueKey('reader-offline-math-status'),
              style: _bodyStyle(state),
            ),
            if (report.renderedHtmlHash != null)
              Text(
                'Render tervalidasi: ${report.renderedHtmlHash}',
                style: _bodyStyle(state),
              ),
          ],
        ),
      ),
    );
  }

  Widget _buildReaderControls(BuildContext context, ReaderViewState state) {
    return Wrap(
      key: const ValueKey('reader-controls'),
      spacing: 8,
      children: <Widget>[
        OutlinedButton(
          key: const ValueKey('reader-font-decrease'),
          onPressed: () => viewModel.setFontScale(state.fontScale - 0.25),
          child: const Text('A-'),
        ),
        OutlinedButton(
          key: const ValueKey('reader-font-increase'),
          onPressed: () => viewModel.setFontScale(state.fontScale + 0.25),
          child: const Text('A+'),
        ),
        Text('Tema: ${state.theme.name}'),
      ],
    );
  }

  List<Widget> _buildMarkdown(
    BuildContext context,
    String markdown,
    ReaderViewState state,
  ) {
    return SafeMarkdownParser.parse(markdown)
        .asMap()
        .entries
        .map((entry) => _buildNode(context, entry.key, entry.value, state))
        .toList(growable: false);
  }

  Widget _buildNode(
    BuildContext context,
    int index,
    SafeMarkdownNode node,
    ReaderViewState state,
  ) {
    final textStyle = _bodyStyle(state);
    switch (node.type) {
      case SafeMarkdownNodeType.heading:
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
                            child: Text(cell, style: textStyle),
                          ),
                        )
                        .toList(growable: false),
                  ),
                )
                .toList(growable: false),
          ),
        );
      case SafeMarkdownNodeType.link:
        if (!node.safe) {
          return ListTile(
            key: ValueKey('reader-blocked-link-$index'),
            leading: const Icon(Icons.link_off),
            title: Text('Tautan diblokir: ${node.text}'),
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

  Widget _buildFigures(
    BuildContext context,
    ReaderReport report,
    ReaderViewState state,
  ) {
    if (report.figures.isEmpty) return const SizedBox.shrink();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: report.figures
          .map((figure) {
            final assetUri = _assetUri(report, figure.assetPath);
            return Card(
              key: ValueKey('reader-figure-${figure.id}'),
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    if (figure.tableRows.isNotEmpty)
                      _buildSourceTable(context, figure.tableRows, state),
                    if (assetUri != null)
                      Image.network(
                        assetUri.toString(),
                        key: ValueKey('reader-figure-image-${figure.id}'),
                        fit: BoxFit.contain,
                        headers: report.assetRequestHeaders,
                        loadingBuilder: (context, child, progress) {
                          if (progress == null) return child;
                          return Semantics(
                            label: 'Memuat figure ${figure.id}',
                            child: const Padding(
                              padding: EdgeInsets.all(16),
                              child: Center(child: CircularProgressIndicator()),
                            ),
                          );
                        },
                        errorBuilder: (context, error, stackTrace) => Text(
                          'Figure tidak tersedia atau akses ditolak: ${figure.caption}',
                          style: _bodyStyle(state),
                        ),
                      ),
                    if (!figure.available)
                      Text(
                        'Figure tidak tersedia: ${figure.caption}',
                        style: _bodyStyle(state),
                      ),
                    if (figure.available)
                      Text(
                        'Figure ${figure.id}: ${figure.caption}',
                        style: _bodyStyle(state),
                      ),
                  ],
                ),
              ),
            );
          })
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
              Icon(Icons.table_chart_outlined, size: 16, color: theme.colorScheme.primary),
              const SizedBox(width: 6),
              Text(
                'Tabel Sumber (geser horizontal untuk melihat data penuh ↔)',
                style: theme.textTheme.labelSmall?.copyWith(
                  color: theme.colorScheme.outline,
                  fontStyle: FontStyle.italic,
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

    final spans = <InlineSpan>[];
    final regex = RegExp(r'\\(\(([\s\S]*?)\\\)|\\\[([\s\S]*?)\\\])');
    var lastIndex = 0;

    for (final match in regex.allMatches(text)) {
      if (match.start > lastIndex) {
        spans.add(
          TextSpan(
            text: text.substring(lastIndex, match.start),
            style: baseStyle,
          ),
        );
      }

      final isDisplay = match.group(0)!.startsWith(r'\[');
      final rawFormula = (isDisplay ? match.group(3) : match.group(2)) ?? '';
      final formatted = _formatMathLatex(rawFormula);

      spans.add(
        WidgetSpan(
          alignment: PlaceholderAlignment.middle,
          child: Container(
            padding: EdgeInsets.symmetric(
              horizontal: isDisplay ? 12 : 4,
              vertical: isDisplay ? 6 : 1,
            ),
            decoration: isDisplay
                ? BoxDecoration(
                    color: Colors.grey.withAlpha(30),
                    borderRadius: BorderRadius.circular(6),
                  )
                : null,
            child: Text(
              formatted,
              style: baseStyle.copyWith(
                fontFamily: 'serif',
                fontStyle: FontStyle.italic,
                fontWeight: FontWeight.w600,
                letterSpacing: 0.5,
              ),
            ),
          ),
        ),
      );

      lastIndex = match.end;
    }

    if (lastIndex < text.length) {
      spans.add(
        TextSpan(
          text: text.substring(lastIndex),
          style: baseStyle,
        ),
      );
    }

    return Text.rich(
      TextSpan(children: spans),
      key: key,
      textAlign: textAlign,
    );
  }

  static String _formatMathLatex(String formula) {
    var result = formula.trim();
    result = result.replaceAll(r'\mathbb{R}', 'ℝ');
    result = result.replaceAll(r'\mathbb{N}', 'ℕ');
    result = result.replaceAll(r'\mathbb{Z}', 'ℤ');
    result = result.replaceAll(r'\mathbb{C}', 'ℂ');
    result = result.replaceAll(r'\mathbb{Q}', 'ℚ');

    result = result.replaceAll(r'\alpha', 'α');
    result = result.replaceAll(r'\beta', 'β');
    result = result.replaceAll(r'\gamma', 'γ');
    result = result.replaceAll(r'\delta', 'δ');
    result = result.replaceAll(r'\epsilon', 'ε');
    result = result.replaceAll(r'\theta', 'θ');
    result = result.replaceAll(r'\lambda', 'λ');
    result = result.replaceAll(r'\mu', 'μ');
    result = result.replaceAll(r'\pi', 'π');
    result = result.replaceAll(r'\sigma', 'σ');
    result = result.replaceAll(r'\phi', 'φ');
    result = result.replaceAll(r'\omega', 'ω');
    result = result.replaceAll(r'\ell', 'ℓ');

    result = result.replaceAll(r'\in', ' ∈ ');
    result = result.replaceAll(r'\notin', ' ∉ ');
    result = result.replaceAll(r'\le', ' ≤ ');
    result = result.replaceAll(r'\leq', ' ≤ ');
    result = result.replaceAll(r'\ge', ' ≥ ');
    result = result.replaceAll(r'\geq', ' ≥ ');
    result = result.replaceAll(r'\neq', ' ≠ ');
    result = result.replaceAll(r'\approx', ' ≈ ');
    result = result.replaceAll(r'\sim', ' ~ ');
    result = result.replaceAll(r'\times', ' × ');
    result = result.replaceAll(r'\cdot', ' · ');
    result = result.replaceAll(r'\pm', ' ± ');
    result = result.replaceAll(r'\to', ' → ');
    result = result.replaceAll(r'\rightarrow', ' → ');
    result = result.replaceAll(r'\leftarrow', ' ← ');
    result = result.replaceAll(r'\Rightarrow', ' ⇒ ');
    result = result.replaceAll(r'\forall', ' ∀ ');
    result = result.replaceAll(r'\exists', ' ∃ ');
    result = result.replaceAll(r'\infty', ' ∞ ');
    result = result.replaceAll(r'\%', '%');

    result = result.replaceAll(r'^{2}', '²').replaceAll(r'^2', '²');
    result = result.replaceAll(r'^{3}', '³').replaceAll(r'^3', '³');
    result = result.replaceAll(r'^{d}', 'ᵈ').replaceAll(r'^d', 'ᵈ');
    result = result.replaceAll(r'^{n}', 'ⁿ').replaceAll(r'^n', 'ⁿ');
    result = result.replaceAll(r'^{T}', 'ᵀ').replaceAll(r'^T', 'ᵀ');
    result = result.replaceAll(r'^{+}', '⁺').replaceAll(r'^+', '⁺');
    result = result.replaceAll(r'^{-}', '⁻').replaceAll(r'^-', '⁻');

    result = result.replaceAll(r'_{1}', '₁').replaceAll(r'_1', '₁');
    result = result.replaceAll(r'_{2}', '₂').replaceAll(r'_2', '₂');
    result = result.replaceAll(r'_{3}', '₃').replaceAll(r'_3', '₃');
    result = result.replaceAll(r'_{i}', 'ᵢ').replaceAll(r'_i', 'ᵢ');
    result = result.replaceAll(r'_{j}', 'ⱼ').replaceAll(r'_j', 'ⱼ');
    result = result.replaceAll(r'_{t}', 'ₜ').replaceAll(r'_t', 'ₜ');

    result = result.replaceAll(RegExp(r'[{}]'), '');
    return result;
  }

  Widget _buildSignal(ReaderReport report, ReaderViewState state) {
    if (report.signal.isEmpty) return const SizedBox.shrink();
    final entries = report.signal.entries.toList(growable: false)
      ..sort((left, right) => left.key.compareTo(right.key));
    return Card(
      key: const ValueKey('reader-signal'),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            const Text(
              'Signal research',
              style: TextStyle(fontWeight: FontWeight.bold),
            ),
            ...entries.map(
              (entry) => Text(
                '${entry.key}: ${_safeSignalValue(entry.value)}',
                style: _bodyStyle(state),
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
      Map<Object?, Object?> _ => 'tersedia',
      _ => 'tidak tersedia',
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
        const Padding(
          padding: EdgeInsets.only(top: 16, bottom: 4),
          child: Text(
            'Evidence',
            style: TextStyle(fontSize: 20, fontWeight: FontWeight.bold),
          ),
        ),
        ...report.evidence.map((evidence) {
          final expanded = state.expandedEvidenceId == evidence.id;
          return Card(
            child: Column(
              children: <Widget>[
                ListTile(
                  key: ValueKey('reader-evidence-${evidence.id}'),
                  title: Text('Evidence ${evidence.id}'),
                  subtitle: Text(
                    '${evidence.relationLabel} · ${evidence.sourceId}',
                  ),
                  trailing: Icon(
                    expanded ? Icons.expand_less : Icons.expand_more,
                  ),
                  onTap: () => viewModel.toggleEvidence(evidence.id),
                ),
                if (expanded)
                  Padding(
                    padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                    child: Text(
                      evidence.available
                          ? '“${evidence.quote}”'
                          : 'Evidence tidak tersedia atau sudah kedaluwarsa.',
                      key: ValueKey('reader-evidence-content-${evidence.id}'),
                      style: _bodyStyle(state),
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
          label: Text(sourceAllowed ? 'Buka sumber' : 'Sumber diblokir'),
        ),
        TextButton.icon(
          key: const ValueKey('reader-open-pdf'),
          onPressed: pdfAllowed
              ? () => widget.externalLinkOpener.open(report.pdfUri)
              : null,
          icon: const Icon(Icons.picture_as_pdf),
          label: Text(pdfAllowed ? 'Buka PDF' : 'PDF diblokir'),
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
        title: const Text('Beri rating 1-10'),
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

  Future<void> _confirmDelete(BuildContext context) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Hapus report?'),
        content: const Text('Report akan dihapus dari Library lokal.'),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('Batal'),
          ),
          FilledButton(
            key: const ValueKey('reader-confirm-delete'),
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text('Hapus'),
          ),
        ],
      ),
    );
    if (confirmed == true) await viewModel.deleteReport();
  }
}
