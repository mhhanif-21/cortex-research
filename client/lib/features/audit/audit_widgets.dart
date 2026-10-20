// Menyediakan komponen bersama layar audit: kartu paper, chip, dan label tanggal.
// Seluruh warna memakai token tema agar enam kombinasi tema berlaku otomatis.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';

const _weekdayAbbreviations = <String>[
  'Mon',
  'Tue',
  'Wed',
  'Thu',
  'Fri',
  'Sat',
  'Sun',
];

const _monthAbbreviations = <String>[
  'Jan',
  'Feb',
  'Mar',
  'Apr',
  'May',
  'Jun',
  'Jul',
  'Aug',
  'Sep',
  'Oct',
  'Nov',
  'Dec',
];

/// Memformat tanggal kelompok menjadi "Tue 13 Oct".
String auditGroupDateLabel(DateTime value) {
  final weekday = _weekdayAbbreviations[value.weekday - 1];
  final month = _monthAbbreviations[value.month - 1];
  return '$weekday ${value.day} $month';
}

/// Memformat tanggal ringkas menjadi "13 Oct".
String auditShortDate(DateTime value) =>
    '${value.day} ${_monthAbbreviations[value.month - 1]}';

/// Menampilkan kartu satu paper audit dengan metadata, alasan, dan aksi.
class AuditPaperCard extends StatelessWidget {
  /// Membuat kartu paper dengan chip kategori, judul, meta, dan alasan.
  const AuditPaperCard({
    super.key,
    required this.title,
    this.authors = const <String>[],
    this.category,
    this.arxivId,
    this.meta,
    this.statusLabel,
    this.reason,
    this.reasonKey,
    this.trailing,
    this.onTap,
  });

  final String title;
  final List<String> authors;
  final String? category;
  final String? arxivId;
  final String? meta;
  final String? statusLabel;
  final String? reason;
  final Key? reasonKey;
  final Widget? trailing;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final authorLine = authors.isEmpty ? null : authors.join(', ');
    final content = Container(
      padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 14),
      decoration: BoxDecoration(
        border: Border(top: BorderSide(color: tokens.borderSoft)),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Row(
                  children: <Widget>[
                    if (category != null && category!.isNotEmpty) ...<Widget>[
                      AppChip(label: category!),
                      const SizedBox(width: 8),
                    ],
                    if (arxivId != null && arxivId!.isNotEmpty)
                      Flexible(
                        child: Text(
                          'arXiv $arxivId',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 11.5,
                            color: tokens.inkSoft,
                          ),
                        ),
                      ),
                  ],
                ),
                if (statusLabel != null && statusLabel!.isNotEmpty) ...<Widget>[
                  const SizedBox(height: 6),
                  AppChip(label: statusLabel!, tone: AppChipTone.status),
                ],
                const SizedBox(height: 6),
                Text(
                  title,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w600,
                    height: 1.3,
                    color: tokens.ink,
                  ),
                ),
                if (authorLine != null) ...<Widget>[
                  const SizedBox(height: 3),
                  Text(
                    authorLine,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 12.5, color: tokens.inkSoft),
                  ),
                ],
                if (meta != null && meta!.isNotEmpty) ...<Widget>[
                  const SizedBox(height: 3),
                  Text(
                    meta!,
                    style: TextStyle(fontSize: 12, color: tokens.inkSoft),
                  ),
                ],
                if (reason != null && reason!.trim().isNotEmpty) ...<Widget>[
                  const SizedBox(height: 6),
                  Text(
                    reason!.trim(),
                    key: reasonKey,
                    style: TextStyle(
                      fontSize: 13,
                      height: 1.45,
                      color: tokens.ink2,
                    ),
                  ),
                ],
              ],
            ),
          ),
          if (trailing != null) ...<Widget>[
            const SizedBox(width: 12),
            trailing!,
          ],
        ],
      ),
    );
    if (onTap == null) return content;
    return InkWell(onTap: onTap, child: content);
  }
}
