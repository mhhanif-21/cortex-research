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
  succeeded,
  failed,
  unavailable,
}

class ReportGenerationViewState {
  const ReportGenerationViewState({
    this.status = ReportGenerationViewStatus.ready,
    this.message = 'Siap membuat report versi v2.',
    this.job,
  });

  final ReportGenerationViewStatus status;
  final String message;
  final ReportGenerationState? job;

  bool get isBusy =>
      status == ReportGenerationViewStatus.submitting ||
      status == ReportGenerationViewStatus.queued ||
      status == ReportGenerationViewStatus.running;

  bool get canOpenReport =>
      status == ReportGenerationViewStatus.succeeded && job?.reportId != null;
}

typedef ReportIdempotencyKeyFactory = String Function();

class ReportGenerationViewModel extends ChangeNotifier {
  ReportGenerationViewModel({
    required this.paperId,
    required ReportPipelineApi api,
    required ReportRequestMetadataFactory metadataFactory,
    ReportIdempotencyKeyFactory? idempotencyKeyFactory,
    ReportGenerationState? initialJob,
  }) : _api = api,
       _metadataFactory = metadataFactory,
       _idempotencyKeyFactory = idempotencyKeyFactory ?? _defaultIdempotencyKey,
       state = _initialState(initialJob);

  final String paperId;
  final ReportPipelineApi _api;
  final ReportRequestMetadataFactory _metadataFactory;
  final ReportIdempotencyKeyFactory _idempotencyKeyFactory;
  ReportGenerationViewState state;
  String? _idempotencyKey;

  Future<void> submit() async {
    if (state.status == ReportGenerationViewStatus.submitting ||
        state.job != null) {
      return;
    }
    _set(
      const ReportGenerationViewState(
        status: ReportGenerationViewStatus.submitting,
        message: 'Mengirim request report v2...',
      ),
    );
    _idempotencyKey ??= _idempotencyKeyFactory();
    final result = await _api.submit(
      paperId: paperId,
      metadata: _metadataFactory(idempotencyKey: _idempotencyKey),
    );
    if (!result.isSuccess || result.value == null) {
      _set(
        ReportGenerationViewState(
          status: ReportGenerationViewStatus.unavailable,
          message: _safeApiMessage(result.error?.message),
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
      ),
    );
  }

  Future<void> refreshStatus() async {
    final current = state.job;
    if (current == null || current.isTerminal) return;
    final result = await _api.getStatus(
      jobId: current.jobId,
      metadata: _metadataFactory(),
    );
    if (!result.isSuccess || result.value == null) {
      _set(
        ReportGenerationViewState(
          status: ReportGenerationViewStatus.unavailable,
          message: _safeApiMessage(result.error?.message),
          job: current,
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
    );
  }

  static ReportGenerationViewStatus _viewStatus(ReportGenerationStatus status) {
    return switch (status) {
      ReportGenerationStatus.queued => ReportGenerationViewStatus.queued,
      ReportGenerationStatus.running => ReportGenerationViewStatus.running,
      ReportGenerationStatus.succeeded => ReportGenerationViewStatus.succeeded,
      ReportGenerationStatus.failed => ReportGenerationViewStatus.failed,
    };
  }

  static String _statusMessage(ReportGenerationState state) {
    return switch (state.status) {
      ReportGenerationStatus.queued => 'Report sedang menunggu diproses.',
      ReportGenerationStatus.running => 'Report sedang dibuat.',
      ReportGenerationStatus.succeeded => 'Report selesai dan siap dibuka.',
      ReportGenerationStatus.failed =>
        state.failureCode == null
            ? 'Pembuatan report gagal secara aman.'
            : 'Pembuatan report dihentikan: ${state.failureCode}.',
    };
  }

  static String _safeApiMessage(String? message) =>
      message == null || message.isEmpty
      ? 'Core API belum dapat dihubungi. Coba lagi nanti.'
      : message;

  static String _defaultIdempotencyKey() =>
      'report-v2-${DateTime.now().microsecondsSinceEpoch}';
}
