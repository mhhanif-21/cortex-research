// Memverifikasi pilihan lintas tab, validasi Save final dan guard halaman.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/features/settings/category_selection_screen.dart';
import 'package:cortex_research_client/features/settings/settings_workflow_models.dart';

/// Menjaga satu draft bersama sampai penyimpanan akhir berhasil.
void main() {
  final catalog = CategoryCatalog(
    source: 'test-boundary',
    groups: List.generate(
      2,
      (group) => CategoryCatalogGroup(
        key: 'group-$group',
        name: 'Group $group',
        subcategories: List.generate(
          6,
          (index) => CategoryCatalogSubcategory(
            key: 'key-${group * 6 + index}',
            name: 'Topic ${group * 6 + index}',
            arxivCategory: 'cs.${group * 6 + index}',
            parentKey: 'group-$group',
          ),
        ),
      ),
    ),
  );
  testWidgets(
    'global selection can exceed ten and Selected removal updates the same draft',
    (tester) async {
      final saved = <List<String>>[];
      await tester.pumpWidget(
        MaterialApp(
          home: CategorySelectionScreen(
            catalog: catalog,
            initialKeys: {},
            onSave: (keys) async {
              saved.add(keys);
            },
          ),
        ),
      );
      await tester.enterText(
        find.byKey(const ValueKey('category-global-search')),
        'Topic',
      );
      await tester.pumpAndSettle();
      for (var index = 0; index < 11; index++) {
        final option = find.byKey(ValueKey('search-key-$index'));
        await tester.scrollUntilVisible(
          option,
          150,
          scrollable: find.byType(Scrollable).last,
        );
        await tester.tap(option);
        await tester.pump();
      }
      expect(find.text('11/10 selected'), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('category-selection-save')));
      await tester.pump();
      expect(saved, isEmpty);
      expect(find.textContaining('at most 10'), findsOneWidget);
      await tester.tap(find.text('Selected'));
      await tester.pumpAndSettle();
      final row = find.byKey(const ValueKey('selected-key-0'));
      await tester.tap(
        find.descendant(of: row, matching: find.byType(IconButton)),
      );
      await tester.pump();
      expect(find.text('10/10 selected'), findsOneWidget);
      expect(saved, isEmpty);
      await tester.tap(find.text('Categories'));
      await tester.pumpAndSettle();
      await tester.scrollUntilVisible(
        find.byKey(const ValueKey('search-key-0')),
        -150,
        scrollable: find.byType(Scrollable).last,
      );
      expect(
        tester
            .widget<CheckboxListTile>(
              find.byKey(const ValueKey('search-key-0')),
            )
            .value,
        isFalse,
      );
    },
  );
  testWidgets('failed save retains selection and reports error', (
    tester,
  ) async {
    var calls = 0;
    await tester.pumpWidget(
      MaterialApp(
        home: CategorySelectionScreen(
          catalog: catalog,
          initialKeys: {'key-0'},
          onSave: (_) async {
            calls++;
            throw const SettingsWorkflowFailure('Save failed');
          },
        ),
      ),
    );
    await tester.tap(find.byKey(const ValueKey('category-selection-save')));
    await tester.pumpAndSettle();
    expect(calls, 1);
    expect(find.text('Save failed'), findsOneWidget);
    expect(find.text('1/10 selected'), findsOneWidget);
  });
  testWidgets(
    'parent Back confirms discard and Keep editing retains the draft',
    (tester) async {
      var calls = 0;
      await tester.pumpWidget(
        MaterialApp(
          home: Builder(
            builder: (context) => TextButton(
              onPressed: () => Navigator.of(context).push(
                MaterialPageRoute<void>(
                  builder: (_) => CategorySelectionScreen(
                    catalog: catalog,
                    initialKeys: {},
                    onSave: (_) async {
                      calls++;
                    },
                  ),
                ),
              ),
              child: const Text('Open'),
            ),
          ),
        ),
      );
      await tester.tap(find.text('Open'));
      await tester.pumpAndSettle();
      await tester.enterText(
        find.byKey(const ValueKey('category-global-search')),
        'Topic 0',
      );
      await tester.pump();
      await tester.tap(find.byKey(const ValueKey('search-key-0')));
      await tester.pump();
      await tester.binding.handlePopRoute();
      await tester.pumpAndSettle();
      await tester.tap(find.text('Keep editing'));
      await tester.pumpAndSettle();
      expect(find.text('1/10 selected'), findsOneWidget);
      await tester.tap(find.byTooltip('Back'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Discard changes'));
      await tester.pumpAndSettle();
      expect(find.text('Open'), findsOneWidget);
      expect(calls, 0);
    },
  );
  testWidgets('final Save remains above the keyboard', (tester) async {
    tester.view.physicalSize = const Size(360, 800);
    tester.view.devicePixelRatio = 1;
    tester.view.viewInsets = const FakeViewPadding(bottom: 300);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetViewInsets);
    await tester.pumpWidget(
      MaterialApp(
        home: CategorySelectionScreen(
          catalog: catalog,
          initialKeys: {'key-0'},
          onSave: (_) async {},
        ),
      ),
    );
    await tester.pumpAndSettle();
    final button = find.byKey(const ValueKey('category-selection-save'));
    expect(tester.getBottomRight(button).dy, lessThanOrEqualTo(500));
    expect(tester.takeException(), isNull);
  });
}
