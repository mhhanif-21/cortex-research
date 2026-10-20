// Purpose: menyimpan tema pembaca dan skala teks melalui baris pengaturan Core terautentikasi agar preferensi bertahan melintasi restart aplikasi dan proses Core.
// Nilai preferensi berbagi dokumen pengaturan berversi dan tidak pernah menjadi pengganti lokal produksi untuk penyimpanan Core durable.

import '../../core/api/api_models.dart';
import '../../core/api/core_api_client.dart';
import '../../core/api/json_codec.dart';
import 'reader_models.dart';
import 'reader_preferences.dart';

typedef ReaderPreferencesMetadataFactory =
    ApiRequestMetadata Function({String? idempotencyKey});

class CoreReaderPreferencesRepository implements ReaderPreferencesRepository {
  CoreReaderPreferencesRepository({
    required CoreApiClient client,
    required ReaderPreferencesMetadataFactory metadataFactory,
  }) : _client = client,
       _metadataFactory = metadataFactory;

  final CoreApiClient _client;
  final ReaderPreferencesMetadataFactory _metadataFactory;

  @override
  Future<ReaderPreferences> load() async {
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(path: '/v1/settings', metadata: _metadataFactory()),
    );
    final settings = _requireMap(result);
    return _preferencesFromSettings(settings);
  }

  @override
  Future<ReaderPreferences> save(ReaderPreferences preferences) async {
    final current = await _client.fetch<Object?>(
      ApiQuery<Object?>(path: '/v1/settings', metadata: _metadataFactory()),
    );
    final settings = _requireMap(current);
    final personalization = _map(settings['personalization_config']);
    final result = await _client.send<Object?>(
      ApiCommand<Object?>(
        method: 'PATCH',
        path: '/v1/settings',
        metadata: _metadataFactory(),
        body: <String, Object?>{
          'personalization_config': <String, Object?>{
            ...personalization,
            'reader_theme': preferences.theme.name,
            'reader_font_scale': preferences.fontScale,
            'reader_font_family': preferences.fontFamily,
            'reader_line_height': preferences.lineHeight.name,
            'reader_content_width': preferences.contentWidth.name,
          },
          'base_version': _requiredInt(settings['version']),
        },
      ),
    );
    final saved = _requireMap(result);
    return _preferencesFromSettings(saved);
  }

  Map<String, Object?> _requireMap(ApiResult<Object?> result) {
    if (!result.isSuccess || result.value is! Map) {
      throw StateError('Core reader preferences request failed.');
    }
    return readJsonObject(result.value);
  }

  Map<String, Object?> _map(Object? value) => readJsonObject(value);

  ReaderPreferences _preferencesFromSettings(Map<String, Object?> settings) {
    final personalization = _map(settings['personalization_config']);
    // Tema Sepia kini tersimpan apa adanya; alias Malam lama tetap ke Dark.
    final theme = switch (personalization['reader_theme']) {
      'dark' || 'malam' => ReaderTheme.dark,
      'sepia' => ReaderTheme.sepia,
      _ => ReaderTheme.light,
    };
    final fontScale = personalization['reader_font_scale'] is num
        ? (personalization['reader_font_scale'] as num).toDouble()
        : 1.0;
    final lineHeight = switch (personalization['reader_line_height']) {
      'compact' => ReaderLineHeight.compact,
      'spacious' => ReaderLineHeight.spacious,
      _ => ReaderLineHeight.comfortable,
    };
    final contentWidth = switch (personalization['reader_content_width']) {
      'narrow' => ReaderContentWidth.narrow,
      'wide' => ReaderContentWidth.wide,
      _ => ReaderContentWidth.standard,
    };
    final storedFontFamily = personalization['reader_font_family'];
    final fontFamily =
        const <String>{
          'System',
          'Serif',
          'Sans Serif',
        }.contains(storedFontFamily)
        ? storedFontFamily as String
        : 'System';
    return ReaderPreferences(
      theme: theme,
      fontScale: fontScale,
      fontFamily: fontFamily,
      lineHeight: lineHeight,
      contentWidth: contentWidth,
    );
  }

  int _requiredInt(Object? value) {
    if (value is int) return value;
    throw StateError('Core settings version is invalid.');
  }
}
