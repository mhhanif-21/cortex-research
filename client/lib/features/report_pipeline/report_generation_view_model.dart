// Purpose: submit and poll one immutable v2 report-generation job.
// Boundary: the view model never retries a mutation with a new idempotency key
// and it never exposes provider failure details beyond Core's safe code.

import 'package:flutter/foundation.dart';

import 'report_pipeline_api.dart';
import 'report_pipeline_models.dart';

enum ReportGenerationViewStatus {
  ready,
  submitting,
  queued,
  running,
  retryable,
  succeeded,
  failed,
  unavailable,
}

class ReportGenerationViewState {
  const ReportGenerationViewState({
    this.status = ReportGenerationViewStatus.ready,
    this.message = 'Siap membuat laporan.',
    this.job,
    this.isRefreshing = false,
    this.lastRefreshedAt,
  });

  final ReportGenerationViewStatus status;
  final String message;
  final ReportGenerationState? job;
  final bool isRefreshing;
  final DateTime? lastRefreshedAt;

  bool get isBusy =>
      status == ReportGenerationViewStatus.submitting ||
      status == ReportGenerationViewStatus.queued ||
      status == ReportGenerationViewStatus.running ||
      status == ReportGenerationViewStatus.retryable;

  bool get canOpenReport =>
      status == ReportGenerationViewStatus.succeeded && job?.reportId != null;

  bool get canRetryNow =>
      status == ReportGenerationViewStatus.retryable &&
      job?.canRetryNow == true;

  bool get canRegenerate =>
      status == ReportGenerationViewStatus.failed;
}

typedef ReportIdempotencyKeyFactory = String Function();

class ReportGenerationViewModel extends ChangeNotifier {
  ReportGenerationViewModel({
    required this.paperId,
    required ReportPipelineApi api,
    required ReportRequestMetadataFactory metadataFactory,
    ReportIdempotencyKeyFactory? idempotencyKeyFactory,
    ReportGenerationState? initialJob,
    this.pipelineVersion,
  }) : _api = api,
       _metadataFactory = metadataFactory,
       _idempotencyKeyFactory = idempotencyKeyFactory ?? _defaultIdempotencyKey,
       state = _initialState(initialJob);

  final String paperId;
  final String? pipelineVersion;
  final ReportPipelineApi _api;
  final ReportRequestMetadataFactory _metadataFactory;
  final ReportIdempotencyKeyFactory _idempotencyKeyFactory;
  ReportGenerationViewState state;
  String? _idempotencyKey;
  bool _isPolling = false;

  String get _formatLabel =>
      pipelineVersion == null
          ? 'format default'
          : (reportFormatLabels[pipelineVersion] ?? pipelineVersion!);

  Future<void> submit() async {
    if (state.status == ReportGenerationViewStatus.submitting ||
        (state.job != null && !state.job!.isTerminal)) {
      return;
    }
    _set(
      ReportGenerationViewState(
        status: ReportGenerationViewStatus.submitting,
        message: 'Mengirim permintaan laporan $_formatLabel...',
        job: state.job,
        lastRefreshedAt: state.lastRefreshedAt,
      ),
    );
    _idempotencyKey ??= _idempotencyKeyFactory();
    final result = await _api.submit(
      paperId: paperId,
      metadata: _metadataFactory(idempotencyKey: _idempotencyKey),
      pipelineVersion: pipelineVersion,
    );
    if (!result.isSuccess || result.value == null) {
      _set(
        ReportGenerationViewState(
          status: ReportGenerationViewStatus.unavailable,
          message: _safeApiMessage(result.error?.message),
          job: state.job,
          lastRefreshedAt: DateTime.now(),
        ),
      );
      return;
    }
    final submission = result.value!;
    _set(
      ReportGenerationViewState(
        status: _viewStatus(submission.status),
        message: 'Job report telah diterima. Status dapat diperbarui.',
        job: ReportGenerationState(
          jobId: submission.jobId,
          paperId: submission.paperId,
          pipelineVersion: submission.pipelineVersion,
          status: submission.status,
          updatedAt: DateTime.now().toUtc(),
        ),
        lastRefreshedAt: DateTime.now(),
      ),
    );
  }

  Future<void> regenerate() async {
    // Generate a fresh idempotency key to recover from terminal failure
    _idempotencyKey = _idempotencyKeyFactory();
    state = const ReportGenerationViewState(
      status: ReportGenerationViewStatus.ready,
      message: 'Memulai ulang pembuatan report...',
    );
    await submit();
  }

  Future<void> refreshStatus() async {
    final current = state.job;
    if (current == null || current.isTerminal) return;
    if (_isPolling) return; // In-flight polling guard

    _isPolling = true;
    _set(
      ReportGenerationViewState(
        status: state.status,
        message: state.message,
        job: current,
        isRefreshing: true,
        lastRefreshedAt: state.lastRefreshedAt,
      ),
    );

    try {
      final result = await _api.getStatus(
        jobId: current.jobId,
        metadata: _metadataFactory(),
      );
      if (!result.isSuccess || result.value == null) {
        _set(
          ReportGenerationViewState(
            status: state.status,
            message: _safeApiMessage(result.error?.message),
            job: current,
            isRefreshing: false,
            lastRefreshedAt: DateTime.now(),
          ),
        );
        return;
      }
      final next = result.value!;
      _set(
        ReportGenerationViewState(
          status: _viewStatus(next.status),
          message: _statusMessage(next),
          job: next,
          isRefreshing: false,
          lastRefreshedAt: DateTime.now(),
        ),
      );
    } finally {
      _isPolling = false;
    }
  }

  Future<void> retryNow() async {
    final current = state.job;
    if (current == null || current.status != ReportGenerationStatus.retryable) {
      return;
    }
    _set(
      ReportGenerationViewState(
        status: ReportGenerationViewStatus.submitting,
        message: 'Mengajukan retry sekarang...',
        job: current,
        isRefreshing: true,
        lastRefreshedAt: state.lastRefreshedAt,
      ),
    );

    final result = await _api.retry(
      jobId: current.jobId,
      metadata: _metadataFactory(),
    );
    if (!result.isSuccess || result.value == null) {
      _set(
        ReportGenerationViewState(
          status: ReportGenerationViewStatus.retryable,
          message: _safeApiMessage(result.error?.message),
          job: current,
          isRefreshing: false,
          lastRefreshedAt: DateTime.now(),
        ),
      );
      return;
    }
    final next = result.value!;
    _set(
      ReportGenerationViewState(
        status: _viewStatus(next.status),
        message: _statusMessage(next),
        job: next,
        isRefreshing: false,
        lastRefreshedAt: DateTime.now(),
      ),
    );
  }

  void _set(ReportGenerationViewState next) {
    state = next;
    notifyListeners();
  }

  static ReportGenerationViewState _initialState(
    ReportGenerationState? initialJob,
  ) {
    if (initialJob == null) return const ReportGenerationViewState();
    return ReportGenerationViewState(
      status: _viewStatus(initialJob.status),
      message: _statusMessage(initialJob),
      job: initialJob,
      lastRefreshedAt: DateTime.now(),
    );
  }

  static ReportGenerationViewStatus _viewStatus(ReportGenerationStatus status) {
    return switch (status) {
      ReportGenerationStatus.queued => ReportGenerationViewStatus.queued,
      ReportGenerationStatus.running => ReportGenerationViewStatus.running,
      ReportGenerationStatus.retryable => ReportGenerationViewStatus.retryable,
      ReportGenerationStatus.succeeded => ReportGenerationViewStatus.succeeded,
      ReportGenerationStatus.failed => ReportGenerationViewStatus.failed,
    };
  }

  static String _statusMessage(ReportGenerationState state) {
    return switch (state.status) {
      ReportGenerationStatus.queued =>
        state.nextAttemptAt != null && state.nextAttemptAt!.isAfter(DateTime.now())
            ? 'Dalam antrean: Dijadwalkan diproses pada ${_formatLocalTime(state.nextAttemptAt!)} (jeda antrean).'
            : 'Dalam antrean (menunggu giliran).',
      ReportGenerationStatus.running =>
        'Sedang berjalan: memproses dokumen ArXiv...',
      ReportGenerationStatus.retryable =>
        state.nextAttemptAt != null
            ? 'Akan dicoba lagi pada ${_formatLocalTime(state.nextAttemptAt!)} (Percobaan ${state.attemptsToday ?? 1}/${state.maxAttemptsPerDay ?? 3}).'
            : 'Menunggu jadwal percobaan ulang.',
      ReportGenerationStatus.succeeded =>
        'Selesai: Report berhasil dibuat dan siap dibuka.',
      ReportGenerationStatus.failed =>
        state.failureCode == null
            ? 'Gagal: Pembuatan report dihentikan.'
            : 'Gagal (${state.failureCode}): Pembuatan report dihentikan.',
    };
  }

  static String _formatLocalTime(DateTime utcTime) {
    final local = utcTime.toLocal();
    final hour = local.hour.toString().padLeft(2, '0');
    final minute = local.minute.toString().padLeft(2, '0');
    return '$hour:$minute';
  }

  static String _safeApiMessage(String? message) =>
      message == null || message.isEmpty
      ? 'Core API belum dapat dihubungi. Coba lagi nanti.'
      : message;

  static int _idempotencyCounter = 0;
  static String _defaultIdempotencyKey() =>
      'report-v2-${DateTime.now().microsecondsSinceEpoch}-${++_idempotencyCounter}';
}
