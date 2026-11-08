/// Ringkasan aturan format yang dapat dipahami tanpa menampilkan skema internal.
library;

import 'package:flutter/material.dart';
import '../../core/api/json_codec.dart';

/// Menampilkan aturan bagian, cakupan, panjang dan kebijakan visual dari data asli.
class FormatRulesView extends StatelessWidget {
  /// Memakai satu spesifikasi yang telah dibaca dari room atau revisi terbit.
  const FormatRulesView({super.key, required this.specification});
  final Map<String, Object?> specification;

  @override
  Widget build(BuildContext context) {
    final sections = (specification['sections'] as List? ?? const [])
        .map(requireJsonObject)
        .toList();
    final titles = {for (final item in sections) item['id']: item['title']};
    final rules = specification['length_rules'] as List? ?? const [];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          specification['name'] as String? ?? 'Report format',
          style: Theme.of(context).textTheme.titleMedium,
        ),
        const SizedBox(height: 8),
        if (specification['language'] case final String language)
          Text('Report language: $language'),
        if ((specification['overview'] as String? ??
                specification['instructions'] as String? ??
                '')
            .isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text(
              specification['overview'] as String? ??
                  specification['instructions'] as String? ??
                  '',
            ),
          ),
        for (final section in sections)
          Padding(
            padding: const EdgeInsets.only(top: 12),
            child: Card(
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      section['title'] as String? ?? '',
                      style: Theme.of(context).textTheme.titleSmall,
                    ),
                    const SizedBox(height: 6),
                    if ((section['description'] as String? ??
                            section['instructions'] as String? ??
                            '')
                        .isNotEmpty)
                      Text(
                        'Content Description: ${section['description'] as String? ?? section['instructions'] as String? ?? ''}',
                      ),
                    if ((section['user_notes'] as String? ?? '').isNotEmpty)
                      Padding(
                        padding: const EdgeInsets.only(top: 4),
                        child: Text(
                          'User Notes: ${section['user_notes']}',
                          style: TextStyle(
                            fontStyle: FontStyle.italic,
                            color: Theme.of(
                              context,
                            ).colorScheme.onSurfaceVariant,
                          ),
                        ),
                      ),
                    const SizedBox(height: 8),
                    Text(
                      '${section['min_words']}–${section['max_words']} words',
                    ),
                    if ((section['required_topics'] as List? ?? const [])
                        .isNotEmpty)
                      Text(
                        'Must cover: ${(section['required_topics'] as List).join(', ')}',
                      ),
                    if ((section['coverage_from'] as List? ?? const [])
                        .isNotEmpty)
                      Text(
                        'Addresses every point in: ${(section['coverage_from'] as List).map((id) => titles[id] ?? 'Related section').join(', ')}',
                      ),
                    if ((section['depends_on'] as List? ?? const []).isNotEmpty)
                      Text(
                        'Uses context from: ${(section['depends_on'] as List).map((id) => titles[id] ?? 'Related section').join(', ')}',
                      ),
                    Text('Figures: ${_policy(section['figures'])}'),
                    Text('Tables: ${_policy(section['tables'])}'),
                  ],
                ),
              ),
            ),
          ),
        for (final raw in rules)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Builder(
              builder: (_) {
                final rule = requireJsonObject(raw);
                return Text(
                  '${titles[rule['longer_section']] ?? 'Longer section'} must be at least '
                  '${rule['minimum_ratio']} times as long as ${titles[rule['shorter_section']] ?? 'the related section'}.',
                );
              },
            ),
          ),
      ],
    );
  }

  /// Menerjemahkan kebijakan visual menjadi keputusan pembacaan yang jelas.
  String _policy(Object? value) => switch (value) {
    'auto' => 'Include when helpful',
    'never' => 'Do not include',
    'required' => 'Required from the paper',
    'ask' => 'Ask before including',
    _ => 'Not specified',
  };
}
