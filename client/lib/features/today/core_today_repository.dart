// Purpose: load the authenticated daily list from Core and retain the latest
// successful snapshot for the current process.
// Boundary: this adapter maps public Core paper DTOs to the presentation-safe
// Today model. Durable encrypted offline storage remains the S7 boundary.

import '../../core/api/api_models.dart';
import '../../core/api/core_api_client.dart';
import 'today_models.dart';
import 'today_repository.dart';

typedef TodayRequestMetadataFactory =
    ApiRequestMetadata Function({String? idempotencyKey});

class CoreTodayRepository implements TodayRepository {
  CoreTodayRepository({
    required CoreApiClient client,
    required TodayRequestMetadataFactory metadataFactory,
    DateTime Function()? nowUtc,
  }) : _client = client,
       _metadataFactory = metadataFactory,
       _nowUtc = nowUtc ?? (() => DateTime.now().toUtc());

  final CoreApiClient _client;
  final TodayRequestMetadataFactory _metadataFactory;
  final DateTime Function() _nowUtc;
  List<DailyPaper> _cache = const <DailyPaper>[];

  @override
  Future<List<DailyPaper>> loadCached() async => _cache;

  @override
  Future<ApiResult<TodaySnapshot>> refresh() async {
    final localDate = _jakartaDate(_nowUtc());
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(
        path: '/v1/daily-lists/$localDate',
        metadata: _metadataFactory(),
      ),
    );
    if (!result.isSuccess) {
      return ApiResult<TodaySnapshot>.failure(result.error!);
    }
    try {
      final papers = _papersFromPayload(result.value);
      _cache = List<DailyPaper>.unmodifiable(papers);
      return ApiResult<TodaySnapshot>.success(
        TodaySnapshot(papers: _cache, fetchedAtUtc: _nowUtc()),
      );
    } on FormatException {
      return ApiResult<TodaySnapshot>.failure(ApiError.fromStatusCode(500));
    }
  }

  DailyPaper? findCached(String paperId) {
    for (final paper in _cache) {
      if (paper.id == paperId) return paper;
    }
    return null;
  }

  static String _jakartaDate(DateTime utc) {
    final jakarta = utc.toUtc().add(const Duration(hours: 7));
    final month = jakarta.month.toString().padLeft(2, '0');
    final day = jakarta.day.toString().padLeft(2, '0');
    return '${jakarta.year}-$month-$day';
  }

  static List<DailyPaper> _papersFromPayload(Object? payload) {
    final value = _objectMap(payload);
    final items = value['items'];
    if (items is! List) throw const FormatException();
    return items
        .map((item) => _paperFromJson(_objectMap(item)))
        .toList(growable: false);
  }

  static DailyPaper _paperFromJson(Map<String, Object?> value) {
    final arxivId = _requiredString(value, 'arxiv_id');
    final abstractEnglish = _requiredString(value, 'abstract_en');
    final abstractIndonesian = _optionalString(value, 'abstract_id');
    return DailyPaper(
      id: _requiredString(value, 'id'),
      title: _requiredString(value, 'title'),
      authors: _authors(value['authors']),
      topic: 'research',
      abstractSnippet: abstractIndonesian ?? abstractEnglish,
      category: 'research',
      sourceUrl: arxivId.startsWith('http')
          ? arxivId
          : 'https://arxiv.org/abs/$arxivId',
      status: _paperStatus(_requiredString(value, 'status')),
    );
  }

  static String _authors(Object? value) {
    if (value is! List || value.any((item) => item is! String)) {
      throw const FormatException();
    }
    final authors = value
        .cast<String>()
        .map((author) => author.trim())
        .where((author) => author.isNotEmpty)
        .toList(growable: false);
    return authors.isEmpty ? 'Penulis tidak tersedia' : authors.join(', ');
  }

  static PaperStatus _paperStatus(String value) {
    return switch (value.toUpperCase()) {
      'ACCEPTED' || 'PROCESSING' || 'REPORT_READY' =>
        value.toUpperCase() == 'PROCESSING'
            ? PaperStatus.processing
            : PaperStatus.accepted,
      'DEFERRED' => PaperStatus.deferred,
      'REJECTED' => PaperStatus.rejected,
      'PENDING_TRIAGE' || 'DISCOVERED' || 'OFFERED' => PaperStatus.newPaper,
      _ => throw const FormatException(),
    };
  }

  static Map<String, Object?> _objectMap(Object? value) {
    if (value is! Map) throw const FormatException();
    final mapped = <String, Object?>{};
    for (final entry in value.entries) {
      if (entry.key is! String) throw const FormatException();
      mapped[entry.key as String] = entry.value;
    }
    return mapped;
  }

  static String _requiredString(Map<String, Object?> value, String key) {
    final result = value[key];
    if (result is! String || result.trim().isEmpty) {
      throw const FormatException();
    }
    return result.trim();
  }

  static String? _optionalString(Map<String, Object?> value, String key) {
    final result = value[key];
    if (result == null) return null;
    if (result is! String || result.trim().isEmpty) {
      throw const FormatException();
    }
    return result.trim();
  }
}
