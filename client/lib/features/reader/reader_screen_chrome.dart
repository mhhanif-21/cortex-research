// Purpose: komponen chrome atas dan bawah layar pembaca.
part of 'reader_screen.dart';

extension _ReaderScreenChrome on _ReaderScreenState {
  // Top Chrome (.chrome-top)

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
            color: AppColors.overlay.withAlpha(40),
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
                    text: '≈ $readMinutes min ',
                    style: TextStyle(
                      fontWeight: FontWeight.w600,
                      color: tokens.text,
                    ),
                  ),
                  TextSpan(
                    text:
                        'read · ${report.displayCategory} · arXiv:${report.displayArxivId}',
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
        child: Container(height: 2.5, color: tokens.accent),
      ),
    );
  }

  // Bottom Chrome (.chrome-bottom)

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
            color: AppColors.overlay.withAlpha(70),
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
          if (widget.reportFormatsApi != null)
            Expanded(
              child: _PillAction(
                icon: Icons.library_add_outlined,
                label: 'Formats',
                color: tokens.textSoft,
                onTap: () => _openFormats(state.report!),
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

  // Header (.r-article top)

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
                'Theme: ${_humanizeTheme(state.theme)}',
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
              style: _applyReaderFont(
                GoogleFonts.sourceSerif4(
                  fontSize: 26 * state.fontScale,
                  fontWeight: FontWeight.w600,
                  color: tokens.text,
                  letterSpacing: -0.4,
                  height: 1.25,
                ),
                state,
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
            const SizedBox.shrink(key: ValueKey('reader-status')),
          const SizedBox(height: 12),
        ],
      ),
    );
  }
}
