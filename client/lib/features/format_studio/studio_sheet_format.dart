/// Lembar artefak Format Space untuk melihat spesifikasi format laporan terstruktur.
library;

import 'package:flutter/material.dart';
import '../../core/api/json_codec.dart';
import '../../core/theme/app_theme_tokens.dart';

/// Menampilkan lembar bawah interaktif untuk spesifikasi format laporan.
class StudioSheetFormat extends StatelessWidget {
  /// Mengikat snapshot spesifikasi, versi spesifikasi, dan aksi interaksi pengguna.
  const StudioSheetFormat({
    super.key,
    required this.specification,
    this.specVersion,
    this.onAskRevision,
    this.onSaveFormat,
  });

  final Map<String, Object?> specification;
  final int? specVersion;
  final ValueChanged<String>? onAskRevision;
  final VoidCallback? onSaveFormat;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final theme = Theme.of(context);
    final primary = theme.colorScheme.primary;

    final name = specification['name'] as String? ?? 'Format Rules';
    final language = specification['language'] as String? ?? 'Indonesian';
    final overview =
        specification['overview'] as String? ??
        specification['instructions'] as String? ??
        '';
    final sections = (specification['sections'] as List? ?? const [])
        .map(requireJsonObject)
        .toList();
    final versionLabel = 'v${specVersion ?? 1} Draft';

    return Container(
      decoration: BoxDecoration(
        color: tokens.surface,
        borderRadius: const BorderRadius.vertical(top: Radius.circular(28)),
        border: Border(top: BorderSide(color: tokens.borderSoft)),
      ),
      child: SafeArea(
        top: false,
        child: Column(
          children: [
            _buildHeader(context, tokens, primary, versionLabel, language),
            Expanded(
              child: ListView(
                padding: const EdgeInsets.fromLTRB(20, 16, 20, 24),
                children: [
                  _buildOverview(tokens, name, overview),
                  const SizedBox(height: 16),
                  for (var i = 0; i < sections.length; i++) ...[
                    _buildSectionBlock(tokens, primary, sections[i], i + 1),
                    const SizedBox(height: 16),
                  ],
                ],
              ),
            ),
            _buildBottomBar(context, tokens, primary),
          ],
        ),
      ),
    );
  }

  /// Membangun header lembar artefak dengan drag handle dan informasi versi.
  Widget _buildHeader(
    BuildContext context,
    AppThemeTokens tokens,
    Color primary,
    String versionLabel,
    String language,
  ) {
    return Container(
      padding: const EdgeInsets.fromLTRB(16, 10, 16, 12),
      decoration: BoxDecoration(
        color: tokens.surface,
        border: Border(bottom: BorderSide(color: tokens.borderSoft)),
      ),
      child: Column(
        children: [
          Container(
            width: 36,
            height: 4,
            margin: const EdgeInsets.only(bottom: 12),
            decoration: BoxDecoration(
              color: tokens.borderSoft,
              borderRadius: BorderRadius.circular(2),
            ),
          ),
          Row(
            children: [
              Container(
                width: 32,
                height: 32,
                decoration: BoxDecoration(
                  color: primary.withValues(alpha: 0.1),
                  borderRadius: BorderRadius.circular(8),
                ),
                child: Icon(Icons.tune, size: 18, color: primary),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Wrap(
                      spacing: 6,
                      runSpacing: 2,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: [
                        Text(
                          'Format Specification',
                          style: TextStyle(
                            fontSize: 13,
                            fontWeight: FontWeight.w600,
                            color: tokens.ink,
                          ),
                        ),
                        Container(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 6,
                            vertical: 1,
                          ),
                          decoration: BoxDecoration(
                            color: primary.withValues(alpha: 0.1),
                            borderRadius: BorderRadius.circular(4),
                          ),
                          child: Text(
                            versionLabel,
                            style: TextStyle(
                              fontSize: 10,
                              fontWeight: FontWeight.w600,
                              color: primary,
                            ),
                          ),
                        ),
                      ],
                    ),
                    Text(
                      'Struktur & Penjelasan Format Laporan',
                      style: TextStyle(fontSize: 11, color: tokens.ink2),
                    ),
                  ],
                ),
              ),
              IconButton(
                visualDensity: VisualDensity.compact,
                onPressed: () => Navigator.of(context).pop(),
                icon: Icon(Icons.close, size: 18, color: tokens.ink2),
              ),
            ],
          ),
          const SizedBox(height: 10),
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
            decoration: BoxDecoration(
              color: tokens.background,
              borderRadius: BorderRadius.circular(10),
            ),
            child: Wrap(
              spacing: 8,
              runSpacing: 4,
              alignment: WrapAlignment.spaceBetween,
              children: [
                Text(
                  'Format: Riset & Analisis',
                  style: TextStyle(
                    fontSize: 12,
                    fontWeight: FontWeight.w500,
                    color: tokens.ink,
                  ),
                ),
                Text(
                  'Bahasa: $language',
                  style: TextStyle(
                    fontSize: 12,
                    fontWeight: FontWeight.w600,
                    color: primary,
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  /// Membangun ringkasan awal format laporan.
  Widget _buildOverview(AppThemeTokens tokens, String name, String overview) {
    return Container(
      padding: const EdgeInsets.only(bottom: 12),
      decoration: BoxDecoration(
        border: Border(bottom: BorderSide(color: tokens.borderSoft)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            name,
            style: TextStyle(
              fontSize: 17,
              fontWeight: FontWeight.bold,
              color: tokens.ink,
            ),
          ),
          if (overview.isNotEmpty) ...[
            const SizedBox(height: 6),
            Text(
              overview,
              style: TextStyle(fontSize: 12.5, height: 1.5, color: tokens.ink2),
            ),
          ],
        ],
      ),
    );
  }

  /// Membangun blok seksi blueprint format laporan.
  Widget _buildSectionBlock(
    AppThemeTokens tokens,
    Color primary,
    Map<String, Object?> section,
    int index,
  ) {
    final title = section['title'] as String? ?? 'Section $index';
    final desc =
        section['description'] as String? ??
        section['instructions'] as String? ??
        '';
    final minWords = section['min_words'];
    final maxWords = section['max_words'];
    final figures = section['figures'] as String? ?? 'auto';
    final tables = section['tables'] as String? ?? 'auto';
    final notes = (section['user_notes'] as String? ?? '').trim();
    final requiredTopics = (section['required_topics'] as List? ?? const [])
        .map((e) => e.toString().trim())
        .where((e) => e.isNotEmpty)
        .toList();
    final numberPrefix = index < 10 ? '0$index' : '$index';

    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: tokens.background,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: tokens.borderSoft),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.center,
            children: [
              Expanded(
                child: Text(
                  '$numberPrefix. $title',
                  style: TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.bold,
                    color: tokens.ink,
                  ),
                ),
              ),
              if (minWords != null && maxWords != null)
                Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 8,
                    vertical: 3,
                  ),
                  decoration: BoxDecoration(
                    color: primary.withValues(alpha: 0.1),
                    borderRadius: BorderRadius.circular(12),
                  ),
                  child: Text(
                    '$minWords–$maxWords kata',
                    style: TextStyle(
                      fontSize: 10.5,
                      fontWeight: FontWeight.w600,
                      color: primary,
                    ),
                  ),
                ),
            ],
          ),
          if (desc.isNotEmpty) ...[
            const SizedBox(height: 8),
            Text(
              desc,
              style: TextStyle(fontSize: 12.5, height: 1.5, color: tokens.ink),
            ),
          ],
          if (requiredTopics.isNotEmpty) ...[
            const SizedBox(height: 10),
            Text(
              'POIN PEMBAHASAN BAGIAN INI:',
              style: TextStyle(
                fontSize: 10,
                fontWeight: FontWeight.w700,
                color: tokens.ink2,
                letterSpacing: 0.5,
              ),
            ),
            const SizedBox(height: 4),
            for (final topic in requiredTopics) _buildBullet(tokens, topic),
          ],
          const SizedBox(height: 10),
          Text(
            'KETERANGAN TABEL & GAMBAR:',
            style: TextStyle(
              fontSize: 10,
              fontWeight: FontWeight.w700,
              color: tokens.ink2,
              letterSpacing: 0.5,
            ),
          ),
          const SizedBox(height: 6),
          Wrap(
            spacing: 8,
            runSpacing: 6,
            children: [
              _buildVisualPolicyChip(
                tokens: tokens,
                primary: primary,
                icon: Icons.image_outlined,
                label: 'Gambar',
                policy: figures,
              ),
              _buildVisualPolicyChip(
                tokens: tokens,
                primary: primary,
                icon: Icons.table_chart_outlined,
                label: 'Tabel',
                policy: tables,
              ),
            ],
          ),
          if (notes.isNotEmpty) ...[
            const SizedBox(height: 10),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                color: primary.withValues(alpha: 0.06),
                borderRadius: BorderRadius.circular(10),
                border: Border.all(color: primary.withValues(alpha: 0.22)),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Icon(Icons.edit_note, size: 15, color: primary),
                      const SizedBox(width: 4),
                      Flexible(
                        child: Text(
                          'CATATAN KHUSUS PENGGUNA:',
                          style: TextStyle(
                            fontSize: 10,
                            fontWeight: FontWeight.w700,
                            color: primary,
                            letterSpacing: 0.4,
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 4),
                  Text(
                    notes,
                    style: TextStyle(
                      fontSize: 12,
                      height: 1.45,
                      color: tokens.ink,
                    ),
                  ),
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }

  /// Membangun chip status kebijakan gambar atau tabel pada satu bagian format.
  Widget _buildVisualPolicyChip({
    required AppThemeTokens tokens,
    required Color primary,
    required IconData icon,
    required String label,
    required String policy,
  }) {
    final (String statusText, bool enabled) = switch (policy) {
      'required' => ('Wajib disertakan', true),
      'auto' => ('Bisa diisi (Otomatis)', true),
      'ask' => ('Bisa diisi (Konfirmasi)', true),
      _ => ('Tidak disertakan', false),
    };
    final accent = enabled ? tokens.sage : tokens.ink2;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
      decoration: BoxDecoration(
        color: tokens.surface,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(
          color: enabled ? accent.withValues(alpha: 0.4) : tokens.borderSoft,
        ),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 14, color: accent),
          const SizedBox(width: 6),
          Flexible(
            child: Text(
              '$label: $statusText',
              style: TextStyle(
                fontSize: 11,
                fontWeight: FontWeight.w600,
                color: enabled ? tokens.ink : tokens.ink2,
              ),
            ),
          ),
        ],
      ),
    );
  }

  /// Membangun baris bullet teks kecil di dalam kontainer catatan.
  Widget _buildBullet(AppThemeTokens tokens, String text) {
    return Padding(
      padding: const EdgeInsets.only(top: 2),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('• ', style: TextStyle(fontSize: 11, color: tokens.ink2)),
          Expanded(
            child: Text(
              text,
              style: TextStyle(fontSize: 11.5, height: 1.4, color: tokens.ink2),
            ),
          ),
        ],
      ),
    );
  }

  /// Membangun bilah aksi bawah tersemat untuk revisi dan simpan format.
  Widget _buildBottomBar(
    BuildContext context,
    AppThemeTokens tokens,
    Color primary,
  ) {
    return Container(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
      decoration: BoxDecoration(
        color: tokens.surface,
        border: Border(top: BorderSide(color: tokens.borderSoft)),
      ),
      child: SizedBox(
        width: double.infinity,
        child: FilledButton.icon(
          style: FilledButton.styleFrom(
            padding: const EdgeInsets.symmetric(vertical: 11),
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(12),
            ),
          ),
          onPressed: () {
            Navigator.of(context).pop();
            onSaveFormat?.call();
          },
          icon: const Icon(Icons.check, size: 16),
          label: const Text(
            'Jadikan Custom Format',
            style: TextStyle(fontSize: 12),
          ),
        ),
      ),
    );
  }
}
