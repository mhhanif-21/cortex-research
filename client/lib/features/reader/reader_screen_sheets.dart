// Purpose: modal sheet daftar isi dan pengaturan tampilan.
part of 'reader_screen.dart';

extension _ReaderScreenSheets on _ReaderScreenState {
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
}
