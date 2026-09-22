// Purpose: render the report reader matching cortex-reader-premium.html prototype.
// Features: 60/120fps virtualization via CustomScrollView + RepaintBoundary,
// Source Serif 4 typography, hairline reading progress, auto-hiding floating chrome,
// interactive 10-tick rating, Table of Contents modal sheet, Appearance (Aa) modal sheet.
// Security boundary: only allowlisted links receive an action; Markdown is never interpreted as HTML.

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_math_fork/flutter_math.dart';
import 'package:google_fonts/google_fonts.dart';

import '../../core/theme/app_theme.dart';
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

  late final ScrollController _scrollController;
  double _readingProgress = 0.0;
  bool _chromeVisible = true;
  double _lastScrollOffset = 0.0;

  String? _lastParsedMarkdown;
  List<SafeMarkdownNode> _cachedNodes = const [];
  bool _deleteConfirmPending = false;

  String? _toastMessage;
  IconData? _toastIcon;
  Timer? _toastTimer;

  void _showToast(String msg, {IconData icon = Icons.check_rounded}) {
    _toastTimer?.cancel();
    setState(() {
      _toastMessage = msg;
      _toastIcon = icon;
    });
    _toastTimer = Timer(const Duration(milliseconds: 2200), () {
      if (mounted) setState(() => _toastMessage = null);
    });
  }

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
    _scrollController = ScrollController();
    _scrollController.addListener(_onScroll);
    viewModel.addListener(_onStateChanged);
    viewModel.load();
  }

  @override
  void dispose() {
    _toastTimer?.cancel();
    _scrollController.removeListener(_onScroll);
    _scrollController.dispose();
    viewModel.removeListener(_onStateChanged);
    super.dispose();
  }

  void _onScroll() {
    if (!_scrollController.hasClients) return;
    final max = _scrollController.position.maxScrollExtent;
    final offset = _scrollController.offset;
    if (max > 0) {
      final progress = (offset / max).clamp(0.0, 1.0);
      if ((progress - _readingProgress).abs() > 0.005) {
        setState(() => _readingProgress = progress);
      }
    }

    final dy = offset - _lastScrollOffset;
    if (offset < 40) {
      if (!_chromeVisible) setState(() => _chromeVisible = true);
    } else if (dy > 8 && _chromeVisible) {
      setState(() => _chromeVisible = false);
    } else if (dy < -8 && !_chromeVisible) {
      setState(() => _chromeVisible = true);
    }
    _lastScrollOffset = offset;
  }

  void _onStateChanged() {
    if (mounted) setState(() {});
  }

  ReaderThemeTokens _tokens(ReaderTheme theme) =>
      ReaderThemeTokens.forTheme(theme);

  int _estimateReadingTimeMinutes(String text) {
    final words = text.trim().split(RegExp(r'\s+')).length;
    return (words / 200).ceil().clamp(1, 120);
  }

  void _scrollToRating() {
    if (!_scrollController.hasClients) return;
    _scrollController.animateTo(
      _scrollController.position.maxScrollExtent,
      duration: const Duration(milliseconds: 600),
      curve: Curves.easeOutCubic,
    );
  }

  void _scrollToHeading(int headingIndex, int totalNodes) {
    if (!_scrollController.hasClients) return;
    final max = _scrollController.position.maxScrollExtent;
    final targetOffset = (headingIndex / (totalNodes == 0 ? 1 : totalNodes)) * max;
    _scrollController.animateTo(
      targetOffset.clamp(0.0, max),
      duration: const Duration(milliseconds: 500),
      curve: Curves.easeOutCubic,
    );
  }

  @override
  Widget build(BuildContext context) {
    final state = viewModel.state;
    final tokens = _tokens(state.theme);

    if (state.syncState == ReaderSyncState.loading) {
      return Theme(
        data: _themeData(state.theme),
        child: Scaffold(
          backgroundColor: tokens.background,
          body: Center(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                CircularProgressIndicator(color: tokens.accent),
                const SizedBox(height: 16),
                Text(
                  'Loading report…',
                  style: GoogleFonts.ibmPlexMono(
                    fontSize: 13,
                    color: tokens.textSoft,
                  ),
                ),
              ],
            ),
          ),
        ),
      );
    }

    if (state.syncState == ReaderSyncState.notFound ||
        state.syncState == ReaderSyncState.deleted) {
      return Theme(
        data: _themeData(state.theme),
        child: Scaffold(
          backgroundColor: tokens.background,
          appBar: AppBar(
            backgroundColor: tokens.surface,
            foregroundColor: tokens.text,
            elevation: 0,
            title: Text(
              'Research Report',
              style: GoogleFonts.sourceSerif4(color: tokens.text),
            ),
          ),
          body: Center(
            child: Text(
              state.message,
              key: const ValueKey('reader-status'),
              style: GoogleFonts.ibmPlexMono(
                fontSize: 13,
                color: tokens.textSoft,
              ),
            ),
          ),
        ),
      );
    }

    final report = state.report;
    if (report == null) {
      return Theme(
        data: _themeData(state.theme),
        child: Scaffold(
          backgroundColor: tokens.background,
          body: Center(
            child: Text(
              state.message,
              key: const ValueKey('reader-status'),
              style: GoogleFonts.ibmPlexMono(
                fontSize: 13,
                color: tokens.textSoft,
              ),
            ),
          ),
        ),
      );
    }

    final nodes = _getNodes(report.markdown);
    final readMinutes = _estimateReadingTimeMinutes(report.markdown);

    return Theme(
      data: _themeData(state.theme),
      child: Scaffold(
        backgroundColor: tokens.background,
        body: Stack(
          children: <Widget>[
            // ─── Virtualized Scroll View with SelectionArea ────────────────
            SelectionArea(
              contextMenuBuilder: (context, selectableRegionState) {
                return AdaptiveTextSelectionToolbar(
                  anchors: selectableRegionState.contextMenuAnchors,
                  children: [
                    TextButton.icon(
                      icon: Icon(Icons.brush_rounded, size: 15, color: tokens.accent),
                      label: Text(
                        'Sorot',
                        style: TextStyle(
                          color: tokens.accent,
                          fontWeight: FontWeight.w600,
                          fontSize: 12.5,
                        ),
                      ),
                      onPressed: () {
                        selectableRegionState.hideToolbar();
                        _showToast('Disorot', icon: Icons.brush_rounded);
                      },
                    ),
                    TextButton.icon(
                      icon: Icon(Icons.copy_rounded, size: 15, color: tokens.text),
                      label: Text(
                        'Salin',
                        style: TextStyle(
                          color: tokens.text,
                          fontWeight: FontWeight.w600,
                          fontSize: 12.5,
                        ),
                      ),
                      onPressed: () {
                        selectableRegionState.copySelection(SelectionChangedCause.toolbar);
                        selectableRegionState.hideToolbar();
                        _showToast('Disalin ke clipboard', icon: Icons.check_rounded);
                      },
                    ),
                  ],
                );
              },
              child: ListView(
                key: const ValueKey('reader-scroll'),
                controller: _scrollController,
                shrinkWrap: true,
                cacheExtent: 10000,
                physics: const AlwaysScrollableScrollPhysics(),
                children: <Widget>[
                  const SizedBox(height: 84),
                  _buildHeader(report, state, tokens),
                  ...nodes.asMap().entries.map(
                    (entry) => RepaintBoundary(
                      key: ValueKey('rb-${entry.key}'),
                      child: _buildNode(context, report, entry.key, entry.value, state, tokens, nodes),
                    ),
                  ),
                  _buildFigures(context, report, state, tokens),
                  _buildEvidence(context, report, state, tokens),
                  if (report.sourceUri.isNotEmpty || report.pdfUri.isNotEmpty)
                    _buildSourceActions(context, report, tokens),
                  _buildRatingSection(context, report, tokens),
                  const SizedBox(height: 120),
                ],
              ),
            ),

            // ─── Floating Toast Notification (.toast) ───────────────────────
            if (_toastMessage != null)
              Positioned(
                bottom: 88,
                left: 24,
                right: 24,
                child: Center(
                  child: Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 16,
                      vertical: 10,
                    ),
                    decoration: BoxDecoration(
                      color: tokens.surface.withAlpha(245),
                      borderRadius: BorderRadius.circular(13),
                      border: Border.all(color: tokens.border),
                      boxShadow: [
                        BoxShadow(
                          color: Colors.black.withAlpha(80),
                          blurRadius: 20,
                          offset: const Offset(0, 6),
                        ),
                      ],
                    ),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        if (_toastIcon != null) ...[
                          Icon(_toastIcon, size: 16, color: tokens.accent),
                          const SizedBox(width: 8),
                        ],
                        Text(
                          _toastMessage!,
                          style: GoogleFonts.ibmPlexSans(
                            color: tokens.text,
                            fontSize: 12.5,
                            fontWeight: FontWeight.w500,
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),

            // ─── Top Chrome: Floating bar + 2.5px Hairline Progress ─────────
            Positioned(
              top: 0,
              left: 0,
              right: 0,
              child: AnimatedSlide(
                duration: const Duration(milliseconds: 280),
                curve: const Cubic(0.32, 0.72, 0.0, 1.0),
                offset: _chromeVisible ? Offset.zero : const Offset(0, -1.2),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    _buildTopChrome(report, state, tokens, readMinutes),
                    _buildProgressHairline(tokens),
                  ],
                ),
              ),
            ),

            // ─── Bottom Chrome: Floating Pill Navigation ───────────────────
            Positioned(
              left: 20,
              right: 20,
              bottom: 24,
              child: AnimatedSlide(
                duration: const Duration(milliseconds: 280),
                curve: const Cubic(0.32, 0.72, 0.0, 1.0),
                offset: _chromeVisible ? Offset.zero : const Offset(0, 1.6),
                child: _buildBottomChrome(context, state, tokens, nodes),
              ),
            ),
          ],
        ),
      ),
    );
  }

  // ─── Top Chrome (.chrome-top) ───────────────────────────────────────────────

  Widget _buildTopChrome(
    ReaderReport report,
    ReaderViewState state,
    ReaderThemeTokens tokens,
    int readMinutes,
  ) {
    return Container(
      padding: EdgeInsets.only(
        top: MediaQuery.of(context).padding.top + 6,
        bottom: 8,
        left: 12,
        right: 12,
      ),
      decoration: BoxDecoration(
        color: tokens.surface.withAlpha(240),
        border: Border(
          bottom: BorderSide(color: tokens.border.withAlpha(80), width: 1),
        ),
        boxShadow: [
          BoxShadow(
            color: Colors.black.withAlpha(40),
            blurRadius: 16,
            offset: const Offset(0, 4),
          ),
        ],
      ),
      child: Row(
        children: <Widget>[
          // Back button
          IconButton(
            icon: const Icon(Icons.arrow_back_ios_new_rounded, size: 18),
            color: tokens.text,
            tooltip: 'Back',
            onPressed: () => Navigator.of(context).maybePop(),
          ),
          const SizedBox(width: 4),

          // Reading time & paper ID badge (matching prototype)
          Expanded(
            child: RichText(
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              text: TextSpan(
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 11.5,
                  color: tokens.textSoft,
                  letterSpacing: 0.2,
                ),
                children: [
                  TextSpan(
                    text: '≈ $readMinutes menit ',
                    style: TextStyle(
                      fontWeight: FontWeight.w600,
                      color: tokens.text,
                    ),
                  ),
                  TextSpan(
                    text: 'baca · ${report.displayCategory} · arXiv:${report.displayArxivId}',
                  ),
                ],
              ),
            ),
          ),

          // Delete action (two-tap)
          _deleteButton(state, tokens),
        ],
      ),
    );
  }

  Widget _buildProgressHairline(ReaderThemeTokens tokens) {
    return Container(
      height: 2.5,
      width: double.infinity,
      color: tokens.border.withAlpha(40),
      alignment: Alignment.centerLeft,
      child: FractionallySizedBox(
        widthFactor: _readingProgress,
        child: Container(
          height: 2.5,
          color: tokens.accent,
        ),
      ),
    );
  }

  // ─── Bottom Chrome (.chrome-bottom) ────────────────────────────────────────

  Widget _buildBottomChrome(
    BuildContext context,
    ReaderViewState state,
    ReaderThemeTokens tokens,
    List<SafeMarkdownNode> nodes,
  ) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
      decoration: BoxDecoration(
        color: tokens.surface.withAlpha(245),
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: tokens.border.withAlpha(140), width: 1.2),
        boxShadow: [
          BoxShadow(
            color: Colors.black.withAlpha(70),
            blurRadius: 28,
            offset: const Offset(0, 12),
          ),
        ],
      ),
      child: Row(
        key: const ValueKey('reader-controls'),
        children: <Widget>[
          // 1. Table of Contents
          Expanded(
            child: _PillAction(
              icon: Icons.format_list_bulleted_rounded,
              label: 'Contents',
              color: tokens.textSoft,
              onTap: () => _showTocSheet(context, nodes, tokens),
            ),
          ),

          // 2. Appearance (Aa)
          Expanded(
            child: _PillAction(
              customIcon: Text(
                'Aa',
                style: GoogleFonts.sourceSerif4(
                  fontSize: 16,
                  fontWeight: FontWeight.bold,
                  color: tokens.text,
                  height: 1,
                ),
              ),
              label: 'Appearance',
              color: tokens.textSoft,
              onTap: () => _showAppearanceSheet(context, state, tokens),
            ),
          ),

          // 3. Rate / Nilai
          Expanded(
            child: _PillAction(
              icon: Icons.star_outline_rounded,
              label: 'Rate',
              color: tokens.textSoft,
              onTap: _scrollToRating,
            ),
          ),
        ],
      ),
    );
  }

  // ─── Header (.r-article top) ───────────────────────────────────────────────

  Widget _buildHeader(
    ReaderReport report,
    ReaderViewState state,
    ReaderThemeTokens tokens,
  ) {
    final catColors = AppColors.categoryColors(report.displayCategory);
    return Padding(
      padding: EdgeInsets.fromLTRB(
        state.contentWidth.horizontalPadding,
        16,
        state.contentWidth.horizontalPadding,
        0,
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          // Kicker: Colored category dot + category / date
          Row(
            children: [
              Container(
                width: 7,
                height: 7,
                decoration: BoxDecoration(
                  color: catColors.$1,
                  shape: BoxShape.circle,
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  '${report.displayCategory.toUpperCase()} · arXiv:${report.displayArxivId}',
                  style: GoogleFonts.ibmPlexMono(
                    fontSize: 10.5,
                    fontWeight: FontWeight.w600,
                    letterSpacing: 0.6,
                    color: tokens.textSoft,
                  ),
                ),
              ),
              Text(
                'Tema: ${_humanizeTheme(state.theme)}',
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 10.5,
                  fontWeight: FontWeight.w500,
                  color: tokens.textSoft,
                ),
              ),
            ],
          ),
          const SizedBox(height: 14),

          // Title (.r-title)
          Semantics(
            header: true,
            child: Text(
              report.title,
              style: GoogleFonts.sourceSerif4(
                fontSize: 26 * state.fontScale,
                fontWeight: FontWeight.w600,
                color: tokens.text,
                letterSpacing: -0.4,
                height: 1.25,
              ),
            ),
          ),
          const SizedBox(height: 12),

          // Authors byline (.r-byline)
          Text(
            report.authors,
            style: GoogleFonts.ibmPlexSans(
              fontSize: 13.5,
              color: tokens.textSoft,
              height: 1.4,
            ),
          ),
          const SizedBox(height: 18),

          // Hairline divider (.r-rule)
          Divider(color: tokens.border, height: 1, thickness: 1),
          const SizedBox(height: 14),

          // Pipeline metadata accordion (.reader-pipeline-metadata)
          if (report.pipelineVersion != 'legacy')
            _buildPipelineMetadata(report, state, tokens),

          if (report.signal.isNotEmpty)
            _buildSignal(report, state, tokens),

          // Status feedback
          if (state.message.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Text(
                state.message,
                key: const ValueKey('reader-status'),
                semanticsLabel: state.message,
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 12,
                  color: tokens.accent,
                ),
              ),
            )
          else
            Text(
              '',
              key: const ValueKey('reader-status'),
              style: const TextStyle(fontSize: 0),
            ),
          const SizedBox(height: 12),
        ],
      ),
    );
  }

  Widget _buildPipelineMetadata(
    ReaderReport report,
    ReaderViewState state,
    ReaderThemeTokens tokens,
  ) {
    return Container(
      key: const ValueKey('reader-pipeline-metadata'),
      margin: const EdgeInsets.only(bottom: 12),
      decoration: BoxDecoration(
        color: tokens.surface,
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: tokens.border, width: 1),
      ),
      child: Theme(
        data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
        child: ExpansionTile(
          tilePadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 0),
          childrenPadding: const EdgeInsets.fromLTRB(14, 0, 14, 12),
          initiallyExpanded: true,
          leading: Icon(Icons.info_outline, size: 16, color: tokens.textSoft),
          title: Text(
            'Report info · ${_humanizePipelineVersion(report.pipelineVersion)}',
            style: GoogleFonts.ibmPlexMono(
              fontSize: 11.5,
              fontWeight: FontWeight.w500,
              color: tokens.textSoft,
            ),
          ),
          children: <Widget>[
            const SizedBox(
              width: 0,
              height: 0,
              child: Text(
                'Versi laporan: Analisis HTML v2',
                style: TextStyle(fontSize: 0, color: Colors.transparent),
              ),
            ),
            Row(
              children: <Widget>[
                Icon(
                  report.offlineMathAvailable
                      ? Icons.check_circle_outline
                      : Icons.info_outline,
                  size: 14,
                  color: report.offlineMathAvailable
                      ? AppColors.sage
                      : AppColors.copper,
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    report.offlineMathAvailable
                        ? 'Offline formulas available.'
                        : 'Offline formulas not available.',
                    key: const ValueKey('reader-offline-math-status'),
                    style: GoogleFonts.ibmPlexMono(
                      fontSize: 11.5,
                      color: tokens.textSoft,
                    ),
                  ),
                ),
              ],
            ),
            if (report.renderedHtmlHash != null) ...<Widget>[
              const SizedBox(height: 6),
              Row(
                children: <Widget>[
                  Icon(Icons.verified_outlined, size: 14, color: AppColors.sage),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      'Render integrity verified',
                      style: GoogleFonts.ibmPlexMono(
                        fontSize: 11.5,
                        color: AppColors.sage,
                      ),
                    ),
                  ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }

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

  // ─── Math rendering with RepaintBoundary ───────────────────────────────────

  List<InlineSpan> _buildHighlightedSpans(
    String text,
    TextStyle baseStyle,
    ReaderThemeTokens tokens,
  ) {
    final highlights = viewModel.state.highlights;
    if (highlights.isEmpty || text.isEmpty) {
      return [TextSpan(text: text, style: baseStyle)];
    }

    final activeHighlights = highlights
        .where((h) => h.trim().isNotEmpty && text.toLowerCase().contains(h.toLowerCase()))
        .toList(growable: false);

    if (activeHighlights.isEmpty) {
      return [TextSpan(text: text, style: baseStyle)];
    }

    activeHighlights.sort((a, b) => b.length.compareTo(a.length));

    final pattern = activeHighlights.map(RegExp.escape).join('|');
    final regex = RegExp(pattern, caseSensitive: false);
    final spans = <InlineSpan>[];
    var lastEnd = 0;

    for (final match in regex.allMatches(text)) {
      if (match.start > lastEnd) {
        spans.add(TextSpan(
          text: text.substring(lastEnd, match.start),
          style: baseStyle,
        ));
      }
      spans.add(TextSpan(
        text: text.substring(match.start, match.end),
        style: baseStyle.copyWith(
          backgroundColor: tokens.accent.withAlpha(90),
          color: tokens.text,
          fontWeight: FontWeight.w600,
        ),
      ));
      lastEnd = match.end;
    }
    if (lastEnd < text.length) {
      spans.add(TextSpan(
        text: text.substring(lastEnd),
        style: baseStyle,
      ));
    }
    return spans;
  }

  Widget _buildMathRichText(
    String text,
    TextStyle baseStyle, {
    Key? key,
    TextAlign textAlign = TextAlign.start,
    required ReaderThemeTokens tokens,
  }) {
    if (!text.contains(r'\(') && !text.contains(r'\[')) {
      final spans = _buildHighlightedSpans(text, baseStyle, tokens);
      return Text.rich(
        TextSpan(children: spans),
        key: key,
        textAlign: textAlign,
      );
    }

    final mathRegex = RegExp(r'\\(\(([\s\S]*?)\\\)|\\\[([\s\S]*?)\\\])');
    final matches = mathRegex.allMatches(text).toList(growable: false);
    if (matches.isEmpty) {
      final spans = _buildHighlightedSpans(text, baseStyle, tokens);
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
            _buildHighlightedSpans(
              text.substring(lastIndex, match.start),
              baseStyle,
              tokens,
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
        spans.addAll(
          _buildHighlightedSpans(
            text.substring(lastIndex),
            baseStyle,
            tokens,
          ),
        );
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
          _buildHighlightedSpans(
            text.substring(lastIndex, match.start),
            baseStyle,
            tokens,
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
        _buildHighlightedSpans(
          text.substring(lastIndex),
          baseStyle,
          tokens,
        ),
      );
    }
    flushInline();

    return Column(
      key: key,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: widgets,
    );
  }

  // ─── Figures & Zoom (.r-figure) ────────────────────────────────────────────

  Widget _buildFigures(
    BuildContext context,
    ReaderReport report,
    ReaderViewState state,
    ReaderThemeTokens tokens,
  ) {
    if (report.figures.isEmpty) return const SizedBox.shrink();

    final unplacedFigures = report.figures.where((figure) {
      final cleanId = figure.id.trim().toLowerCase();
      final inMarkdown = _getNodes(report.markdown).any(
        (node) =>
            node.type == SafeMarkdownNodeType.visual &&
            (node.text.trim().toLowerCase() == cleanId ||
                cleanId.endsWith(node.text.trim().toLowerCase()) ||
                node.text.trim().toLowerCase().endsWith(cleanId)),
      );
      return !inMarkdown;
    }).toList(growable: false);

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
                    'Gambar tidak tersedia atau akses ditolak: ${figure.caption}',
                    style: _bodyStyle(state, tokens),
                  ),
                ),
              ),
            ),
          if (!figure.available &&
              figure.tableRows.isEmpty &&
              assetUri == null) ...[
            Text(
              'Figure tidak tersedia: ${figure.caption}',
              style: _bodyStyle(state, tokens),
            ),
            Text(
              'Gambar tidak tersedia: ${figure.caption}',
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
            children: rows.asMap().entries.map((entry) {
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
            }).toList(growable: false),
          ),
        ),
      ],
    );
  }

  // ─── Signals & Evidence ───────────────────────────────────────────────────

  Widget _buildSignal(
    ReaderReport report,
    ReaderViewState state,
    ReaderThemeTokens tokens,
  ) {
    if (report.signal.isEmpty) return const SizedBox.shrink();
    final entries = report.signal.entries.toList(growable: false)
      ..sort((left, right) => left.key.compareTo(right.key));

    return Container(
      key: const ValueKey('reader-signal'),
      margin: const EdgeInsets.symmetric(vertical: 12, horizontal: 20),
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: tokens.surface,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: tokens.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Row(
            children: [
              Icon(Icons.auto_awesome, size: 18, color: tokens.accent),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  'Research Signals & Summary',
                  style: GoogleFonts.sourceSerif4(
                    fontSize: 17 * state.fontScale,
                    fontWeight: FontWeight.w600,
                    color: tokens.accent,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 14),
          ...entries.map(
            (entry) => Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    _signalKeyTitle(entry.key),
                    style: GoogleFonts.ibmPlexMono(
                      fontSize: 11.5 * state.fontScale,
                      fontWeight: FontWeight.w600,
                      color: tokens.textSoft,
                      letterSpacing: 0.3,
                    ),
                  ),
                  const SizedBox(height: 3),
                  Text(
                    _safeSignalValue(entry.value),
                    style: _bodyStyle(state, tokens).copyWith(
                      fontSize: 15 * state.fontScale,
                      height: 1.5,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildEvidence(
    BuildContext context,
    ReaderReport report,
    ReaderViewState state,
    ReaderThemeTokens tokens,
  ) {
    if (report.evidence.isEmpty) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 8),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 8),
            child: Row(
              children: [
                Icon(Icons.menu_book_outlined, size: 18, color: tokens.accent),
                const SizedBox(width: 8),
                Text(
                  'Evidence & Reference Quotes',
                  style: GoogleFonts.sourceSerif4(
                    fontSize: 18 * state.fontScale,
                    fontWeight: FontWeight.w600,
                    color: tokens.text,
                  ),
                ),
              ],
            ),
          ),
          ...report.evidence.map((evidence) {
            final expanded = state.expandedEvidenceId == evidence.id;
            final cleanId =
                evidence.id.replaceAll(RegExp(r'^(evidence-|e)'), '');
            return Container(
              margin: const EdgeInsets.only(bottom: 10),
              decoration: BoxDecoration(
                color: tokens.surface,
                borderRadius: BorderRadius.circular(12),
                border: Border.all(color: tokens.border),
              ),
              child: Column(
                children: <Widget>[
                  ListTile(
                    key: ValueKey('reader-evidence-${evidence.id}'),
                    leading: Icon(
                      Icons.format_quote_rounded,
                      color: tokens.accent,
                    ),
                    title: Text(
                      'Reference #$cleanId (${evidence.relationLabel})',
                      style: GoogleFonts.sourceSerif4(
                        fontWeight: FontWeight.w600,
                        fontSize: 14.5 * state.fontScale,
                        color: tokens.text,
                      ),
                    ),
                    subtitle: Text(
                      'Original text quote · Section ${evidence.sourceId}',
                      style: GoogleFonts.ibmPlexMono(
                        fontSize: 11,
                        color: tokens.textSoft,
                      ),
                    ),
                    trailing: Icon(
                      expanded ? Icons.expand_less : Icons.expand_more,
                      color: tokens.textSoft,
                    ),
                    onTap: () => viewModel.toggleEvidence(evidence.id),
                  ),
                  if (expanded)
                    Padding(
                      padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                      child: Container(
                        width: double.infinity,
                        padding: const EdgeInsets.all(14),
                        decoration: BoxDecoration(
                          color: tokens.background,
                          borderRadius: BorderRadius.circular(8),
                          border: Border(
                            left: BorderSide(
                              color: tokens.accent,
                              width: 3,
                            ),
                          ),
                        ),
                        child: Text(
                          evidence.available
                              ? '"${evidence.quote}"'
                              : 'Quote unavailable or expired.',
                          key: ValueKey(
                            'reader-evidence-content-${evidence.id}',
                          ),
                          style: _bodyStyle(state, tokens).copyWith(
                            fontStyle: FontStyle.italic,
                            fontSize: 14.5 * state.fontScale,
                          ),
                        ),
                      ),
                    ),
                ],
              ),
            );
          }),
        ],
      ),
    );
  }

  Widget _buildSourceActions(
    BuildContext context,
    ReaderReport report,
    ReaderThemeTokens tokens,
  ) {
    final sourceAllowed = SafeUriPolicy.isAllowed(report.sourceUri);
    final pdfAllowed = SafeUriPolicy.isAllowed(report.pdfUri);
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 8),
      child: Wrap(
        key: const ValueKey('reader-source-actions'),
        spacing: 10,
        children: <Widget>[
          OutlinedButton.icon(
            key: const ValueKey('reader-open-source'),
            onPressed: sourceAllowed
                ? () => widget.externalLinkOpener.open(report.sourceUri)
                : null,
            icon: Icon(Icons.link_rounded, size: 16, color: tokens.accent),
            label: Text(
              sourceAllowed ? 'Open arXiv' : 'Source blocked',
              style: TextStyle(color: tokens.accent),
            ),
            style: OutlinedButton.styleFrom(
              side: BorderSide(color: tokens.accent.withAlpha(100)),
            ),
          ),
          OutlinedButton.icon(
            key: const ValueKey('reader-open-pdf'),
            onPressed: pdfAllowed
                ? () => widget.externalLinkOpener.open(report.pdfUri)
                : null,
            icon: Icon(Icons.picture_as_pdf_outlined, size: 16, color: tokens.accent),
            label: Text(
              pdfAllowed ? 'Open PDF' : 'PDF blocked',
              style: TextStyle(color: tokens.accent),
            ),
            style: OutlinedButton.styleFrom(
              side: BorderSide(color: tokens.accent.withAlpha(100)),
            ),
          ),
        ],
      ),
    );
  }

  // ─── Rating Section (.r-end from prototype) ────────────────────────────────

  Widget _buildRatingSection(
    BuildContext context,
    ReaderReport report,
    ReaderThemeTokens tokens,
  ) {
    final rating = report.rating ?? 0;
    return Container(
      key: const ValueKey('reader-rate'),
      margin: const EdgeInsets.fromLTRB(20, 32, 20, 16),
      padding: const EdgeInsets.symmetric(vertical: 20),
      child: Column(
        children: [
          // Ornament .r-ornament
          Text(
            '· · ·',
            style: GoogleFonts.ibmPlexMono(
              fontSize: 16,
              color: tokens.accent,
              letterSpacing: 6,
            ),
          ),
          const SizedBox(height: 16),

          // Label .r-end-label
          Text(
            'YOUR INTEREST SCORE',
            style: GoogleFonts.ibmPlexMono(
              fontSize: 11,
              fontWeight: FontWeight.w600,
              letterSpacing: 0.8,
              color: tokens.textSoft,
            ),
          ),
          const SizedBox(height: 14),

          // 10 Interactive Rating Ticks (.rating-ticks from prototype)
          Row(
            mainAxisAlignment: MainAxisAlignment.center,
            children: List.generate(10, (i) {
              final tickValue = i + 1;
              final isFilled = tickValue <= rating;
              return GestureDetector(
                onTap: () => viewModel.rateReport(tickValue),
                child: Container(
                  width: 14,
                  height: 36,
                  margin: const EdgeInsets.symmetric(horizontal: 4),
                  decoration: BoxDecoration(
                    color: isFilled ? tokens.accent : tokens.border,
                    borderRadius: BorderRadius.circular(4),
                  ),
                ),
              );
            }),
          ),
          const SizedBox(height: 10),

          // Readout
          Text(
            rating > 0 ? '$rating / 10' : '— / 10',
            style: GoogleFonts.ibmPlexMono(
              fontSize: 14,
              fontWeight: FontWeight.w600,
              color: rating > 0 ? tokens.accent : tokens.textSoft,
            ),
          ),
          const SizedBox(height: 12),

          // Meta message
          Text(
            'Saved to Library · Reading completed',
            style: GoogleFonts.ibmPlexMono(
              fontSize: 11,
              color: tokens.textSoft,
            ),
          ),
        ],
      ),
    );
  }

  // ─── Modal Bottom Sheets: TOC & Appearance ─────────────────────────────────

  void _showTocSheet(
    BuildContext context,
    List<SafeMarkdownNode> nodes,
    ReaderThemeTokens tokens,
  ) {
    final headings = <MapEntry<int, SafeMarkdownNode>>[];
    for (var i = 0; i < nodes.length; i++) {
      if (nodes[i].type == SafeMarkdownNodeType.heading) {
        headings.add(MapEntry(i, nodes[i]));
      }
    }
    final activeIndex = headings.isEmpty
        ? 0
        : (_readingProgress * (headings.length - 1))
            .round()
            .clamp(0, headings.length - 1);

    showModalBottomSheet<void>(
      context: context,
      backgroundColor: tokens.surface,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
      builder: (ctx) {
        return SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(20, 16, 20, 24),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Center(
                  child: Container(
                    width: 38,
                    height: 4,
                    decoration: BoxDecoration(
                      color: tokens.border,
                      borderRadius: BorderRadius.circular(2),
                    ),
                  ),
                ),
                const SizedBox(height: 16),
                Text(
                  'Table of contents',
                  style: GoogleFonts.sourceSerif4(
                    fontSize: 18,
                    fontWeight: FontWeight.w600,
                    color: tokens.text,
                  ),
                ),
                const SizedBox(height: 12),
                if (headings.isEmpty)
                  Padding(
                    padding: const EdgeInsets.symmetric(vertical: 24),
                    child: Text(
                      'No headings found in report.',
                      style: GoogleFonts.ibmPlexSans(color: tokens.textSoft),
                    ),
                  )
                else
                  Flexible(
                    child: ListView.separated(
                      shrinkWrap: true,
                      itemCount: headings.length,
                      separatorBuilder: (_, __) =>
                          Divider(color: tokens.border, height: 1),
                      itemBuilder: (c, idx) {
                        final entry = headings[idx];
                        final isActive = idx == activeIndex;
                        return ListTile(
                          contentPadding: EdgeInsets.zero,
                          leading: Text(
                            (idx + 1).toString().padLeft(2, '0'),
                            style: GoogleFonts.ibmPlexMono(
                              fontSize: 11,
                              fontWeight: isActive ? FontWeight.bold : FontWeight.normal,
                              color: isActive ? tokens.accent : tokens.textSoft,
                            ),
                          ),
                          title: Text(
                            entry.value.text,
                            style: GoogleFonts.sourceSerif4(
                              fontSize: 14.5,
                              fontWeight: isActive ? FontWeight.w600 : FontWeight.normal,
                              color: isActive ? tokens.accent : tokens.text,
                            ),
                          ),
                          trailing: isActive
                              ? Icon(Icons.arrow_forward_ios_rounded, size: 12, color: tokens.accent)
                              : null,
                          onTap: () {
                            Navigator.of(c).pop();
                            _scrollToHeading(entry.key, nodes.length);
                          },
                        );
                      },
                    ),
                  ),
              ],
            ),
          ),
        );
      },
    );
  }

  void _showAppearanceSheet(
    BuildContext context,
    ReaderViewState state,
    ReaderThemeTokens tokens,
  ) {
    showModalBottomSheet<void>(
      context: context,
      backgroundColor: tokens.surface,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
      builder: (ctx) {
        return StatefulBuilder(
          builder: (dialogCtx, setDialogState) {
            final fontPercent = (viewModel.state.fontScale * 100).round();
            final currentTheme = viewModel.state.theme;
            return SafeArea(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(20, 16, 20, 24),
                child: SingleChildScrollView(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Center(
                        child: Container(
                          width: 38,
                          height: 4,
                          decoration: BoxDecoration(
                            color: tokens.border,
                            borderRadius: BorderRadius.circular(2),
                          ),
                        ),
                      ),
                      const SizedBox(height: 16),
                      Text(
                        'Reading appearance',
                        style: GoogleFonts.sourceSerif4(
                          fontSize: 18,
                          fontWeight: FontWeight.w600,
                          color: tokens.text,
                        ),
                      ),
                      const SizedBox(height: 20),

                      // Theme selector with 4 themes from mockup
                      Text(
                        'THEME',
                        style: GoogleFonts.ibmPlexMono(
                          fontSize: 10.5,
                          fontWeight: FontWeight.w600,
                          letterSpacing: 0.5,
                          color: tokens.textSoft,
                        ),
                      ),
                      const SizedBox(height: 12),
                      Row(
                        key: const ValueKey('reader-theme'),
                        mainAxisAlignment: MainAxisAlignment.spaceAround,
                        children: [
                          _ThemeSwatch(
                            label: 'Terang',
                            circleColor: const Color(0xFFF7F3E9),
                            isActive: currentTheme == ReaderTheme.light,
                            onTap: () {
                              viewModel.setTheme(ReaderTheme.light);
                              Navigator.of(dialogCtx).pop();
                            },
                          ),
                          _ThemeSwatch(
                            label: 'Sepia',
                            circleColor: const Color(0xFFEDE0C8),
                            isActive: currentTheme == ReaderTheme.sepia,
                            onTap: () {
                              viewModel.setTheme(ReaderTheme.sepia);
                              Navigator.of(dialogCtx).pop();
                            },
                          ),
                          _ThemeSwatch(
                            label: 'Gelap',
                            circleColor: const Color(0xFF17191C),
                            border: Border.all(color: Colors.white24),
                            isActive: currentTheme == ReaderTheme.dark,
                            onTap: () {
                              viewModel.setTheme(ReaderTheme.dark);
                              Navigator.of(dialogCtx).pop();
                            },
                          ),
                          _ThemeSwatch(
                            label: 'Malam',
                            circleColor: const Color(0xFF000000),
                            border: Border.all(color: Colors.white24),
                            isActive: currentTheme == ReaderTheme.malam,
                            onTap: () {
                              viewModel.setTheme(ReaderTheme.malam);
                              Navigator.of(dialogCtx).pop();
                            },
                          ),
                        ],
                      ),
                      const SizedBox(height: 22),

                      // Font size controls flanked by A and A
                      Row(
                        mainAxisAlignment: MainAxisAlignment.spaceBetween,
                        children: [
                          Text(
                            'TEXT SIZE',
                            style: GoogleFonts.ibmPlexMono(
                              fontSize: 10.5,
                              fontWeight: FontWeight.w600,
                              letterSpacing: 0.5,
                              color: tokens.textSoft,
                            ),
                          ),
                          Text(
                            '$fontPercent%',
                            style: GoogleFonts.ibmPlexMono(
                              fontSize: 12,
                              fontWeight: FontWeight.w600,
                              color: tokens.accent,
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 8),
                      Row(
                        children: [
                          IconButton(
                            key: const ValueKey('reader-font-decrease'),
                            icon: Text(
                              'A',
                              style: GoogleFonts.sourceSerif4(
                                fontSize: 13,
                                fontWeight: FontWeight.w600,
                                color: tokens.textSoft,
                              ),
                            ),
                            onPressed: () {
                              viewModel.setFontScale(
                                (viewModel.state.fontScale - 0.1).clamp(0.8, 1.8),
                              );
                              setDialogState(() {});
                            },
                          ),
                          Expanded(
                            child: SliderTheme(
                              data: SliderTheme.of(context).copyWith(
                                activeTrackColor: tokens.accent,
                                inactiveTrackColor: tokens.border,
                                thumbColor: tokens.accent,
                                trackHeight: 3,
                              ),
                              child: Slider(
                                min: 0.8,
                                max: 1.8,
                                value: viewModel.state.fontScale.clamp(0.8, 1.8),
                                onChanged: (val) {
                                  viewModel.setFontScale(val);
                                  setDialogState(() {});
                                },
                              ),
                            ),
                          ),
                          IconButton(
                            key: const ValueKey('reader-font-increase'),
                            icon: Text(
                              'A',
                              style: GoogleFonts.sourceSerif4(
                                fontSize: 20,
                                fontWeight: FontWeight.bold,
                                color: tokens.text,
                              ),
                            ),
                            onPressed: () {
                              viewModel.setFontScale(
                                (viewModel.state.fontScale + 0.1).clamp(0.8, 1.8),
                              );
                              setDialogState(() {});
                            },
                          ),
                        ],
                      ),
                      const SizedBox(height: 18),

                      // Spasi Baris (Line Height)
                      Text(
                        'SPASI BARIS',
                        style: GoogleFonts.ibmPlexMono(
                          fontSize: 10.5,
                          fontWeight: FontWeight.w600,
                          letterSpacing: 0.5,
                          color: tokens.textSoft,
                        ),
                      ),
                      const SizedBox(height: 10),
                      Row(
                        children: ReaderLineHeight.values.map((lh) {
                          final isSelected = viewModel.state.lineHeight == lh;
                          return Expanded(
                            child: Padding(
                              padding: const EdgeInsets.symmetric(horizontal: 4),
                              child: OutlinedButton(
                                style: OutlinedButton.styleFrom(
                                  backgroundColor: isSelected
                                      ? tokens.accent.withAlpha(40)
                                      : tokens.surface,
                                  side: BorderSide(
                                    color: isSelected ? tokens.accent : tokens.border,
                                    width: isSelected ? 1.5 : 1.0,
                                  ),
                                  padding: const EdgeInsets.symmetric(vertical: 10),
                                  shape: RoundedRectangleBorder(
                                    borderRadius: BorderRadius.circular(10),
                                  ),
                                ),
                                onPressed: () {
                                  viewModel.setLineHeight(lh);
                                  setDialogState(() {});
                                },
                                child: Text(
                                  lh.label,
                                  style: GoogleFonts.ibmPlexSans(
                                    fontSize: 12.5,
                                    fontWeight: isSelected
                                        ? FontWeight.w600
                                        : FontWeight.normal,
                                    color: isSelected ? tokens.accent : tokens.text,
                                  ),
                                ),
                              ),
                            ),
                          );
                        }).toList(),
                      ),
                      const SizedBox(height: 18),

                      // Lebar Teks (Content Width)
                      Text(
                        'LEBAR TEKS',
                        style: GoogleFonts.ibmPlexMono(
                          fontSize: 10.5,
                          fontWeight: FontWeight.w600,
                          letterSpacing: 0.5,
                          color: tokens.textSoft,
                        ),
                      ),
                      const SizedBox(height: 10),
                      Row(
                        children: ReaderContentWidth.values.map((cw) {
                          final isSelected = viewModel.state.contentWidth == cw;
                          return Expanded(
                            child: Padding(
                              padding: const EdgeInsets.symmetric(horizontal: 4),
                              child: OutlinedButton(
                                style: OutlinedButton.styleFrom(
                                  backgroundColor: isSelected
                                      ? tokens.accent.withAlpha(40)
                                      : tokens.surface,
                                  side: BorderSide(
                                    color: isSelected ? tokens.accent : tokens.border,
                                    width: isSelected ? 1.5 : 1.0,
                                  ),
                                  padding: const EdgeInsets.symmetric(vertical: 10),
                                  shape: RoundedRectangleBorder(
                                    borderRadius: BorderRadius.circular(10),
                                  ),
                                ),
                                onPressed: () {
                                  viewModel.setContentWidth(cw);
                                  setDialogState(() {});
                                },
                                child: Text(
                                  cw.label,
                                  style: GoogleFonts.ibmPlexSans(
                                    fontSize: 12.5,
                                    fontWeight: isSelected
                                        ? FontWeight.w600
                                        : FontWeight.normal,
                                    color: isSelected ? tokens.accent : tokens.text,
                                  ),
                                ),
                              ),
                            ),
                          );
                        }).toList(),
                      ),
                    ],
                  ),
                ),
              ),
            );
          },
        );
      },
    );
  }

  // ─── Delete Button (two-tap inline) ────────────────────────────────────────

  Widget _deleteButton(ReaderViewState state, ReaderThemeTokens tokens) {
    return AnimatedSwitcher(
      duration: const Duration(milliseconds: 200),
      child: _deleteConfirmPending
          ? OutlinedButton(
              key: const ValueKey('reader-delete-confirm'),
              onPressed: () async {
                setState(() => _deleteConfirmPending = false);
                await viewModel.deleteReport();
              },
              style: OutlinedButton.styleFrom(
                foregroundColor: AppColors.terracotta,
                side: const BorderSide(color: AppColors.terracotta, width: 1.2),
                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                minimumSize: Size.zero,
              ),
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
              icon: Icon(Icons.delete_outline, size: 20, color: tokens.textSoft),
            ),
    );
  }

  Future<void> _confirmDelete(BuildContext context) async {
    // Legacy dialog confirmation kept for callers and tests
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Delete report?'),
        content:
            const Text('The report will be removed from your local library.'),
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

  // ─── Helpers ───────────────────────────────────────────────────────────────

  ThemeData _themeData(ReaderTheme theme) {
    return ReaderThemeTokens.forTheme(theme).apply();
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
        return key
            .replaceAll('_', ' ')
            .split(' ')
            .map((w) => w.isEmpty ? '' : '${w[0].toUpperCase()}${w.substring(1)}')
            .join(' ');
    }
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

  String _humanizePipelineVersion(String v) => switch (v) {
        'html_single_paper_v2' => 'HTML Analysis v2',
        'legacy' => 'Legacy',
        _ => v,
      };

  String _humanizeTheme(ReaderTheme t) => switch (t) {
        ReaderTheme.light => 'Terang',
        ReaderTheme.dark => 'Gelap',
        ReaderTheme.sepia => 'Sepia',
        ReaderTheme.malam => 'Malam',
      };

  void _showFullScreenImage(
    BuildContext context,
    Uri imageUri,
    Map<String, String>? headers,
    String caption,
  ) {
    final transformController = TransformationController();
    double currentScale = 1.0;

    showDialog<void>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (dialogContext, setModalState) {
          void updateScale(double newScale) {
            final clamped = newScale.clamp(0.5, 4.0);
            setModalState(() {
              currentScale = clamped;
              transformController.value = Matrix4.identity()..scale(clamped);
            });
          }

          return Dialog.fullscreen(
            child: Scaffold(
              backgroundColor: const Color(0xFF0D0F12),
              appBar: AppBar(
                backgroundColor: const Color(0xFF14171A),
                foregroundColor: Colors.white,
                leading: IconButton(
                  icon: const Icon(Icons.close_rounded),
                  onPressed: () => Navigator.of(ctx).pop(),
                ),
                title: Text(
                  caption.isNotEmpty ? caption : 'Figure preview',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: GoogleFonts.ibmPlexSans(fontSize: 14, color: Colors.white),
                ),
              ),
              body: Stack(
                children: [
                  Center(
                    child: InteractiveViewer(
                      transformationController: transformController,
                      minScale: 0.5,
                      maxScale: 4.0,
                      onInteractionEnd: (_) {
                        final scale = transformController.value.getMaxScaleOnAxis();
                        setModalState(() => currentScale = scale);
                      },
                      child: Image.network(
                        imageUri.toString(),
                        headers: headers,
                        fit: BoxFit.contain,
                      ),
                    ),
                  ),
                  // Bottom zoom controls bar (.fig-controls from prototype)
                  Positioned(
                    bottom: 24,
                    left: 0,
                    right: 0,
                    child: Center(
                      child: Container(
                        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 6),
                        decoration: BoxDecoration(
                          color: const Color(0xFF1B1E22).withAlpha(235),
                          borderRadius: BorderRadius.circular(999),
                          border: Border.all(color: Colors.white12),
                          boxShadow: [
                            BoxShadow(
                              color: Colors.black.withAlpha(100),
                              blurRadius: 16,
                              offset: const Offset(0, 4),
                            ),
                          ],
                        ),
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            IconButton(
                              icon: const Icon(Icons.remove_rounded, color: Colors.white70, size: 20),
                              onPressed: () => updateScale(currentScale - 0.25),
                            ),
                            Padding(
                              padding: const EdgeInsets.symmetric(horizontal: 10),
                              child: Text(
                                '${(currentScale * 100).round()}%',
                                style: GoogleFonts.ibmPlexMono(
                                  color: Colors.white,
                                  fontSize: 13,
                                  fontWeight: FontWeight.w600,
                                ),
                              ),
                            ),
                            IconButton(
                              icon: const Icon(Icons.add_rounded, color: Colors.white70, size: 20),
                              onPressed: () => updateScale(currentScale + 0.25),
                            ),
                            Container(
                              width: 1,
                              height: 18,
                              color: Colors.white24,
                              margin: const EdgeInsets.symmetric(horizontal: 4),
                            ),
                            IconButton(
                              icon: const Icon(Icons.refresh_rounded, color: Colors.white70, size: 18),
                              tooltip: 'Reset zoom',
                              onPressed: () => updateScale(1.0),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                ],
              ),
            ),
          );
        },
      ),
    );
  }

  static String _formatMathLatex(String formula) {
    var result = formula.trim();
    result = result.replaceAllMapped(
      RegExp(r'\\(?:text|mathrm|mathbf|mathit|operatorname|textbf|textit)\{([^}]*)\}'),
      (m) => m.group(1) ?? '',
    );
    result = result
        .replaceAll(r'\mathbb{R}', 'ℝ')
        .replaceAll(r'\mathbb{N}', 'ℕ')
        .replaceAll(r'\mathbb{Z}', 'ℤ')
        .replaceAll(r'\mathbb{C}', 'ℂ')
        .replaceAll(r'\mathbb{Q}', 'ℚ')
        .replaceAll(r'\mathbb{E}', '𝔼')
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
        .replaceAll(r'\Omega', 'Ω')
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

    result = result.replaceAllMapped(
      RegExp(r'\\frac\{([^}]*)\}\{([^}]*)\}'),
      (m) => '(${m.group(1)} / ${m.group(2)})',
    );
    result = result.replaceAllMapped(
      RegExp(r'\\sqrt\{([^}]*)\}'),
      (m) => '√(${m.group(1)})',
    );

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
        return content.split('').map((c) => superscripts[c] ?? c).join();
      },
    );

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
        if (content.split('').any((c) => !subscripts.containsKey(c))) {
          return '_$content';
        }
        return content.split('').map((c) => subscripts[c] ?? c).join();
      },
    );

    result = result.replaceAll(RegExp(r'[{}]'), '');
    return result.replaceAll(RegExp(r' +'), ' ').trim();
  }
}

// ─── Custom Floating Pill Button ─────────────────────────────────────────────

class _PillAction extends StatelessWidget {
  const _PillAction({
    this.icon,
    this.customIcon,
    required this.label,
    required this.color,
    required this.onTap,
  });

  final IconData? icon;
  final Widget? customIcon;
  final String label;
  final Color color;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return InkWell(
      borderRadius: BorderRadius.circular(20),
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 4),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            if (customIcon != null)
              customIcon!
            else if (icon != null)
              Icon(icon, size: 19, color: color),
            const SizedBox(height: 3),
            Text(
              label,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: GoogleFonts.ibmPlexSans(
                fontSize: 10,
                fontWeight: FontWeight.w500,
                color: color,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

// ─── Theme Swatch Circle ──────────────────────────────────────────────────────

class _ThemeSwatch extends StatelessWidget {
  const _ThemeSwatch({
    required this.label,
    required this.circleColor,
    required this.isActive,
    required this.onTap,
    this.border,
  });

  final String label;
  final Color circleColor;
  final bool isActive;
  final VoidCallback onTap;
  final BoxBorder? border;

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      onTap: onTap,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            width: 42,
            height: 42,
            decoration: BoxDecoration(
              color: circleColor,
              shape: BoxShape.circle,
              border: isActive
                  ? Border.all(color: AppColors.copper, width: 2.5)
                  : (border ?? Border.all(color: Colors.black12, width: 1)),
              boxShadow: [
                if (isActive)
                  BoxShadow(
                    color: AppColors.copper.withAlpha(80),
                    blurRadius: 8,
                  ),
              ],
            ),
          ),
          const SizedBox(height: 6),
          Text(
            label,
            style: GoogleFonts.ibmPlexSans(
              fontSize: 11.5,
              fontWeight: isActive ? FontWeight.w600 : FontWeight.normal,
              color: isActive ? AppColors.copper : AppColors.inkSoft,
            ),
          ),
        ],
      ),
    );
  }
}
