// Menyusun state reader: skeleton loading, offline, dan banner cakupan laporan.
part of 'reader_screen.dart';

extension _ReaderScreenStates on _ReaderScreenState {
  /// Membangun layar loading dengan chrome dan placeholder artikel.
  Widget _buildLoadingScreen(ReaderViewState state, ReaderThemeTokens tokens) {
    return Theme(
      data: _themeData(state.theme),
      child: Scaffold(
        key: const ValueKey('reader-loading'),
        backgroundColor: tokens.background,
        body: SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(20, 24, 20, 0),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  'OPENING REPORT',
                  style: GoogleFonts.ibmPlexMono(
                    fontSize: 10.5,
                    fontWeight: FontWeight.w600,
                    letterSpacing: 0.8,
                    color: tokens.textSoft,
                  ),
                ),
                const SizedBox(height: 8),
                Text(
                  'Prose Summary',
                  style: GoogleFonts.sourceSerif4(
                    fontSize: 20,
                    fontWeight: FontWeight.w600,
                    color: tokens.text,
                  ),
                ),
                const SizedBox(height: 6),
                Text(
                  'Preparing the report and its figures.',
                  style: GoogleFonts.ibmPlexSans(
                    fontSize: 13,
                    color: tokens.textSoft,
                  ),
                ),
                const SizedBox(height: 24),
                ...List<Widget>.generate(5, (index) {
                  final widths = <double>[0.85, 1.0, 0.92, 0.7, 0.96];
                  return Padding(
                    padding: const EdgeInsets.only(bottom: 14),
                    child: Container(
                      key: ValueKey('reader-loading-line-$index'),
                      height: index == 0 ? 22 : 14,
                      width:
                          MediaQuery.of(context).size.width * widths[index] -
                          40,
                      decoration: BoxDecoration(
                        color: tokens.surface,
                        borderRadius: BorderRadius.circular(8),
                        border: Border.all(color: tokens.border),
                      ),
                    ),
                  );
                }),
                const SizedBox(height: 8),
                Row(
                  children: <Widget>[
                    SizedBox(
                      width: 16,
                      height: 16,
                      child: CircularProgressIndicator(
                        strokeWidth: 2,
                        color: tokens.accent,
                      ),
                    ),
                    const SizedBox(width: 10),
                    Text(
                      'Opening report…',
                      style: GoogleFonts.ibmPlexMono(
                        fontSize: 12.5,
                        color: tokens.textSoft,
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  /// Membangun layar offline ketika report belum tersimpan di perangkat.
  Widget _buildOfflineScreen(ReaderViewState state, ReaderThemeTokens tokens) {
    return Theme(
      data: _themeData(state.theme),
      child: Scaffold(
        key: const ValueKey('reader-offline'),
        backgroundColor: tokens.background,
        body: SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(24, 32, 24, 24),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  'NOT SAVED ON THIS DEVICE',
                  style: GoogleFonts.ibmPlexMono(
                    fontSize: 10.5,
                    fontWeight: FontWeight.w600,
                    letterSpacing: 0.8,
                    color: tokens.textSoft,
                  ),
                ),
                const SizedBox(height: 10),
                Text(
                  'You are offline',
                  style: GoogleFonts.sourceSerif4(
                    fontSize: 22,
                    fontWeight: FontWeight.w600,
                    color: tokens.text,
                  ),
                ),
                const SizedBox(height: 8),
                Text(
                  'This report is not saved on this device yet. Connect to the '
                  'internet to open it.',
                  style: GoogleFonts.ibmPlexSans(
                    fontSize: 13.5,
                    color: tokens.text,
                    height: 1.5,
                  ),
                ),
                const SizedBox(height: 12),
                Text(
                  'Reports you opened recently stay available offline.',
                  style: GoogleFonts.ibmPlexSans(
                    fontSize: 12.5,
                    color: tokens.textSoft,
                  ),
                ),
                const SizedBox(height: 24),
                FilledButton(
                  key: const ValueKey('reader-offline-retry'),
                  onPressed: () => unawaited(viewModel.retry()),
                  child: const Text('Try again'),
                ),
                const SizedBox(height: 8),
                TextButton(
                  key: const ValueKey('reader-offline-library'),
                  onPressed: () => Navigator.of(context).maybePop(),
                  child: const Text('Back to Library'),
                ),
                const SizedBox(height: 16),
                Text(
                  state.message,
                  key: const ValueKey('reader-status'),
                  style: GoogleFonts.ibmPlexMono(
                    fontSize: 11.5,
                    color: tokens.textSoft,
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  /// Menyusun banner status dari sinyal report yang benar benar ada.
  List<Widget> _buildStateBanners(
    ReaderReport report,
    ReaderViewState state,
    ReaderThemeTokens tokens,
  ) {
    final banners = <Widget>[];
    if (state.syncState == ReaderSyncState.offline) {
      banners.add(
        _statusBanner(
          key: const ValueKey('reader-offline-banner'),
          title: 'OFFLINE COPY',
          body:
              'Showing the copy saved on this device. New changes will sync '
              'when you are back online.',
          tokens: tokens,
          action: TextButton(
            key: const ValueKey('reader-offline-banner-retry'),
            onPressed: () => unawaited(viewModel.retry()),
            child: const Text('Try again'),
          ),
        ),
      );
    }
    if (report.signal['abstract_only'] == true) {
      banners.add(
        _statusBanner(
          key: const ValueKey('reader-abstract-only'),
          title: 'ABSTRACT ONLY',
          body:
              'The full text is not freely available, so this report is based '
              'on the abstract.',
          tokens: tokens,
        ),
      );
    }
    if (report.signal['full_text_unavailable'] == true) {
      banners.add(
        _statusBanner(
          key: const ValueKey('reader-fulltext-unavailable'),
          title: 'FULL TEXT NOT AVAILABLE',
          body: 'Tables, figures and method details need the full text.',
          tokens: tokens,
        ),
      );
    }
    return banners;
  }

  /// Membangun satu banner status dengan judul, isi, dan aksi opsional.
  Widget _statusBanner({
    required Key key,
    required String title,
    required String body,
    required ReaderThemeTokens tokens,
    Widget? action,
  }) {
    return Container(
      key: key,
      margin: const EdgeInsets.fromLTRB(20, 8, 20, 8),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: tokens.surface,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: tokens.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(
            title,
            style: GoogleFonts.ibmPlexMono(
              fontSize: 10.5,
              fontWeight: FontWeight.w600,
              letterSpacing: 0.8,
              color: tokens.accent,
            ),
          ),
          const SizedBox(height: 6),
          Text(
            body,
            style: GoogleFonts.ibmPlexSans(
              fontSize: 13,
              color: tokens.text,
              height: 1.45,
            ),
          ),
          if (action != null)
            Align(alignment: Alignment.centerLeft, child: action),
        ],
      ),
    );
  }
}
