// Memverifikasi OK dan Back hanya memutasi working copy dialog kategori.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/features/settings/settings_workflow_models.dart';
import 'package:cortex_research_client/features/settings/subcategory_selection_dialog.dart';

/// Memeriksa guard Back dan penerapan draft tanpa request penyimpanan.
void main() {
  final group = CategoryCatalogGroup(
    key: 'science',
    name: 'Science',
    subcategories: List.generate(
      12,
      (index) => CategoryCatalogSubcategory(
        key: 'key-$index',
        name: 'Subcategory $index',
        arxivCategory: 'cs.$index',
        parentKey: 'science',
      ),
    ),
  );
  for (final discard in [false, true]) {
    testWidgets('Back confirms dirty dialog discard=$discard', (tester) async {
      Set<String>? result;
      await tester.pumpWidget(
        MaterialApp(
          home: Builder(
            builder: (context) => TextButton(
              onPressed: () async {
                result = await showSubcategorySelectionDialog(
                  context,
                  group: group,
                  selected: {},
                );
              },
              child: const Text('Open'),
            ),
          ),
        ),
      );
      await tester.tap(find.text('Open'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('subcategory-option-key-0')));
      await tester.pump();
      await tester.tap(find.byKey(const ValueKey('subcategory-back')));
      await tester.pumpAndSettle();
      expect(find.text('Discard changes?'), findsOneWidget);
      await tester.tap(find.text(discard ? 'Discard changes' : 'Keep editing'));
      await tester.pumpAndSettle();
      if (!discard) {
        expect(
          tester
              .widget<CheckboxListTile>(
                find.byKey(const ValueKey('subcategory-option-key-0')),
              )
              .value,
          isTrue,
        );
        await tester.tap(find.byKey(const ValueKey('subcategory-ok')));
        await tester.pumpAndSettle();
        expect(result, {'key-0'});
      } else {
        expect(result, isNull);
        expect(find.byKey(const ValueKey('subcategory-ok')), findsNothing);
      }
    });
  }
}
