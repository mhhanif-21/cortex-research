import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_models.dart';
import 'package:cortex_research_client/features/reader/core_reader_preferences_repository.dart';
import 'package:cortex_research_client/features/reader/reader_models.dart';
import 'package:cortex_research_client/features/reader/reader_preferences.dart';
import 'package:cortex_research_client/features/settings/core_settings_workflow_repository.dart';
import 'package:cortex_research_client/features/settings/settings_workflow_models.dart';

import 'support/settings_reader_support.dart';

void main() {
  test(
    'settings workflow maps server state and sends versioned Core commands',
    () async {
      final client = RecordingCoreApiClient(
        fetchResults: settingsReaderLoadResults(),
      );
      final repository = CoreSettingsWorkflowRepository(
        client: client,
        multipartClient: client,
        metadataFactory: settingsReaderMetadata,
      );

      final data = await repository.load();

      expect(data.settings.fetchTime, '07:00');
      expect(data.settings.defaultPipelineVersion, proseSummaryV1);
      expect(data.configuration.currentGoal, 'Server-owned goal');
      expect(data.configuration.limits.maxTopics, 2);
      expect(data.modelRoutes, isEmpty);
      expect(data.modelStatuses, isEmpty);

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
    },
  );

  test(
    'daily time patch preserves server defaults and writes only its contract',
    () async {
      final client = RecordingCoreApiClient();
      final repository = CoreSettingsWorkflowRepository(
        client: client,
        multipartClient: client,
        metadataFactory: settingsReaderMetadata,
      );
      const settings = ServerSettings(
        timezone: 'Asia/Jakarta',
        fetchTime: '07:00',
        notificationTime: '08:00',
        reminderTime: '09:00',
        generationConfig: <String, Object?>{'min_reports': 1, 'max_reports': 4},
        personalizationConfig: <String, Object?>{'training_help': true},
        version: 7,
      );

      await repository.saveDailyTime(settings: settings, fetchTime: '09:30');

      expect(client.commands.single.body, <String, Object?>{
        'timezone': 'Asia/Jakarta',
        'fetch_time': '09:30',
        'base_version': 7,
      });
    },
  );

  test(
    'reader preferences persist through Core and restore from Core',
    () async {
      final savedSettings = settingsReaderSettingsPayload();
      savedSettings['version'] = 8;
      savedSettings['personalization_config'] = <String, Object?>{
        'training_help': true,
        'reader_theme': 'dark',
        'reader_font_family': 'Serif',
        'reader_font_scale': 1.4,
        'reader_line_height': 'compact',
        'reader_content_width': 'narrow',
      };
      final client = RecordingCoreApiClient(
        fetchResults: <String, ApiResult<Object?>>{
          '/v1/settings': ApiResult<Object?>.success(
            settingsReaderSettingsPayload(),
          ),
        },
        commandResults: <String, ApiResult<Object?>>{
          '/v1/settings': ApiResult<Object?>.success(savedSettings),
        },
      );
      final repository = CoreReaderPreferencesRepository(
        client: client,
        metadataFactory: settingsReaderMetadata,
      );
      final store = ReaderPreferencesStore(repository: repository);

      await store.restore();
      expect(store.preferences.theme, ReaderTheme.light);
      await store.setTheme(ReaderTheme.dark);
      await store.setFontFamily('Serif');
      await store.setFontScale(1.4);
      await store.setLineHeight(ReaderLineHeight.compact);
      await store.setContentWidth(ReaderContentWidth.narrow);

      final lastCommand = client.commands.last;
      expect(lastCommand.method, 'PATCH');
      expect(lastCommand.path, '/v1/settings');
      expect(lastCommand.body, <String, Object?>{
        'personalization_config': <String, Object?>{
          'training_help': true,
          'reader_theme': 'dark',
          'reader_font_family': 'Serif',
          'reader_font_scale': 1.4,
          'reader_line_height': 'compact',
          'reader_content_width': 'narrow',
        },
        'base_version': 7,
      });

      client.fetchResults['/v1/settings'] = ApiResult<Object?>.success(
        savedSettings,
      );
      await store.restore();
      expect(store.preferences.theme, ReaderTheme.dark);
      expect(store.preferences.fontFamily, 'Serif');
      expect(store.preferences.fontScale, 1.4);
      expect(store.preferences.lineHeight, ReaderLineHeight.compact);
      expect(store.preferences.contentWidth, ReaderContentWidth.narrow);
      store.dispose();
    },
  );

  test(
    'settings workflow exposes an actionable conflict without local fallback',
    () async {
      final client = RecordingCoreApiClient(
        commandResults: <String, ApiResult<Object?>>{
          '/v1/settings': ApiResult<Object?>.failure(
            ApiError.fromStatusCode(409),
          ),
        },
      );
      final repository = CoreSettingsWorkflowRepository(
        client: client,
        multipartClient: client,
        metadataFactory: settingsReaderMetadata,
      );
      const settings = ServerSettings(
        timezone: 'Asia/Jakarta',
        fetchTime: '07:00',
        notificationTime: '08:00',
        reminderTime: '09:00',
        generationConfig: <String, Object?>{'min_reports': 1, 'max_reports': 4},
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
              .having(
                (failure) => failure.message,
                'message',
                contains('Muat ulang'),
              ),
        ),
      );
    },
  );

  test('model upload derives tenant scope from the Core configuration', () async {
    final client = RecordingCoreApiClient();
    final repository = CoreSettingsWorkflowRepository(
      client: client,
      multipartClient: client,
      metadataFactory: settingsReaderMetadata,
    );
    const configuration = SettingsConfiguration(
      tenantId: settingsReaderTenantId,
      userId: settingsReaderUserId,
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
      manifestJson:
          '{"tenant_id":"untrusted","user_id":"untrusted","artifact_id":"model"}',
      metricsJson: '{"accuracy":0.9}',
    );

    final upload = client.multipartCommands.single;
    final manifest =
        jsonDecode(upload.fields['manifest']!) as Map<String, Object?>;
    expect(manifest['tenant_id'], settingsReaderTenantId);
    expect(manifest['user_id'], settingsReaderUserId);
    expect(upload.file.fieldName, 'artifact');
    expect(upload.file.bytes, <int>[8, 1]);
  });

  test(
    'production composition binds Core adapters and no local reader preference port',
    () {
      final runtime = File(
        'lib/core/runtime/production_client_runtime.dart',
      ).readAsStringSync();

      expect(runtime, contains('CoreSettingsWorkflowRepository('));
      expect(runtime, contains('CoreReaderPreferencesRepository('));
      expect(
        runtime,
        isNot(
          contains(
            'readerPreferencesRepository: UnavailableReaderPreferencesRepository(',
          ),
        ),
      );
      expect(runtime, isNot(contains('Fake')));
    },
  );
}
