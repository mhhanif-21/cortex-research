// Bagian dari core_workflow_screens: kartu pratinjau paper arXiv.
// Setiap nilai ditampilkan apa adanya dari respons pratinjau backend.

part of 'core_workflow_screens.dart';

/// Menampilkan ringkasan paper dari pratinjau arXiv nyata.
class _PaperSummaryCard extends StatelessWidget {
  const _PaperSummaryCard({required this.preview});

  final ManualArxivPreview preview;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Container(
      key: const ValueKey('manual-arxiv-paper-card'),
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        color: tokens.surface,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: tokens.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Row(
            children: <Widget>[
              Icon(Icons.check_circle, size: 16, color: tokens.sage),
              const SizedBox(width: 6),
              Text(
                'Paper found',
                style: TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w700,
                  color: tokens.sageText,
                ),
              ),
            ],
          ),
          const SizedBox(height: 10),
          Text(
            preview.title,
            style: TextStyle(
              fontSize: 18,
              height: 1.28,
              fontWeight: FontWeight.w700,
              color: tokens.ink,
            ),
          ),
          const SizedBox(height: 4),
          Text(
            '${preview.authors.isNotEmpty ? preview.authors.join(", ") : "Unknown authors"} · arXiv ${preview.identifier}',
            style: TextStyle(fontSize: 13, color: tokens.ink2),
          ),
          const SizedBox(height: 14),
          _StatusRow(
            icon: Icons.check,
            label: preview.hasHtmlSource
                ? 'Full text available (HTML)'
                : 'No full text. Abstract only',
            positive: preview.hasHtmlSource,
          ),
          const SizedBox(height: 8),
          _StatusRow(
            icon: preview.withdrawn ? Icons.warning_amber : Icons.check,
            label: preview.withdrawn ? 'Withdrawn by author' : 'Not withdrawn',
            positive: !preview.withdrawn,
          ),
          if (preview.existingStatus == 'none') ...<Widget>[
            const SizedBox(height: 8),
            const _StatusRow(
              icon: Icons.check,
              label: 'No report yet. This will be the first.',
              positive: true,
            ),
          ],
        ],
      ),
    );
  }
}

/// Menampilkan satu baris status dengan ikon dan nada positif atau peringatan.
class _StatusRow extends StatelessWidget {
  const _StatusRow({
    required this.icon,
    required this.label,
    required this.positive,
  });

  final IconData icon;
  final String label;
  final bool positive;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final color = positive ? tokens.sage : tokens.terracottaText;
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Icon(icon, size: 16, color: color),
        const SizedBox(width: 8),
        Expanded(
          child: Text(
            label,
            style: TextStyle(fontSize: 13, color: tokens.ink2),
          ),
        ),
      ],
    );
  }
}

/// Menampilkan pemilih revisi arXiv dari opsi pratinjau nyata.
class _VersionPicker extends StatelessWidget {
  const _VersionPicker({
    required this.preview,
    required this.enabled,
    required this.onSelected,
  });

  final ManualArxivPreview preview;
  final bool enabled;
  final ValueChanged<String> onSelected;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(
          'arXiv version',
          style: TextStyle(
            fontSize: 13,
            fontWeight: FontWeight.w600,
            color: tokens.inkSoft,
          ),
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
                        ? '${option.revision} (selected)'
                        : option.revision,
                  ),
                ),
              )
              .toList(growable: false),
          onChanged: enabled
              ? (revision) {
                  if (revision == null || revision == preview.revision) return;
                  onSelected(revision);
                }
              : null,
        ),
      ],
    );
  }
}

/// Menampilkan abstrak terjemahan dan abstrak Inggris dari respons nyata.
class _AbstractSection extends StatelessWidget {
  const _AbstractSection({required this.preview});

  final ManualArxivPreview preview;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final translated = preview.abstractId;
    final hasTranslation = translated != null && translated.trim().isNotEmpty;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(
          hasTranslation ? 'Abstract (Indonesian)' : 'Abstract (English)',
          style: TextStyle(
            fontSize: 13,
            fontWeight: FontWeight.w600,
            color: tokens.inkSoft,
          ),
        ),
        const SizedBox(height: 4),
        if (hasTranslation) ...<Widget>[
          Text(
            translated,
            key: const ValueKey('manual-arxiv-abstract-translated'),
            style: TextStyle(fontSize: 12.5, color: tokens.ink2),
          ),
          const SizedBox(height: 10),
          Text(
            'Original abstract (English)',
            style: TextStyle(fontSize: 12, color: tokens.inkFaint),
          ),
          const SizedBox(height: 4),
        ],
        Text(
          preview.abstractEn,
          key: const ValueKey('manual-arxiv-abstract-english'),
          style: TextStyle(fontSize: 12.5, color: tokens.ink2),
        ),
        if (!hasTranslation && preview.translationStatus != null) ...<Widget>[
          const SizedBox(height: 8),
          Text(
            _translationStatusLabel(preview.translationStatus!),
            key: const ValueKey('manual-arxiv-translation-status'),
            style: TextStyle(
              color: tokens.steelText,
              fontSize: 12,
              fontWeight: FontWeight.w600,
            ),
          ),
        ],
      ],
    );
  }
}

/// Menerjemahkan status terjemahan Core menjadi label penjelas Indonesia.
String _translationStatusLabel(String status) {
  return switch (status) {
    'translation_pending' =>
      'Terjemahan sedang disiapkan; abstrak Inggris ditampilkan.',
    'translation_unavailable' =>
      'Terjemahan tidak tersedia; abstrak Inggris ditampilkan.',
    _ => 'Abstrak Inggris ditampilkan.',
  };
}
