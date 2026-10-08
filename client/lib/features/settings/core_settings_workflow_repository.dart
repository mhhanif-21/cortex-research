// Purpose: connect the settings surface to authenticated, durable Core
// APIs for configuration, Gemini routes, and private ONNX model lifecycle.
// Boundary: this adapter maps safe DTOs only. It never stores settings locally,
// sends tenant scope from a form, or exposes artifact bytes after upload.

import 'dart:convert';

import '../../core/api/api_models.dart';
import '../../core/api/core_api_client.dart';
import 'settings_workflow_models.dart';

typedef SettingsWorkflowMetadataFactory =
    ApiRequestMetadata Function({String? idempotencyKey});

class CoreSettingsWorkflowRepository {
  CoreSettingsWorkflowRepository({
    required CoreApiClient client,
    required MultipartCoreApiClient multipartClient,
    required SettingsWorkflowMetadataFactory metadataFactory,
  }) : _client = client,
       _multipartClient = multipartClient,
       _metadataFactory = metadataFactory;

  final CoreApiClient _client;
  final MultipartCoreApiClient _multipartClient;
  final SettingsWorkflowMetadataFactory _metadataFactory;

  /// Loads all server-owned data before an editable settings value is shown.
  Future<SettingsWorkflowData> load() async {
    final results = await Future.wait<ApiResult<Object?>>(<Future<ApiResult<Object?>>>[
      _client.fetch<Object?>(
        ApiQuery<Object?>(path: '/v1/settings', metadata: _metadataFactory()),
      ),
      _client.fetch<Object?>(
        ApiQuery<Object?>(
          path: '/v1/settings/configuration',
          metadata: _metadataFactory(),
        ),
      ),
      _client.fetch<Object?>(
        ApiQuery<Object?>(path: '/v1/model-routes', metadata: _metadataFactory()),
      ),
      _client.fetch<Object?>(
        ApiQuery<Object?>(
          path: '/v1/personalization-models',
          metadata: _metadataFactory(),
        ),
      ),
    ]);
    final configuration = _configurationFromPayload(
      _require(results[1], 'Konfigurasi pengaturan belum dapat dimuat.'),
    );
    return SettingsWorkflowData(
      settings: _settingsFromPayload(
        _require(results[0], 'Pengaturan belum dapat dimuat.'),
        configuration.limits,
      ),
      configuration: configuration,
      modelRoutes: _routesFromPayload(
        _require(results[2], 'Rute model belum dapat dimuat.'),
      ),
      modelStatuses: _modelStatusesFromPayload(
        _require(results[3], 'Status model belum dapat dimuat.'),
      ),
    );
  }

  Future<void> saveSettings({
    required ServerSettings settings,
    required String fetchTime,
    required String notificationTime,
    required String reminderTime,
    required int minReports,
    required int maxReports,
    required bool trainingHelp,
    required String defaultPipelineVersion,
  }) {
    return _sendVoid(
      ApiCommand<Object?>(
        method: 'PATCH',
        path: '/v1/settings',
        metadata: _metadataFactory(),
        body: settings.toPatch(
          fetchTime: fetchTime,
          notificationTime: notificationTime,
          reminderTime: reminderTime,
          minReports: minReports,
          maxReports: maxReports,
          trainingHelp: trainingHelp,
          defaultPipelineVersion: defaultPipelineVersion,
        ),
      ),
      'Pengaturan belum tersimpan.',
    );
  }

  Future<void> replaceGoal(String goal) {
    return _sendVoid(
      ApiCommand<Object?>(
        method: 'PUT',
        path: '/v1/settings/goals',
        metadata: _metadataFactory(),
        body: <String, Object?>{'goal_text': goal.trim()},
      ),
      'Tujuan riset belum tersimpan.',
    );
  }

  Future<void> createCategory({
    required String name,
    String? description,
  }) {
    return _sendVoid(
      ApiCommand<Object?>(
        path: '/v1/settings/categories',
        metadata: _metadataFactory(),
        body: <String, Object?>{
          'name': name.trim(),
          if (description != null && description.trim().isNotEmpty)
            'description': description.trim(),
        },
      ),
      'Kategori belum tersimpan.',
    );
  }

  Future<void> setCategoryState({
    required SettingsCategory category,
    bool? locked,
    bool? archived,
  }) {
    return _sendVoid(
      ApiCommand<Object?>(
        method: 'PATCH',
        path: '/v1/settings/categories/${Uri.encodeComponent(category.id)}',
        metadata: _metadataFactory(),
        body: <String, Object?>{
          if (locked != null) 'is_locked': locked,
          if (archived != null) 'archived': archived,
        },
      ),
      'Status kategori belum diperbarui.',
    );
  }

  Future<void> replaceTopics(List<String> categoryIds) {
    return _sendVoid(
      ApiCommand<Object?>(
        method: 'PUT',
        path: '/v1/settings/topics',
        metadata: _metadataFactory(),
        body: <String, Object?>{'category_ids': categoryIds},
      ),
      'Urutan topik belum tersimpan.',
    );
  }

  Future<void> pinTopic(String categoryId) {
    return _sendVoid(
      ApiCommand<Object?>(
        method: 'PUT',
        path: '/v1/settings/topics/${Uri.encodeComponent(categoryId)}/pin',
        metadata: _metadataFactory(),
      ),
      'Pin topik belum diperbarui.',
    );
  }

  Future<void> createPlan({
    required String startDate,
    required String endDate,
    required List<String> categoryIds,
    required int minReports,
    required int maxReports,
  }) {
    return _sendVoid(
      ApiCommand<Object?>(
        path: '/v1/settings/plans',
        metadata: _metadataFactory(),
        body: <String, Object?>{
          'start_date': startDate,
          'end_date': endDate,
          'category_ids': categoryIds,
          'generation_config': <String, Object?>{
            'min_reports': minReports,
            'max_reports': maxReports,
          },
        },
      ),
      'Rencana topik belum tersimpan.',
    );
  }

  Future<void> saveModelRoute(GeminiRouteConfiguration route) {
    return _sendVoid(
      ApiCommand<Object?>(
        method: 'PATCH',
        path: '/v1/model-routes/${Uri.encodeComponent(route.routeKey)}',
        metadata: _metadataFactory(),
        body: <String, Object?>{
          'expected_version': route.version,
          'model_order': route.modelOrder,
        },
      ),
      'Urutan model belum tersimpan.',
    );
  }

  Future<void> uploadModel({
    required SettingsConfiguration configuration,
    required PickedOnnxFile file,
    required String manifestJson,
    required String metricsJson,
  }) async {
    final manifest = _jsonObject(manifestJson, 'Manifest model harus berupa JSON object.');
    final metrics = _jsonObject(metricsJson, 'Metrics model harus berupa JSON object.');
    // Scope never comes from a free-form field. Core validates this same
    // authenticated scope before any private artifact is written.
    manifest['tenant_id'] = configuration.tenantId;
    manifest['user_id'] = configuration.userId;
    final result = await _multipartClient.sendMultipart<Object?>(
      ApiMultipartCommand<Object?>(
        path: '/v1/personalization-models',
        metadata: _metadataFactory(),
        fields: <String, String>{
          'manifest': jsonEncode(manifest),
          'metrics': jsonEncode(metrics),
        },
        file: ApiMultipartFile(
          fieldName: 'artifact',
          fileName: file.name,
          contentType: file.contentType,
          bytes: file.bytes,
        ),
      ),
    );
    _require(result, 'Model belum dapat diunggah.');
  }

  Future<void> activateModel({
    required PersonalizationModelStatus model,
    required int expectedPreviousAssignmentVersion,
  }) {
    return _sendVoid(
      ApiCommand<Object?>(
        path: '/v1/personalization-models/${Uri.encodeComponent(model.artifactId)}/${Uri.encodeComponent(model.artifactVersion)}/activate?expected_previous_assignment_version=$expectedPreviousAssignmentVersion',
        metadata: _metadataFactory(),
      ),
      'Model belum dapat diaktifkan.',
    );
  }

  Future<void> rollbackModel(int expectedPreviousAssignmentVersion) {
    return _sendVoid(
      ApiCommand<Object?>(
        path: '/v1/personalization-models/rollback?expected_previous_assignment_version=$expectedPreviousAssignmentVersion',
        metadata: _metadataFactory(),
      ),
      'Model sebelumnya belum dapat dipulihkan.',
    );
  }

  Future<void> _sendVoid(ApiCommand<Object?> command, String fallback) async {
    _require(await _client.send<Object?>(command), fallback);
  }

  Object? _require(ApiResult<Object?> result, String fallback) {
    if (result.isSuccess) return result.value;
    throw _failure(result.error, fallback);
  }

  SettingsWorkflowFailure _failure(ApiError? error, String fallback) {
    return switch (error?.kind) {
      ApiErrorKind.conflict => const SettingsWorkflowFailure(
        'Data telah berubah di perangkat lain. Muat ulang sebelum menyimpan lagi.',
        kind: ApiErrorKind.conflict,
      ),
      ApiErrorKind.validation => const SettingsWorkflowFailure(
        'Input tidak valid. Periksa nilai yang ditandai dan coba lagi.',
        kind: ApiErrorKind.validation,
      ),
      ApiErrorKind.unauthorized || ApiErrorKind.forbidden => const SettingsWorkflowFailure(
        'Sesi atau hak akses tidak valid. Masuk kembali untuk melanjutkan.',
        kind: ApiErrorKind.unauthorized,
      ),
      ApiErrorKind.server => const SettingsWorkflowFailure(
        'Core sementara tidak tersedia. Perubahan belum diterapkan.',
        kind: ApiErrorKind.server,
      ),
      _ => SettingsWorkflowFailure(fallback, kind: error?.kind),
    };
  }

  ServerSettings _settingsFromPayload(
    Object? payload,
    ConfigurationLimits limits,
  ) {
    final value = _map(payload, 'Respons pengaturan tidak valid.');
    final generation = _map(value['generation_config'], 'Konfigurasi quota tidak valid.');
    final personalization = _map(
      value['personalization_config'],
      'Konfigurasi personalisasi tidak valid.',
    );
    return ServerSettings(
      timezone: _string(value['timezone'], 'timezone'),
      fetchTime: _string(value['fetch_time'], 'fetch_time'),
      notificationTime: _string(value['notification_time'], 'notification_time'),
      reminderTime: _string(value['reminder_time'], 'reminder_time'),
      generationConfig: <String, Object?>{
        ...generation,
        'min_reports': _intOr(generation['min_reports'], limits.minReports),
        'max_reports': _intOr(generation['max_reports'], limits.maxReports),
      },
      personalizationConfig: personalization,
      version: _int(value['version'], 'version'),
    );
  }

  SettingsConfiguration _configurationFromPayload(Object? payload) {
    final value = _map(payload, 'Respons konfigurasi tidak valid.');
    final limitsPayload = _map(value['limits'], 'Batas konfigurasi tidak valid.');
    final limits = ConfigurationLimits(
      maxTopics: _int(limitsPayload['max_topics'], 'max_topics'),
      activeTopicSlots: _int(limitsPayload['active_topic_slots'], 'active_topic_slots'),
      maxPlans: _int(limitsPayload['max_plans'], 'max_plans'),
      minReports: _int(limitsPayload['min_reports'], 'min_reports'),
      maxReports: _int(limitsPayload['max_reports'], 'max_reports'),
    );
    return SettingsConfiguration(
      tenantId: _string(value['tenant_id'], 'tenant_id'),
      userId: _string(value['user_id'], 'user_id'),
      currentGoal: value['current_goal'] is String
          ? (value['current_goal'] as String).trim()
          : null,
      categories: _list(value['categories'], 'categories')
          .map((item) => _categoryFromPayload(item))
          .toList(growable: false),
      topicSlots: _list(value['topic_slots'], 'topic_slots')
          .map((item) => _topicFromPayload(item))
          .toList(growable: false),
      plans: _list(value['plans'], 'plans')
          .map((item) => _planFromPayload(item))
          .toList(growable: false),
      limits: limits,
    );
  }

  SettingsCategory _categoryFromPayload(Object? payload) {
    final value = _map(payload, 'Kategori dari Core tidak valid.');
    return SettingsCategory(
      id: _string(value['id'], 'category.id'),
      name: _string(value['name'], 'category.name'),
      description: value['description'] is String
          ? (value['description'] as String).trim()
          : null,
      isLocked: _bool(value['is_locked'], 'category.is_locked'),
      archived: _bool(value['archived'], 'category.archived'),
      version: _int(value['version'], 'category.version'),
    );
  }

  RankedTopic _topicFromPayload(Object? payload) {
    final value = _map(payload, 'Topik dari Core tidak valid.');
    return RankedTopic(
      categoryId: _string(value['category_id'], 'topic.category_id'),
      rank: _int(value['rank'], 'topic.rank'),
      isActive: _bool(value['is_active'], 'topic.is_active'),
      temporaryPin: _bool(value['temporary_pin'], 'topic.temporary_pin'),
    );
  }

  TopicPlanSummary _planFromPayload(Object? payload) {
    final value = _map(payload, 'Rencana topik dari Core tidak valid.');
    final config = _map(value['generation_config'], 'Quota rencana tidak valid.');
    return TopicPlanSummary(
      id: _string(value['id'], 'plan.id'),
      startDate: _string(value['start_date'], 'plan.start_date'),
      endDate: _string(value['end_date'], 'plan.end_date'),
      status: _string(value['status'], 'plan.status'),
      categoryIds: _list(value['category_ids'], 'plan.category_ids')
          .map((item) => _string(item, 'plan.category_id'))
          .toList(growable: false),
      generationConfig: <String, int>{
        'min_reports': _int(config['min_reports'], 'plan.min_reports'),
        'max_reports': _int(config['max_reports'], 'plan.max_reports'),
      },
    );
  }

  List<GeminiRouteConfiguration> _routesFromPayload(Object? payload) {
    final value = _map(payload, 'Respons rute model tidak valid.');
    return _list(value['routes'], 'routes')
        .map((item) {
          final route = _map(item, 'Rute model tidak valid.');
          return GeminiRouteConfiguration(
            routeKey: _string(route['route_key'], 'route_key'),
            modelOrder: _list(route['model_order'], 'model_order')
                .map((model) => _string(model, 'model'))
                .toList(growable: false),
            version: _int(route['version'], 'route.version'),
          );
        })
        .toList(growable: false);
  }

  List<PersonalizationModelStatus> _modelStatusesFromPayload(Object? payload) {
    final value = _map(payload, 'Respons status model tidak valid.');
    return _list(value['items'], 'model items')
        .map((item) {
          final model = _map(item, 'Status model tidak valid.');
          return PersonalizationModelStatus(
            artifactId: _string(model['artifact_id'], 'artifact_id'),
            artifactVersion: _string(model['artifact_version'], 'artifact_version'),
            lifecycleState: _string(model['lifecycle_state'], 'lifecycle_state'),
            active: _bool(model['active'], 'model.active'),
            assignmentVersion: model['assignment_version'] == null
                ? null
                : _int(model['assignment_version'], 'assignment_version'),
          );
        })
        .toList(growable: false);
  }

  Map<String, Object?> _jsonObject(String source, String errorMessage) {
    try {
      final decoded = jsonDecode(source);
      return _map(decoded, errorMessage);
    } on FormatException {
      throw SettingsWorkflowFailure(errorMessage, kind: ApiErrorKind.validation);
    }
  }

  Map<String, Object?> _map(Object? payload, String errorMessage) {
    if (payload is! Map) {
      throw SettingsWorkflowFailure(errorMessage, kind: ApiErrorKind.unexpected);
    }
    final result = <String, Object?>{};
    for (final entry in payload.entries) {
      if (entry.key is! String) {
        throw SettingsWorkflowFailure(errorMessage, kind: ApiErrorKind.unexpected);
      }
      result[entry.key as String] = entry.value;
    }
    return result;
  }

  List<Object?> _list(Object? payload, String field) {
    if (payload is! List) {
      throw SettingsWorkflowFailure('Respons $field tidak valid.');
    }
    return List<Object?>.unmodifiable(payload);
  }

  String _string(Object? value, String field) {
    if (value is String && value.trim().isNotEmpty) return value.trim();
    throw SettingsWorkflowFailure('Respons $field tidak valid.');
  }

  int _int(Object? value, String field) {
    if (value is int) return value;
    throw SettingsWorkflowFailure('Respons $field tidak valid.');
  }

  int _intOr(Object? value, int serverProvidedFallback) =>
      value is int ? value : serverProvidedFallback;

  bool _bool(Object? value, String field) {
    if (value is bool) return value;
    throw SettingsWorkflowFailure('Respons $field tidak valid.');
  }
}
