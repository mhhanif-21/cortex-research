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
          child: Text(
            node.text,
            key: ValueKey('reader-paragraph-$index'),
            style: textStyle,
          ),
        );
      case SafeMarkdownNodeType.bullet:
        return ListTile(
          dense: true,
          leading: const Text('•'),
          title: Text(node.text, style: textStyle),
        );
      case SafeMarkdownNodeType.numbered:
        return ListTile(
          dense: true,
          leading: const Icon(Icons.format_list_numbered),
          title: Text(node.text, style: textStyle),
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
    return Table(
      key: const ValueKey('reader-v2-source-table'),
      border: TableBorder.all(color: Theme.of(context).dividerColor),
      children: rows
          .map(
            (row) => TableRow(
              children: row
                  .map(
                    (cell) => Padding(
                      padding: const EdgeInsets.all(6),
                      child: Text(cell, style: _bodyStyle(state)),
                    ),
                  )
                  .toList(growable: false),
            ),
          )
          .toList(growable: false),
    );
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
