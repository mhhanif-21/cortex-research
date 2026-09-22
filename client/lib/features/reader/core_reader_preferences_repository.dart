// Purpose: persist reader theme and text scale through the authenticated Core
// settings row so preferences survive application and Core process restart.
// Boundary: preference values share the versioned settings document and never
// become a local production substitute for durable Core storage.

import '../../core/api/api_models.dart';
import '../../core/api/core_api_client.dart';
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
    return _map(result.value);
  }

  Map<String, Object?> _map(Object? value) {
    if (value is! Map) return const <String, Object?>{};
    final result = <String, Object?>{};
    for (final entry in value.entries) {
      if (entry.key is String) {
        result[entry.key as String] = entry.value;
      }
    }
    return result;
  }

  ReaderPreferences _preferencesFromSettings(Map<String, Object?> settings) {
    final personalization = _map(settings['personalization_config']);
    final theme = switch (personalization['reader_theme']) {
      'dark' => ReaderTheme.dark,
      'sepia' => ReaderTheme.sepia,
      'malam' => ReaderTheme.malam,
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
    return ReaderPreferences(
      theme: theme,
      fontScale: fontScale,
      lineHeight: lineHeight,
      contentWidth: contentWidth,
    );
  }

  int _requiredInt(Object? value) {
    if (value is int) return value;
    throw StateError('Core settings version is invalid.');
  }
}
