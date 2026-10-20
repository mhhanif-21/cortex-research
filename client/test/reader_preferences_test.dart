// Purpose: verify S6-T09 reader theme, text scale, persistence, and accessibility.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/features/reader/reader_models.dart';
import 'support/fake_repositories.dart';
import 'support/fixtures.dart';
import 'package:cortex_research_client/features/reader/reader_preferences.dart';
import 'package:cortex_research_client/features/reader/reader_screen.dart';
import 'package:cortex_research_client/features/reader/reader_view_model.dart';

void main() {
  test(
    'reader persists light/dark theme, font family, and text scale',
    () async {
      final repository = FakeReaderPreferencesRepository();
      final store = ReaderPreferencesStore(repository: repository);

      await store.setTheme(ReaderTheme.dark);
      await store.setFontFamily('Serif');
      await store.setFontScale(2.5);

      final restored = ReaderPreferencesStore(repository: repository);
      await restored.restore();

      expect(restored.preferences.theme, ReaderTheme.dark);
      expect(restored.preferences.fontFamily, 'Serif');
      expect(restored.preferences.fontScale, 2.0);
    },
  );

  test('reader keeps sepia and normalises the legacy malam alias', () async {
    final store = ReaderPreferencesStore(
      repository: FakeReaderPreferencesRepository(),
      initial: const ReaderPreferences(theme: ReaderTheme.sepia),
    );

    expect(store.preferences.theme, ReaderTheme.sepia);
    await store.setTheme(ReaderTheme.malam);
    expect(store.preferences.theme, ReaderTheme.dark);
    await store.setTheme(ReaderTheme.sepia);
    expect(store.preferences.theme, ReaderTheme.sepia);

    final repository = FakeReaderPreferencesRepository();
    final persisted = ReaderPreferencesStore(repository: repository);
    await persisted.setTheme(ReaderTheme.sepia);
    await persisted.setLineHeight(ReaderLineHeight.spacious);
    await persisted.setContentWidth(ReaderContentWidth.wide);
    final restored = ReaderPreferencesStore(repository: repository);
    await restored.restore();
    expect(restored.preferences.theme, ReaderTheme.sepia);
    expect(restored.preferences.lineHeight, ReaderLineHeight.spacious);
    expect(restored.preferences.contentWidth, ReaderContentWidth.wide);
  });

  test(
    'reader theme tokens provide the required light, dark, sepia, and malam surfaces',
    () {
      expect(
        ReaderThemeTokens.forTheme(ReaderTheme.light).background,
        const Color(0xFFF7F3E9),
      );
      expect(
        ReaderThemeTokens.forTheme(ReaderTheme.dark).background,
        const Color(0xFF17191C),
      );
      expect(
        ReaderThemeTokens.forTheme(ReaderTheme.sepia).background,
        const Color(0xFFEDE0C8),
      );
      expect(
        ReaderThemeTokens.forTheme(ReaderTheme.malam).background,
        const Color(0xFF000000),
      );
    },
  );

  testWidgets('reader consumes shared preferences and scales its content', (
    tester,
  ) async {
    final report = ReaderFixtures.reports().first;
    final store = ReaderPreferencesStore(
      repository: FakeReaderPreferencesRepository(),
    );
    await store.setTheme(ReaderTheme.dark);
    await store.setFontScale(2.0);
    final viewModel = ReaderViewModel(
      repository: FakeReaderRepository(reports: <ReaderReport>[report]),
      reportId: report.id,
      preferencesStore: store,
    );

    await tester.pumpWidget(
      MaterialApp(home: ReaderScreen(viewModel: viewModel)),
    );
    await tester.pumpAndSettle();

    expect(find.text(report.title), findsWidgets);
    expect(tester.takeException(), isNull);
    viewModel.dispose();
  });

  testWidgets('reader appearance controls stay inside the reader', (
    tester,
  ) async {
    final report = ReaderFixtures.reports().first;
    final store = ReaderPreferencesStore(
      repository: FakeReaderPreferencesRepository(),
    );
    final viewModel = ReaderViewModel(
      repository: FakeReaderRepository(reports: <ReaderReport>[report]),
      reportId: report.id,
      preferencesStore: store,
    );

    await tester.pumpWidget(
      MaterialApp(home: ReaderScreen(viewModel: viewModel)),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Appearance'));
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('reader-theme')), findsOneWidget);
    expect(find.text('Light'), findsOneWidget);
    expect(find.text('Dark'), findsOneWidget);
    expect(find.text('Sepia'), findsOneWidget);
    expect(find.byKey(const ValueKey('reader-font-family')), findsOneWidget);
    expect(find.byKey(const ValueKey('reader-font-decrease')), findsOneWidget);
    expect(find.byKey(const ValueKey('reader-font-increase')), findsOneWidget);
    viewModel.dispose();
  });

  testWidgets('appearance sheet persists spacing, width, and reset defaults', (
    tester,
  ) async {
    final report = ReaderFixtures.reports().first;
    final repository = FakeReaderPreferencesRepository();
    final store = ReaderPreferencesStore(repository: repository);
    final viewModel = ReaderViewModel(
      repository: FakeReaderRepository(reports: <ReaderReport>[report]),
      reportId: report.id,
      preferencesStore: store,
    );

    await tester.pumpWidget(
      MaterialApp(home: ReaderScreen(viewModel: viewModel)),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Appearance'));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Relaxed'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Wide'));
    await tester.pumpAndSettle();
    expect(store.preferences.lineHeight, ReaderLineHeight.spacious);
    expect(store.preferences.contentWidth, ReaderContentWidth.wide);
    expect(
      find.byKey(const ValueKey('reader-appearance-preview')),
      findsOneWidget,
    );

    final reset = find.byKey(const ValueKey('reader-reset-defaults'));
    await tester.ensureVisible(reset);
    await tester.pumpAndSettle();
    await tester.tap(reset);
    await tester.pumpAndSettle();
    expect(store.preferences.theme, ReaderTheme.light);
    expect(store.preferences.fontFamily, 'System');
    expect(store.preferences.fontScale, 1.0);
    expect(store.preferences.lineHeight, ReaderLineHeight.comfortable);
    expect(store.preferences.contentWidth, ReaderContentWidth.standard);
    viewModel.dispose();
  });
}
