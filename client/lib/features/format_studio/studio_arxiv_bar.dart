/// Bilah pill horizontal kompak untuk paper arXiv contoh pada Custom Format Studio.
library;

import 'package:flutter/material.dart';
import '../../core/theme/app_theme_tokens.dart';

/// Menampilkan daftar pill contoh arXiv yang aktif dengan aksi tambah dan hapus.
class StudioArxivBar extends StatelessWidget {
  /// Mengikat data contoh paper, status aktif, dan callback interaksi.
  const StudioArxivBar({
    super.key,
    required this.examples,
    required this.active,
    this.pendingReferences = const <String>[],
    this.onAddExample,
    this.onRemoveExample,
  });

  final List<Map<String, Object?>> examples;
  final List<String> pendingReferences;
  final bool active;
  final VoidCallback? onAddExample;
  final ValueChanged<String>? onRemoveExample;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final theme = Theme.of(context);
    final primary = theme.colorScheme.primary;
    final pendingOnly = pendingReferences.where((pending) {
      final base = pending.split('v').first;
      return !examples.any((item) {
        final existing = item['reference'] as String? ?? '';
        return existing == pending || existing.split('v').first == base;
      });
    }).toList();
    final totalCount = examples.length + pendingOnly.length;

    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
      decoration: BoxDecoration(
        color: tokens.background,
        border: Border(bottom: BorderSide(color: tokens.borderSoft)),
      ),
      child: SizedBox(
        height: 34,
        child: ListView(
          scrollDirection: Axis.horizontal,
          children: [
            for (final example in examples) ...[
              _buildExamplePill(context, tokens, primary, example),
              const SizedBox(width: 8),
            ],
            for (final pending in pendingOnly) ...[
              _buildPendingPill(context, tokens, primary, pending),
              const SizedBox(width: 8),
            ],
            if (totalCount < 3) _buildAddPill(context, tokens, totalCount),
          ],
        ),
      ),
    );
  }

  /// Membangun pill individual untuk satu paper arXiv yang telah dipilih.
  Widget _buildExamplePill(
    BuildContext context,
    AppThemeTokens tokens,
    Color primary,
    Map<String, Object?> example,
  ) {
    final reference = example['reference'] as String? ?? '';
    final title = example['title'] as String? ?? reference;
    final category = example['category_key'] as String? ?? 'arXiv';

    return Container(
      constraints: const BoxConstraints(maxWidth: 220),
      padding: const EdgeInsets.fromLTRB(8, 4, 4, 4),
      decoration: BoxDecoration(
        color: tokens.surface,
        border: Border.all(color: tokens.borderSoft),
        borderRadius: BorderRadius.circular(20),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
            decoration: BoxDecoration(
              color: primary.withValues(alpha: 0.12),
              borderRadius: BorderRadius.circular(10),
            ),
            child: Text(
              category,
              style: TextStyle(
                fontSize: 10,
                fontWeight: FontWeight.w600,
                color: primary,
              ),
            ),
          ),
          const SizedBox(width: 6),
          Flexible(
            child: Text(
              title,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                fontSize: 12,
                fontWeight: FontWeight.w500,
                color: tokens.ink,
              ),
            ),
          ),
          const SizedBox(width: 4),
          InkWell(
            borderRadius: BorderRadius.circular(12),
            onTap: active || onRemoveExample == null
                ? null
                : () => onRemoveExample!(reference),
            child: Padding(
              padding: const EdgeInsets.all(2),
              child: Icon(Icons.close, size: 14, color: tokens.ink2),
            ),
          ),
        ],
      ),
    );
  }

  /// Membangun pill sementara untuk paper arXiv yang sedang diekstraksi di background.
  Widget _buildPendingPill(
    BuildContext context,
    AppThemeTokens tokens,
    Color primary,
    String reference,
  ) {
    return Container(
      constraints: const BoxConstraints(maxWidth: 220),
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: tokens.surface,
        border: Border.all(color: primary.withValues(alpha: 0.35)),
        borderRadius: BorderRadius.circular(20),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          SizedBox(
            width: 12,
            height: 12,
            child: CircularProgressIndicator(strokeWidth: 1.8, color: primary),
          ),
          const SizedBox(width: 6),
          Flexible(
            child: Text(
              'Memuat $reference…',
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                fontSize: 12,
                fontWeight: FontWeight.w500,
                color: tokens.ink2,
              ),
            ),
          ),
        ],
      ),
    );
  }

  /// Membangun pill tombol tambah paper arXiv jika jumlah contoh kurang dari tiga.
  Widget _buildAddPill(
    BuildContext context,
    AppThemeTokens tokens,
    int totalCount,
  ) {
    final label = totalCount == 0 ? 'Add examples' : 'arXiv';
    return InkWell(
      borderRadius: BorderRadius.circular(20),
      onTap: active ? null : onAddExample,
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
        decoration: BoxDecoration(
          color: tokens.surface.withValues(alpha: 0.5),
          border: Border.all(
            color: tokens.borderSoft,
            style: BorderStyle.solid,
          ),
          borderRadius: BorderRadius.circular(20),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.add, size: 14, color: tokens.ink2),
            const SizedBox(width: 4),
            Text(
              label,
              style: TextStyle(
                fontSize: 12,
                fontWeight: FontWeight.w500,
                color: tokens.ink2,
              ),
            ),
          ],
        ),
      ),
    );
  }
}
