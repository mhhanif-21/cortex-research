// Purpose: bagian sinyal, bukti, sumber, dan penilaian laporan.
part of 'reader_screen.dart';

extension _ReaderScreenEvidence on _ReaderScreenState {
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
}
