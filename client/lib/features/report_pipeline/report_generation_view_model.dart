// Purpose: mengirim dan melakukan polling satu job generasi laporan v2 yang immutable.
// View model tidak pernah mengulang mutasi dengan kunci idempotensi baru dan tidak mengekspos detail kegagalan penyedia di luar kode aman Core.

import 'package:flutter/foundation.dart';

import '../../core/api/api_models.dart';
import '../../core/utils/date_time.dart';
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
  offline,
  stopped,
}

class ReportGenerationViewState {
  const ReportGenerationViewState({
    this.status = ReportGenerationViewStatus.ready,
    this.message = 'Ready to generate a report.',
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

  bool get canRegenerate => status == ReportGenerationViewStatus.failed;

  /// Menandakan kegagalan koneksi nyata sehingga tidak ada progres palsu.
  bool get isOffline => status == ReportGenerationViewStatus.offline;

  /// Menandakan pelacakan dihentikan pengguna tanpa mengklaim pembatalan server.
  bool get isStopped => status == ReportGenerationViewStatus.stopped;

  /// Menandakan job atau hasil menyatakan hanya sebagian laporan yang berhasil.
  bool get isPartial {
    final job = this.job;
    if (job == null) return false;
    final code = (job.failureCode ?? '').toUpperCase();
    final reason = (job.errorReason ?? '').toUpperCase();
    return code.contains('PARTIAL') || reason.contains('PARTIAL');
  }

  /// Menentukan apakah pembatalan pelacakan masih relevan untuk job aktif.
  bool get canStop =>
      job != null &&
      !job!.isTerminal &&
      !isStopped &&
      status != ReportGenerationViewStatus.offline;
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

  String get _formatLabel => pipelineVersion == null
      ? 'default format'
      : (reportFormatLabels[pipelineVersion] ?? pipelineVersion!);

  Future<void> submit() async {
    if (state.status == ReportGenerationViewStatus.submitting ||
        (state.job != null && !state.job!.isTerminal)) {
      return;
    }
    _set(
      ReportGenerationViewState(
        status: ReportGenerationViewStatus.submitting,
        message: 'Submitting the $_formatLabel report request...',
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
      final offline = _isConnectionFailure(result.error);
      _set(
        ReportGenerationViewState(
          status: offline
              ? ReportGenerationViewStatus.offline
              : ReportGenerationViewStatus.unavailable,
          message: offline
              ? 'You are offline. Reconnect to generate.'
              : _safeApiMessage(result.error?.message),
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
        message: 'The report job was accepted. Its status can be refreshed.',
        job: ReportGenerationState(
          jobId: submission.jobId,
          paperId: submission.paperId,
          pipelineVersion: submission.pipelineVersion,
          status: submission.status,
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
      message: 'Restarting report generation...',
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
        final offline = _isConnectionFailure(result.error);
        _set(
          ReportGenerationViewState(
            status: offline ? ReportGenerationViewStatus.offline : state.status,
            message: offline
                ? 'You are offline. The last known status is shown.'
                : _safeApiMessage(result.error?.message),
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
        message: 'Requesting an immediate retry...',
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
      final offline = _isConnectionFailure(result.error);
      _set(
        ReportGenerationViewState(
          status: offline
              ? ReportGenerationViewStatus.offline
              : ReportGenerationViewStatus.retryable,
          message: offline
              ? 'You are offline. Reconnect to retry now.'
              : _safeApiMessage(result.error?.message),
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

  /// Menghentikan pelacakan lokal setelah konfirmasi pengguna tanpa mengarang status server.
  void stopTracking() {
    final current = state.job;
    if (current == null || current.isTerminal) return;
    _set(
      ReportGenerationViewState(
        status: ReportGenerationViewStatus.stopped,
        message:
            'Tracking stopped on this phone. The job may still finish in Activity.',
        job: current,
        lastRefreshedAt: state.lastRefreshedAt,
      ),
    );
  }

  /// Mendeteksi kegagalan koneksi transport sehingga UI menampilkan state offline.
  static bool _isConnectionFailure(ApiError? error) =>
      error != null && error.kind == ApiErrorKind.server;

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
        state.nextAttemptAt != null &&
                state.nextAttemptAt!.isAfter(DateTime.now())
            ? 'Queued for ${_formatLocalTime(state.nextAttemptAt!)}.'
            : 'Queued and waiting to start.',
      ReportGenerationStatus.running => 'Processing the arXiv paper...',
      ReportGenerationStatus.retryable =>
        state.nextAttemptAt != null
            ? 'Retry scheduled for ${_formatLocalTime(state.nextAttemptAt!)} '
                  '(attempt ${state.attemptsToday ?? 1}/${state.maxAttemptsPerDay ?? 3}).'
            : 'Waiting for a retry slot.',
      ReportGenerationStatus.succeeded => 'Report generated and ready to open.',
      ReportGenerationStatus.failed =>
        state.failureCode == null
            ? 'Report generation stopped.'
            : 'Report generation stopped (${state.failureCode}).',
    };
  }

  static String _formatLocalTime(DateTime utcTime) =>
      formatTimeHm(utcTime.toLocal());

  static String _safeApiMessage(String? message) =>
      message == null || message.isEmpty
      ? 'Core API is unavailable. Try again later.'
      : message;

  static int _idempotencyCounter = 0;
  static String _defaultIdempotencyKey() =>
      'report-v2-${DateTime.now().microsecondsSinceEpoch}-${++_idempotencyCounter}';
}
