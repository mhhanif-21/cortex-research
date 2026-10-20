// Menampilkan dialog penilaian report dengan label board dan endpoint nyata.
part of 'reader_screen.dart';

extension _ReaderScreenRating on _ReaderScreenState {
  Future<void> _showRateDialog(
    BuildContext context,
    ReaderReport report,
    ReaderThemeTokens tokens,
  ) {
    var selected = report.rating ?? 0;
    var submitting = false;
    String? error;
    return showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: tokens.surface,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
      builder: (sheetContext) => StatefulBuilder(
        builder: (dialogContext, setSheetState) => SafeArea(
          child: SingleChildScrollView(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(20, 18, 20, 20),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    'Rate this report',
                    style: GoogleFonts.sourceSerif4(
                      fontSize: 18,
                      fontWeight: FontWeight.w600,
                      color: tokens.text,
                    ),
                  ),
                  const SizedBox(height: 4),
                  Text(
                    report.title,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: GoogleFonts.ibmPlexSans(
                      fontSize: 13,
                      color: tokens.textSoft,
                    ),
                  ),
                  const SizedBox(height: 12),
                  Center(
                    child: Text(
                      selected > 0 ? '$selected / 10' : '— / 10',
                      key: const ValueKey('reader-rate-value'),
                      style: GoogleFonts.ibmPlexMono(
                        fontSize: 22,
                        fontWeight: FontWeight.w600,
                        color: tokens.accent,
                      ),
                    ),
                  ),
                  const SizedBox(height: 10),
                  Wrap(
                    alignment: WrapAlignment.center,
                    spacing: 6,
                    runSpacing: 6,
                    children: List<Widget>.generate(10, (index) {
                      final score = index + 1;
                      return ChoiceChip(
                        key: ValueKey('reader-rate-$score'),
                        label: Text('$score'),
                        selected: selected == score,
                        onSelected: (_) =>
                            setSheetState(() => selected = score),
                      );
                    }),
                  ),
                  const SizedBox(height: 8),
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: <Widget>[
                      Text(
                        '1 · Not useful',
                        style: GoogleFonts.ibmPlexMono(
                          fontSize: 10.5,
                          color: tokens.textSoft,
                        ),
                      ),
                      Text(
                        '10 · Very useful',
                        style: GoogleFonts.ibmPlexMono(
                          fontSize: 10.5,
                          color: tokens.textSoft,
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 10),
                  Text(
                    'Your rating helps pick better papers for you. '
                    'You can change it later.',
                    style: GoogleFonts.ibmPlexSans(
                      fontSize: 11.5,
                      color: tokens.textSoft,
                    ),
                  ),
                  if (error != null)
                    Padding(
                      padding: const EdgeInsets.only(top: 8),
                      child: Text(
                        error!,
                        key: const ValueKey('reader-rate-error'),
                        style: GoogleFonts.ibmPlexMono(
                          fontSize: 11.5,
                          color: tokens.accent,
                        ),
                      ),
                    ),
                  const SizedBox(height: 12),
                  Row(
                    mainAxisAlignment: MainAxisAlignment.end,
                    children: <Widget>[
                      TextButton(
                        key: const ValueKey('reader-rate-cancel'),
                        onPressed: submitting
                            ? null
                            : () => Navigator.of(sheetContext).pop(),
                        child: const Text('Cancel'),
                      ),
                      const SizedBox(width: 8),
                      FilledButton(
                        key: const ValueKey('reader-rate-save'),
                        onPressed: selected < 1 || submitting
                            ? null
                            : () async {
                                setSheetState(() {
                                  submitting = true;
                                  error = null;
                                });
                                await viewModel.rateReport(selected);
                                if (!sheetContext.mounted) return;
                                final saved =
                                    viewModel.state.report?.rating == selected;
                                if (saved) {
                                  Navigator.of(sheetContext).pop();
                                } else {
                                  setSheetState(() {
                                    submitting = false;
                                    error = viewModel.state.message;
                                  });
                                }
                              },
                        child: submitting
                            ? const SizedBox(
                                width: 16,
                                height: 16,
                                child: CircularProgressIndicator(
                                  strokeWidth: 2,
                                ),
                              )
                            : const Text('Save rating'),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
