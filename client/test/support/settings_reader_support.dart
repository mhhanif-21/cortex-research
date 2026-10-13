import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/api/core_api_client.dart';
import 'package:cortex_research_client/features/reader/reader_preferences.dart';
import 'package:cortex_research_client/features/settings/settings_workflow_models.dart';

const settingsReaderTenantId = '11111111-1111-1111-1111-111111111111';
const settingsReaderUserId = '22222222-2222-2222-2222-222222222222';
const settingsReaderModels = <String>[
  'gemini-3.5-flash-lite',
  'gemini-3.5-flash',
  'gemini-3.6-flash',
  'gemini-3.7-flash',
];
const settingsReaderRouteKeys = <String>[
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

ApiRequestMetadata settingsReaderMetadata({String? idempotencyKey}) =>
    ApiRequestMetadata(
      correlationId: '55555555-5555-5555-5555-555555555555',
      idempotencyKey: idempotencyKey,
    );

Map<String, ApiResult<Object?>> settingsReaderLoadResults({
  Map<String, Object?>? configuration,
  Map<String, Object?>? catalog,
}) => <String, ApiResult<Object?>>{
  '/v1/settings': ApiResult<Object?>.success(settingsReaderSettingsPayload()),
  '/v1/settings/configuration': ApiResult<Object?>.success(
    configuration ?? settingsReaderConfigurationPayload(),
  ),
  '/v1/settings/categories/catalog': ApiResult<Object?>.success(
    catalog ?? settingsReaderCatalogPayload(),
  ),
  '/v1/model-routes': ApiResult<Object?>.success(<String, Object?>{
    'routes': settingsReaderRouteKeys
        .map(
          (key) => <String, Object?>{
            'route_key': key,
            'model_order': settingsReaderModels,
            'version': 1,
          },
        )
        .toList(growable: false),
  }),
  '/v1/personalization-models': ApiResult<Object?>.success(<String, Object?>{
    'items': <Object?>[],
  }),
};

Map<String, Object?> settingsReaderSettingsPayload() => <String, Object?>{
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

Map<String, Object?> settingsReaderConfigurationPayload({
  int activeTopicSlots = 1,
}) => <String, Object?>{
  'tenant_id': settingsReaderTenantId,
  'user_id': settingsReaderUserId,
  'current_goal': 'Server-owned goal',
  'categories': <Object?>[
    <String, Object?>{
      'id': '66666666-6666-6666-6666-666666666666',
      'name': 'Artificial Intelligence',
      'description': 'system:cs-ai:cs.AI',
      'is_locked': true,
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
    'active_topic_slots': activeTopicSlots,
    'max_plans': 1,
    'min_reports': 1,
    'max_reports': 4,
  },
};

Map<String, Object?> settingsReaderCatalogPayload() => <String, Object?>{
  'source': 'arxiv_live',
  'groups': <Object?>[
    <String, Object?>{
      'key': 'cs',
      'name': 'Computer Science',
      'subcategories': <Object?>[
        <String, Object?>{
          'key': 'cs-ai',
          'name': 'Artificial Intelligence',
          'arxiv_category': 'cs.AI',
        },
        <String, Object?>{
          'key': 'cs-lg',
          'name': 'Machine Learning',
          'arxiv_category': 'cs.LG',
        },
      ],
    },
    <String, Object?>{
      'key': 'physics',
      'name': 'Physics',
      'subcategories': <Object?>[
        <String, Object?>{
          'key': 'physics-gen-ph',
          'name': 'General Physics',
          'arxiv_category': 'physics.gen-ph',
        },
      ],
    },
  ],
};

Map<String, Object?> settingsReaderWideCatalogPayload() => <String, Object?>{
  'source': 'curated',
  'groups': <Object?>[
    <String, Object?>{
      'key': 'multi',
      'name': 'Multi Domain',
      'subcategories': List<Object?>.generate(
        11,
        (index) => <String, Object?>{
          'key': 'sub-$index',
          'name': 'Subcategory $index',
          'arxiv_category': 'cat.$index',
        },
      ),
    },
  ],
};

Map<String, Object?> settingsReaderWideConfigurationPayload() =>
    <String, Object?>{
      'tenant_id': settingsReaderTenantId,
      'user_id': settingsReaderUserId,
      'current_goal': 'Server-owned goal',
      'categories': <Object?>[
        <String, Object?>{
          'id': '88888888-8888-8888-8888-888888888888',
          'name': 'Subcategory 0',
          'description': 'system:sub-0:cat.0',
          'is_locked': true,
          'archived': false,
          'version': 1,
        },
      ],
      'topic_slots': <Object?>[
        <String, Object?>{
          'category_id': '88888888-8888-8888-8888-888888888888',
          'rank': 1,
          'is_active': true,
          'temporary_pin': false,
        },
      ],
      'plans': <Object?>[],
      'limits': <String, Object?>{
        'max_topics': 10,
        'active_topic_slots': 10,
        'max_plans': 1,
        'min_reports': 1,
        'max_reports': 4,
      },
    };

class RecordingCoreApiClient implements CoreApiClient, MultipartCoreApiClient {
  RecordingCoreApiClient({
    this.fetchResults = const <String, ApiResult<Object?>>{},
    this.commandResults = const <String, ApiResult<Object?>>{},
  });

  final Map<String, ApiResult<Object?>> fetchResults;
  final Map<String, ApiResult<Object?>> commandResults;
  final List<ApiCommand<Object?>> commands = <ApiCommand<Object?>>[];
  final List<ApiMultipartCommand<Object?>> multipartCommands =
      <ApiMultipartCommand<Object?>>[];

  @override
  Future<ApiResult<T>> fetch<T>(ApiQuery<T> query) async =>
      _result<T>(fetchResults[query.path]);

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

class SettingsReaderPreferencesDouble implements ReaderPreferencesRepository {
  @override
  Future<ReaderPreferences> load() async => const ReaderPreferences();

  @override
  Future<ReaderPreferences> save(ReaderPreferences preferences) async =>
      preferences;
}

class SettingsReaderNoopPicker implements ModelArtifactPicker {
  @override
  Future<PickedOnnxFile?> pickOnnx() async => null;
}
