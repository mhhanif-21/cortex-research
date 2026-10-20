// Menampilkan FAQ yang dapat dicari dan diperluas tanpa memerlukan backend.
// Seluruh pertanyaan dan jawaban berasal dari copy board FAQ yang disetujui.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_fields.dart';
import '../../core/ui/app_state_views.dart';
import 'help_content.dart';
import 'help_scaffold.dart';

/// Layar FAQ dengan kotak pencarian dan daftar jawaban yang dapat diperluas.
class FaqScreen extends StatefulWidget {
  /// Membuat layar FAQ dengan aksi kembali opsional.
  const FaqScreen({super.key, this.onBack});

  final VoidCallback? onBack;

  @override
  State<FaqScreen> createState() => _FaqScreenState();
}

class _FaqScreenState extends State<FaqScreen> {
  final TextEditingController _search = TextEditingController();
  final Set<int> _expanded = <int>{0};
  String _query = '';

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final entries = HelpContent.searchFaq(_query);
    final hasQuery = _query.trim().isNotEmpty;
    return HelpScaffold(
      title: 'Help and FAQ',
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
          if (hasQuery && entries.isEmpty)
            const AppEmptyState(
              icon: Icons.search_off,
              title: 'No answer found',
              message: 'Try a different word, or open the user guide.',
            )
          else
            ..._buildGroups(entries),
          const SizedBox(height: 24),
        ],
      ),
    );
  }

  /// Menyusun daftar item FAQ terkelompok menurut kategori.
  List<Widget> _buildGroups(List<HelpFaqEntry> entries) {
    final widgets = <Widget>[];
    String? currentCategory;
    for (final entry in entries) {
      if (entry.category != currentCategory) {
        currentCategory = entry.category;
        widgets.add(HelpSectionLabel(label: entry.category));
      }
      final index = HelpContent.faqEntries.indexOf(entry);
      widgets.add(
        _FaqItem(
          entry: entry,
          expanded: _expanded.contains(index),
          onToggle: () => setState(() {
            if (!_expanded.remove(index)) _expanded.add(index);
          }),
        ),
      );
    }
    return widgets;
  }
}

/// Menampilkan satu pertanyaan FAQ dengan jawaban yang dapat dibuka.
class _FaqItem extends StatelessWidget {
  const _FaqItem({
    required this.entry,
    required this.expanded,
    required this.onToggle,
  });

  final HelpFaqEntry entry;
  final bool expanded;
  final VoidCallback onToggle;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Container(
      margin: const EdgeInsets.symmetric(horizontal: 20),
      decoration: BoxDecoration(
        border: Border(top: BorderSide(color: tokens.borderSoft)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          InkWell(
            onTap: onToggle,
            child: Container(
              constraints: const BoxConstraints(minHeight: 56),
              padding: const EdgeInsets.symmetric(vertical: 10),
              child: Row(
                children: <Widget>[
                  Expanded(
                    child: Text(
                      entry.question,
                      style: TextStyle(
                        fontSize: 15,
                        fontWeight: expanded
                            ? FontWeight.w700
                            : FontWeight.w600,
                        color: tokens.ink,
                      ),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Icon(
                    expanded ? Icons.expand_less : Icons.expand_more,
                    size: 18,
                    color: expanded ? tokens.copper : tokens.inkSoft,
                  ),
                ],
              ),
            ),
          ),
          if (expanded)
            Padding(
              padding: const EdgeInsets.only(right: 24, bottom: 14),
              child: Text(
                entry.answer,
                style: TextStyle(fontSize: 14, height: 1.6, color: tokens.ink2),
              ),
            ),
        ],
      ),
    );
  }
}
