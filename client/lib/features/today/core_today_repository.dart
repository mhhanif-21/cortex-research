// Purpose: memuat daftar harian terautentikasi dari Core dan menahan snapshot sukses terbaru untuk proses saat ini.
// Adaptor ini memetakan DTO paper publik Core ke model Today aman presentasi; penyimpanan offline terenkripsi durable tetap batas S7.

import '../../core/api/api_models.dart';
import '../../core/api/core_api_client.dart';
import '../../core/api/json_codec.dart';
import '../../core/utils/account_calendar.dart';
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
       _nowUtc = nowUtc ?? (() => DateTime.now().toUtc()),
       _calendar = AccountCalendar(
         client: client,
         metadata: () => metadataFactory(),
         nowUtc: nowUtc,
       );

  final CoreApiClient _client;
  final TodayRequestMetadataFactory _metadataFactory;
  final DateTime Function() _nowUtc;
  final AccountCalendar _calendar;
  List<DailyPaper> _cache = const <DailyPaper>[];

  @override
  Future<List<DailyPaper>> loadCached() async => _cache;

  @override
  Future<ApiResult<TodaySnapshot>> refresh({String? targetDate}) async {
    String? yesterday;
    if (targetDate == null) {
      final day = await _calendar.loadDay();
      if (!day.isSuccess) {
        return ApiResult<TodaySnapshot>.failure(day.error!);
      }
      targetDate = day.value!.today;
      yesterday = day.value!.yesterday;
    }
    return _refreshDate(targetDate, yesterday: yesterday);
  }

  /// Memuat satu tanggal eksplisit dengan fallback kemarin paling banyak sekali.
  Future<ApiResult<TodaySnapshot>> _refreshDate(
    String localDate, {
    String? yesterday,
  }) async {
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(
        path: '/v1/daily-lists/$localDate',
        metadata: _metadataFactory(),
      ),
    );
    if (!result.isSuccess) {
      if (result.error?.kind == ApiErrorKind.notFound && yesterday != null) {
        return _refreshDate(yesterday);
      }
      return ApiResult<TodaySnapshot>.failure(result.error!);
    }
    try {
      final papers = _papersFromPayload(result.value);
      if (papers.isEmpty && yesterday != null) {
        return _refreshDate(yesterday);
      }
      _cache = List<DailyPaper>.unmodifiable(papers);
      return ApiResult<TodaySnapshot>.success(
        TodaySnapshot(
          papers: _cache,
          fetchedAtUtc: _nowUtc(),
          canSelect: requireJsonObject(result.value)['can_select'] == true,
          expiresAt: requireJsonObject(result.value)['expires_at'] is String
              ? DateTime.parse(
                  requireJsonObject(result.value)['expires_at'] as String,
                )
              : null,
        ),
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

  static List<DailyPaper> _papersFromPayload(Object? payload) {
    final value = requireJsonObject(payload);
    final items = value['items'];
    if (items is! List) throw const FormatException();
    return items
        .map((item) => _paperFromJson(requireJsonObject(item)))
        .toList(growable: false);
  }

  static DailyPaper _paperFromJson(Map<String, Object?> value) {
    final arxivId = requireJsonString(value, 'arxiv_id');
    final abstractEnglish = requireJsonString(value, 'abstract_en');
    final abstractIndonesian = requireJsonStringOrNull(value, 'abstract_id');
    final translationStatus = readJsonString(value, 'translation_status');
    // Status unavailable wajib memakai abstrak Inggris kanonik, bukan terjemahan parsial.
    final availabilityFailed = translationStatus == 'translation_unavailable';
    return DailyPaper(
      id: requireJsonString(value, 'id'),
      title: requireJsonString(value, 'title'),
      authors: _authors(value['authors']),
      topic: readJsonString(value, 'topic') ?? '',
      abstractSnippet: availabilityFailed
          ? abstractEnglish
          : (abstractIndonesian ?? abstractEnglish),
      category:
          readJsonString(value, 'category') ??
          readJsonString(value, 'category_name') ??
          '',
      sourceUrl: arxivId.startsWith('http')
          ? arxivId
          : 'https://arxiv.org/abs/$arxivId',
      status: _paperStatus(
        requireJsonString(value, 'status'),
        readJsonString(value, 'triage_state'),
      ),
      reportId: requireJsonStringOrNull(value, 'report_id'),
      translationStatus: translationStatus,
      abstractEnglish: abstractEnglish,
    );
  }

  static String _authors(Object? value) {
    final authors = jsonStringList(value);
    return authors.isEmpty ? 'Authors not available' : authors.join(', ');
  }

  /// Memetakan sembilan nilai paper_status backend ke status tampilan kanonik.
  static PaperStatus _paperStatus(String value, String? triageState) {
    return switch (value.toUpperCase()) {
      'ACCEPTED' || 'REPORT_READY' => PaperStatus.accepted,
      'PROCESSING' => PaperStatus.processing,
      'DEFERRED' => PaperStatus.deferred,
      'REJECTED' => PaperStatus.rejected,
      'REPORT_FAILED' => PaperStatus.reportFailed,
      'DISCOVERED' || 'OFFERED' || 'PENDING_TRIAGE' =>
        triageState == 'selected'
            ? PaperStatus.selectedByAi
            : PaperStatus.newPaper,
      _ => PaperStatus.newPaper,
    };
  }
}
