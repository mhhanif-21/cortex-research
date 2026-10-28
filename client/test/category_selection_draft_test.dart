// Memverifikasi draft sementara dan penerapan pilihan per kategori.
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/features/settings/category_selection_draft.dart';

/// Menjaga batas Save final, identitas unik, serta isolasi dialog dan halaman.
void main() {
  final allowed = Set<String>.from(
    List.generate(15, (index) => 'subcategory-$index'),
  );
  test('draft allows eleven selections but final save is invalid', () {
    final draft = CategorySelectionDraft(initialKeys: {}, allowedKeys: allowed);
    for (final key in allowed.take(11)) {
      draft.toggle(key, true);
    }
    expect(draft.count, 11);
    expect(draft.validationMessage, contains('at most 10'));
    draft.toggle(allowed.first, false);
    expect(draft.count, 10);
    expect(draft.validationMessage, isNull);
    draft.toggle(allowed.first, true);
    expect(draft.count, 11);
  });
  test('group copy applies only on OK and preserves other groups', () {
    final draft = CategorySelectionDraft(
      initialKeys: {'subcategory-0', 'subcategory-14'},
      allowedKeys: allowed,
    );
    final group = {'subcategory-0', 'subcategory-1'};
    final dialog = draft.forGroup(group);
    dialog.toggle('subcategory-1', true);
    expect(dialog.isDirty, isTrue);
    expect(draft.selected, {'subcategory-0', 'subcategory-14'});
    draft.applyGroup(group, dialog.selected);
    expect(draft.selected, {
      'subcategory-0',
      'subcategory-1',
      'subcategory-14',
    });
    expect(draft.isDirty, isTrue);
  });
  test(
    'remove and reselect restores clean state without duplicate choices',
    () {
      final draft = CategorySelectionDraft(
        initialKeys: {'subcategory-0'},
        allowedKeys: allowed,
      );
      draft.toggle('subcategory-0', false);
      expect(draft.count, 0);
      expect(draft.validationMessage, isNotNull);
      draft.toggle('subcategory-0', true);
      draft.toggle('subcategory-0', true);
      expect(draft.count, 1);
      expect(draft.isDirty, isFalse);
      expect(() => draft.selected.add('subcategory-1'), throwsUnsupportedError);
    },
  );
  test('invalid group replacement leaves parent draft intact', () {
    final draft = CategorySelectionDraft(
      initialKeys: {'subcategory-0'},
      allowedKeys: allowed,
    );
    expect(
      () => draft.applyGroup({'subcategory-0'}, {'subcategory-14'}),
      throwsArgumentError,
    );
    expect(draft.selected, {'subcategory-0'});
    expect(() => draft.toggle('unknown', true), throwsArgumentError);
  });
}
