// Bagian lembar dialog dan konfirmasi layar pengajuan paper arXiv manual.

part of 'core_workflow_screens.dart';

extension _ManualArxivSheets on _ManualArxivScreenState {
  void _showErrorDialog({required String title, required String message}) {
    showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(title),
        content: Text(message),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(),
            child: const Text('Close'),
          ),
        ],
      ),
    );
  }

  void _showDuplicateReadyDialog(ManualArxivPreview preview) {
    showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Report Already Available'),
        content: Text(
          'Laporan riset untuk paper "${preview.title}" sudah selesai dibuat sebelumnya. Anda dapat langsung membukanya tanpa perlu membuat ulang.',
        ),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(),
            child: const Text('Close'),
          ),
          FilledButton(
            onPressed: () {
              Navigator.of(ctx).pop();
              Navigator.of(
                context,
              ).pushReplacementNamed(AppRoutes.report(preview.reportId!));
            },
            child: const Text('Open Research Report'),
          ),
        ],
      ),
    );
  }

  void _showDuplicateProcessingDialog(ManualArxivPreview preview) {
    showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Paper Is Processing'),
        content: Text(
          'Paper "${preview.title}" saat ini sedang berada dalam proses pengerjaan oleh sistem komputasi.',
        ),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(),
            child: const Text('Close'),
          ),
          FilledButton(
            onPressed: () {
              Navigator.of(ctx).pop();
              Navigator.of(context).pushReplacementNamed(
                AppRoutes.reportGenerate(preview.paperId!),
                arguments: preview.jobId,
              );
            },
            child: const Text('Track Status'),
          ),
        ],
      ),
    );
  }

  void _showDuplicateDeferredDialog(ManualArxivPreview preview) {
    showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Paper Is in Activity'),
        content: Text(
          'Paper "${preview.title}" telah tersimpan dalam daftar tertunda Anda. Anda dapat memulai pembuatan laporannya dari halaman antrean.',
        ),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(),
            child: const Text('Close'),
          ),
          FilledButton(
            onPressed: () {
              Navigator.of(ctx).pop();
              Navigator.of(context).pushReplacementNamed(AppRoutes.pending);
            },
            child: const Text('Open Activity'),
          ),
        ],
      ),
    );
  }

  void _showHtmlUnavailableDialog(ManualArxivPreview preview) {
    showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Unsupported Document Format'),
        content: Text(
          'Paper "${preview.title}" tidak memiliki format teks HTML lengkap (arXiv HTML maupun ar5iv).\n\nSistem saat ini hanya memproses paper berformat HTML untuk menjamin akurasi ekstraksi visual, tabel riset, dan formula LaTeX.',
        ),
        actions: <Widget>[
          FilledButton(
            onPressed: () => Navigator.of(ctx).pop(),
            child: const Text('Got It'),
          ),
        ],
      ),
    );
  }

  void _showWithdrawnWarningDialog(ManualArxivPreview preview) {
    showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Paper Has Been Withdrawn'),
        content: Text(
          'Paper "${preview.title}" telah ditandai ditarik oleh penulis di arXiv.\n\nApakah Anda ingin tetap melanjutkan proses pembuatan laporan riset?',
        ),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () {
              Navigator.of(ctx).pop();
              _submit(confirmed: true);
            },
            child: const Text('Continue'),
          ),
        ],
      ),
    );
  }

  void _showConfirmationBottomSheet(ManualArxivPreview preview) {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      builder: (ctx) => SafeArea(
        child: Padding(
          padding: EdgeInsets.only(
            left: 20,
            right: 20,
            top: 20,
            bottom: MediaQuery.of(ctx).viewInsets.bottom + 20,
          ),
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    const Text(
                      'Confirm Paper',
                      style: TextStyle(
                        fontSize: 18,
                        fontWeight: FontWeight.bold,
                      ),
                    ),
                    IconButton(
                      icon: const Icon(Icons.close),
                      onPressed: () => Navigator.of(ctx).pop(),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                _previewCard(preview),
                _versionPicker(ctx, preview),
                _abstractSection(preview),
                const SizedBox(height: 20),
                Row(
                  children: [
                    Expanded(
                      child: OutlinedButton(
                        onPressed: () => Navigator.of(ctx).pop(),
                        child: const Text('Cancel'),
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: FilledButton(
                        key: const ValueKey('manual-arxiv-confirm-start'),
                        onPressed: () {
                          Navigator.of(ctx).pop();
                          _submit(confirmed: false);
                        },
                        child: const Text('Generate Report'),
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

  Widget _previewCard(ManualArxivPreview preview) {
    final theme = Theme.of(context);
    final tokens = context.appThemeTokens;
    return Card(
      elevation: 0,
      color: theme.colorScheme.surfaceContainerHighest.withValues(alpha: 0.5),
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              preview.title,
              style: const TextStyle(fontSize: 16, fontWeight: FontWeight.bold),
            ),
            const SizedBox(height: 8),
            Text(
              'Penulis: ${preview.authors.isNotEmpty ? preview.authors.join(", ") : "Tidak diketahui"}',
              style: TextStyle(
                color: theme.colorScheme.onSurfaceVariant,
                fontSize: 13,
              ),
            ),
            const SizedBox(height: 4),
            Text(
              'Publikasi: ${formatDateYmd(preview.publishedAt)}',
              style: TextStyle(color: tokens.inkFaint, fontSize: 12),
            ),
            const SizedBox(height: 10),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
              decoration: BoxDecoration(
                color: tokens.sageTint,
                borderRadius: BorderRadius.circular(8),
                border: Border.all(color: tokens.sage.withValues(alpha: 0.4)),
              ),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(Icons.check_circle, size: 14, color: tokens.sage),
                  const SizedBox(width: 6),
                  Text(
                    'Format Dokumen HTML Lengkap Tersedia',
                    style: TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.w600,
                      color: tokens.sage,
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _versionPicker(BuildContext sheetContext, ManualArxivPreview preview) {
    if (preview.versionOptions.isEmpty) return const SizedBox.shrink();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        const SizedBox(height: 14),
        const Text(
          'Versi arXiv',
          style: TextStyle(fontSize: 13, fontWeight: FontWeight.w600),
        ),
        const SizedBox(height: 6),
        DropdownButtonFormField<String>(
          key: const ValueKey('manual-arxiv-version-picker'),
          isExpanded: true,
          initialValue: preview.revision,
          decoration: const InputDecoration(
            border: OutlineInputBorder(),
            isDense: true,
          ),
          items: preview.versionOptions
              .map(
                (option) => DropdownMenuItem<String>(
                  value: option.revision,
                  child: Text(
                    option.isResolved
                        ? '${option.revision} (dipilih)'
                        : option.revision,
                  ),
                ),
              )
              .toList(growable: false),
          onChanged: (revision) {
            if (revision == null || revision == preview.revision) return;
            Navigator.of(sheetContext).pop();
            _previewRevision(preview, revision);
          },
        ),
      ],
    );
  }

  Widget _abstractSection(ManualArxivPreview preview) {
    final theme = Theme.of(context);
    final tokens = context.appThemeTokens;
    final translated = preview.abstractId;
    final hasTranslation = translated != null && translated.trim().isNotEmpty;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        const SizedBox(height: 16),
        Text(
          hasTranslation
              ? 'Abstrak (Terjemahan Indonesia)'
              : 'Abstrak (Inggris)',
          style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w600),
        ),
        const SizedBox(height: 4),
        if (hasTranslation) ...[
          Text(
            translated,
            key: const ValueKey('manual-arxiv-abstract-translated'),
            style: TextStyle(
              color: theme.colorScheme.onSurfaceVariant,
              fontSize: 12.5,
            ),
          ),
          const SizedBox(height: 10),
          Text(
            'Abstrak asli (Inggris)',
            style: TextStyle(color: tokens.inkFaint, fontSize: 12),
          ),
          const SizedBox(height: 4),
        ],
        Text(
          preview.abstractEn,
          key: const ValueKey('manual-arxiv-abstract-english'),
          style: TextStyle(
            color: theme.colorScheme.onSurfaceVariant,
            fontSize: 12.5,
          ),
        ),
        if (!hasTranslation && preview.translationStatus != null) ...[
          const SizedBox(height: 8),
          Text(
            _translationStatusLabel(preview.translationStatus!),
            key: const ValueKey('manual-arxiv-translation-status'),
            style: TextStyle(
              color: theme.colorScheme.primary,
              fontSize: 12,
              fontWeight: FontWeight.w600,
            ),
          ),
        ],
      ],
    );
  }

  String _translationStatusLabel(String status) {
    return switch (status) {
      'translation_pending' =>
        'Terjemahan sedang disiapkan; abstrak Inggris ditampilkan.',
      'translation_unavailable' =>
        'Terjemahan tidak tersedia; abstrak Inggris ditampilkan.',
      _ => 'Abstrak Inggris ditampilkan.',
    };
  }
}
