// Purpose: map authenticated Core workflow endpoints to presentation-safe data.
// Boundary: all tenant and user scope is derived by Core from the access token;
// no client request contains tenant IDs, credentials, or provider payloads.

import '../../core/api/api_models.dart';
import '../../core/api/core_api_client.dart';
import '../../core/api/request_ids.dart';
import '../notifications/notification_models.dart';

typedef WorkflowMetadataFactory = ApiRequestMetadata Function({
  String? idempotencyKey,
});

enum CoreWorkflowState { ready, empty, offline, failure, unauthorized, validation, conflict }

class CoreWorkflowResult<T> {
  const CoreWorkflowResult._({required this.state, this.value, this.message = ''});

  final CoreWorkflowState state;
  final T? value;
  final String message;

  bool get isReady => state == CoreWorkflowState.ready;

  factory CoreWorkflowResult.ready(T value) =>
      CoreWorkflowResult<T>._(state: CoreWorkflowState.ready, value: value);

  factory CoreWorkflowResult.empty() => CoreWorkflowResult<T>._(
    state: CoreWorkflowState.empty,
  );

  factory CoreWorkflowResult.failure(ApiError? error) => CoreWorkflowResult<T>._(
    state: _stateForError(error),
    message: error?.message ?? 'Layanan Core belum tersedia.',
  );
}

class WorkflowPaper {
  const WorkflowPaper({
    required this.id,
    required this.title,
    required this.authors,
    required this.abstractText,
    required this.sourceUrl,
    required this.status,
    required this.version,
    required this.updatedAt,
  });

  final String id;
  final List<String> authors;
  final String title;
  final String abstractText;
  final String sourceUrl;
  final String status;
  final int version;
  final DateTime updatedAt;
}

class WorkflowTriageResult {
  const WorkflowTriageResult({
    required this.paperId,
    required this.action,
    required this.version,
    this.undoToken,
  });

  final String paperId;
  final String action;
  final int version;
  final String? undoToken;
}

class ManualArxivOutcome {
  const ManualArxivOutcome({
    required this.outcome,
    required this.paperId,
    this.jobId,
    this.reportId,
  });

  final String outcome;
  final String? paperId;
  final String? jobId;
  final String? reportId;
}

class ManualArxivPreview {
  const ManualArxivPreview({
    required this.identifier,
    required this.revision,
    required this.title,
    required this.authors,
    required this.abstractEn,
    required this.publishedAt,
    required this.withdrawn,
    required this.hasHtmlSource,
    required this.existingStatus,
    this.sourceMode,
    this.reportId,
    this.paperId,
    this.jobId,
    this.message,
  });

  final String identifier;
  final String revision;
  final String title;
  final List<String> authors;
  final String abstractEn;
  final DateTime publishedAt;
  final bool withdrawn;
  final bool hasHtmlSource;
  final String existingStatus;
  final String? sourceMode;
  final String? reportId;
  final String? paperId;
  final String? jobId;
  final String? message;
}

class AuditRecord {
  const AuditRecord({
    required this.id,
    required this.eventType,
    required this.createdAt,
    this.reason,
    this.entityId,
  });

  final String id;
  final String eventType;
  final DateTime createdAt;
  final String? reason;
  final String? entityId;
}

class CoreWorkflowRepository {
  CoreWorkflowRepository({
    required CoreApiClient client,
    required WorkflowMetadataFactory metadataFactory,
    DateTime Function()? nowUtc,
  }) : _client = client,
       _metadataFactory = metadataFactory,
       _nowUtc = nowUtc ?? (() => DateTime.now().toUtc());

  final CoreApiClient _client;
  final WorkflowMetadataFactory _metadataFactory;
  final DateTime Function() _nowUtc;

  Future<CoreWorkflowResult<List<WorkflowPaper>>> loadToday() async {
    final date = _jakartaDate(_nowUtc());
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(
        path: '/v1/daily-lists/$date',
        metadata: _metadataFactory(),
      ),
    );
    if (!result.isSuccess) {
      return result.error?.kind == ApiErrorKind.notFound
          ? CoreWorkflowResult<List<WorkflowPaper>>.empty()
          : CoreWorkflowResult.failure(result.error);
    }
    try {
      final items = _objectMap(result.value)['items'];
      if (items is! List) throw const FormatException();
      final papers = items.map((item) => _paper(_objectMap(item))).toList(growable: false);
      return papers.isEmpty
          ? CoreWorkflowResult<List<WorkflowPaper>>.empty()
          : CoreWorkflowResult<List<WorkflowPaper>>.ready(papers);
    } on FormatException {
      return CoreWorkflowResult<List<WorkflowPaper>>.failure(
        ApiError.fromStatusCode(500),
      );
    }
  }

  Future<CoreWorkflowResult<WorkflowPaper>> loadPaper(String paperId) async {
    if (!_isUuid(paperId)) {
      return CoreWorkflowResult<WorkflowPaper>.failure(ApiError.fromStatusCode(422));
    }
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(
        path: '/v1/papers/$paperId',
        metadata: _metadataFactory(),
      ),
    );
    if (!result.isSuccess) {
      return result.error?.kind == ApiErrorKind.notFound
          ? CoreWorkflowResult<WorkflowPaper>.empty()
          : CoreWorkflowResult.failure(result.error);
    }
    try {
      return CoreWorkflowResult.ready(_paper(_objectMap(result.value)));
    } on FormatException {
      return CoreWorkflowResult<WorkflowPaper>.failure(ApiError.fromStatusCode(500));
    }
  }

  Future<CoreWorkflowResult<WorkflowTriageResult>> submitTriage({
    required WorkflowPaper paper,
    required String action,
    int? interestScore,
    bool useProxyScore = false,
  }) async {
    if (!const <String>{'accept', 'reject', 'defer'}.contains(action) ||
        (interestScore != null && (interestScore < 1 || interestScore > 10))) {
      return CoreWorkflowResult<WorkflowTriageResult>.failure(ApiError.fromStatusCode(422));
    }
    final idempotencyKey = newIdempotencyKey('triage');
    final result = await _client.send<Object?>(
      ApiCommand<Object?>(
        path: '/v1/papers/${paper.id}/triage',
        metadata: _metadataFactory(idempotencyKey: idempotencyKey).copyWith(
          idempotencyHeaderName: 'Idempotency-Key',
        ),
        body: <String, Object?>{
          'action': action,
          if (interestScore != null) 'interest_score': interestScore,
          'score_source': useProxyScore ? 'proxy' : 'manual',
          'client_mutation_id': idempotencyKey,
          'base_version': paper.version,
        },
      ),
    );
    if (!result.isSuccess) return CoreWorkflowResult.failure(result.error);
    try {
      final value = _objectMap(result.value);
      final version = value['version'];
      if (version is! int || version < 1) throw const FormatException();
      return CoreWorkflowResult.ready(
        WorkflowTriageResult(
          paperId: _requiredUuid(value, 'paper_id'),
          action: _requiredString(value, 'action'),
          version: version,
          undoToken: _optionalString(value, 'undo_token'),
        ),
      );
    } on FormatException {
      return CoreWorkflowResult<WorkflowTriageResult>.failure(ApiError.fromStatusCode(500));
    }
  }

  Future<CoreWorkflowResult<void>> undoTriage({
    required String paperId,
    required String undoToken,
  }) async {
    final result = await _client.send<Object?>(
      ApiCommand<Object?>(
        path: '/v1/papers/$paperId/triage/undo',
        metadata: _metadataFactory(idempotencyKey: newIdempotencyKey('triage-undo')),
        body: <String, Object?>{'undo_token': undoToken},
      ),
    );
    return result.isSuccess
        ? CoreWorkflowResult<void>.ready(null)
        : CoreWorkflowResult<void>.failure(result.error);
  }

  Future<CoreWorkflowResult<ManualArxivPreview>> previewManualArxiv({
    required String input,
  }) async {
    final normalized = input.trim();
    if (!_isArxivReference(normalized)) {
      return CoreWorkflowResult<ManualArxivPreview>.failure(
        ApiError.fromStatusCode(
          422,
          serverMessage:
              'Format Arxiv tidak valid. Masukkan ID (cth: 2401.12345) atau URL https://arxiv.org/abs/...',
        ),
      );
    }
    final result = await _client.send<Object?>(
      ApiCommand<Object?>(
        path: '/v1/papers/preview',
        metadata: _metadataFactory(),
        body: <String, Object?>{
          'arxiv_input': normalized,
        },
      ),
    );
    if (!result.isSuccess) {
      return CoreWorkflowResult<ManualArxivPreview>.failure(result.error);
    }
    try {
      final value = _objectMap(result.value);
      final authorsList = value['authors'] is List
          ? (value['authors'] as List).map((e) => e.toString()).toList(growable: false)
          : const <String>[];
      final publishedAt = DateTime.tryParse(_requiredString(value, 'published_at')) ?? DateTime.now();
      return CoreWorkflowResult.ready(
        ManualArxivPreview(
          identifier: _requiredString(value, 'identifier'),
          revision: _requiredString(value, 'revision'),
          title: _requiredString(value, 'title'),
          authors: authorsList,
          abstractEn: _requiredString(value, 'abstract_en'),
          publishedAt: publishedAt,
          withdrawn: value['withdrawn'] == true,
          hasHtmlSource: value['has_html_source'] == true,
          sourceMode: _optionalString(value, 'source_mode'),
          existingStatus: _optionalString(value, 'existing_status') ?? 'none',
          reportId: _optionalUuid(value, 'report_id'),
          paperId: _optionalUuid(value, 'paper_id'),
          jobId: _optionalUuid(value, 'job_id'),
          message: _optionalString(value, 'message'),
        ),
      );
    } on FormatException {
      return CoreWorkflowResult<ManualArxivPreview>.failure(ApiError.fromStatusCode(500));
    }
  }

  Future<CoreWorkflowResult<ManualArxivOutcome>> submitManualArxiv({
    required String input,
    required bool withdrawnConfirmation,
  }) async {
    final normalized = input.trim();
    if (!_isArxivReference(normalized)) {
      return CoreWorkflowResult<ManualArxivOutcome>.failure(
        ApiError.fromStatusCode(
          422,
          serverMessage:
              'Format Arxiv tidak valid. Masukkan ID (cth: 2401.12345) atau URL https://arxiv.org/abs/...',
        ),
      );
    }
    final result = await _client.send<Object?>(
      ApiCommand<Object?>(
        path: '/v1/papers/manual',
        metadata: _metadataFactory(
          idempotencyKey: newIdempotencyKey('manual-arxiv'),
        ),
        body: <String, Object?>{
          'arxiv_input': normalized,
          'withdrawn_confirmation': withdrawnConfirmation,
        },
      ),
    );
    if (!result.isSuccess) {
      return result.error?.kind == ApiErrorKind.notFound
          ? CoreWorkflowResult<ManualArxivOutcome>.failure(
              const ApiError(
                kind: ApiErrorKind.validation,
                statusCode: 422,
                message: 'Arxiv tidak ditemukan.',
              ),
            )
          : CoreWorkflowResult.failure(result.error);
    }
    try {
      final value = _objectMap(result.value);
      final outcome = _requiredString(value, 'outcome');
      if (!const <String>{'queued', 'redirect', 'deferred'}.contains(outcome)) {
        throw const FormatException();
      }
      return CoreWorkflowResult.ready(
        ManualArxivOutcome(
          outcome: outcome,
          paperId: _optionalUuid(value, 'paper_id'),
          jobId: _optionalUuid(value, 'job_id'),
          reportId: _optionalUuid(value, 'report_id'),
        ),
      );
    } on FormatException {
      return CoreWorkflowResult<ManualArxivOutcome>.failure(ApiError.fromStatusCode(500));
    }
  }

  Future<CoreWorkflowResult<List<AuditRecord>>> loadAudit() =>
      _loadAuditEndpoint('/v1/audit/triage');

  Future<CoreWorkflowResult<List<WorkflowPaper>>> loadRecentRejected() async {
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(
        path: '/v1/papers?status=rejected&page_size=100',
        metadata: _metadataFactory(),
      ),
    );
    if (!result.isSuccess) return CoreWorkflowResult.failure(result.error);
    try {
      final items = _objectMap(result.value)['items'];
      if (items is! List) throw const FormatException();
      final papers = items.map((item) => _paper(_objectMap(item))).toList(growable: false);
      return papers.isEmpty
          ? CoreWorkflowResult<List<WorkflowPaper>>.empty()
          : CoreWorkflowResult<List<WorkflowPaper>>.ready(papers);
    } on FormatException {
      return CoreWorkflowResult<List<WorkflowPaper>>.failure(ApiError.fromStatusCode(500));
    }
  }

  Future<CoreWorkflowResult<List<NotificationEvent>>> loadNotifications() async {
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(path: '/v1/notifications', metadata: _metadataFactory()),
    );
    if (!result.isSuccess) return CoreWorkflowResult.failure(result.error);
    try {
      final items = _objectMap(result.value)['items'];
      if (items is! List) throw const FormatException();
      final notifications = <NotificationEvent>[];
      for (final raw in items) {
        final item = _objectMap(raw);
        final payload = <String, Object?>{};
        for (final key in const <String>[
          'notification_id', 'event_type', 'title', 'body', 'deep_link',
          'correlation_id', 'created_at', 'resource_id',
        ]) {
          if (item.containsKey(key)) payload[key] = item[key];
        }
        final parsed = NotificationEvent.tryParse(payload);
        if (parsed.isValid) {
          notifications.add(parsed.event!.copyWith(isRead: item['read_at'] != null));
        }
      }
      return notifications.isEmpty
          ? CoreWorkflowResult<List<NotificationEvent>>.empty()
          : CoreWorkflowResult<List<NotificationEvent>>.ready(notifications);
    } on FormatException {
      return CoreWorkflowResult<List<NotificationEvent>>.failure(ApiError.fromStatusCode(500));
    }
  }

  Future<CoreWorkflowResult<void>> markNotificationRead(String notificationId) async {
    if (!_isUuid(notificationId)) {
      return CoreWorkflowResult<void>.failure(ApiError.fromStatusCode(422));
    }
    final result = await _client.send<Object?>(
      ApiCommand<Object?>(
        method: 'PATCH',
        path: '/v1/notifications/$notificationId',
        metadata: _metadataFactory(idempotencyKey: newIdempotencyKey('notification-read')),
      ),
    );
    return result.isSuccess
        ? CoreWorkflowResult<void>.ready(null)
        : CoreWorkflowResult<void>.failure(result.error);
  }

  Future<CoreWorkflowResult<List<AuditRecord>>> _loadAuditEndpoint(String path) async {
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(path: path, metadata: _metadataFactory()),
    );
    if (!result.isSuccess) return CoreWorkflowResult.failure(result.error);
    try {
      if (result.value is! List) throw const FormatException();
      final values = (result.value! as List).map((raw) {
        final item = _objectMap(raw);
        return AuditRecord(
          id: _requiredUuid(item, 'id'),
          eventType: _requiredString(item, 'event_type'),
          entityId: _optionalUuid(item, 'entity_id'),
          reason: _optionalString(item, 'reason'),
          createdAt: _timestamp(item, 'created_at'),
        );
      }).toList(growable: false);
      return values.isEmpty
          ? CoreWorkflowResult<List<AuditRecord>>.empty()
          : CoreWorkflowResult<List<AuditRecord>>.ready(values);
    } on FormatException {
      return CoreWorkflowResult<List<AuditRecord>>.failure(ApiError.fromStatusCode(500));
    }
  }

  static WorkflowPaper _paper(Map<String, Object?> value) {
    final arxivId = _requiredString(value, 'arxiv_id');
    return WorkflowPaper(
      id: _requiredUuid(value, 'id'),
      title: _requiredString(value, 'title'),
      authors: _stringList(value['authors']),
      abstractText: _optionalString(value, 'abstract_id') ?? _requiredString(value, 'abstract_en'),
      sourceUrl: arxivId.startsWith('http') ? arxivId : 'https://arxiv.org/abs/$arxivId',
      status: _requiredString(value, 'status').toLowerCase(),
      version: _requiredInt(value, 'version'),
      updatedAt: _timestamp(value, 'updated_at'),
    );
  }

  static CoreWorkflowState _stateForError(ApiError? error) {
    switch (error?.kind) {
      case ApiErrorKind.unauthorized:
      case ApiErrorKind.forbidden:
        return CoreWorkflowState.unauthorized;
      case ApiErrorKind.validation:
        return CoreWorkflowState.validation;
      case ApiErrorKind.conflict:
        return CoreWorkflowState.conflict;
      case ApiErrorKind.server:
      case ApiErrorKind.unexpected:
      case ApiErrorKind.notFound:
        return CoreWorkflowState.validation;
      case null:
        return CoreWorkflowState.offline;
    }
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
    final item = value[key];
    if (item is! String || item.trim().isEmpty) throw const FormatException();
    return item.trim();
  }

  static String? _optionalString(Map<String, Object?> value, String key) {
    if (value[key] == null) return null;
    return _requiredString(value, key);
  }

  static String _requiredUuid(Map<String, Object?> value, String key) {
    final candidate = _requiredString(value, key);
    if (!_isUuid(candidate)) throw const FormatException();
    return candidate;
  }

  static String? _optionalUuid(Map<String, Object?> value, String key) {
    if (value[key] == null) return null;
    return _requiredUuid(value, key);
  }

  static int _requiredInt(Map<String, Object?> value, String key) {
    final item = value[key];
    if (item is! int || item < 1) throw const FormatException();
    return item;
  }

  static DateTime _timestamp(Map<String, Object?> value, String key) {
    final result = DateTime.tryParse(_requiredString(value, key));
    if (result == null) throw const FormatException();
    return result.toUtc();
  }

  static List<String> _stringList(Object? value) {
    if (value is! List || value.any((item) => item is! String || item.trim().isEmpty)) {
      throw const FormatException();
    }
    return List<String>.unmodifiable(value.cast<String>());
  }

  static String _jakartaDate(DateTime utc) {
    final jakarta = utc.toUtc().add(const Duration(hours: 7));
    final month = jakarta.month.toString().padLeft(2, '0');
    final day = jakarta.day.toString().padLeft(2, '0');
    return '${jakarta.year}-$month-$day';
  }

  static bool _isUuid(String value) => RegExp(
    r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$',
  ).hasMatch(value);

  static bool _isArxivReference(String value) {
    var normalized = value.trim();
    if (normalized.contains('?')) {
      normalized = normalized.split('?').first;
    }
    if (normalized.contains('#')) {
      normalized = normalized.split('#').first;
    }
    while (normalized.endsWith('/')) {
      normalized = normalized.substring(0, normalized.length - 1);
    }
    return RegExp(r'(?:\d{4}\.\d{4,5}(?:v\d+)?|arxiv\.org/(?:abs|pdf)/\d{4}\.\d{4,5})').hasMatch(normalized);
  }
}

CoreWorkflowState _stateForError(ApiError? error) =>
    CoreWorkflowRepository._stateForError(error);
