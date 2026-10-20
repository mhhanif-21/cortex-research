// Bagian dari core_workflow_screens: widget pendukung layar Add Paper.
// Seluruh warna memakai token tema agar enam kombinasi tema dan mode berlaku otomatis.

part of 'core_workflow_screens.dart';

/// Menampilkan daftar format arXiv yang diterima pada state invalid.
class _AcceptedFormatsCard extends StatelessWidget {
  const _AcceptedFormatsCard();

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Container(
      key: const ValueKey('manual-arxiv-accepted-formats'),
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: tokens.surface2,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: tokens.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(
            'Accepted formats',
            style: TextStyle(
              fontSize: 13,
              fontWeight: FontWeight.w700,
              color: tokens.ink2,
            ),
          ),
          const SizedBox(height: 10),
          for (final format in addPaperAcceptedFormats) ...<Widget>[
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Expanded(
                  child: Text(
                    format.value,
                    style: TextStyle(
                      fontSize: 13,
                      fontWeight: FontWeight.w600,
                      color: tokens.ink,
                    ),
                  ),
                ),
                Text(
                  format.label,
                  style: TextStyle(fontSize: 12, color: tokens.inkSoft),
                ),
              ],
            ),
            const SizedBox(height: 8),
          ],
        ],
      ),
    );
  }
}

/// Menampilkan kartu informasi dengan ikon dan aksi opsional.
class _InfoCard extends StatelessWidget {
  const _InfoCard({
    super.key,
    required this.icon,
    required this.title,
    required this.message,
    this.actionKey,
    this.actionLabel,
    this.onAction,
  });

  final IconData icon;
  final String title;
  final String message;
  final Key? actionKey;
  final String? actionLabel;
  final VoidCallback? onAction;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Container(
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        color: tokens.surface,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: tokens.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Container(
            width: 44,
            height: 44,
            decoration: BoxDecoration(
              color: tokens.surface2,
              shape: BoxShape.circle,
            ),
            child: Icon(icon, size: 22, color: tokens.inkSoft),
          ),
          const SizedBox(height: 12),
          Text(
            title,
            style: TextStyle(
              fontSize: 18,
              fontWeight: FontWeight.w700,
              color: tokens.ink,
            ),
          ),
          const SizedBox(height: 6),
          Text(
            message,
            style: TextStyle(fontSize: 13.5, height: 1.5, color: tokens.ink2),
          ),
          if (actionLabel != null) ...<Widget>[
            const SizedBox(height: 16),
            AppPrimaryButton(
              key: actionKey,
              label: actionLabel!,
              onPressed: onAction,
              expand: true,
            ),
          ],
        ],
      ),
    );
  }
}

/// Menampilkan pemilih lima format pipeline bawaan laporan.
class _FormatPicker extends StatelessWidget {
  const _FormatPicker({
    required this.selected,
    required this.enabled,
    required this.onSelected,
  });

  final String selected;
  final bool enabled;
  final ValueChanged<String> onSelected;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final versions = supportedPipelineVersions.toList(growable: false);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Row(
          crossAxisAlignment: CrossAxisAlignment.baseline,
          textBaseline: TextBaseline.alphabetic,
          children: <Widget>[
            Expanded(
              child: Text(
                'Report format',
                style: TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w600,
                  color: tokens.inkSoft,
                ),
              ),
            ),
            Text(
              'Default from Settings',
              style: TextStyle(fontSize: 12, color: tokens.inkSoft),
            ),
          ],
        ),
        const SizedBox(height: 10),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: <Widget>[
            for (final version in versions)
              AppChip(
                key: ValueKey('manual-arxiv-format-$version'),
                label: reportFormatLabels[version] ?? version,
                tone: AppChipTone.format,
                selected: selected == version,
                onTap: enabled ? () => onSelected(version) : null,
              ),
          ],
        ),
      ],
    );
  }
}

/// Menampilkan pesan batas harian tanpa angka kuota karena backend tidak mengeksposnya.
class _DailyLimitCard extends StatelessWidget {
  const _DailyLimitCard();

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Container(
      key: const ValueKey('manual-arxiv-daily-limit'),
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        color: tokens.terracottaTint,
        borderRadius: BorderRadius.circular(16),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Row(
            children: <Widget>[
              Icon(Icons.error_outline, size: 18, color: tokens.terracottaText),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  'Daily limit reached',
                  style: TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w700,
                    color: tokens.terracottaText,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Text(
            'You have reached today\'s report limit. Generating opens again '
            'tomorrow. Reports already running will finish as normal.',
            style: TextStyle(fontSize: 13, height: 1.5, color: tokens.ink2),
          ),
        ],
      ),
    );
  }
}

/// Menampilkan bilah aksi bawah dengan tombol utama dan keterangan.
class _ActionBar extends StatelessWidget {
  const _ActionBar({
    this.buttonKey,
    this.label,
    this.loading = false,
    this.onPressed,
    required this.hint,
  });

  final Key? buttonKey;
  final String? label;
  final bool loading;
  final VoidCallback? onPressed;
  final String hint;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 20),
      decoration: BoxDecoration(
        color: tokens.background,
        border: Border(top: BorderSide(color: tokens.border)),
      ),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          if (label != null)
            AppPrimaryButton(
              key: buttonKey,
              label: label!,
              loading: loading,
              onPressed: onPressed,
              expand: true,
            ),
          if (label != null) const SizedBox(height: 8),
          Text(
            hint,
            textAlign: TextAlign.center,
            style: TextStyle(fontSize: 12, color: tokens.inkSoft),
          ),
        ],
      ),
    );
  }
}
