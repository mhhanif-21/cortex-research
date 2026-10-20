// Memverifikasi wizard onboarding tiga langkah pada enam kombinasi tema.
// Skenario mencakup batas topik, simpan gagal, format default, waktu, dan penyelesaian.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/theme/app_theme.dart';
import 'package:cortex_research_client/core/ui/app_controls.dart';
import 'package:cortex_research_client/core/ui/app_fields.dart';
import 'package:cortex_research_client/features/notifications/notification_preference_port.dart';
import 'package:cortex_research_client/features/onboarding/onboarding_welcome_screen.dart';
import 'package:cortex_research_client/features/onboarding/welcome_progress_store.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_models.dart';
import 'package:cortex_research_client/features/settings/core_settings_workflow_repository.dart';
import 'package:cortex_research_client/features/settings/settings_workflow_models.dart';

import 'support/settings_reader_support.dart';
import 'support/theme_conformance.dart';

void main() {
  testWidgets('onboarding topics renders on all six theme combinations', (
    tester,
  ) async {
    final repository = _FakeSettingsRepository();
    final notifications = _FakeNotificationPort();
    final progress = _FakeProgressStore();

    await pumpForAllThemes(
      tester,
      (context) => OnboardingWelcomeScreen(
        accountId: 'account-theme',
        settingsRepository: repository,
        notificationPreference: notifications,
        progressStore: progress,
        onFinished: () {},
      ),
    );
  });

  testWidgets('shell shows step one and disables continue without topics', (
    tester,
  ) async {
    await _pumpWizard(tester);
    expect(find.text('Step 1 of 3'), findsOneWidget);
    expect(find.text('0 selected · max 10'), findsOneWidget);
    final button = tester.widget<AppPrimaryButton>(
      find.byKey(const ValueKey('onboarding-topics-continue')),
    );
    expect(button.onPressed, isNull);
  });

  testWidgets('topics save the real selection and advance to format', (
    tester,
  ) async {
    final repository = _FakeSettingsRepository();
    await _pumpWizard(tester, repository: repository);

    await _tapTopic(tester, 'topic-0');
    await _tapTopic(tester, 'topic-1');
    expect(find.text('2 selected · max 10'), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('onboarding-topics-continue')));
    await tester.pumpAndSettle();

    expect(repository.savedTopics, <String>['topic-0', 'topic-1']);
    expect(find.text('Step 2 of 3'), findsOneWidget);
    for (final label in reportFormatLabels.values) {
      expect(find.text(label), findsOneWidget);
    }
  });

  testWidgets('browse all categories delegates to the Explore callback', (
    tester,
  ) async {
    var browsed = false;
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.dark,
        home: OnboardingWelcomeScreen(
          accountId: 'account-1',
          settingsRepository: _FakeSettingsRepository(),
          notificationPreference: _FakeNotificationPort(),
          progressStore: _FakeProgressStore(),
          onFinished: () {},
          onBrowseCategories: () => browsed = true,
        ),
      ),
    );
    await tester.pumpAndSettle();

    final link = find.byKey(const ValueKey('onboarding-browse-categories'));
    await tester.ensureVisible(link);
    await tester.tap(link);
    await tester.pumpAndSettle();

    expect(browsed, isTrue);
  });

  testWidgets('eleventh topic is rejected with a limit message', (
    tester,
  ) async {
    final repository = _FakeSettingsRepository();
    await _pumpWizard(tester, repository: repository);

    for (var index = 0; index < 10; index++) {
      await _tapTopic(tester, 'topic-$index');
    }
    await _tapTopic(tester, 'topic-10');

    expect(find.text('10 selected · max 10'), findsOneWidget);
    expect(find.text('You can select up to 10 topics.'), findsOneWidget);
    expect(repository.savedTopics, isNull);
    expect(find.text('Step 1 of 3'), findsOneWidget);
  });

  testWidgets(
    'topic save failure shows the real message and does not advance',
    (tester) async {
      final repository = _FakeSettingsRepository(failTopics: true);
      await _pumpWizard(tester, repository: repository);

      await _tapTopic(tester, 'topic-0');
      await tester.tap(
        find.byKey(const ValueKey('onboarding-topics-continue')),
      );
      await tester.pumpAndSettle();

      expect(find.text('The server rejected the topics.'), findsOneWidget);
      expect(find.text('Step 1 of 3'), findsOneWidget);
      expect(repository.savedTopics, isNull);
    },
  );

  testWidgets('format step offers five formats and saves the default', (
    tester,
  ) async {
    final repository = _FakeSettingsRepository();
    await _pumpWizard(tester, repository: repository);
    await _advanceToFormat(tester);

    expect(find.text('Step 2 of 3'), findsOneWidget);
    for (final label in reportFormatLabels.values) {
      expect(find.text(label), findsOneWidget);
    }

    await tester.ensureVisible(
      find.byKey(const ValueKey('onboarding-format-critical_review_v1')),
    );
    await tester.tap(
      find.byKey(const ValueKey('onboarding-format-critical_review_v1')),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('onboarding-format-continue')));
    await tester.pumpAndSettle();

    expect(repository.savedPipeline, criticalReviewV1);
    expect(find.text('Step 3 of 3'), findsOneWidget);
  });

  testWidgets('notify toggles stay disabled and the daily time is saved', (
    tester,
  ) async {
    final repository = _FakeSettingsRepository();
    final notifications = _FakeNotificationPort();
    final progress = _FakeProgressStore();
    var finished = false;
    await _pumpWizard(
      tester,
      repository: repository,
      notifications: notifications,
      progress: progress,
      onFinished: () => finished = true,
    );
    await _advanceToNotify(tester);

    for (final kind in NotificationKind.values) {
      final toggle = tester.widget<AppSwitchRow>(
        find.byKey(ValueKey('onboarding-notification-toggle-${kind.keyName}')),
      );
      expect(toggle.onChanged, isNull);
    }
    expect(
      find.text('Notification settings are not available yet.'),
      findsOneWidget,
    );

    await _pickDailyTime(tester, hour: '08', minute: '30');
    expect(repository.savedFetchTime, '08:30');
    expect(find.textContaining('Daily time saved.'), findsOneWidget);

    await tester.tap(
      find.byKey(const ValueKey('onboarding-allow-notifications')),
    );
    await tester.pumpAndSettle();

    expect(progress.markedAccounts, <String>['account-1']);
    expect(finished, isTrue);
    expect(notifications.setEnabledCalls, 0);
  });

  testWidgets('not now also completes the wizard honestly', (tester) async {
    final progress = _FakeProgressStore();
    var finished = false;
    await _pumpWizard(
      tester,
      progress: progress,
      onFinished: () => finished = true,
    );
    await _advanceToNotify(tester);

    await tester.tap(find.byKey(const ValueKey('onboarding-not-now')));
    await tester.pumpAndSettle();

    expect(progress.markedAccounts, <String>['account-1']);
    expect(finished, isTrue);
  });

  testWidgets('format and notify steps fit all themes at text scale 1.3', (
    tester,
  ) async {
    addTearDown(() => tester.binding.setSurfaceSize(null));
    for (final colorTheme in AppColorTheme.values) {
      for (final mode in AppThemeMode.values) {
        final repository = _FakeSettingsRepository();
        await pumpForTheme(
          tester,
          (context) => OnboardingWelcomeScreen(
            key: ValueKey('onboarding-$colorTheme-$mode'),
            accountId: 'account-scale',
            settingsRepository: repository,
            notificationPreference: _FakeNotificationPort(),
            progressStore: _FakeProgressStore(),
            onFinished: () {},
          ),
          colorTheme: colorTheme,
          mode: mode,
          textScale: 1.3,
        );
        await _advanceToNotify(tester);
        expect(
          tester.takeException(),
          isNull,
          reason: 'Langkah format atau notify gagal pada $colorTheme $mode.',
        );
      }
    }
  });
}

/// Memompa wizard dengan tema gelap dan dependensi uji bawaan.
Future<void> _pumpWizard(
  WidgetTester tester, {
  _FakeSettingsRepository? repository,
  _FakeNotificationPort? notifications,
  _FakeProgressStore? progress,
  VoidCallback? onFinished,
}) async {
  await tester.pumpWidget(
    MaterialApp(
      theme: AppTheme.dark,
      home: OnboardingWelcomeScreen(
        accountId: 'account-1',
        settingsRepository: repository ?? _FakeSettingsRepository(),
        notificationPreference: notifications ?? _FakeNotificationPort(),
        progressStore: progress ?? _FakeProgressStore(),
        onFinished: onFinished ?? () {},
      ),
    ),
  );
  await tester.pumpAndSettle();
}

/// Menekan satu baris topik setelah menggulirnya ke area terlihat.
Future<void> _tapTopic(WidgetTester tester, String key) async {
  final finder = find.byKey(ValueKey('onboarding-topic-row-$key'));
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

/// Memilih satu topik lalu menyimpan untuk masuk ke langkah format.
Future<void> _advanceToFormat(WidgetTester tester) async {
  await _tapTopic(tester, 'topic-0');
  await tester.tap(find.byKey(const ValueKey('onboarding-topics-continue')));
  await tester.pumpAndSettle();
}

/// Menyimpan format bawaan lalu masuk ke langkah notify.
Future<void> _advanceToNotify(WidgetTester tester) async {
  await _advanceToFormat(tester);
  await tester.tap(find.byKey(const ValueKey('onboarding-format-continue')));
  await tester.pumpAndSettle();
}

/// Membuka pemilih waktu Material dan mengisi jam melalui mode input teks.
Future<void> _pickDailyTime(
  WidgetTester tester, {
  required String hour,
  required String minute,
}) async {
  await tester.ensureVisible(
    find.byKey(const ValueKey('onboarding-daily-time')),
  );
  await tester.tap(find.byKey(const ValueKey('onboarding-daily-time')));
  await tester.pumpAndSettle();
  await tester.tap(find.byIcon(Icons.keyboard_outlined));
  await tester.pumpAndSettle();
  final fields = find.byType(TextFormField);
  await tester.enterText(fields.at(0), hour);
  await tester.enterText(fields.at(1), minute);
  await tester.pumpAndSettle();
  await tester.tap(find.text('OK'));
  await tester.pumpAndSettle();
}

/// Menyediakan data pengaturan nyata dan mencatat operasi simpan.
class _FakeSettingsRepository extends CoreSettingsWorkflowRepository {
  _FakeSettingsRepository({SettingsWorkflowData? data, this.failTopics = false})
    : data = data ?? _workflowData(),
      super(
        client: RecordingCoreApiClient(),
        multipartClient: RecordingCoreApiClient(),
        metadataFactory: settingsReaderMetadata,
      );

  SettingsWorkflowData data;
  final bool failTopics;
  List<String>? savedTopics;
  String? savedPipeline;
  String? savedFetchTime;
  int loadCalls = 0;

  @override
  Future<SettingsWorkflowData> load() async {
    loadCalls += 1;
    return data;
  }

  @override
  Future<void> replaceCategorySelection(List<String> subcategoryKeys) async {
    if (failTopics) {
      throw const SettingsWorkflowFailure('The server rejected the topics.');
    }
    savedTopics = List<String>.of(subcategoryKeys);
  }

  @override
  Future<void> saveSettings({
    required ServerSettings settings,
    required String fetchTime,
    required String notificationTime,
    required String reminderTime,
    required int minReports,
    required int maxReports,
    required bool trainingHelp,
    required String defaultPipelineVersion,
  }) async {
    savedPipeline = defaultPipelineVersion;
    _updateSettings(
      fetchTime: fetchTime,
      defaultPipelineVersion: defaultPipelineVersion,
    );
  }

  @override
  Future<void> saveDailyTime({
    required ServerSettings settings,
    required String fetchTime,
  }) async {
    savedFetchTime = fetchTime;
    _updateSettings(fetchTime: fetchTime);
  }

  /// Memperbarui data tiruan agar pembacaan ulang mencerminkan hasil simpan.
  void _updateSettings({String? fetchTime, String? defaultPipelineVersion}) {
    final current = data.settings;
    data = SettingsWorkflowData(
      settings: ServerSettings(
        timezone: current.timezone,
        fetchTime: fetchTime ?? current.fetchTime,
        notificationTime: current.notificationTime,
        reminderTime: current.reminderTime,
        generationConfig: <String, Object?>{
          ...current.generationConfig,
          if (defaultPipelineVersion != null)
            'default_pipeline_version': defaultPipelineVersion,
        },
        personalizationConfig: current.personalizationConfig,
        version: current.version + 1,
      ),
      configuration: data.configuration,
      categoryCatalog: data.categoryCatalog,
      modelRoutes: data.modelRoutes,
      modelStatuses: data.modelStatuses,
    );
  }
}

/// Menyediakan snapshot preferensi notifikasi belum tersedia dan mencatat panggilan.
class _FakeNotificationPort implements NotificationPreferencePort {
  int setEnabledCalls = 0;

  static const _unavailable = NotificationPreferenceSnapshot(
    state: NotificationPreferenceState.unavailable,
    message: 'Notification settings are not available yet.',
  );

  @override
  Future<NotificationPreferenceSnapshot> load() async => _unavailable;

  @override
  Future<NotificationPreferenceSnapshot> setEnabled(
    NotificationKind kind,
    bool enabled,
  ) async {
    setEnabledCalls += 1;
    return _unavailable;
  }
}

/// Mencatat akun yang ditandai selesai oleh wizard.
class _FakeProgressStore implements WelcomeProgressStore {
  final List<String> markedAccounts = <String>[];

  @override
  Future<bool> isCompleted(String accountId) async =>
      markedAccounts.contains(accountId);

  @override
  Future<void> markCompleted(String accountId) async {
    markedAccounts.add(accountId);
  }
}

/// Membentuk data pengaturan dan katalog nyata untuk pengujian wizard.
SettingsWorkflowData _workflowData({
  String defaultPipelineVersion = proseSummaryV1,
  String fetchTime = '07:00',
}) {
  final subcategories = <CategoryCatalogSubcategory>[
    for (var index = 0; index < 11; index++)
      CategoryCatalogSubcategory(
        key: 'topic-$index',
        name: 'Topic $index',
        arxivCategory: 'cat.$index',
        parentKey: 'cs',
      ),
  ];
  const limits = ConfigurationLimits(
    maxTopics: 10,
    activeTopicSlots: 10,
    maxPlans: 1,
    minReports: 1,
    maxReports: 4,
  );
  return SettingsWorkflowData(
    settings: ServerSettings(
      timezone: 'Asia/Jakarta',
      fetchTime: fetchTime,
      notificationTime: '08:00',
      reminderTime: '09:00',
      generationConfig: <String, Object?>{
        'min_reports': 1,
        'max_reports': 4,
        'default_pipeline_version': defaultPipelineVersion,
      },
      personalizationConfig: <String, Object?>{'training_help': true},
      version: 7,
    ),
    configuration: const SettingsConfiguration(
      tenantId: 'tenant-1',
      userId: 'user-1',
      categories: <SettingsCategory>[],
      topicSlots: <RankedTopic>[],
      plans: <TopicPlanSummary>[],
      limits: limits,
    ),
    categoryCatalog: CategoryCatalog(
      source: 'test_catalog',
      groups: <CategoryCatalogGroup>[
        CategoryCatalogGroup(
          key: 'cs',
          name: 'Computer Science',
          subcategories: subcategories,
        ),
      ],
    ),
    modelRoutes: const <GeminiRouteConfiguration>[],
    modelStatuses: const <PersonalizationModelStatus>[],
  );
}
