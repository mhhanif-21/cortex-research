// Purpose: menampilkan daftar isi dan kontrol tampilan reader.
// Kontrol tampilan menggunakan preferensi durable yang dibagi dengan layar Settings.
part of 'reader_screen.dart';

extension _ReaderScreenSheets on _ReaderScreenState {
  void _showTocSheet(
    BuildContext context,
    List<SafeMarkdownNode> nodes,
    ReaderThemeTokens tokens,
  ) {
    final headings = <MapEntry<int, SafeMarkdownNode>>[];
    for (var index = 0; index < nodes.length; index++) {
      if (nodes[index].type == SafeMarkdownNodeType.heading) {
        headings.add(MapEntry(index, nodes[index]));
      }
    }
    final activeIndex = headings.isEmpty
        ? 0
        : (_readingProgress * (headings.length - 1)).round().clamp(
            0,
            headings.length - 1,
          );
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
                    itemBuilder: (itemContext, index) {
                      final entry = headings[index];
                      final selected = index == activeIndex;
                      return ListTile(
                        contentPadding: EdgeInsets.zero,
                        leading: Text(
                          '${index + 1}'.padLeft(2, '0'),
                          style: GoogleFonts.ibmPlexMono(
                            fontSize: 11,
                            color: selected ? tokens.accent : tokens.textSoft,
                          ),
                        ),
                        title: Text(
                          entry.value.text,
                          style: GoogleFonts.sourceSerif4(
                            fontSize: 14.5,
                            fontWeight: selected
                                ? FontWeight.w600
                                : FontWeight.normal,
                            color: selected ? tokens.accent : tokens.text,
                          ),
                        ),
                        onTap: () {
                          Navigator.of(sheetContext).pop();
                          _scrollToHeading(entry.key, nodes.length);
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
      builder: (sheetContext) => StatefulBuilder(
        builder: (dialogContext, setDialogState) {
          final current = viewModel.state;
          final fontPercent = (current.fontScale * 100).round();
          return SafeArea(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(20, 16, 20, 24),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    'Reading appearance',
                    style: GoogleFonts.sourceSerif4(
                      fontSize: 18,
                      fontWeight: FontWeight.w600,
                      color: tokens.text,
                    ),
                  ),
                  const SizedBox(height: 16),
                  Text(
                    'THEME',
                    style: GoogleFonts.ibmPlexMono(
                      fontSize: 10.5,
                      fontWeight: FontWeight.w600,
                      color: tokens.textSoft,
                    ),
                  ),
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
                  Text(
                    'FONT',
                    style: GoogleFonts.ibmPlexMono(
                      fontSize: 10.5,
                      fontWeight: FontWeight.w600,
                      color: tokens.textSoft,
                    ),
                  ),
                  const SizedBox(height: 8),
                  DropdownButtonFormField<String>(
                    key: const ValueKey('reader-font-family'),
                    initialValue: current.fontFamily,
                    items: const <DropdownMenuItem<String>>[
                      DropdownMenuItem(value: 'System', child: Text('System')),
                      DropdownMenuItem(value: 'Serif', child: Text('Serif')),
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
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: <Widget>[
                      Text(
                        'TEXT SIZE',
                        style: GoogleFonts.ibmPlexMono(
                          fontSize: 10.5,
                          fontWeight: FontWeight.w600,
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
                        icon: const Text('A', style: TextStyle(fontSize: 20)),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          );
        },
      ),
    );
  }
}
