import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/api/core_api_client.dart';
import 'package:cortex_research_client/features/reader/core_reader_preferences_repository.dart';
import 'package:cortex_research_client/features/reader/reader_models.dart';
import 'package:cortex_research_client/features/reader/reader_preferences.dart';
import 'package:cortex_research_client/features/reader/reader_screen.dart';
import 'package:cortex_research_client/features/reader/reader_view_model.dart';
import 'package:cortex_research_client/features/reader/v2_report_presentation.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_models.dart';
import 'package:cortex_research_client/features/settings/core_settings_workflow_repository.dart';
import 'package:cortex_research_client/features/settings/settings_workflow_models.dart';
import 'package:cortex_research_client/features/settings/settings_workflow_screen.dart';

const _tenantId = '11111111-1111-1111-1111-111111111111';
const _userId = '22222222-2222-2222-2222-222222222222';
const _reportId = '33333333-3333-3333-3333-333333333333';
const _assetId = '44444444-4444-4444-4444-444444444444';
const _models = <String>[
  'gemini-3.5-flash-lite',
  'gemini-3.5-flash',
  'gemini-3.6-flash',
  'gemini-3.7-flash',
];
const _routeKeys = <String>[
  'daily.ranking',
  'inactivity.final_selection',
  'triage.proxy_interest_score',
  'translation.fallback_batch',
  'category.description_suggestion',
  'category.similarity_warning',
  'report.content_plan',
  'report.structure_plan',
  'report.write',
  'report.evaluate',
  'report.repair',
  'report.signal',
];

void main() {
  ApiRequestMetadata metadata({String? idempotencyKey}) => ApiRequestMetadata(
    correlationId: '55555555-5555-5555-5555-555555555555',
    idempotencyKey: idempotencyKey,
  );

  test('settings workflow maps server state and sends versioned Core commands', () async {
    final client = _RecordingClient(fetchResults: _loadResults());
    final repository = CoreSettingsWorkflowRepository(
      client: client,
      multipartClient: client,
      metadataFactory: metadata,
    );

    final data = await repository.load();

    expect(data.settings.fetchTime, '07:00');
    expect(data.settings.defaultPipelineVersion, proseSummaryV1);
    expect(data.configuration.currentGoal, 'Server-owned goal');
    expect(data.configuration.limits.maxTopics, 2);
    expect(data.modelRoutes.map((route) => route.routeKey).toList(), _routeKeys);
    expect(data.modelRoutes.every((route) => route.modelOrder.length == 4), isTrue);

    await repository.saveSettings(
      settings: data.settings,
      fetchTime: '08:00',
      notificationTime: '09:00',
      reminderTime: '10:00',
      minReports: 2,
      maxReports: 3,
      trainingHelp: false,
      defaultPipelineVersion: proseSummaryV1,
    );
    await repository.saveModelRoute(data.modelRoutes.singleWhere(
      (route) => route.routeKey == 'report.write',
    ));

    final settingsCommand = client.commands[0];
    expect(settingsCommand.method, 'PATCH');
    expect(settingsCommand.path, '/v1/settings');
    expect(settingsCommand.body, <String, Object?>{
      'timezone': 'Asia/Jakarta',
      'fetch_time': '08:00',
      'notification_time': '09:00',
      'reminder_time': '10:00',
      'generation_config': <String, Object?>{
        'min_reports': 2,
        'max_reports': 3,
        'default_pipeline_version': 'prose_summary_v1',
      },
      'personalization_config': <String, Object?>{'training_help': false},
      'base_version': 7,
    });
    final routeCommand = client.commands[1];
    expect(routeCommand.method, 'PATCH');
    expect(routeCommand.path, '/v1/model-routes/report.write');
    expect(routeCommand.body, <String, Object?>{
      'expected_version': 1,
      'model_order': _models,
    });
  });

  test('settings workflow exposes an actionable conflict without local fallback', () async {
    final client = _RecordingClient(
      commandResults: <String, ApiResult<Object?>>{
        '/v1/settings': ApiResult<Object?>.failure(ApiError.fromStatusCode(409)),
      },
    );
    final repository = CoreSettingsWorkflowRepository(
      client: client,
      multipartClient: client,
      metadataFactory: metadata,
    );
    const settings = ServerSettings(
      timezone: 'Asia/Jakarta',
      fetchTime: '07:00',
      notificationTime: '08:00',
      reminderTime: '09:00',
      generationConfig: <String, Object?>{
        'min_reports': 1,
        'max_reports': 4,
      },
      personalizationConfig: <String, Object?>{'training_help': true},
      version: 7,
    );

    await expectLater(
      repository.saveSettings(
        settings: settings,
        fetchTime: '08:00',
        notificationTime: '09:00',
        reminderTime: '10:00',
        minReports: 1,
        maxReports: 4,
        trainingHelp: true,
        defaultPipelineVersion: htmlSinglePaperV2,
      ),
      throwsA(
        isA<SettingsWorkflowFailure>()
            .having((failure) => failure.isConflict, 'isConflict', isTrue)
            .having((failure) => failure.message, 'message', contains('Muat ulang')),
      ),
    );
  });

  test('model upload derives tenant scope from the Core configuration', () async {
    final client = _RecordingClient();
    final repository = CoreSettingsWorkflowRepository(
      client: client,
      multipartClient: client,
      metadataFactory: metadata,
    );
    const configuration = SettingsConfiguration(
      tenantId: _tenantId,
      userId: _userId,
      categories: <SettingsCategory>[],
      topicSlots: <RankedTopic>[],
      plans: <TopicPlanSummary>[],
      limits: ConfigurationLimits(
        maxTopics: 30,
        activeTopicSlots: 10,
        maxPlans: 7,
        minReports: 1,
        maxReports: 4,
      ),
    );

    await repository.uploadModel(
      configuration: configuration,
      file: const PickedOnnxFile(name: 'model.onnx', bytes: <int>[8, 1]),
      manifestJson: '{"tenant_id":"untrusted","user_id":"untrusted","artifact_id":"model"}',
      metricsJson: '{"accuracy":0.9}',
    );

    final upload = client.multipartCommands.single;
    final manifest = jsonDecode(upload.fields['manifest']!) as Map<String, Object?>;
    expect(manifest['tenant_id'], _tenantId);
    expect(manifest['user_id'], _userId);
    expect(upload.file.fieldName, 'artifact');
    expect(upload.file.bytes, <int>[8, 1]);
  });

  test('Core reader preferences use settings version and retain only safe values', () async {
    final savedSettings = _settingsPayload()
      ..['personalization_config'] = <String, Object?>{
        'training_help': true,
        'reader_theme': 'dark',
        'reader_font_scale': 1.5,
      };
    final client = _RecordingClient(
      fetchResults: _loadResults(),
      commandResults: <String, ApiResult<Object?>>{
        '/v1/settings': ApiResult<Object?>.success(savedSettings),
      },
    );
    final repository = CoreReaderPreferencesRepository(
      client: client,
      metadataFactory: metadata,
    );

    final loaded = await repository.load();
    final saved = await repository.save(
      const ReaderPreferences(theme: ReaderTheme.dark, fontScale: 1.5),
    );

    expect(loaded.theme, ReaderTheme.light);
    expect(saved.theme, ReaderTheme.dark);
    final command = client.commands.single;
    expect(command.method, 'PATCH');
    expect(command.path, '/v1/settings');
    expect(command.body, <String, Object?>{
      'personalization_config': <String, Object?>{
        'training_help': true,
        'reader_theme': 'dark',
        'reader_font_scale': 1.5,
        'reader_line_height': 'comfortable',
        'reader_content_width': 'standard',
      },
      'base_version': 7,
    });
  });

  testWidgets('settings screen renders server limits and all server-declared routes on narrow mobile', (tester) async {
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.binding.setSurfaceSize(const Size(320, 700));
    final client = _RecordingClient(fetchResults: _loadResults());
    final repository = CoreSettingsWorkflowRepository(
      client: client,
      multipartClient: client,
      metadataFactory: metadata,
    );
    final preferences = ReaderPreferencesStore(repository: _PreferencesDouble());
    await preferences.restore();

    await tester.pumpWidget(
      MaterialApp(
        home: CoreSettingsWorkflowScreen(
          repository: repository,
          readerPreferences: preferences,
          modelArtifactPicker: _NoopPicker(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    final settingsScroll = find.byType(Scrollable).first;
    final topicLimit = find.text(
      '2/2 topik · 1 peringkat teratas aktif.',
      skipOffstage: false,
    );
    await tester.scrollUntilVisible(
      topicLimit,
      180,
      scrollable: settingsScroll,
    );
    expect(
      topicLimit,
      findsOneWidget,
    );
    final contentPlan = find.byKey(
      const ValueKey('settings-route-report.content_plan'),
      skipOffstage: false,
    );
    await tester.scrollUntilVisible(contentPlan, 220, scrollable: settingsScroll);
    expect(
      contentPlan,
      findsOneWidget,
    );
    final writeRoute = find.byKey(
      const ValueKey('settings-route-report.write'),
      skipOffstage: false,
    );
    await tester.scrollUntilVisible(writeRoute, 220, scrollable: settingsScroll);
    expect(
      writeRoute,
      findsOneWidget,
    );
    final evaluateRoute = find.byKey(
      const ValueKey('settings-route-report.evaluate'),
      skipOffstage: false,
    );
    await tester.scrollUntilVisible(evaluateRoute, 220, scrollable: settingsScroll);
    expect(
      evaluateRoute,
      findsOneWidget,
    );
    preferences.dispose();
  });

  testWidgets('reader accepts only its durable Core asset route and keeps missing figures nonfatal', (tester) async {
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.binding.setSurfaceSize(const Size(320, 700));
    final valid = V2ReportPresentation.fromArtifact(
      artifact: _artifact(
        '<figure data-visual-id="valid"><img src="/v1/reports/$_reportId/assets/$_assetId"><figcaption>Durable figure</figcaption></figure>',
      ),
      assetBaseUri: Uri.parse('https://core.example/'),
      assetRequestHeaders: const <String, String>{'Authorization': 'Bearer session'},
    );
    final invalid = V2ReportPresentation.fromArtifact(
      artifact: _artifact(
        '<figure data-visual-id="missing"><img src="/v1/reports/not-this-report/assets/$_assetId"><figcaption>Missing figure</figcaption></figure>',
      ),
      assetBaseUri: Uri.parse('https://core.example/'),
    );

    expect(valid.figures.single.assetPath, '/v1/reports/$_reportId/assets/$_assetId');
    expect(valid.assetRequestHeaders['Authorization'], 'Bearer session');
    expect(invalid.figures.single.assetPath, isNull);
    expect(invalid.figures.single.available, isFalse);

    final viewModel = ReaderViewModel(
      repository: FakeReaderRepository(reports: <ReaderReport>[invalid]),
      reportId: _reportId,
    );
    await tester.pumpWidget(MaterialApp(home: ReaderScreen(viewModel: viewModel)));
    await tester.pumpAndSettle();

    final readerScroll = find.byType(Scrollable).first;
    final missingFigure = find.text(
      'Gambar tidak tersedia: Missing figure',
      skipOffstage: false,
    );
    await tester.scrollUntilVisible(
      missingFigure,
      180,
      scrollable: readerScroll,
    );
    expect(missingFigure, findsOneWidget);
    viewModel.dispose();
  });

  test('non-HTML format report presents markdown, label, and no figures', () {
    final artifact = ReportArtifactRead(
      reportId: _reportId,
      paperId: 'paper-format',
      pipelineVersion: proseSummaryV1,
      formatLabel: 'Prose Summary',
      markdownContent: '# Ringkasan Prosa\n\nIsi ringkasan.',
      htmlContent: null,
      renderedHtmlHash: null,
      signal: const <String, Object?>{},
      generatedAt: DateTime.utc(2026, 8, 31),
    );

    final presentation = V2ReportPresentation.fromArtifact(artifact: artifact);

    expect(presentation.pipelineVersion, proseSummaryV1);
    expect(presentation.authors, 'Prose Summary');
    expect(presentation.title, 'Ringkasan Prosa');
    expect(presentation.markdown, contains('Isi ringkasan.'));
    expect(presentation.figures, isEmpty);
    expect(presentation.offlineMathAvailable, isFalse);
  });

  test('production composition binds Core adapters and no local reader preference port', () {
    final runtime = File('lib/core/runtime/production_client_runtime.dart').readAsStringSync();

    expect(runtime, contains('CoreSettingsWorkflowRepository('));
    expect(runtime, contains('CoreReaderPreferencesRepository('));
    expect(runtime, isNot(contains('readerPreferencesRepository: UnavailableReaderPreferencesRepository(')));
    expect(runtime, isNot(contains('Fake')));
  });
}

Map<String, ApiResult<Object?>> _loadResults() => <String, ApiResult<Object?>>{
  '/v1/settings': ApiResult<Object?>.success(_settingsPayload()),
  '/v1/settings/configuration': ApiResult<Object?>.success(_configurationPayload()),
  '/v1/model-routes': ApiResult<Object?>.success(<String, Object?>{
    'routes': _routeKeys
        .map(
          (key) => <String, Object?>{
            'route_key': key,
            'model_order': _models,
            'version': 1,
          },
        )
        .toList(growable: false),
  }),
  '/v1/personalization-models': ApiResult<Object?>.success(<String, Object?>{
    'items': <Object?>[],
  }),
};

Map<String, Object?> _settingsPayload() => <String, Object?>{
  'timezone': 'Asia/Jakarta',
  'fetch_time': '07:00',
  'notification_time': '08:00',
  'reminder_time': '09:00',
  'generation_config': <String, Object?>{
    'min_reports': 1,
    'max_reports': 4,
    'default_pipeline_version': 'prose_summary_v1',
  },
  'personalization_config': <String, Object?>{'training_help': true},
  'version': 7,
};

Map<String, Object?> _configurationPayload() => <String, Object?>{
  'tenant_id': _tenantId,
  'user_id': _userId,
  'current_goal': 'Server-owned goal',
  'categories': <Object?>[
    <String, Object?>{
      'id': '66666666-6666-6666-6666-666666666666',
      'name': 'Server category A',
      'description': 'from Core',
      'is_locked': false,
      'archived': false,
      'version': 1,
    },
    <String, Object?>{
      'id': '77777777-7777-7777-7777-777777777777',
      'name': 'Server category B',
      'description': null,
      'is_locked': false,
      'archived': false,
      'version': 1,
    },
  ],
  'topic_slots': <Object?>[
    <String, Object?>{
      'category_id': '66666666-6666-6666-6666-666666666666',
      'rank': 1,
      'is_active': true,
      'temporary_pin': false,
    },
    <String, Object?>{
      'category_id': '77777777-7777-7777-7777-777777777777',
      'rank': 2,
      'is_active': false,
      'temporary_pin': false,
    },
  ],
  'plans': <Object?>[],
  'limits': <String, Object?>{
    'max_topics': 2,
    'active_topic_slots': 1,
    'max_plans': 1,
    'min_reports': 1,
    'max_reports': 4,
  },
};

ReportArtifactRead _artifact(String html) => ReportArtifactRead(
  reportId: _reportId,
  paperId: 'paper-1',
  pipelineVersion: 'html_single_paper_v2',
  markdownContent: '# Narrow report\n\n| Column A | Column B |\n| --- | --- |\n| a | b |',
  htmlContent: html,
  renderedHtmlHash: 'sha256:${List<String>.filled(64, 'a').join()}',
  signal: const <String, Object?>{},
  generatedAt: DateTime.utc(2026, 8, 31),
);

class _RecordingClient implements CoreApiClient, MultipartCoreApiClient {
  _RecordingClient({
    this.fetchResults = const <String, ApiResult<Object?>>{},
    this.commandResults = const <String, ApiResult<Object?>>{},
  });

  final Map<String, ApiResult<Object?>> fetchResults;
  final Map<String, ApiResult<Object?>> commandResults;
  final List<ApiCommand<Object?>> commands = <ApiCommand<Object?>>[];
  final List<ApiMultipartCommand<Object?>> multipartCommands =
      <ApiMultipartCommand<Object?>>[];

  @override
  Future<ApiResult<T>> fetch<T>(ApiQuery<T> query) async => _result<T>(
    fetchResults[query.path],
  );

  @override
  Future<ApiResult<T>> send<T>(ApiCommand<T> command) async {
    commands.add(command as ApiCommand<Object?>);
    return _result<T>(commandResults[command.path]);
  }

  @override
  Future<ApiResult<T>> sendMultipart<T>(ApiMultipartCommand<T> command) async {
    multipartCommands.add(command as ApiMultipartCommand<Object?>);
    return _result<T>(null);
  }

  ApiResult<T> _result<T>(ApiResult<Object?>? result) =>
      (result ?? ApiResult<Object?>.success(null)) as ApiResult<T>;
}

class _PreferencesDouble implements ReaderPreferencesRepository {
  @override
  Future<ReaderPreferences> load() async => const ReaderPreferences();

  @override
  Future<ReaderPreferences> save(ReaderPreferences preferences) async => preferences;
}

class _NoopPicker implements ModelArtifactPicker {
  @override
  Future<PickedOnnxFile?> pickOnnx() async => null;
}
