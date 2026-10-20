// Purpose: sheet menu More pada chrome pembaca beserta aksi dengan state jujur.
part of 'reader_screen.dart';

extension _ReaderScreenMenu on _ReaderScreenState {
  Future<void> _showReaderMenu(
    BuildContext context,
    ReaderReport report,
    ReaderViewState state,
    ReaderThemeTokens tokens,
  ) {
    return showModalBottomSheet<void>(
      context: context,
      backgroundColor: tokens.surface,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
      builder: (sheetContext) => SafeArea(
        child: SingleChildScrollView(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(20, 18, 20, 20),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  report.title,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: GoogleFonts.sourceSerif4(
                    fontSize: 17,
                    fontWeight: FontWeight.w600,
                    color: tokens.text,
                  ),
                ),
                const SizedBox(height: 4),
                Text(
                  '${report.formatLabel.isEmpty ? report.pipelineVersion : report.formatLabel} · arXiv:${report.displayArxivId}',
                  style: GoogleFonts.ibmPlexMono(
                    fontSize: 11,
                    color: tokens.textSoft,
                  ),
                ),
                const SizedBox(height: 12),
                _menuItem(
                  key: const ValueKey('reader-menu-open-original'),
                  label: 'Open original',
                  icon: Icons.open_in_new_rounded,
                  tokens: tokens,
                  subtitle: report.sourceUri.isEmpty
                      ? 'Source link is not available for this report.'
                      : null,
                  onTap: report.sourceUri.isEmpty
                      ? null
                      : () {
                          Navigator.of(sheetContext).pop();
                          unawaited(
                            widget.externalLinkOpener.open(report.sourceUri),
                          );
                        },
                ),
                _menuItem(
                  key: const ValueKey('reader-menu-copy-link'),
                  label: 'Copy link',
                  icon: Icons.link_rounded,
                  tokens: tokens,
                  subtitle: report.sourceUri.isEmpty
                      ? 'Source link is not available for this report.'
                      : null,
                  onTap: report.sourceUri.isEmpty
                      ? null
                      : () {
                          Navigator.of(sheetContext).pop();
                          unawaited(
                            Clipboard.setData(
                              ClipboardData(text: report.sourceUri),
                            ),
                          );
                          _showToast('Link copied', icon: Icons.link_rounded);
                        },
                ),
                _menuItem(
                  key: const ValueKey('reader-menu-share'),
                  label: 'Share report',
                  icon: Icons.ios_share_rounded,
                  tokens: tokens,
                  subtitle: 'Sharing is not available yet.',
                  onTap: null,
                ),
                _menuItem(
                  key: const ValueKey('reader-menu-export'),
                  label: 'Export PDF',
                  icon: Icons.picture_as_pdf_outlined,
                  tokens: tokens,
                  subtitle: widget.exportPort == null
                      ? 'PDF export is not available yet.'
                      : null,
                  onTap: widget.exportPort == null
                      ? null
                      : () {
                          Navigator.of(sheetContext).pop();
                          _showExportSheet(context, state);
                        },
                ),
                _menuItem(
                  key: const ValueKey('reader-menu-rate'),
                  label: 'Rate report',
                  icon: Icons.star_outline_rounded,
                  tokens: tokens,
                  trailing: report.rating == null
                      ? 'Not rated'
                      : '${report.rating}/10',
                  onTap: () {
                    Navigator.of(sheetContext).pop();
                    unawaited(_showRateDialog(context, report, tokens));
                  },
                ),
                _menuItem(
                  key: const ValueKey('reader-menu-generate'),
                  label: 'Generate another format',
                  icon: Icons.library_add_outlined,
                  tokens: tokens,
                  subtitle: widget.reportFormatsApi == null
                      ? 'Format library is not available yet.'
                      : 'Browse saved formats for this paper.',
                  onTap: widget.reportFormatsApi == null
                      ? null
                      : () {
                          Navigator.of(sheetContext).pop();
                          unawaited(_openFormats(report));
                        },
                ),
                _menuItem(
                  key: const ValueKey('reader-menu-problem'),
                  label: 'Report a problem',
                  icon: Icons.flag_outlined,
                  tokens: tokens,
                  subtitle: widget.onReportProblem == null
                      ? 'Reporting is not available yet.'
                      : null,
                  onTap: widget.onReportProblem == null
                      ? null
                      : () {
                          Navigator.of(sheetContext).pop();
                          widget.onReportProblem!.call();
                        },
                ),
                _menuItem(
                  key: const ValueKey('reader-menu-delete'),
                  label: 'Delete reports',
                  icon: Icons.delete_outline,
                  tokens: tokens,
                  onTap: () {
                    Navigator.of(sheetContext).pop();
                    unawaited(_confirmDeleteReport(tokens));
                  },
                ),
                const SizedBox(height: 6),
                SizedBox(
                  width: double.infinity,
                  child: TextButton(
                    key: const ValueKey('reader-menu-cancel'),
                    onPressed: () => Navigator.of(sheetContext).pop(),
                    child: Text(
                      'Cancel',
                      style: GoogleFonts.ibmPlexSans(color: tokens.textSoft),
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget _menuItem({
    required Key key,
    required String label,
    required IconData icon,
    required ReaderThemeTokens tokens,
    String? subtitle,
    String? trailing,
    VoidCallback? onTap,
  }) {
    final enabled = onTap != null;
    final color = enabled ? tokens.text : tokens.textSoft.withAlpha(140);
    return InkWell(
      key: key,
      onTap: onTap,
      borderRadius: BorderRadius.circular(12),
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 10, horizontal: 4),
        child: Row(
          children: <Widget>[
            Icon(icon, size: 20, color: color),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    label,
                    style: GoogleFonts.ibmPlexSans(
                      fontSize: 14.5,
                      fontWeight: FontWeight.w500,
                      color: color,
                    ),
                  ),
                  if (subtitle != null)
                    Text(
                      subtitle,
                      style: GoogleFonts.ibmPlexSans(
                        fontSize: 11.5,
                        color: tokens.textSoft,
                      ),
                    ),
                ],
              ),
            ),
            if (trailing != null)
              Text(
                trailing,
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 11.5,
                  color: tokens.textSoft,
                ),
              ),
          ],
        ),
      ),
    );
  }

  Future<void> _confirmDeleteReport(ReaderThemeTokens tokens) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        backgroundColor: tokens.surface,
        title: Text(
          'Delete this report?',
          style: GoogleFonts.sourceSerif4(color: tokens.text),
        ),
        content: Text(
          'This removes the report from your library.',
          style: GoogleFonts.ibmPlexSans(color: tokens.textSoft),
        ),
        actions: <Widget>[
          TextButton(
            key: const ValueKey('reader-menu-delete-cancel'),
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('Cancel'),
          ),
          TextButton(
            key: const ValueKey('reader-menu-delete-confirm'),
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text('Delete'),
          ),
        ],
      ),
    );
    if (confirmed == true) {
      await viewModel.deleteReport();
    }
  }
}
