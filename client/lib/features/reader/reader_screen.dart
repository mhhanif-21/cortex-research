// Purpose: merender pembaca laporan sesuai prototipe cortex-reader-premium.html.
// Virtualisasi via CustomScrollView dan RepaintBoundary, tipografi Source Serif 4, progres baca halus, chrome mengambang auto-sembunyi, penilaian 10 tingkat, sheet Daftar Isi dan Tampilan; hanya tautan yang diizinkan menerima aksi dan Markdown tidak pernah ditafsirkan sebagai HTML.

import '../../core/api/request_ids.dart';
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_math_fork/flutter_math.dart';
import 'package:google_fonts/google_fonts.dart';

import '../../core/theme/app_theme.dart';
import '../../core/navigation/app_routes.dart';
import '../report_pipeline/report_pipeline_api.dart';
import 'reader_models.dart';
import 'reader_asset_image.dart';
import '../../core/api/reader_asset_loader.dart';
import 'reader_preferences.dart';
import 'reader_screen_formats.dart';
import 'reader_view_model.dart';
import '../format_studio/studio_repository.dart';
import '../report_formats/report_format_reference.dart';
import '../report_formats/format_catalog_dialog.dart';
import 'safe_markdown.dart';
import 'reader_inline_content.dart';

part 'reader_screen_core_actions.dart';
part 'reader_screen_chrome.dart';
part 'reader_screen_menu.dart';
part 'reader_screen_rating.dart';
part 'reader_screen_states.dart';
part 'reader_screen_nodes.dart';
part 'reader_screen_math.dart';
part 'reader_screen_figures.dart';
part 'reader_screen_evidence.dart';
part 'reader_screen_sheets.dart';
part 'reader_screen_blocks.dart';
part 'reader_screen_tables.dart';
part 'reader_screen_helpers.dart';
part 'reader_screen_widgets.dart';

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
    this.reportFormatsApi,
    this.previewMode = false,
    this.formatRepository,
    this.onGenerateReferenceRequested,
    this.onCreateFormat,
    this.reportMetadataFactory,
    this.onGenerateFormatRequested,
  });

  final ReaderViewModel viewModel;
  final bool previewMode;
  final StudioRepository? formatRepository;
  final Future<void> Function(String, ResolvedFormatReference)?
  onGenerateReferenceRequested;
  final Future<void> Function()? onCreateFormat;
  final ExternalLinkOpener externalLinkOpener;
  final ReportFormatsApi? reportFormatsApi;
  final ReportRequestMetadataFactory? reportMetadataFactory;
  final void Function(String paperId, String pipelineVersion)?
  onGenerateFormatRequested;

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
  final Map<int, GlobalKey> _headingKeys = <int, GlobalKey>{};
  final Map<int, double> _headingOffsets = <int, double>{};
  bool _deleteConfirmPending = false;
  int? _ratingDraft;

  String? _toastMessage;
  IconData? _toastIcon;
  Timer? _toastTimer;

  ReaderThemeTokens _tokens(ReaderTheme theme) =>
      ReaderThemeTokens.forTheme(theme);

  /// Menerapkan pilihan font hanya pada teks konten laporan.
  TextStyle _applyReaderFont(TextStyle style, ReaderViewState state) {
    final family = switch (state.fontFamily) {
      'Serif' => 'serif',
      'Sans Serif' => 'sans-serif',
      _ => null,
    };
    return family == null ? style : style.copyWith(fontFamily: family);
  }

  void _applyStateMutation(VoidCallback mutate) {
    setState(mutate);
  }

  int _estimateReadingTimeMinutes(String text) {
    final words = text.trim().split(RegExp(r'\s+')).length;
    return (words / 200).ceil().clamp(1, 120);
  }

  /// Membuka daftar format tersimpan dan jalur pembuatan format tambahan.
  Future<void> _openFormats(
    ReaderReport report, {
    bool generateOnly = false,
  }) async {
    final api = widget.reportFormatsApi;
    final metadataFactory = widget.reportMetadataFactory;
    if (api == null || metadataFactory == null || report.paperId.isEmpty) {
      return;
    }
    if (generateOnly &&
        widget.formatRepository != null &&
        widget.onGenerateReferenceRequested != null) {
      final formats = await api.listFormatsForPaper(
        paperId: report.paperId,
        metadata: metadataFactory(),
      );
      if (!mounted) return;
      if (!formats.isSuccess) {
        _showToast('Formats could not be loaded.');
        return;
      }
      final excluded = {
        for (final item in formats.value!.items)
          FormatIdentity(
            key: item.formatId ?? item.pipelineVersion,
            isCustom: item.formatId != null,
          ),
      };
      ReportFormatOption? chosen;
      await showFormatCatalogDialog(
        context,
        title: 'Generate another format',
        confirmLabel: 'Generate',
        load: widget.formatRepository!.catalog,
        excluded: excluded,
        onCreate: widget.onCreateFormat,
        onSave: (option) async {
          chosen = option;
        },
      );
      if (mounted && chosen != null) {
        await widget.onGenerateReferenceRequested!(
          report.paperId,
          chosen!.reference,
        );
      }
      return;
    }
    final tokens = ReaderThemeTokens.forTheme(
      ReaderPreferences.normalizeTheme(viewModel.state.theme),
    );
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: tokens.surface,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
      builder: (context) => ReaderFormatsSheet(
        paperId: report.paperId,
        generateOnly: generateOnly,
        api: api,
        metadataFactory: metadataFactory,
        tokens: tokens,
        currentVersion: report.pipelineVersion,
        currentFormatId: report.formatId,
        onOpenReport: (format) => Navigator.of(
          this.context,
        ).pushNamed(AppRoutes.report(format.reportId)),
        onGenerateFormat: (version) =>
            widget.onGenerateFormatRequested?.call(report.paperId, version),
      ),
    );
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
    _captureHeadingOffsets();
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
    if (!mounted) return;
    setState(() {});
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _captureHeadingOffsets();
    });
  }

  /// Mengambil GlobalKey stabil per heading agar offset nyata dapat diukur.
  GlobalKey _headingKeyFor(int index) =>
      _headingKeys.putIfAbsent(index, () => GlobalKey());

  /// Mencatat offset konten tiap heading yang sudah dibangun oleh SliverList.
  void _captureHeadingOffsets() {
    if (!_scrollController.hasClients) return;
    final scrollOffset = _scrollController.offset;
    for (final entry in _headingKeys.entries) {
      final renderObject = entry.value.currentContext?.findRenderObject();
      if (renderObject is! RenderBox || !renderObject.hasSize) continue;
      final top = renderObject.localToGlobal(Offset.zero).dy;
      _headingOffsets[entry.key] = scrollOffset + top;
    }
  }

  @override
  Widget build(BuildContext context) {
    final state = viewModel.state;
    final tokens = _tokens(state.theme);

    if (state.syncState == ReaderSyncState.loading) {
      return _buildLoadingScreen(state, tokens);
    }

    if (state.syncState == ReaderSyncState.offline && state.report == null) {
      return _buildOfflineScreen(state, tokens);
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
            // Virtualized Scroll View with SelectionArea
            SelectionArea(
              contextMenuBuilder: (context, selectableRegionState) {
                return AdaptiveTextSelectionToolbar(
                  anchors: selectableRegionState.contextMenuAnchors,
                  children: [
                    TextButton.icon(
                      key: const ValueKey('reader-selection-copy'),
                      icon: Icon(
                        Icons.copy_rounded,
                        size: 15,
                        color: tokens.text,
                      ),
                      label: Text(
                        'Copy',
                        style: TextStyle(
                          color: tokens.text,
                          fontWeight: FontWeight.w600,
                          fontSize: 12.5,
                        ),
                      ),
                      onPressed: () {
                        for (final item
                            in selectableRegionState.contextMenuButtonItems) {
                          if (item.type == ContextMenuButtonType.copy) {
                            item.onPressed?.call();
                            break;
                          }
                        }
                        selectableRegionState.hideToolbar();
                        _showToast(
                          'Copied to clipboard',
                          icon: Icons.check_rounded,
                        );
                      },
                    ),
                  ],
                );
              },
              // CustomScrollView dengan SliverList mem-build node secara lazy
              // dan hanya menyimpan node yang terlihat sehingga virtualisasi aktif.
              child: CustomScrollView(
                key: const ValueKey('reader-scroll'),
                controller: _scrollController,
                physics: const AlwaysScrollableScrollPhysics(),
                slivers: <Widget>[
                  const SliverToBoxAdapter(child: SizedBox(height: 84)),
                  SliverToBoxAdapter(
                    child: _buildHeader(report, state, tokens, readMinutes),
                  ),
                  SliverToBoxAdapter(
                    child: Column(
                      children: _buildStateBanners(report, state, tokens),
                    ),
                  ),
                  SliverList(
                    delegate: SliverChildBuilderDelegate(
                      (context, index) => RepaintBoundary(
                        key: ValueKey('rb-$index'),
                        child: _buildNode(
                          context,
                          report,
                          index,
                          nodes[index],
                          state,
                          tokens,
                          nodes,
                        ),
                      ),
                      childCount: nodes.length,
                    ),
                  ),
                  SliverToBoxAdapter(
                    child: _buildFigures(context, report, state, tokens),
                  ),
                  SliverToBoxAdapter(
                    child: _buildEvidence(context, report, state, tokens),
                  ),
                  if (report.sourceUri.isNotEmpty || report.pdfUri.isNotEmpty)
                    SliverToBoxAdapter(
                      child: _buildSourceActions(context, report, tokens),
                    ),
                  if (!widget.previewMode)
                    SliverToBoxAdapter(
                      child: _buildRatingSection(context, report, tokens),
                    ),
                  const SliverToBoxAdapter(child: SizedBox(height: 120)),
                ],
              ),
            ),

            // Floating Toast Notification (.toast)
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
                          color: AppColors.overlay.withAlpha(80),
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

            // Top Chrome: Floating bar + 2.5px Hairline Progress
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

            // Bottom Chrome: Floating Pill Navigation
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
}
