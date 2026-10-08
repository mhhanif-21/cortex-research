// Bagian dari core_workflow_repository.dart: implementasi repositori alur kerja Core.

part of 'core_workflow_repository.dart';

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

  Future<CoreWorkflowResult<List<WorkflowPaper>>> loadToday({String? targetDate}) async {
    final date = targetDate ?? _jakartaDate(_nowUtc());
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(
        path: '/v1/daily-lists/$date',
        metadata: _metadataFactory(),
      ),
    );
    if (!result.isSuccess) {
      if (result.error?.kind == ApiErrorKind.notFound && targetDate == null) {
        final yesterday = _jakartaDate(_nowUtc().subtract(const Duration(days: 1)));
        return loadToday(targetDate: yesterday);
      }
      return result.error?.kind == ApiErrorKind.notFound
          ? CoreWorkflowResult<List<WorkflowPaper>>.empty()
          : CoreWorkflowResult.failure(result.error);
    }
    try {
      final items = _objectMap(result.value)['items'];
      if (items is! List) throw const FormatException();
      final papers = items.map((item) => _paper(_objectMap(item))).toList(growable: false);
      if (papers.isEmpty && targetDate == null) {
        final yesterday = _jakartaDate(_nowUtc().subtract(const Duration(days: 1)));
        return loadToday(targetDate: yesterday);
      }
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
    required String pipelineVersion,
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
          'pipeline_version': pipelineVersion,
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
    required String pipelineVersion,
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
          'pipeline_version': pipelineVersion,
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
        return CoreWorkflowState.offline;
      case ApiErrorKind.notFound:
        return CoreWorkflowState.empty;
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
    final raw = value[key];
    if (raw == null) return DateTime.now().toUtc();
    final result = DateTime.tryParse(raw is String ? raw : '');
    if (result == null) throw const FormatException();
    return result.toUtc();
  }

  static List<String> _stringList(Object? value) {
    if (value is String) {
      final trimmed = value.trim();
      if (trimmed.startsWith('[') && trimmed.endsWith(']')) {
        try {
          final decoded = jsonDecode(trimmed);
          if (decoded is List) {
            return List<String>.unmodifiable(
              decoded
                  .map((item) => item?.toString().trim() ?? '')
                  .where((item) => item.isNotEmpty),
            );
          }
        } catch (_) {}
      }
      return trimmed.isNotEmpty ? List<String>.unmodifiable([trimmed]) : const <String>[];
    }
    if (value is! List) {
      throw const FormatException();
    }
    final items = value
        .map((item) => item?.toString().trim() ?? '')
        .where((item) => item.isNotEmpty)
        .toList();
    if (items.length > 3 && items.first == '[' && (items.contains('"') || items.contains("'"))) {
      try {
        final decoded = jsonDecode(items.join(''));
        if (decoded is List) {
          return List<String>.unmodifiable(
            decoded
                .map((item) => item?.toString().trim() ?? '')
                .where((item) => item.isNotEmpty),
          );
        }
      } catch (_) {}
    }
    return List<String>.unmodifiable(items);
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
