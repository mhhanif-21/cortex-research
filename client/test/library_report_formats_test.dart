// Purpose: memverifikasi navigasi format tersimpan dan permintaan format baru dari Library.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/features/library/library_models.dart';
import 'package:cortex_research_client/features/library/library_screen.dart';
import 'package:cortex_research_client/features/library/library_view_model.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_api.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_models.dart';
import 'support/fake_repositories.dart';
import 'support/fixtures.dart';

void main() {
  for (final count in [1, 2]) {
    testWidgets('library opens stored formats with $count available', (
      tester,
    ) async {
      final paperId = 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb';
      final report = LibraryFixtures.reports().first;
      final scopedReport = LibraryReport(
        id: report.id,
        paperId: paperId,
        pipelineVersion: proseSummaryV1,
        title: report.title,
        authors: report.authors,
        summary: report.summary,
        category: report.category,
        relevanceTags: report.relevanceTags,
        contributionType: report.contributionType,
        publishedAtUtc: report.publishedAtUtc,
      );
      final viewModel = LibraryViewModel(
        repository: FakeLibraryRepository(
          cachedReports: <LibraryReport>[scopedReport],
        ),
      );
      final observer = _RecordingNavigatorObserver();
      await tester.pumpWidget(
        MaterialApp(
          home: LibraryScreen(
            viewModel: viewModel,
            reportFormatsApi: _SavedFormatsApi(count: count),
            reportMetadataFactory: ({String? idempotencyKey}) =>
                const ApiRequestMetadata(correlationId: 'corr-library-formats'),
          ),
          navigatorObservers: <NavigatorObserver>[observer],
          onGenerateRoute: (settings) => MaterialPageRoute<void>(
            settings: settings,
            builder: (_) => const Scaffold(body: Text('Selected reader')),
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(ValueKey('library-open-${scopedReport.id}')));
      await tester.pumpAndSettle();
      if (count == 2) {
        expect(find.text('Available formats'), findsOneWidget);
        expect(find.text('Generate another format'), findsNothing);
        await tester.tap(
          find.byKey(const ValueKey('report-format-prose_summary_v1')),
        );
        await tester.pumpAndSettle();
      } else {
        expect(find.text('Available formats'), findsNothing);
      }
      expect(
        observer.lastPushedRouteName,
        AppRoutes.report(_SavedFormatsApi.reportId),
      );
      expect(find.text('Selected reader'), findsOneWidget);
      viewModel.dispose();
    });
  }

  testWidgets('library picker requests another format for the paper', (
    tester,
  ) async {
    final paperId = 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb';
    final report = LibraryFixtures.reports().first;
    final scopedReport = LibraryReport(
      id: report.id,
      paperId: paperId,
      title: report.title,
      authors: report.authors,
      summary: report.summary,
      category: report.category,
      relevanceTags: report.relevanceTags,
      contributionType: report.contributionType,
      publishedAtUtc: report.publishedAtUtc,
    );
    final generated = <String>[];
    final viewModel = LibraryViewModel(
      repository: FakeLibraryRepository(
        cachedReports: <LibraryReport>[scopedReport],
      ),
    );
    await tester.pumpWidget(
      MaterialApp(
        home: LibraryScreen(
          viewModel: viewModel,
          reportFormatsApi: _SavedFormatsApi(),
          reportMetadataFactory: ({String? idempotencyKey}) =>
              const ApiRequestMetadata(correlationId: 'corr-library-formats'),
          onGenerateFormatRequested: (paper, version) =>
              generated.add('$paper:$version'),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(ValueKey('library-menu-${scopedReport.id}')));
    await tester.pumpAndSettle();
    await tester.tap(
      find.byKey(ValueKey('library-generate-${scopedReport.id}')),
    );
    await tester.pumpAndSettle();
    await tester.tap(
      find.byKey(const ValueKey('generate-format-aspect_matrix_v1')),
    );
    await tester.pumpAndSettle();

    expect(generated, <String>['$paperId:$aspectMatrixV1']);
    viewModel.dispose();
  });
}

class _SavedFormatsApi implements ReportFormatsApi {
  _SavedFormatsApi({this.count = 1});
  final int count;
  static const reportId = 'cccccccc-cccc-cccc-cccc-cccccccccccc';

  @override
  Future<ApiResult<ReportFormats>> listFormatsForPaper({
    required String paperId,
    required ApiRequestMetadata metadata,
  }) async => ApiResult<ReportFormats>.success(
    ReportFormats(
      items: <ReportFormatItem>[
        if (count > 1)
          ReportFormatItem(
            reportId: 'dddddddd-dddd-dddd-dddd-dddddddddddd',
            pipelineVersion: aspectMatrixV1,
            formatLabel: 'Aspect Matrix',
            generatedAt: DateTime.utc(2026, 10, 2),
          ),
        ReportFormatItem(
          reportId: reportId,
          pipelineVersion: proseSummaryV1,
          formatLabel: 'Prose Summary',
          generatedAt: DateTime.utc(2026, 10, 1),
        ),
      ],
    ),
  );
}

class _RecordingNavigatorObserver extends NavigatorObserver {
  String? lastPushedRouteName;

  @override
  void didPush(Route<dynamic> route, Route<dynamic>? previousRoute) {
    lastPushedRouteName = route.settings.name;
    super.didPush(route, previousRoute);
  }
}
