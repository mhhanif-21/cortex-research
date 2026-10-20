// Menyediakan panel opsi export PDF sesuai board handoff.
// Seluruh warna memakai token tema agar enam kombinasi tema berlaku otomatis.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_fields.dart';
import '../../core/ui/app_rows.dart';
import 'export_port.dart';
import 'export_report_context.dart';

/// Menampilkan opsi export PDF beserta aksi pembuatan berkas.
class ExportOptionsView extends StatelessWidget {
  /// Membuat panel opsi dengan konteks laporan dan callback perubahan.
  const ExportOptionsView({
    super.key,
    required this.options,
    required this.onChanged,
    required this.onCreate,
    this.report,
  });

  final ExportReportContext? report;
  final ExportOptions options;
  final ValueChanged<ExportOptions> onChanged;
  final VoidCallback onCreate;

  @override
  Widget build(BuildContext context) {
    final report = this.report;
    final tokens = context.appThemeTokens;
    return Column(
      key: const ValueKey('export-options'),
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Text(
          'Export PDF',
          style: TextStyle(
            fontSize: 20,
            fontWeight: FontWeight.w700,
            color: tokens.ink,
          ),
        ),
        if (report != null) ...<Widget>[
          const SizedBox(height: 4),
          Text(
            report.title,
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(fontSize: 14, color: tokens.ink2),
          ),
          if (report.summaryLine.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 2),
              child: Text(
                report.summaryLine,
                style: TextStyle(fontSize: 12.5, color: tokens.inkSoft),
              ),
            ),
        ],
        const SizedBox(height: 12),
        _SectionLabel('Background'),
        _AppearanceRow(
          label: 'Clean white',
          subtitle: 'Best for printing and sharing',
          selected: options.appearance == ExportAppearance.cleanWhite,
          onTap: () => onChanged(
            _copy(options, appearance: ExportAppearance.cleanWhite),
          ),
        ),
        _AppearanceRow(
          label: 'Match my theme',
          subtitle: 'Dark, same as Reader. Uses a lot of ink if printed.',
          selected: options.appearance == ExportAppearance.matchTheme,
          onTap: () => onChanged(
            _copy(options, appearance: ExportAppearance.matchTheme),
          ),
        ),
        _SectionLabel('Page size'),
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 4, 20, 4),
          child: AppSegmentedControl<ExportPageSize>(
            segments: const <ButtonSegment<ExportPageSize>>[
              ButtonSegment(value: ExportPageSize.a4, label: Text('A4')),
              ButtonSegment(
                value: ExportPageSize.letter,
                label: Text('Letter'),
              ),
            ],
            selected: <ExportPageSize>{options.pageSize},
            onSelectionChanged: (selection) =>
                onChanged(_copy(options, pageSize: selection.first)),
          ),
        ),
        if (report != null && report.highlightCount > 0) ...<Widget>[
          const SizedBox(height: 6),
          AppSwitchRow(
            title: 'Include highlights',
            subtitle:
                '${report.highlightCount} highlight'
                '${report.highlightCount == 1 ? '' : 's'} in this report',
            value: options.includeHighlights,
            onChanged: (value) =>
                onChanged(_copy(options, includeHighlights: value)),
          ),
        ],
        if (report?.estimatedPages != null)
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 12, 20, 0),
            child: Text(
              'About ${report!.estimatedPages} pages, with tables and figures.',
              style: TextStyle(fontSize: 12.5, color: tokens.inkSoft),
            ),
          ),
        const SizedBox(height: 16),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 20),
          child: AppPrimaryButton(
            key: const ValueKey('export-create'),
            label: 'Create PDF',
            expand: true,
            onPressed: onCreate,
          ),
        ),
      ],
    );
  }
}

/// Menyalin opsi export dengan perubahan terpilih.
ExportOptions _copy(
  ExportOptions options, {
  ExportAppearance? appearance,
  ExportPageSize? pageSize,
  bool? includeHighlights,
  bool? includeFigures,
}) => ExportOptions(
  pipelineVersion: options.pipelineVersion,
  appearance: appearance ?? options.appearance,
  pageSize: pageSize ?? options.pageSize,
  includeHighlights: includeHighlights ?? options.includeHighlights,
  includeFigures: includeFigures ?? options.includeFigures,
);

/// Menyusun label tampilan untuk pilihan appearance.
String exportAppearanceLabel(ExportAppearance appearance) =>
    appearance == ExportAppearance.cleanWhite ? 'Clean white' : 'Match theme';

/// Menyusun label tampilan untuk pilihan ukuran halaman.
String exportPageSizeLabel(ExportPageSize pageSize) =>
    pageSize == ExportPageSize.a4 ? 'A4' : 'Letter';

class _SectionLabel extends StatelessWidget {
  const _SectionLabel(this.label);

  final String label;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(20, 14, 20, 2),
      child: Text(
        label,
        style: TextStyle(
          fontSize: 12.5,
          fontWeight: FontWeight.w600,
          letterSpacing: 0.3,
          color: context.appThemeTokens.inkSoft,
        ),
      ),
    );
  }
}

class _AppearanceRow extends StatelessWidget {
  const _AppearanceRow({
    required this.label,
    required this.subtitle,
    required this.selected,
    required this.onTap,
  });

  final String label;
  final String subtitle;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return AppListRow(
      key: ValueKey('export-appearance-$label'),
      title: label,
      subtitle: subtitle,
      selected: selected,
      onTap: onTap,
      leading: Icon(
        selected ? Icons.radio_button_checked : Icons.radio_button_unchecked,
        size: 20,
        color: selected ? tokens.copper : tokens.inkFaint,
      ),
    );
  }
}
