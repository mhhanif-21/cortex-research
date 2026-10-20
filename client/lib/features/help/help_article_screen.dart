// Menampilkan artikel satu bab User guide dengan navigasi bab sebelumnya/berikut.
// Seluruh isi artikel berasal dari copy board GuideArticle yang disetujui.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme.dart';
import 'help_guide_content.dart';
import 'help_scaffold.dart';

/// Layar artikel panduan dengan isi bab dan navigasi antar bab.
class GuideArticleScreen extends StatelessWidget {
  /// Membuat layar artikel dengan nomor bab dan aksi navigasi bab.
  const GuideArticleScreen({
    super.key,
    this.chapterNumber = 4,
    this.onOpenChapter,
    this.onBack,
  });

  final int chapterNumber;
  final ValueChanged<int>? onOpenChapter;
  final VoidCallback? onBack;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final chapter = HelpGuide.chapter(chapterNumber);
    final previous = chapter.number > 1
        ? HelpGuide.chapter(chapter.number - 1)
        : null;
    final next = chapter.number < HelpGuide.chapters.length
        ? HelpGuide.chapter(chapter.number + 1)
        : null;
    return HelpScaffold(
      title: 'User guide',
      onBack: onBack,
      bottom: _ChapterNavigation(
        previous: previous,
        next: next,
        onOpenChapter: onOpenChapter,
      ),
      child: ListView(
        padding: EdgeInsets.zero,
        children: <Widget>[
          Padding(
            padding: const EdgeInsets.fromLTRB(24, 12, 24, 0),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  'Chapter ${chapter.number} of '
                  '${HelpGuide.chapters.length}',
                  style: TextStyle(
                    fontSize: 12,
                    fontWeight: FontWeight.w600,
                    color: tokens.copper,
                  ),
                ),
                const SizedBox(height: 6),
                Text(
                  chapter.title,
                  style: AppTextStyles.serif(
                    fontSize: 26,
                    color: tokens.ink,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                const SizedBox(height: 12),
                Text(
                  chapter.intro,
                  style: TextStyle(
                    fontSize: 15,
                    height: 1.6,
                    color: tokens.ink2,
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 16),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 24),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                for (final section in chapter.sections)
                  _ArticleSectionView(section: section),
              ],
            ),
          ),
          const SizedBox(height: 32),
        ],
      ),
    );
  }
}

/// Menampilkan satu bagian artikel beserta catatan opsionalnya.
class _ArticleSectionView extends StatelessWidget {
  const _ArticleSectionView({required this.section});

  final HelpGuideSection section;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Container(
      padding: const EdgeInsets.symmetric(vertical: 12),
      decoration: BoxDecoration(
        border: Border(top: BorderSide(color: tokens.borderSoft)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(
            section.title,
            style: TextStyle(
              fontSize: 15,
              fontWeight: FontWeight.w700,
              color: tokens.ink,
            ),
          ),
          const SizedBox(height: 3),
          Text(
            section.body,
            style: TextStyle(fontSize: 14, height: 1.5, color: tokens.ink2),
          ),
          if (section.note != null) ...<Widget>[
            const SizedBox(height: 3),
            Text(
              section.note!,
              style: TextStyle(fontSize: 12, color: tokens.inkSoft),
            ),
          ],
        ],
      ),
    );
  }
}

/// Baris bawah untuk berpindah ke bab sebelumnya atau berikutnya.
class _ChapterNavigation extends StatelessWidget {
  const _ChapterNavigation({
    required this.previous,
    required this.next,
    required this.onOpenChapter,
  });

  final HelpGuideChapter? previous;
  final HelpGuideChapter? next;
  final ValueChanged<int>? onOpenChapter;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Container(
      padding: const EdgeInsets.fromLTRB(16, 10, 16, 16),
      decoration: BoxDecoration(
        color: tokens.background,
        border: Border(top: BorderSide(color: tokens.border)),
      ),
      child: Row(
        children: <Widget>[
          Expanded(
            child: _ChapterNavButton(
              label: 'Previous',
              title: previous?.title ?? 'Start of guide',
              icon: Icons.chevron_left,
              trailing: false,
              enabled: previous != null,
              onPressed: previous == null || onOpenChapter == null
                  ? null
                  : () => onOpenChapter!(previous!.number),
            ),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: _ChapterNavButton(
              label: 'Next',
              title: next?.title ?? 'End of guide',
              icon: Icons.chevron_right,
              trailing: true,
              enabled: next != null,
              onPressed: next == null || onOpenChapter == null
                  ? null
                  : () => onOpenChapter!(next!.number),
            ),
          ),
        ],
      ),
    );
  }
}

/// Tombol navigasi bab dengan label kecil di atas judul bab.
class _ChapterNavButton extends StatelessWidget {
  const _ChapterNavButton({
    required this.label,
    required this.title,
    required this.icon,
    required this.trailing,
    required this.enabled,
    required this.onPressed,
  });

  final String label;
  final String title;
  final IconData icon;
  final bool trailing;
  final bool enabled;
  final VoidCallback? onPressed;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final background = enabled ? tokens.copper : tokens.surface2;
    final foreground = enabled ? tokens.onCopper : tokens.inkFaint;
    final text = Column(
      crossAxisAlignment: trailing
          ? CrossAxisAlignment.end
          : CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        Text(
          label,
          style: TextStyle(
            fontSize: 11,
            fontWeight: FontWeight.w600,
            color: enabled ? foreground : tokens.inkSoft,
          ),
        ),
        Text(
          title,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: TextStyle(
            fontSize: 14,
            fontWeight: FontWeight.w700,
            color: enabled ? foreground : tokens.inkSoft,
          ),
        ),
      ],
    );
    return SizedBox(
      height: 52,
      child: FilledButton(
        onPressed: onPressed,
        style: FilledButton.styleFrom(
          backgroundColor: background,
          foregroundColor: foreground,
          disabledBackgroundColor: tokens.surface2,
          disabledForegroundColor: tokens.inkFaint,
          padding: const EdgeInsets.symmetric(horizontal: 12),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(14),
          ),
        ),
        child: Row(
          mainAxisAlignment: trailing
              ? MainAxisAlignment.end
              : MainAxisAlignment.start,
          children: trailing
              ? <Widget>[
                  Flexible(child: text),
                  const SizedBox(width: 6),
                  Icon(icon, size: 18),
                ]
              : <Widget>[
                  Icon(icon, size: 18),
                  const SizedBox(width: 6),
                  Flexible(child: text),
                ],
        ),
      ),
    );
  }
}
