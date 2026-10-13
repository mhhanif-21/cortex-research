// Purpose: menghubungkan permukaan pengaturan ke API Core terautentikasi dan durable untuk konfigurasi, rute Gemini, serta siklus model ONNX privat.
// Adaptor ini hanya memetakan DTO aman; tidak menyimpan pengaturan lokal, mengirim cakupan tenant dari formulir, atau mengekspos byte artefak setelah unggah.

import 'dart:convert';

import '../../core/api/api_models.dart';
import '../../core/api/core_api_client.dart';
import '../../core/api/json_codec.dart';
import 'settings_workflow_models.dart';

part 'core_settings_workflow_repository_parsers.dart';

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

  /// Loads only server data required by the daily controls and category catalog.
  Future<SettingsWorkflowData> load() async {
    final results = await Future.wait<ApiResult<Object?>>(
      <Future<ApiResult<Object?>>>[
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
          ApiQuery<Object?>(
            path: '/v1/settings/categories/catalog',
            metadata: _metadataFactory(),
          ),
        ),
      ],
    );
    final configuration = _configurationFromPayload(
      _require(results[1], 'Konfigurasi pengaturan belum dapat dimuat.'),
    );
    return SettingsWorkflowData(
      settings: _settingsFromPayload(
        _require(results[0], 'Pengaturan belum dapat dimuat.'),
        configuration.limits,
      ),
      configuration: configuration,
      categoryCatalog: _categoryCatalogFromPayload(
        _require(results[2], 'Katalog kategori belum dapat dimuat.'),
      ),
      modelRoutes: const <GeminiRouteConfiguration>[],
      modelStatuses: const <PersonalizationModelStatus>[],
    );
  }

  /// Menyimpan jadwal daily tanpa menulis ulang konfigurasi server lain.
  Future<void> saveDailyTime({
    required ServerSettings settings,
    required String fetchTime,
  }) {
    return _sendVoid(
      ApiCommand<Object?>(
        method: 'PATCH',
        path: '/v1/settings',
        metadata: _metadataFactory(),
        body: <String, Object?>{
          'timezone': settings.timezone,
          'fetch_time': fetchTime,
          'base_version': settings.version,
        },
      ),
      'Jadwal daily belum tersimpan.',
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

  Future<void> createCategory({required String name, String? description}) {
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

  /// Mengganti seluruh subkategori aktif; klien menegakkan batas sepuluh slot.
  Future<void> replaceCategorySelection(List<String> subcategoryKeys) async {
    if (subcategoryKeys.isEmpty || subcategoryKeys.length > 10) {
      throw const SettingsWorkflowFailure(
        'Pilih 1 sampai 10 subkategori aktif.',
        kind: ApiErrorKind.validation,
      );
    }
    await _sendVoid(
      ApiCommand<Object?>(
        method: 'PUT',
        path: '/v1/settings/categories/selection',
        metadata: _metadataFactory(),
        body: <String, Object?>{'subcategory_keys': subcategoryKeys},
      ),
      'Subkategori aktif belum tersimpan.',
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
    final manifest = _jsonObject(
      manifestJson,
      'Manifest model harus berupa JSON object.',
    );
    final metrics = _jsonObject(
      metricsJson,
      'Metrics model harus berupa JSON object.',
    );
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
        path:
            '/v1/personalization-models/${Uri.encodeComponent(model.artifactId)}/${Uri.encodeComponent(model.artifactVersion)}/activate?expected_previous_assignment_version=$expectedPreviousAssignmentVersion',
        metadata: _metadataFactory(),
      ),
      'Model belum dapat diaktifkan.',
    );
  }

  Future<void> rollbackModel(int expectedPreviousAssignmentVersion) {
    return _sendVoid(
      ApiCommand<Object?>(
        path:
            '/v1/personalization-models/rollback?expected_previous_assignment_version=$expectedPreviousAssignmentVersion',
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
      ApiErrorKind.unauthorized ||
      ApiErrorKind.forbidden => const SettingsWorkflowFailure(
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
}
