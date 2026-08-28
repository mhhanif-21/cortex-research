// Purpose: derive Pending items from the authenticated Today snapshot and
// submit report generation to Core with a stable idempotency key.
// Boundary: queue/worker execution remains server-owned; this adapter reports
// the accepted job and never fabricates a completed report.

import '../../core/api/api_models.dart';
import '../../core/api/request_ids.dart';
import '../report_pipeline/report_pipeline_api.dart';
import '../today/today_models.dart';
import '../today/core_today_repository.dart';
import 'pending_models.dart';

class CorePendingRepository implements PendingRepository {
  CorePendingRepository({
    required CoreTodayRepository today,
    required ReportPipelineApi reportApi,
    required ReportRequestMetadataFactory metadataFactory,
    DateTime Function()? nowUtc,
  }) : _today = today,
       _reportApi = reportApi,
       _metadataFactory = metadataFactory,
       _nowUtc = nowUtc ?? (() => DateTime.now().toUtc());

  final CoreTodayRepository _today;
  final ReportPipelineApi _reportApi;
  final ReportRequestMetadataFactory _metadataFactory;
  final DateTime Function() _nowUtc;

  @override
  Future<PendingLoadResult> loadPending() async {
    final cached = await _today.loadCached();
    final refreshed = await _today.refresh();
    final papers = refreshed.isSuccess && refreshed.value != null
        ? refreshed.value!.papers
        : cached;
    final pending = papers
        .where((paper) => paper.status == PaperStatus.deferred)
        .map((paper) => PendingPaper(paper: paper, deferredAtUtc: _nowUtc()))
        .toList(growable: false);
    if (!refreshed.isSuccess && cached.isNotEmpty) {
      return PendingLoadResult.offline(
        papers: pending,
        message: 'Offline - pending terakhir tidak tersedia.',
      );
    }
    if (!refreshed.isSuccess) {
      return PendingLoadResult.failure(
        refreshed.error?.message ?? 'Pending belum dapat dimuat dari Core API.',
      );
    }
    return PendingLoadResult.success(pending);
  }

  @override
  Future<ReportGenerationOutcome> generateReport({
    required String paperId,
  }) async {
    final result = await _reportApi.submit(
      paperId: paperId,
      metadata: _metadataFactory(
        idempotencyKey: newIdempotencyKey('report-v2'),
      ),
    );
    if (result.isSuccess && result.value != null) {
      return ReportGenerationOutcome.processing(jobId: result.value!.jobId);
    }
    if (result.error?.statusCode == 429) {
      return ReportGenerationOutcome.quota(
        message: result.error?.message ?? 'Kuota generasi belum tersedia.',
      );
    }
    final error = result.error;
    final retryAllowed =
        error == null ||
        error.kind == ApiErrorKind.server ||
        error.kind == ApiErrorKind.unexpected ||
        error.kind == ApiErrorKind.unauthorized;
    return ReportGenerationOutcome.failed(
      message: result.error?.message ?? 'Generasi report belum dapat dimulai.',
      retryAllowed: retryAllowed,
    );
  }
}
