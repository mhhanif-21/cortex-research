// Memverifikasi markup prosa melalui reader production untuk seluruh format bawaan.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/features/reader/v2_report_presentation.dart';
import 'package:cortex_research_client/features/reader/cached_reader_report.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_models.dart';
import 'package:cortex_research_client/features/reader/reader_screen.dart';
import 'package:cortex_research_client/features/reader/reader_view_model.dart';
import 'support/fake_repositories.dart';

/// Menjaga format berbeda memakai representasi teks inline yang sama.
void main() {
  for (final version in [
    'html_single_paper_v2',
    'prose_summary_v1',
    'aspect_matrix_v1',
    'number_facts_v1',
    'critical_review_v1',
  ]) {
    testWidgets('bold lead-in renders without markers for $version', (
      tester,
    ) async {
      final artifact = ReportArtifactRead(
        reportId: 'report-a',
        paperId: 'paper-a',
        pipelineVersion: version,
        markdownContent: '# Readable report\n\n**Masalah.** Isi paragraf.',
        generatedAt: DateTime.utc(2026, 10, 28),
      );
      final remote = V2ReportPresentation.fromArtifact(artifact: artifact);
      final cached = CachedReaderReport.fromArtifact(
        artifact: artifact,
        savedAt: DateTime.utc(2026, 10, 28),
      );
      final report = V2ReportPresentation.fromArtifact(
        artifact: cached.toArtifact(),
      );
      expect(report.markdown, remote.markdown);
      final model = ReaderViewModel(
        reportId: report.id,
        repository: FakeReaderRepository(reports: [report]),
      );
      await tester.pumpWidget(
        MaterialApp(home: ReaderScreen(viewModel: model)),
      );
      await tester.pumpAndSettle();
      expect(find.textContaining('**'), findsNothing);
      expect(
        find.text('Masalah. Isi paragraf.', findRichText: true),
        findsOneWidget,
      );
      expect(find.text('*'), findsNothing);
      await tester.pumpWidget(const SizedBox.shrink());
      model.dispose();
    });
  }
}
