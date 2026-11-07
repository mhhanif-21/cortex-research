// Bagian dari core_workflow_repository.dart: implementasi repositori alur kerja Core.

part of 'core_workflow_repository.dart';

class CoreWorkflowRepository {
  CoreWorkflowRepository({
    required CoreApiClient client,
    required WorkflowMetadataFactory metadataFactory,
    DateTime Function()? nowUtc,
  }) : _client = client,
       _metadataFactory = metadataFactory,
       _calendar = AccountCalendar(
         client: client,
         metadata: () => metadataFactory(),
         nowUtc: nowUtc,
       );

  final CoreApiClient _client;
  final WorkflowMetadataFactory _metadataFactory;
  final AccountCalendar _calendar;

  Future<CoreWorkflowResult<DailyListSnapshot>> loadToday({
    String? targetDate,
  }) async {
    if (targetDate != null) {
      return _loadDailyList(targetDate);
    }
    final day = await _calendar.loadDay();
    if (!day.isSuccess) {
      return CoreWorkflowResult.failure(day.error);
    }
    return _loadDailyList(day.value!.today, yesterday: day.value!.yesterday);
  }

  Future<CoreWorkflowResult<DailyListSnapshot>> _loadDailyList(
    String date, {
    String? yesterday,
    bool isFallback = false,
  }) async {
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(
        path: '/v1/daily-lists/$date',
        metadata: _metadataFactory(),
      ),
    );
    if (!result.isSuccess) {
      if (result.error?.kind == ApiErrorKind.notFound && yesterday != null) {
        return _loadDailyList(yesterday, isFallback: true);
      }
      return result.error?.kind == ApiErrorKind.notFound
          ? CoreWorkflowResult<DailyListSnapshot>.empty()
          : CoreWorkflowResult.failure(result.error);
    }
    try {
      final payload = requireJsonObject(result.value);
      final items = payload['items'];
      if (items is! List) throw const FormatException();
      final canSelect = payload['can_select'];
      if (canSelect != null && canSelect is! bool) {
        throw const FormatException();
      }
      final papers = items
          .map((item) => _paper(requireJsonObject(item)))
          .toList(growable: false);
      if (papers.isEmpty && yesterday != null) {
        return _loadDailyList(yesterday, isFallback: true);
      }
      return papers.isEmpty
          ? CoreWorkflowResult<DailyListSnapshot>.empty()
          : CoreWorkflowResult<DailyListSnapshot>.ready(
              DailyListSnapshot(
                localDate: date,
                papers: papers,
                canSelect: canSelect == true,
                expiresAt: payload['expires_at'] is String
                    ? DateTime.parse(payload['expires_at'] as String)
                    : null,
                finalizedBy: payload['finalized_by'] is String
                    ? payload['finalized_by'] as String
                    : null,
                isFallback: isFallback,
              ),
            );
    } on FormatException {
      return CoreWorkflowResult<DailyListSnapshot>.failure(
        ApiError.fromStatusCode(500),
      );
    }
  }

  /// Mengirim generate batch 1-10 paper terpilih pada daftar harian.
  Future<CoreWorkflowResult<DailyGenerationOutcome>> generateDailyReports({
    required String localDate,
    required List<String> paperIds,
    ResolvedFormatReference? formatReference,
  }) async {
    if (paperIds.isEmpty || paperIds.length > 10) {
      return CoreWorkflowResult<DailyGenerationOutcome>.failure(
        ApiError.fromStatusCode(
          422,
          serverMessage: 'Pilih 1 sampai 10 paper untuk generate laporan.',
        ),
      );
    }
    final result = await _client.send<Object?>(
      ApiCommand<Object?>(
        path: '/v1/daily-lists/$localDate/generate',
        metadata: _metadataFactory(
          idempotencyKey: newIdempotencyKey('daily-generate'),
        ),
        body: <String, Object?>{
          'paper_ids': paperIds,
          if (formatReference != null) ...formatReference.toSubmissionFields(),
        },
      ),
    );
    if (!result.isSuccess) {
      return CoreWorkflowResult.failure(result.error);
    }
    try {
      final value = requireJsonObject(result.value);
      final generated = value['generated_count'];
      final skipped = value['skipped_count'];
      if (generated is! int ||
          skipped is! int ||
          generated < 0 ||
          skipped < 0) {
        throw const FormatException();
      }
      return CoreWorkflowResult.ready(
        DailyGenerationOutcome(
          generatedCount: generated,
          skippedCount: skipped,
        ),
      );
    } on FormatException {
      return CoreWorkflowResult<DailyGenerationOutcome>.failure(
        ApiError.fromStatusCode(500),
      );
    }
  }

  /// Membaca pengaturan training_help; default Core false bila belum diisi.
  Future<CoreWorkflowResult<bool>> loadTrainingHelp() async {
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(path: '/v1/settings', metadata: _metadataFactory()),
    );
    if (!result.isSuccess) return CoreWorkflowResult.failure(result.error);
    try {
      final value = requireJsonObject(result.value);
      final personalization = readJsonObject(value['personalization_config']);
      final trainingHelp = personalization['training_help'];
      if (trainingHelp == null) return CoreWorkflowResult.ready(false);
      if (trainingHelp is! bool) throw const FormatException();
      return CoreWorkflowResult.ready(trainingHelp);
    } on FormatException {
      return CoreWorkflowResult<bool>.failure(ApiError.fromStatusCode(500));
    }
  }

  Future<CoreWorkflowResult<WorkflowPaper>> loadPaper(String paperId) async {
    if (!isUuidValue(paperId)) {
      return CoreWorkflowResult<WorkflowPaper>.failure(
        ApiError.fromStatusCode(422),
      );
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
      return CoreWorkflowResult.ready(_paper(requireJsonObject(result.value)));
    } on FormatException {
      return CoreWorkflowResult<WorkflowPaper>.failure(
        ApiError.fromStatusCode(500),
      );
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
      return CoreWorkflowResult<WorkflowTriageResult>.failure(
        ApiError.fromStatusCode(422),
      );
    }
    final idempotencyKey = newIdempotencyKey('triage');
    final result = await _client.send<Object?>(
      ApiCommand<Object?>(
        path: '/v1/papers/${paper.id}/triage',
        metadata: _metadataFactory(
          idempotencyKey: idempotencyKey,
        ).copyWith(idempotencyHeaderName: 'Idempotency-Key'),
        body: <String, Object?>{
          'action': action,
          if (interestScore != null) 'interest_score': interestScore,
          'score_source': useProxyScore ? 'llm_proxy' : 'manual',
          'client_mutation_id': idempotencyKey,
          'base_version': paper.version,
        },
      ),
    );
    if (!result.isSuccess) return CoreWorkflowResult.failure(result.error);
    try {
      final value = requireJsonObject(result.value);
      final version = value['version'];
      if (version is! int || version < 1) throw const FormatException();
      return CoreWorkflowResult.ready(
        WorkflowTriageResult(
          paperId: requireJsonUuid(value, 'paper_id'),
          action: requireJsonString(value, 'action'),
          version: version,
          undoToken: requireJsonStringOrNull(value, 'undo_token'),
        ),
      );
    } on FormatException {
      return CoreWorkflowResult<WorkflowTriageResult>.failure(
        ApiError.fromStatusCode(500),
      );
    }
  }

  Future<CoreWorkflowResult<void>> undoTriage({
    required String paperId,
    required String undoToken,
  }) async {
    final result = await _client.send<Object?>(
      ApiCommand<Object?>(
        path: '/v1/papers/$paperId/triage/undo',
        metadata: _metadataFactory(
          idempotencyKey: newIdempotencyKey('triage-undo'),
        ),
        body: <String, Object?>{'undo_token': undoToken},
      ),
    );
    return result.isSuccess
        ? CoreWorkflowResult<void>.ready(null)
        : CoreWorkflowResult<void>.failure(result.error);
  }

  Future<CoreWorkflowResult<ManualArxivPreview>> previewManualArxiv({
    required String input,
    required String? pipelineVersion,
    ResolvedFormatReference? formatReference,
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
          if (formatReference != null)
            ...formatReference.toSubmissionFields()
          else if (pipelineVersion != null)
            'pipeline_version': pipelineVersion,
        },
      ),
    );
    if (!result.isSuccess) {
      return CoreWorkflowResult<ManualArxivPreview>.failure(result.error);
    }
    try {
      final value = requireJsonObject(result.value);
      final publishedAt = requireJsonDateTimeUtc(value, 'published_at');
      return CoreWorkflowResult.ready(
        ManualArxivPreview(
          identifier: requireJsonString(value, 'identifier'),
          revision: requireJsonString(value, 'revision'),
          title: requireJsonString(value, 'title'),
          authors: jsonStringList(value['authors']),
          abstractEn: requireJsonString(value, 'abstract_en'),
          abstractId: requireJsonStringOrNull(value, 'abstract_id'),
          translationStatus: requireJsonStringOrNull(
            value,
            'translation_status',
          ),
          versionOptions: _versionOptionsFromJson(value['version_options']),
          publishedAt: publishedAt,
          withdrawn: value['withdrawn'] == true,
          hasHtmlSource: value['has_html_source'] == true,
          sourceMode: requireJsonStringOrNull(value, 'source_mode'),
          existingStatus:
              requireJsonStringOrNull(value, 'existing_status') ?? 'none',
          reportId: requireJsonUuidOrNull(value, 'report_id'),
          paperId: requireJsonUuidOrNull(value, 'paper_id'),
          jobId: requireJsonUuidOrNull(value, 'job_id'),
          message: requireJsonStringOrNull(value, 'message'),
        ),
      );
    } on FormatException {
      return CoreWorkflowResult<ManualArxivPreview>.failure(
        ApiError.fromStatusCode(500),
      );
    }
  }

  Future<CoreWorkflowResult<ManualArxivOutcome>> submitManualArxiv({
    required String input,
    required bool withdrawnConfirmation,
    required String? pipelineVersion,
    ResolvedFormatReference? formatReference,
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
          if (formatReference != null)
            ...formatReference.toSubmissionFields()
          else if (pipelineVersion != null)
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
      final value = requireJsonObject(result.value);
      final outcome = requireJsonString(value, 'outcome');
      if (!const <String>{'queued', 'redirect', 'deferred'}.contains(outcome)) {
        throw const FormatException();
      }
      return CoreWorkflowResult.ready(
        ManualArxivOutcome(
          outcome: outcome,
          paperId: requireJsonUuidOrNull(value, 'paper_id'),
          jobId: requireJsonUuidOrNull(value, 'job_id'),
          reportId: requireJsonUuidOrNull(value, 'report_id'),
        ),
      );
    } on FormatException {
      return CoreWorkflowResult<ManualArxivOutcome>.failure(
        ApiError.fromStatusCode(500),
      );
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
      final items = requireJsonObject(result.value)['items'];
      if (items is! List) throw const FormatException();
      final papers = items
          .map((item) => _paper(requireJsonObject(item)))
          .toList(growable: false);
      return papers.isEmpty
          ? CoreWorkflowResult<List<WorkflowPaper>>.empty()
          : CoreWorkflowResult<List<WorkflowPaper>>.ready(papers);
    } on FormatException {
      return CoreWorkflowResult<List<WorkflowPaper>>.failure(
        ApiError.fromStatusCode(500),
      );
    }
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
      case ApiErrorKind.offline:
      case ApiErrorKind.server:
      case ApiErrorKind.unexpected:
        return CoreWorkflowState.offline;
      case ApiErrorKind.notFound:
        return CoreWorkflowState.empty;
      case null:
        return CoreWorkflowState.offline;
    }
  }
}

WorkflowPaper _paper(Map<String, Object?> value) {
  final arxivId = requireJsonString(value, 'arxiv_id');
  final abstractEnglish = requireJsonString(value, 'abstract_en');
  final translationStatus = readJsonString(value, 'translation_status');
  // Terjemahan tidak tersedia wajib menampilkan abstrak Inggris kanonik.
  final translationUnavailable = translationStatus == 'translation_unavailable';
  return WorkflowPaper(
    id: requireJsonUuid(value, 'id'),
    title: requireJsonString(value, 'title'),
    authors: requireJsonStringList(value['authors']),
    abstractText: translationUnavailable
        ? abstractEnglish
        : (requireJsonStringOrNull(value, 'abstract_id') ?? abstractEnglish),
    sourceUrl: arxivId.startsWith('http')
        ? arxivId
        : 'https://arxiv.org/abs/$arxivId',
    status: requireJsonString(value, 'status').toLowerCase(),
    version: _positiveVersion(value, 'version'),
    updatedAt: _timestamp(value, 'updated_at'),
    topic: readJsonString(value, 'topic') ?? '',
    category:
        readJsonString(value, 'category') ??
        readJsonString(value, 'category_name') ??
        '',
    translationStatus: translationStatus,
    decision: readJsonString(value, 'decision') ?? 'undecided',
    decisionActor: readJsonString(value, 'decision_actor') ?? 'unknown',
  );
}

int _positiveVersion(Map<String, Object?> value, String key) {
  final item = requireJsonInt(value, key);
  if (item < 1) throw const FormatException();
  return item;
}

DateTime _timestamp(Map<String, Object?> value, String key) =>
    requireJsonDateTimeUtc(value, key);

List<ManualArxivVersionOption> _versionOptionsFromJson(Object? value) {
  if (value is! List) return const <ManualArxivVersionOption>[];
  return value
      .map((item) {
        final option = requireJsonObject(item);
        return ManualArxivVersionOption(
          revision: requireJsonString(option, 'revision'),
          isResolved: option['is_resolved'] == true,
        );
      })
      .toList(growable: false);
}

bool _isArxivReference(String value) {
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
  return RegExp(
    r'(?:\d{4}\.\d{4,5}(?:v\d+)?|arxiv\.org/(?:abs|pdf)/\d{4}\.\d{4,5})',
  ).hasMatch(normalized);
}
