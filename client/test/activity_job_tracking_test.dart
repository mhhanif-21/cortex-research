// Memverifikasi transisi banner Activity dari job aktif ke terminal.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/features/pending/pending_models.dart';
import 'package:cortex_research_client/features/pending/pending_view_model.dart';
import 'package:cortex_research_client/features/pending/pending_screen.dart';
import 'support/fake_repositories.dart';

/// Menyediakan boundary status yang dapat berubah tanpa worker atau cloud.
class _TrackingRepository extends FakePendingRepository
    implements PendingJobTrackingRepository {
  /// Mengembalikan job queued nyata dari kontrak submit pada boundary test.
  _TrackingRepository()
    : super(
        generationHandler: (_) async =>
            ReportGenerationOutcome.processing(jobId: 'job-active'),
      );
  ReportGenerationOutcome? outcome;
  int completedLoads = 0;
  int statusLoads = 0;

  /// Mencatat bahwa daftar Completed tidak lagi diminta Activity.
  @override
  Future<PendingLoadResult> loadCompleted({String? cursor}) async {
    completedLoads++;
    return PendingLoadResult.success([]);
  }

  /// Membaca snapshot status dari boundary server yang dikendalikan test.
  @override
  Future<ReportGenerationOutcome?> loadJobStatus(String jobId) async {
    expect(jobId, 'job-active');
    statusLoads++;
    return outcome;
  }
}

/// Memastikan status terminal membersihkan banner dan membuka kesempatan submit berikutnya.
void main() {
  for (final terminal in [
    ReportGenerationOutcome.ready(jobId: 'job-active'),
    ReportGenerationOutcome.failed(message: 'Failed'),
  ]) {
    test('refresh clears generating state for ${terminal.state}', () async {
      final repo = _TrackingRepository();
      final model = PendingViewModel(repository: repo);
      await model.load();
      await model.generateReport(repo.papers.first.paper.id);
      expect(model.state.generationState, ReportGenerationState.processing);
      repo.outcome = terminal;
      await model.refresh();
      expect(model.state.generationState, ReportGenerationState.idle);
      expect(model.state.jobId, isNull);
      expect(model.state.activePaperId, isNull);
      expect(repo.completedLoads, 0);
      model.dispose();
    });
  }
  test('unavailable status does not fabricate completion', () async {
    final repo = _TrackingRepository();
    final model = PendingViewModel(repository: repo);
    await model.load();
    await model.generateReport(repo.papers.first.paper.id);
    await model.refresh();
    expect(model.state.generationState, ReportGenerationState.processing);
    expect(model.state.jobId, 'job-active');
    model.dispose();
  });
  testWidgets('polling removes stale View status after completion', (
    tester,
  ) async {
    final repo = _TrackingRepository();
    final model = PendingViewModel(repository: repo);
    await tester.pumpWidget(
      MaterialApp(
        home: PendingScreen(
          viewModel: model,
          onReportGenerationRequested: (_, _) {},
        ),
      ),
    );
    await tester.pumpAndSettle();
    await model.generateReport(repo.papers.first.paper.id);
    await tester.pump();
    expect(find.text('Generating report'), findsOneWidget);
    expect(find.text('View status'), findsOneWidget);
    expect(find.text('Completed'), findsNothing);
    repo.outcome = ReportGenerationOutcome.ready(jobId: 'job-active');
    await tester.pump(const Duration(seconds: 5));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('pending-job-banner')), findsNothing);
    expect(find.text('View status'), findsNothing);
    await tester.pumpWidget(const SizedBox.shrink());
    final loads = repo.statusLoads;
    await tester.pump(const Duration(seconds: 10));
    expect(repo.statusLoads, loads);
    model.dispose();
  });
}
