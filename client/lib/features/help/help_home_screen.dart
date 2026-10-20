// Menampilkan hub bantuan dengan pencarian lokal dan pintasan ke layar help.
// Seluruh destinasi diarahkan lewat callback agar lead dapat mengatur rute.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_fields.dart';
import '../../core/ui/app_state_views.dart';
import 'help_content.dart';
import 'help_scaffold.dart';

/// Layar pusat bantuan dengan pencarian, pelajaran, jawaban, dan kontak.
class HelpHomeScreen extends StatefulWidget {
  /// Membuat layar bantuan dengan callback navigasi opsional yang aman.
  const HelpHomeScreen({
    super.key,
    this.onOpenGuide,
    this.onOpenFaq,
    this.onOpenAbout,
    this.onOpenPrivacy,
    this.onOpenFeedback,
    this.onOpenReportProblem,
    this.onOpenData,
    this.onBack,
  });

  final VoidCallback? onOpenGuide;
  final VoidCallback? onOpenFaq;
  final VoidCallback? onOpenAbout;
  final VoidCallback? onOpenPrivacy;
  final VoidCallback? onOpenFeedback;
  final VoidCallback? onOpenReportProblem;
  final VoidCallback? onOpenData;
  final VoidCallback? onBack;

  @override
  State<HelpHomeScreen> createState() => _HelpHomeScreenState();
}

class _HelpHomeScreenState extends State<HelpHomeScreen> {
  final TextEditingController _search = TextEditingController();
  String _query = '';

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  /// Menyusun seluruh entri bantuan termasuk destinasi tambahan bila tersedia.
  List<_HelpEntry> _buildEntries() {
    final entries = <_HelpEntry>[
      _HelpEntry(
        section: 'Learn',
        title: HelpContent.learnItems[0].title,
        subtitle: HelpContent.learnItems[0].subtitle,
        onTap: widget.onOpenGuide,
      ),
      _HelpEntry(
        section: 'Learn',
        title: HelpContent.learnItems[1].title,
        subtitle: HelpContent.learnItems[1].subtitle,
        onTap: widget.onOpenGuide,
      ),
      _HelpEntry(
        section: 'Answers',
        title: HelpContent.answerItems[0].title,
        subtitle: HelpContent.answerItems[0].subtitle,
        onTap: widget.onOpenFaq,
      ),
      _HelpEntry(
        section: 'Contact',
        title: HelpContent.contactItems[0].title,
        subtitle: HelpContent.contactItems[0].subtitle,
        onTap: widget.onOpenFeedback,
      ),
    ];
    if (widget.onOpenReportProblem != null) {
      entries.add(
        _HelpEntry(
          section: 'Contact',
          title: 'Report a problem',
          subtitle: 'Tell us what looks wrong',
          onTap: widget.onOpenReportProblem,
        ),
      );
    }
    if (widget.onOpenAbout != null) {
      entries.add(
        _HelpEntry(
          section: 'More',
          title: 'About',
          subtitle: HelpContent.aboutName,
          onTap: widget.onOpenAbout,
        ),
      );
    }
    if (widget.onOpenPrivacy != null) {
      entries.add(
        _HelpEntry(
          section: 'More',
          title: 'Privacy policy',
          subtitle: HelpContent.privacyUpdated,
          onTap: widget.onOpenPrivacy,
        ),
      );
    }
    if (widget.onOpenData != null) {
      entries.add(
        _HelpEntry(
          section: 'More',
          title: 'Privacy and data',
          subtitle: 'What the app keeps and how to manage it',
          onTap: widget.onOpenData,
        ),
      );
    }
    return entries;
  }

  @override
  Widget build(BuildContext context) {
    final entries = _buildEntries()
        .where((entry) => entry.matches(_query))
        .toList(growable: false);
    final hasQuery = _query.trim().isNotEmpty;
    return HelpScaffold(
      title: 'Help',
      onBack: widget.onBack,
      child: ListView(
        padding: EdgeInsets.zero,
        children: <Widget>[
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
            child: AppSearchField(
              controller: _search,
              hint: 'Search help',
              onChanged: (value) => setState(() => _query = value),
            ),
          ),
          _QuickHelpBanner(onTap: widget.onOpenFaq),
          if (hasQuery && entries.isEmpty)
            const AppEmptyState(
              icon: Icons.search_off,
              title: 'No help found',
              message: 'Try a different word, or open the user guide.',
            )
          else
            ..._buildGroupedRows(entries),
          const SizedBox(height: 24),
        ],
      ),
    );
  }

  /// Menyusun baris entri terkelompok sesuai label bagian terurut.
  List<Widget> _buildGroupedRows(List<_HelpEntry> entries) {
    final rows = <Widget>[];
    String? currentSection;
    for (final entry in entries) {
      if (entry.section != currentSection) {
        currentSection = entry.section;
        rows.add(HelpSectionLabel(label: entry.section));
      }
      rows.add(
        HelpLinkRow(
          title: entry.title,
          subtitle: entry.subtitle,
          onTap: entry.onTap,
        ),
      );
    }
    return rows;
  }
}

/// Menyimpan satu entri bantuan beserta bagian dan aksi tanya.
class _HelpEntry {
  /// Membuat entri bantuan dengan bagian, judul, dan aksi tap.
  const _HelpEntry({
    required this.section,
    required this.title,
    required this.subtitle,
    required this.onTap,
  });

  final String section;
  final String title;
  final String? subtitle;
  final VoidCallback? onTap;

  /// Menandakan entri cocok dengan kueri pencarian pengguna.
  bool matches(String query) {
    final normalized = query.trim().toLowerCase();
    if (normalized.isEmpty) return true;
    return title.toLowerCase().contains(normalized) ||
        (subtitle?.toLowerCase().contains(normalized) ?? false);
  }
}

/// Kartu bantuan cepat untuk laporan yang gagal sesuai board HelpHome.
class _QuickHelpBanner extends StatelessWidget {
  const _QuickHelpBanner({this.onTap});

  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final content = Container(
      margin: const EdgeInsets.fromLTRB(20, 16, 20, 0),
      padding: const EdgeInsets.symmetric(vertical: 14),
      decoration: BoxDecoration(
        border: Border(
          top: BorderSide(color: tokens.border),
          bottom: BorderSide(color: tokens.border),
        ),
      ),
      child: Row(
        children: <Widget>[
          Container(
            width: 36,
            height: 36,
            decoration: BoxDecoration(
              color: tokens.terracottaTint,
              shape: BoxShape.circle,
            ),
            child: Icon(
              Icons.info_outline,
              size: 18,
              color: tokens.terracottaText,
            ),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  HelpContent.quickHelpTitle,
                  style: TextStyle(
                    fontSize: 14,
                    fontWeight: FontWeight.w600,
                    color: tokens.ink,
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  HelpContent.quickHelpSubtitle,
                  style: TextStyle(fontSize: 13, color: tokens.inkSoft),
                ),
              ],
            ),
          ),
          const SizedBox(width: 8),
          Icon(Icons.chevron_right, size: 16, color: tokens.inkSoft),
        ],
      ),
    );
    if (onTap == null) return content;
    return Semantics(
      button: true,
      child: InkWell(onTap: onTap, child: content),
    );
  }
}
