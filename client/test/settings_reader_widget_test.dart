// Purpose: memverifikasi kontrol Settings yang ringkas dan batas katalog dinamis.
// Skenario mencakup pemilih waktu Material, pilihan kategori, dan preferensi reader.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/theme/app_appearance.dart';
import 'package:cortex_research_client/core/theme/app_appearance_scope.dart';
import 'package:cortex_research_client/features/reader/reader_preferences.dart';
import 'package:cortex_research_client/features/reader/reader_models.dart';
import 'package:cortex_research_client/features/settings/core_settings_workflow_repository.dart';
import 'package:cortex_research_client/features/settings/settings_workflow_screen.dart';

import 'support/settings_reader_support.dart';

void main() {
  testWidgets('settings exposes only daily schedule and active subcategories', (
    tester,
  ) async {
    final client = RecordingCoreApiClient(
      fetchResults: settingsReaderLoadResults(),
    );
    final repository = CoreSettingsWorkflowRepository(
      client: client,
      multipartClient: client,
      metadataFactory: settingsReaderMetadata,
    );
    final preferences = ReaderPreferencesStore(
      repository: SettingsReaderPreferencesDouble(),
    );
    await tester.pumpWidget(
      MaterialApp(
        home: CoreSettingsWorkflowScreen(
          repository: repository,
          readerPreferences: preferences,
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Settings'), findsOneWidget);
    expect(find.text('Daily research'), findsOneWidget);
    expect(find.text('Active subcategories'), findsOneWidget);
    expect(find.text('Reader appearance'), findsNothing);
    expect(find.text('Theme'), findsNothing);
    expect(find.text('Font'), findsNothing);
    expect(find.textContaining('Text size:'), findsNothing);
    expect(find.text('Goals'), findsNothing);
    expect(find.text('Model routes'), findsNothing);
    preferences.dispose();
  });

  testWidgets('daily schedule opens the daily time picker sheet', (
    tester,
  ) async {
    final client = RecordingCoreApiClient(
      fetchResults: settingsReaderLoadResults(),
    );
    final repository = CoreSettingsWorkflowRepository(
      client: client,
      multipartClient: client,
      metadataFactory: settingsReaderMetadata,
    );
    final preferences = ReaderPreferencesStore(
      repository: SettingsReaderPreferencesDouble(),
    );
    await tester.pumpWidget(
      MaterialApp(
        home: CoreSettingsWorkflowScreen(
          repository: repository,
          readerPreferences: preferences,
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const ValueKey('settings-daily-time-picker')));
    await tester.pumpAndSettle();
    expect(find.byIcon(Icons.keyboard_outlined), findsOneWidget);
    expect(find.text('OK'), findsOneWidget);
    expect(find.byKey(const ValueKey('settings-fetch-time')), findsNothing);
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();
    preferences.dispose();
  });

  testWidgets('catalog saves active choices and enforces ten selections', (
    tester,
  ) async {
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.binding.setSurfaceSize(const Size(900, 9000));
    final client = RecordingCoreApiClient(
      fetchResults: settingsReaderLoadResults(
        configuration: settingsReaderWideConfigurationPayload(),
        catalog: settingsReaderWideCatalogPayload(),
      ),
    );
    final repository = CoreSettingsWorkflowRepository(
      client: client,
      multipartClient: client,
      metadataFactory: settingsReaderMetadata,
    );
    final preferences = ReaderPreferencesStore(
      repository: SettingsReaderPreferencesDouble(),
    );
    await tester.pumpWidget(
      MaterialApp(
        home: CoreSettingsWorkflowScreen(
          repository: repository,
          readerPreferences: preferences,
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(
      find.byKey(const ValueKey('settings-catalog-group-multi')),
    );
    await tester.pumpAndSettle();

    for (var index = 1; index < 10; index += 1) {
      final subcategory = find.byKey(
        ValueKey('settings-catalog-sub-$index'),
        skipOffstage: false,
      );
      await tester.ensureVisible(subcategory);
      await tester.pumpAndSettle();
      await tester.tap(subcategory);
      await tester.pumpAndSettle();
    }
    expect(find.text('10/10 active · Catalog: curated'), findsOneWidget);
    final eleventh = find.byKey(
      const ValueKey('settings-catalog-sub-10'),
      skipOffstage: false,
    );
    await tester.ensureVisible(eleventh);
    await tester.pumpAndSettle();
    await tester.tap(eleventh);
    await tester.pumpAndSettle();
    expect(
      find.text('You can select up to 10 active subcategories.'),
      findsOneWidget,
    );
    expect(client.commands, isEmpty);
    preferences.dispose();
  });

  testWidgets('settings updates account appearance without changing Reader', (
    tester,
  ) async {
    final client = RecordingCoreApiClient(
      fetchResults: settingsReaderLoadResults(),
    );
    final repository = CoreSettingsWorkflowRepository(
      client: client,
      multipartClient: client,
      metadataFactory: settingsReaderMetadata,
    );
    final readerPreferences = ReaderPreferencesStore(
      repository: SettingsReaderPreferencesDouble(),
    );
    final appearance = AppAppearanceStore(
      repository: _AppearanceRepository(),
      accountId: 'settings-account',
    );
    await tester.pumpWidget(
      MaterialApp(
        home: AppAppearanceScope(
          store: appearance,
          child: CoreSettingsWorkflowScreen(
            repository: repository,
            readerPreferences: readerPreferences,
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    final themeControl = find.byKey(const ValueKey('settings-app-theme'));
    await tester.ensureVisible(themeControl);
    await tester.tap(find.text('Light').last);
    await tester.pumpAndSettle();
    expect(appearance.preferences.themeMode, AppThemeMode.light);

    final fontControl = find.byKey(const ValueKey('settings-app-font-family'));
    await tester.ensureVisible(fontControl);
    await tester.tap(fontControl);
    await tester.pumpAndSettle();
    await tester.tap(find.text('System Serif').last);
    await tester.pumpAndSettle();
    expect(appearance.preferences.fontFamily, AppFontFamily.systemSerif);

    final sizeControl = find.byKey(const ValueKey('settings-app-font-size'));
    await tester.ensureVisible(sizeControl);
    await tester.tap(find.text('L').last);
    await tester.pumpAndSettle();
    expect(appearance.preferences.fontSize, AppFontSize.large);
    expect(readerPreferences.preferences.theme, ReaderTheme.light);

    appearance.dispose();
    readerPreferences.dispose();
  });
}

/// Menyimpan preferensi tampilan hanya selama pengujian widget.
class _AppearanceRepository implements AppAppearanceRepository {
  AppAppearancePreferences _preferences = const AppAppearancePreferences();

  /// Memulihkan nilai appearance untuk akun yang sedang diuji.
  @override
  Future<AppAppearancePreferences> load(String accountId) async => _preferences;

  /// Mengingat nilai appearance terbaru yang dipilih pada layar.
  @override
  Future<void> save(
    String accountId,
    AppAppearancePreferences preferences,
  ) async {
    _preferences = preferences;
  }
}
