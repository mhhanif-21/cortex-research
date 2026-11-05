// Memverifikasi layar Settings v2 pada enam kombinasi tema dan state operasional.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/theme/app_appearance_scope.dart';
import 'package:cortex_research_client/core/theme/app_theme.dart';
import 'package:cortex_research_client/features/reader/reader_preferences.dart';
import 'package:cortex_research_client/features/settings/core_settings_workflow_repository.dart';
import 'package:cortex_research_client/features/settings/settings_account_screen.dart';
import 'package:cortex_research_client/features/settings/settings_workflow_screen.dart';

import 'support/settings_reader_support.dart';
import 'support/theme_conformance.dart';

void main() {
  testWidgets('settings renders on all six theme combinations', (tester) async {
    final repository = _repository(
      RecordingCoreApiClient(fetchResults: settingsReaderLoadResults()),
    );
    final preferences = ReaderPreferencesStore(
      repository: SettingsReaderPreferencesDouble(),
    );
    final appearance = AppAppearanceStore(
      repository: _MemoryAppearanceRepository(),
      accountId: 'settings-theme',
    );
    addTearDown(preferences.dispose);
    addTearDown(appearance.dispose);

    await pumpForAllThemes(
      tester,
      (context) => AppAppearanceScope(
        store: appearance,
        child: CoreSettingsWorkflowScreen(
          repository: repository,
          readerPreferences: preferences,
        ),
      ),
    );
    expect(find.text('Usage and limits'), findsNothing);
    expect(find.text('App language'), findsNothing);
    expect(find.text('My formats'), findsNothing);
  });

  testWidgets('settings text scale 1.3 does not overflow on all themes', (
    tester,
  ) async {
    final repository = _repository(
      RecordingCoreApiClient(fetchResults: settingsReaderLoadResults()),
    );
    final preferences = ReaderPreferencesStore(
      repository: SettingsReaderPreferencesDouble(),
    );
    final appearance = AppAppearanceStore(
      repository: _MemoryAppearanceRepository(),
      accountId: 'settings-text-l',
    );
    addTearDown(preferences.dispose);
    addTearDown(appearance.dispose);

    for (final width in [320.0, 600.0]) {
      await pumpForAllThemes(
        tester,
        (context) => AppAppearanceScope(
          store: appearance,
          child: CoreSettingsWorkflowScreen(
            repository: repository,
            readerPreferences: preferences,
          ),
        ),
        size: Size(width, 844),
        textScale: 1.3,
      );
    }
  });

  testWidgets('daily time save success sends the command and shows a notice', (
    tester,
  ) async {
    final client = RecordingCoreApiClient(
      fetchResults: settingsReaderLoadResults(),
    );
    final preferences = ReaderPreferencesStore(
      repository: SettingsReaderPreferencesDouble(),
    );
    await _pumpScreen(
      tester,
      CoreSettingsWorkflowScreen(
        repository: _repository(client),
        readerPreferences: preferences,
      ),
    );

    await _pickDailyTime(tester, hour: '08', minute: '00');

    expect(client.commands, hasLength(1));
    expect(client.commands.single.path, '/v1/settings');
    expect(
      (client.commands.single.body as Map<String, Object?>)['fetch_time'],
      '08:00',
    );
    expect(find.text('Settings saved'), findsOneWidget);
    await tester.pump(const Duration(seconds: 4));
    await tester.pumpAndSettle();
    expect(find.text('Settings saved'), findsNothing);
    preferences.dispose();
  });

  testWidgets('daily time save failure keeps the previous local time', (
    tester,
  ) async {
    final client = RecordingCoreApiClient(
      fetchResults: settingsReaderLoadResults(),
      commandResults: <String, ApiResult<Object?>>{
        '/v1/settings': ApiResult<Object?>.failure(
          ApiError.fromStatusCode(500),
        ),
      },
    );
    final preferences = ReaderPreferencesStore(
      repository: SettingsReaderPreferencesDouble(),
    );
    await _pumpScreen(
      tester,
      CoreSettingsWorkflowScreen(
        repository: _repository(client),
        readerPreferences: preferences,
      ),
    );

    await _pickDailyTime(tester, hour: '08', minute: '00');

    expect(find.textContaining('07:00'), findsOneWidget);
    expect(find.text('Settings saved'), findsNothing);
    expect(find.byKey(const ValueKey('settings-status')), findsOneWidget);
    preferences.dispose();
  });

  testWidgets('daily time cancel and unchanged save send no command', (
    tester,
  ) async {
    final client = RecordingCoreApiClient(
      fetchResults: settingsReaderLoadResults(),
    );
    final preferences = ReaderPreferencesStore(
      repository: SettingsReaderPreferencesDouble(),
    );
    addTearDown(preferences.dispose);
    await _pumpScreen(
      tester,
      CoreSettingsWorkflowScreen(
        repository: _repository(client),
        readerPreferences: preferences,
      ),
    );
    expect(
      find.byKey(const ValueKey('settings-save-daily-time')),
      findsNothing,
    );
    await _pickDailyTime(tester, hour: '08', minute: '00', save: false);
    expect(client.commands, isEmpty);
    expect(find.textContaining('07:00'), findsOneWidget);
    await _pickDailyTime(tester, hour: '07', minute: '00');
    expect(client.commands, isEmpty);
  });

  testWidgets('appearance preferences persist through the appearance store', (
    tester,
  ) async {
    final repository = _repository(
      RecordingCoreApiClient(fetchResults: settingsReaderLoadResults()),
    );
    final preferences = ReaderPreferencesStore(
      repository: SettingsReaderPreferencesDouble(),
    );
    final appearance = AppAppearanceStore(
      repository: _MemoryAppearanceRepository(),
      accountId: 'settings-appearance',
    );
    await _pumpScreen(
      tester,
      AppAppearanceScope(
        store: appearance,
        child: CoreSettingsWorkflowScreen(
          repository: repository,
          readerPreferences: preferences,
        ),
      ),
    );

    final colorControl = find.byKey(const ValueKey('settings-app-color-theme'));
    await tester.ensureVisible(colorControl);
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Indigo'));
    await tester.tap(find.text('Indigo'));
    await tester.pumpAndSettle();
    expect(appearance.preferences.colorTheme, AppColorTheme.indigo);

    final fontControl = find.byKey(const ValueKey('settings-app-font-family'));
    await tester.ensureVisible(fontControl);
    await tester.tap(fontControl);
    await tester.pumpAndSettle();
    await tester.tap(find.text('System Serif').last);
    await tester.pumpAndSettle();
    expect(appearance.preferences.fontFamily, AppFontFamily.systemSerif);

    final sizeControl = find.byKey(const ValueKey('settings-app-font-size'));
    await tester.ensureVisible(sizeControl);
    await tester.tap(find.text('S').last);
    await tester.pumpAndSettle();
    expect(appearance.preferences.fontSize, AppFontSize.small);

    appearance.dispose();
    preferences.dispose();
  });

  testWidgets('account shows the real label and confirms sign out', (
    tester,
  ) async {
    var signedOut = false;
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.dark,
        home: SettingsAccountScreen(
          accountLabel: 'you@example.com',
          onSignOutRequested: () => signedOut = true,
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Signed in as'), findsNothing);
    expect(find.text('you@example.com'), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('settings-sign-out')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Sign out').last);
    await tester.pumpAndSettle();
    expect(signedOut, isTrue);
  });
}

/// Membuka pemilih waktu Material dan mengisi jam melalui mode input teks.
Future<void> _pickDailyTime(
  WidgetTester tester, {
  required String hour,
  required String minute,
  bool save = true,
}) async {
  await tester.tap(find.byKey(const ValueKey('settings-daily-time-picker')));
  await tester.pumpAndSettle();
  await tester.tap(find.byIcon(Icons.keyboard_outlined));
  await tester.pumpAndSettle();
  final fields = find.byType(TextFormField);
  await tester.enterText(fields.at(0), hour);
  await tester.enterText(fields.at(1), minute);
  await tester.pumpAndSettle();
  await tester.tap(find.text(save ? 'Save' : 'Cancel'));
  await tester.pumpAndSettle();
}

/// Membentuk repository pengaturan dari klien API yang diberikan.
CoreSettingsWorkflowRepository _repository(RecordingCoreApiClient client) =>
    CoreSettingsWorkflowRepository(
      client: client,
      metadataFactory: settingsReaderMetadata,
    );

/// Memompa layar Settings dengan tema gelap bawaan.
Future<void> _pumpScreen(WidgetTester tester, Widget child) async {
  await tester.pumpWidget(MaterialApp(theme: AppTheme.dark, home: child));
  await tester.pumpAndSettle();
}

/// Menyimpan preferensi tampilan hanya selama pengujian widget.
class _MemoryAppearanceRepository implements AppAppearanceRepository {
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
