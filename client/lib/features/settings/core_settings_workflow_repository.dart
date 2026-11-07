// Menghubungkan pengaturan pengguna yang dirilis ke API Core terautentikasi.
// Data konfigurasi dan katalog dibaca dari Core; perubahan tetap memakai versi server.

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
    required SettingsWorkflowMetadataFactory metadataFactory,
  }) : _client = client,
       _metadataFactory = metadataFactory;

  final CoreApiClient _client;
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

  /// Menyimpan format saja sambil mempertahankan konfigurasi generasi yang lain.
  Future<void> saveDefaultFormat({
    required ServerSettings settings,
    required String pipelineVersion,
  }) {
    return _sendVoid(
      ApiCommand<Object?>(
        method: 'PATCH',
        path: '/v1/settings',
        metadata: _metadataFactory(),
        body: {
          'generation_config': {
            ...settings.generationConfig,
            'default_pipeline_version': pipelineVersion,
          },
          'base_version': settings.version,
        },
      ),
      'Default format could not be saved.',
    );
  }

  /// Menyimpan identitas default custom tanpa mengunci revisi pekerjaan mendatang.
  Future<void> saveCustomDefault({
    required ServerSettings settings,
    required String? formatId,
    required String builtinVersion,
  }) => _sendVoid(
    ApiCommand<Object?>(
      method: 'PATCH',
      path: '/v1/settings',
      metadata: _metadataFactory(),
      body: {
        'generation_config': {
          ...settings.generationConfig,
          'default_pipeline_version': builtinVersion,
          'default_format': formatId == null
              ? null
              : {'kind': 'custom', 'format_id': formatId},
        },
        'base_version': settings.version,
      },
    ),
    'Default format could not be saved.',
  );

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
