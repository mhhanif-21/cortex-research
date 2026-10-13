// Purpose: menyimpan formulir pengaturan pengguna melalui Core API terautentikasi tanpa membocorkan detail transport atau penyedia ke UI.
// Kontrak pengaturan Core saat ini menyimpan nilai goal, topik, kategori, dan bantuan pelatihan di dalam field konfigurasi JSON berversi.

import '../../core/api/api_models.dart';
import '../../core/api/core_api_client.dart';
import '../../core/api/json_codec.dart';
import 'settings_models.dart';

typedef SettingsRequestMetadataFactory =
    ApiRequestMetadata Function({String? idempotencyKey});

/// Kontrak penyimpanan pengaturan yang dipakai layar pengaturan dan pengujian.
abstract interface class SettingsRepository {
  Future<SettingsSnapshot> save(SettingsSnapshot settings);
}

class SettingsSyncFailure implements Exception {
  const SettingsSyncFailure(this.message, {this.kind});

  final String message;
  final ApiErrorKind? kind;

  @override
  String toString() => message;
}

class CoreSettingsRepository implements SettingsRepository {
  CoreSettingsRepository({
    required CoreApiClient client,
    required SettingsRequestMetadataFactory metadataFactory,
  }) : _client = client,
       _metadataFactory = metadataFactory;

  final CoreApiClient _client;
  final SettingsRequestMetadataFactory _metadataFactory;

  /// Confirms that the authenticated owner has the profile/settings
  /// row. This is a read-only login gate, not a client-side profile bootstrap.
  Future<void> verifyProvisionedProfile() async {
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(path: '/v1/settings', metadata: _metadataFactory()),
    );
    if (!result.isSuccess) {
      throw SettingsSyncFailure(
        'Profil belum dapat dimuat.',
        kind: result.error?.kind,
      );
    }
    final payload = result.value;
    final timezone = payload is Map ? payload['timezone'] : null;
    if (timezone is! String || timezone.trim().isEmpty) {
      throw const SettingsSyncFailure(
        'Respons profil dari Core tidak valid.',
        kind: ApiErrorKind.unexpected,
      );
    }
  }

  @override
  Future<SettingsSnapshot> save(SettingsSnapshot settings) async {
    final result = await _client.send<Object?>(
      ApiCommand<Object?>(
        method: 'PATCH',
        path: '/v1/settings',
        metadata: _metadataFactory(),
        body: settingsSnapshotToPatch(settings),
      ),
    );
    if (!result.isSuccess) {
      throw SettingsSyncFailure(
        result.error?.message ?? 'Pengaturan belum tersinkronisasi.',
        kind: result.error?.kind,
      );
    }
    try {
      return settingsSnapshotFromPayload(result.value, fallback: settings);
    } on FormatException {
      throw const SettingsSyncFailure(
        'Respons pengaturan dari Core tidak valid.',
      );
    }
  }
}

Map<String, Object?> settingsSnapshotToPatch(SettingsSnapshot settings) {
  return <String, Object?>{
    'timezone': settings.timezone,
    'fetch_time': settings.fetchTime,
    'notification_time': settings.notificationTime,
    'generation_config': <String, Object?>{
      'goal': settings.goal,
      'topic': settings.topic,
      'category': settings.category,
      'training_help': settings.trainingHelp,
    },
    'personalization_config': <String, Object?>{
      'training_help': settings.trainingHelp,
    },
    'base_version': settings.version,
  };
}

SettingsSnapshot settingsSnapshotFromPayload(
  Object? payload, {
  required SettingsSnapshot fallback,
}) {
  final value = requireJsonObject(payload);
  final generation = requireJsonObjectOrEmpty(value['generation_config']);
  final personalization = requireJsonObjectOrEmpty(
    value['personalization_config'],
  );
  final version = value['version'];
  if (version != null && version is! int) throw const FormatException();
  return SettingsSnapshot(
    timezone: _string(value['timezone']) ?? fallback.timezone,
    fetchTime: _string(value['fetch_time']) ?? fallback.fetchTime,
    notificationTime:
        _string(value['notification_time']) ?? fallback.notificationTime,
    goal: _string(generation['goal']) ?? fallback.goal,
    topic: _string(generation['topic']) ?? fallback.topic,
    category: _string(generation['category']) ?? fallback.category,
    trainingHelp:
        _bool(generation['training_help']) ??
        _bool(personalization['training_help']) ??
        fallback.trainingHelp,
    version: version as int? ?? fallback.version,
  );
}

String? _string(Object? value) => readJsonStringValue(value);

bool? _bool(Object? value) => value is bool ? value : null;
