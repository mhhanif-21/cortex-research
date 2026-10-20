// Bagian dari core_workflow_screens: layar Add Submitted setelah submit sukses.
// Kartu antrean memakai judul dan format dari pratinjau nyata, bukan nilai pura-pura.

part of 'core_workflow_screens.dart';

/// Layar konfirmasi setelah paper berhasil masuk antrean laporan.
class AddPaperSubmittedView extends StatelessWidget {
  /// Membuat layar submitted dari hasil submit nyata.
  const AddPaperSubmittedView({
    super.key,
    required this.submission,
    required this.onViewActivity,
    required this.onDone,
  });

  final AddPaperSubmission submission;
  final VoidCallback onViewActivity;
  final VoidCallback onDone;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final formatLabel =
        reportFormatLabels[submission.pipelineVersion] ??
        submission.pipelineVersion;
    return Column(
      children: <Widget>[
        Expanded(
          child: ListView(
            padding: const EdgeInsets.fromLTRB(24, 28, 24, 16),
            children: <Widget>[
              Container(
                width: 56,
                height: 56,
                decoration: BoxDecoration(
                  color: tokens.sageTint,
                  shape: BoxShape.circle,
                ),
                child: Icon(Icons.check, size: 28, color: tokens.sageText),
              ),
              const SizedBox(height: 20),
              Text(
                '1 report queued',
                style: TextStyle(
                  fontSize: 26,
                  height: 1.15,
                  fontWeight: FontWeight.w700,
                  color: tokens.ink,
                ),
              ),
              const SizedBox(height: 8),
              Text(
                '$formatLabel for this paper. You can leave this screen and we '
                'will notify you when it is ready.',
                style: TextStyle(fontSize: 15, height: 1.5, color: tokens.ink2),
              ),
              const SizedBox(height: 24),
              Text(
                'Queued reports',
                style: TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w600,
                  color: tokens.inkSoft,
                ),
              ),
              const SizedBox(height: 8),
              _QueuedRow(preview: submission.preview, formatLabel: formatLabel),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
          child: Column(
            children: <Widget>[
              AppPrimaryButton(
                key: const ValueKey('add-submitted-view-activity'),
                label: 'View in Activity',
                onPressed: onViewActivity,
                expand: true,
              ),
              const SizedBox(height: 8),
              AppPrimaryButton(
                key: const ValueKey('add-submitted-done'),
                label: 'Done',
                tone: AppButtonTone.secondary,
                onPressed: onDone,
                expand: true,
              ),
            ],
          ),
        ),
      ],
    );
  }
}

/// Menampilkan satu baris paper yang berada dalam antrean laporan.
class _QueuedRow extends StatelessWidget {
  const _QueuedRow({required this.preview, required this.formatLabel});

  final ManualArxivPreview preview;
  final String formatLabel;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Container(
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
            'arXiv ${preview.identifier}',
            style: TextStyle(fontSize: 12, color: tokens.inkSoft),
          ),
          const SizedBox(height: 4),
          Text(
            preview.title,
            style: TextStyle(
              fontSize: 15,
              height: 1.3,
              fontWeight: FontWeight.w600,
              color: tokens.ink,
            ),
          ),
          const SizedBox(height: 8),
          Row(
            children: <Widget>[
              Expanded(
                child: Text(
                  formatLabel,
                  style: TextStyle(fontSize: 12.5, color: tokens.ink2),
                ),
              ),
              Text(
                'Queued',
                style: TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w700,
                  color: tokens.steelText,
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}
