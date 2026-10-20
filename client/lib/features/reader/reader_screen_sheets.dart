// Purpose: menampilkan daftar isi dan kontrol tampilan reader.
// Kontrol tampilan menggunakan preferensi durable yang dibagi dengan layar Settings.
part of 'reader_screen.dart';

extension _ReaderScreenSheets on _ReaderScreenState {
  /// Membuka sheet export PDF dengan konteks laporan nyata yang aktif.
  void _showExportSheet(BuildContext context, ReaderViewState state) {
    final port = widget.exportPort;
    final report = state.report;
    if (port == null || report == null) return;
    final reportContext = ExportReportContext(
      reportId: report.id,
      title: report.title,
      pipelineVersion: report.pipelineVersion,
      arxivId: report.displayArxivId,
      category: report.displayCategory,
      readMinutes: _estimateReadingTimeMinutes(report.markdown),
      highlightCount: state.highlights.length,
    );
    unawaited(showExportPdfSheet(context, port: port, report: reportContext));
  }

  void _showTocSheet(
    BuildContext context,
    List<SafeMarkdownNode> nodes,
    ReaderThemeTokens tokens,
    int totalMinutes,
  ) {
    final sections = _tocSections(nodes);
    final percent = (_readingProgress * 100).round().clamp(0, 100);
    final remaining = (totalMinutes * (1 - _readingProgress)).ceil().clamp(
      0,
      totalMinutes,
    );
    final activeIndex = _activeSectionIndex(sections);
    showModalBottomSheet<void>(
      context: context,
      backgroundColor: tokens.surface,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
      builder: (sheetContext) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(20, 16, 20, 24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(
                'Contents',
                style: GoogleFonts.sourceSerif4(
                  fontSize: 18,
                  fontWeight: FontWeight.w600,
                  color: tokens.text,
                ),
              ),
              const SizedBox(height: 4),
              Text(
                remaining == 0
                    ? '$percent% read · finished'
                    : '$percent% read · about $remaining min left',
                key: const ValueKey('reader-toc-progress'),
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 11.5,
                  color: tokens.textSoft,
                ),
              ),
              const SizedBox(height: 12),
              if (sections.isEmpty)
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
                    itemCount: sections.length,
                    separatorBuilder: (_, __) =>
                        Divider(color: tokens.border, height: 1),
                    itemBuilder: (itemContext, index) {
                      final section = sections[index];
                      final isActive = index == activeIndex;
                      final isRead = index < activeIndex;
                      final trailing = isActive
                          ? 'You are here'
                          : isRead
                          ? 'Read'
                          : '${section.minutes} min';
                      return ListTile(
                        key: ValueKey('reader-toc-${section.nodeIndex}'),
                        contentPadding: EdgeInsets.zero,
                        title: Text(
                          section.title,
                          style: GoogleFonts.sourceSerif4(
                            fontSize: 14.5,
                            fontWeight: isActive
                                ? FontWeight.w600
                                : FontWeight.normal,
                            color: isActive ? tokens.accent : tokens.text,
                          ),
                        ),
                        trailing: Text(
                          trailing,
                          style: GoogleFonts.ibmPlexMono(
                            fontSize: 10.5,
                            color: isActive ? tokens.accent : tokens.textSoft,
                          ),
                        ),
                        onTap: () {
                          Navigator.of(sheetContext).pop();
                          _scrollToHeading(section.nodeIndex, nodes.length);
                        },
                      );
                    },
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }

  /// Menyusun bagian daftar isi beserta estimasi menit per bagian secara nyata.
  List<_TocSection> _tocSections(List<SafeMarkdownNode> nodes) {
    final headings = <int>[];
    for (var index = 0; index < nodes.length; index++) {
      final node = nodes[index];
      if (node.type != SafeMarkdownNodeType.heading) continue;
      if (index == 0 && node.level == 1) continue;
      headings.add(index);
    }
    final sections = <_TocSection>[];
    for (var i = 0; i < headings.length; i++) {
      final start = headings[i];
      final end = i + 1 < headings.length ? headings[i + 1] : nodes.length;
      var words = 0;
      for (var index = start; index < end; index++) {
        final node = nodes[index];
        words += node.text
            .trim()
            .split(RegExp(r'\s+'))
            .where((w) => w.isNotEmpty)
            .length;
        for (final row in node.rows) {
          for (final cell in row) {
            words += cell
                .trim()
                .split(RegExp(r'\s+'))
                .where((w) => w.isNotEmpty)
                .length;
          }
        }
      }
      final minutes = (words / 200).ceil().clamp(1, 120);
      sections.add(
        _TocSection(
          nodeIndex: start,
          title: nodes[start].text,
          minutes: minutes,
        ),
      );
    }
    return sections;
  }

  /// Menentukan bagian aktif dari offset heading nyata, lalu rasio sebagai fallback.
  int _activeSectionIndex(List<_TocSection> sections) {
    if (sections.isEmpty) return 0;
    final scrollOffset = _scrollController.hasClients
        ? _scrollController.offset
        : 0.0;
    var active = 0;
    for (var i = 0; i < sections.length; i++) {
      final offset = _headingOffsets[sections[i].nodeIndex];
      if (offset != null && offset <= scrollOffset + 80) {
        active = i;
      }
    }
    if (_headingOffsets.isEmpty) {
      return (_readingProgress * (sections.length - 1)).round().clamp(
        0,
        sections.length - 1,
      );
    }
    return active;
  }

  void _showAppearanceSheet(
    BuildContext context,
    ReaderViewState state,
    ReaderThemeTokens tokens,
  ) {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: tokens.surface,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
      builder: (sheetContext) => StatefulBuilder(
        builder: (dialogContext, setDialogState) {
          final current = viewModel.state;
          final fontPercent = (current.fontScale * 100).round();
          return SafeArea(
            child: ConstrainedBox(
              constraints: BoxConstraints(
                maxHeight: MediaQuery.of(dialogContext).size.height * 0.86,
              ),
              child: SingleChildScrollView(
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(20, 16, 20, 24),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Text(
                        'Appearance',
                        style: GoogleFonts.sourceSerif4(
                          fontSize: 18,
                          fontWeight: FontWeight.w600,
                          color: tokens.text,
                        ),
                      ),
                      const SizedBox(height: 16),
                      _appearanceLabel('THEME', tokens),
                      const SizedBox(height: 8),
                      SegmentedButton<ReaderTheme>(
                        key: const ValueKey('reader-theme'),
                        showSelectedIcon: false,
                        segments: const <ButtonSegment<ReaderTheme>>[
                          ButtonSegment(
                            value: ReaderTheme.light,
                            label: Text('Light'),
                          ),
                          ButtonSegment(
                            value: ReaderTheme.sepia,
                            label: Text('Sepia'),
                          ),
                          ButtonSegment(
                            value: ReaderTheme.dark,
                            label: Text('Dark'),
                          ),
                        ],
                        selected: <ReaderTheme>{
                          ReaderPreferences.normalizeTheme(current.theme),
                        },
                        onSelectionChanged: (selection) {
                          if (selection.isEmpty) return;
                          viewModel.setTheme(selection.first);
                          setDialogState(() {});
                        },
                      ),
                      const SizedBox(height: 16),
                      _appearanceLabel(
                        'TEXT SIZE',
                        tokens,
                        trailing: '$fontPercent%',
                      ),
                      Row(
                        children: <Widget>[
                          IconButton(
                            key: const ValueKey('reader-font-decrease'),
                            onPressed: () {
                              viewModel.setFontScale(current.fontScale - 0.1);
                              setDialogState(() {});
                            },
                            icon: const Text('A'),
                          ),
                          Expanded(
                            child: Slider(
                              min: 0.85,
                              max: 2,
                              divisions: 11,
                              value: current.fontScale.clamp(0.85, 2),
                              onChanged: (value) {
                                viewModel.setFontScale(value);
                                setDialogState(() {});
                              },
                            ),
                          ),
                          IconButton(
                            key: const ValueKey('reader-font-increase'),
                            onPressed: () {
                              viewModel.setFontScale(current.fontScale + 0.1);
                              setDialogState(() {});
                            },
                            icon: const Text(
                              'A',
                              style: TextStyle(fontSize: 20),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 12),
                      _appearanceLabel('LINE SPACING', tokens),
                      const SizedBox(height: 8),
                      SegmentedButton<ReaderLineHeight>(
                        key: const ValueKey('reader-line-height'),
                        showSelectedIcon: false,
                        segments: const <ButtonSegment<ReaderLineHeight>>[
                          ButtonSegment(
                            value: ReaderLineHeight.compact,
                            label: Text('Compact'),
                          ),
                          ButtonSegment(
                            value: ReaderLineHeight.comfortable,
                            label: Text('Normal'),
                          ),
                          ButtonSegment(
                            value: ReaderLineHeight.spacious,
                            label: Text('Relaxed'),
                          ),
                        ],
                        selected: <ReaderLineHeight>{current.lineHeight},
                        onSelectionChanged: (selection) {
                          if (selection.isEmpty) return;
                          viewModel.setLineHeight(selection.first);
                          setDialogState(() {});
                        },
                      ),
                      const SizedBox(height: 16),
                      _appearanceLabel('WIDTH', tokens),
                      const SizedBox(height: 8),
                      SegmentedButton<ReaderContentWidth>(
                        key: const ValueKey('reader-content-width'),
                        showSelectedIcon: false,
                        segments: const <ButtonSegment<ReaderContentWidth>>[
                          ButtonSegment(
                            value: ReaderContentWidth.narrow,
                            label: Text('Narrow'),
                          ),
                          ButtonSegment(
                            value: ReaderContentWidth.standard,
                            label: Text('Standard'),
                          ),
                          ButtonSegment(
                            value: ReaderContentWidth.wide,
                            label: Text('Wide'),
                          ),
                        ],
                        selected: <ReaderContentWidth>{current.contentWidth},
                        onSelectionChanged: (selection) {
                          if (selection.isEmpty) return;
                          viewModel.setContentWidth(selection.first);
                          setDialogState(() {});
                        },
                      ),
                      const SizedBox(height: 16),
                      _appearanceLabel('TYPEFACE', tokens),
                      const SizedBox(height: 8),
                      DropdownButtonFormField<String>(
                        key: const ValueKey('reader-font-family'),
                        initialValue: current.fontFamily,
                        items: const <DropdownMenuItem<String>>[
                          DropdownMenuItem(
                            value: 'System',
                            child: Text('System'),
                          ),
                          DropdownMenuItem(
                            value: 'Serif',
                            child: Text('Serif'),
                          ),
                          DropdownMenuItem(
                            value: 'Sans Serif',
                            child: Text('Sans Serif'),
                          ),
                        ],
                        onChanged: (family) {
                          if (family != null) viewModel.setFontFamily(family);
                          setDialogState(() {});
                        },
                      ),
                      const SizedBox(height: 16),
                      Container(
                        key: const ValueKey('reader-appearance-preview'),
                        width: double.infinity,
                        padding: const EdgeInsets.all(14),
                        decoration: BoxDecoration(
                          color: tokens.background,
                          borderRadius: BorderRadius.circular(12),
                          border: Border.all(color: tokens.border),
                        ),
                        child: Text(
                          'A small router chooses which blocks of a document '
                          'each query should read.',
                          style: _applyReaderFont(
                            GoogleFonts.sourceSerif4(
                              fontSize: 14 * current.fontScale,
                              height: current.lineHeight.value,
                              color: tokens.text,
                            ),
                            current,
                          ),
                        ),
                      ),
                      const SizedBox(height: 8),
                      Text(
                        'Changes apply right away.',
                        style: GoogleFonts.ibmPlexMono(
                          fontSize: 11,
                          color: tokens.textSoft,
                        ),
                      ),
                      const SizedBox(height: 8),
                      TextButton(
                        key: const ValueKey('reader-reset-defaults'),
                        onPressed: () async {
                          await viewModel.resetPreferences();
                          setDialogState(() {});
                        },
                        child: Text(
                          'Reset to default',
                          style: GoogleFonts.ibmPlexSans(color: tokens.accent),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          );
        },
      ),
    );
  }

  Widget _appearanceLabel(
    String text,
    ReaderThemeTokens tokens, {
    String? trailing,
  }) {
    return Row(
      mainAxisAlignment: MainAxisAlignment.spaceBetween,
      children: <Widget>[
        Text(
          text,
          style: GoogleFonts.ibmPlexMono(
            fontSize: 10.5,
            fontWeight: FontWeight.w600,
            color: tokens.textSoft,
          ),
        ),
        if (trailing != null)
          Text(
            trailing,
            style: GoogleFonts.ibmPlexMono(
              fontSize: 12,
              fontWeight: FontWeight.w600,
              color: tokens.accent,
            ),
          ),
      ],
    );
  }
}

class _TocSection {
  const _TocSection({
    required this.nodeIndex,
    required this.title,
    required this.minutes,
  });

  final int nodeIndex;
  final String title;
  final int minutes;
}
