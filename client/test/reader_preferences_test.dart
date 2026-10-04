// Purpose: verify S6-T09 reader theme, text scale, persistence, and accessibility.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/features/reader/reader_models.dart';
import 'package:cortex_research_client/features/reader/reader_preferences.dart';
import 'package:cortex_research_client/features/reader/reader_screen.dart';
import 'package:cortex_research_client/features/reader/reader_view_model.dart';
import 'package:cortex_research_client/features/settings/settings_controller.dart';
import 'package:cortex_research_client/features/settings/settings_models.dart';
import 'package:cortex_research_client/features/settings/settings_screen.dart';

void main() {
  const settings = SettingsSnapshot(
    timezone: 'Asia/Jakarta',
    fetchTime: '08:00',
    notificationTime: '09:00',
    goal: 'Goal valid',
    topic: 'Topic valid',
    category: 'machine-learning',
    trainingHelp: true,
  );

  test(
    'reader preferences persist theme and clamp text scale to 200%',
    () async {
      final repository = FakeReaderPreferencesRepository();
      final store = ReaderPreferencesStore(repository: repository);

      await store.setTheme(ReaderTheme.sepia);
      await store.setFontScale(2.5);

      final restored = ReaderPreferencesStore(repository: repository);
      await restored.restore();

      expect(restored.preferences.theme, ReaderTheme.sepia);
      expect(restored.preferences.fontScale, 2.0);
    },
  );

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

  testWidgets('settings exposes theme and accessible text scale controls', (
    tester,
  ) async {
    final store = ReaderPreferencesStore(
      repository: FakeReaderPreferencesRepository(),
    );
    final controller = SettingsController(
      repository: FakeSettingsRepository(saved: settings),
      initial: settings,
    );

    await tester.pumpWidget(
      MaterialApp(
        home: SettingsScreen(controller: controller, readerPreferences: store),
      ),
    );

    expect(find.byKey(const ValueKey('settings-reader-theme')), findsOneWidget);
    expect(
      find.byKey(const ValueKey('settings-reader-font-scale')),
      findsOneWidget,
    );
    expect(find.text('Ukuran teks: 100%'), findsOneWidget);

    await tester.ensureVisible(
      find.byKey(const ValueKey('settings-reader-theme')),
    );
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('settings-reader-theme')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Sepia'));
    await tester.pump();
    expect(store.preferences.theme, ReaderTheme.sepia);

    await store.setFontScale(2.0);
    await tester.pump();
    expect(find.text('Ukuran teks: 200%'), findsOneWidget);
    final semantics = tester.ensureSemantics();
    final sliderSemantics = tester.getSemantics(
      find.byKey(const ValueKey('settings-reader-font-scale')),
    );
    expect(sliderSemantics.label, contains('Ukuran teks reader 200 persen'));
    semantics.dispose();
  });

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

    expect(find.text('Tema: Gelap'), findsOneWidget);
    expect(find.text(report.title), findsWidgets);
    expect(tester.takeException(), isNull);
    viewModel.dispose();
  });
}
