// Purpose: verify S6-T07 safe Markdown rendering, reader states, evidence, and actions.

import 'package:flutter_test/flutter_test.dart';
import 'package:flutter/material.dart';

import 'package:cortex_research_client/app.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/features/reader/reader_models.dart';
import 'package:cortex_research_client/features/reader/reader_screen.dart';
import 'package:cortex_research_client/features/reader/reader_view_model.dart';
import 'package:cortex_research_client/features/reader/safe_markdown.dart';

void main() {
  final report = ReaderFixtures.reports().first;

  test('safe Markdown parser blocks HTML, script, and unsafe URI schemes', () {
    final nodes = SafeMarkdownParser.parse('''
<script>alert('x')</script>
[Unsafe](javascript:blocked)
[Local](file:///tmp/report.md)
[Safe](https://arxiv.org/abs/2502.07071)
''');

    expect(
      nodes.where((node) => node.type == SafeMarkdownNodeType.notice),
      hasLength(1),
    );
    expect(
      nodes.where(
        (node) => node.type == SafeMarkdownNodeType.link && !node.safe,
      ),
      hasLength(2),
    );
    final safeLink = nodes.last;
    expect(safeLink.type, SafeMarkdownNodeType.link);
    expect(safeLink.safe, isTrue);
    expect(SafeUriPolicy.isAllowed('http://arxiv.org/abs/1'), isFalse);
    expect(SafeUriPolicy.isAllowed('https://arxiv.org/abs/1'), isTrue);
  });

  test(
    'reader view model loads cache, validates rating, and deletes safely',
    () async {
      final repository = FakeReaderRepository(reports: <ReaderReport>[report]);
      final viewModel = ReaderViewModel(
        repository: repository,
        reportId: report.id,
      );

      await viewModel.load();
      expect(viewModel.state.syncState, ReaderSyncState.ready);
      expect(viewModel.state.report?.id, report.id);

      await viewModel.rateReport(11);
      expect(viewModel.state.message, contains('1 dan 10'));
      await viewModel.rateReport(8);
      expect(viewModel.state.report?.rating, 8);

      await viewModel.deleteReport();
      expect(viewModel.state.syncState, ReaderSyncState.deleted);
      expect(repository.deletedReportIds, <String>[report.id]);
      viewModel.dispose();
    },
  );

  testWidgets('reader renders table, figure fallback, and evidence quote', (
    tester,
  ) async {
    final viewModel = ReaderViewModel(
      repository: FakeReaderRepository(reports: <ReaderReport>[report]),
      reportId: report.id,
    );
    await tester.pumpWidget(
      MaterialApp(home: ReaderScreen(viewModel: viewModel)),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('reader-table-5')), findsOneWidget);
    await tester.drag(
      find.byKey(const ValueKey('reader-scroll')),
      const Offset(0, -900),
    );
    await tester.pump();
    expect(
      find.text('Gambar tidak tersedia: Figure yang belum tersedia.'),
      findsOneWidget,
    );
    expect(
      find.byKey(const ValueKey('reader-evidence-evidence-001')),
      findsOneWidget,
    );

    await tester.tap(
      find.byKey(const ValueKey('reader-evidence-evidence-001')),
    );
    await tester.pump();
    expect(
      find.textContaining('Evidence coverage is measured'),
      findsOneWidget,
    );
    viewModel.dispose();
  });

  testWidgets('reader blocks malicious content and unsafe link actions', (
    tester,
  ) async {
    final unsafeReport = ReaderReport(
      id: report.id,
      title: report.title,
      authors: report.authors,
      markdown: "<script>alert('x')</script>\n[Unsafe](javascript:blocked)",
      sourceUri: 'https://arxiv.org/abs/2502.07071',
      pdfUri: 'https://arxiv.org/pdf/2502.07071',
    );
    final viewModel = ReaderViewModel(
      repository: FakeReaderRepository(reports: <ReaderReport>[unsafeReport]),
      reportId: report.id,
    );
    await tester.pumpWidget(
      MaterialApp(home: ReaderScreen(viewModel: viewModel)),
    );
    await tester.pumpAndSettle();

    expect(find.textContaining('<script>'), findsNothing);
    expect(find.textContaining('alert'), findsNothing);
    expect(
      find.byKey(const ValueKey('reader-safety-notice-0')),
      findsOneWidget,
    );
    expect(find.byKey(const ValueKey('reader-blocked-link-1')), findsOneWidget);
    viewModel.dispose();
  });

  testWidgets('safe source action uses injected external-link boundary', (
    tester,
  ) async {
    final opener = _RecordingLinkOpener();
    final linkReport = ReaderReport(
      id: report.id,
      title: report.title,
      authors: report.authors,
      markdown: '',
      sourceUri: report.sourceUri,
      pdfUri: report.pdfUri,
    );
    final viewModel = ReaderViewModel(
      repository: FakeReaderRepository(reports: <ReaderReport>[linkReport]),
      reportId: report.id,
    );
    await tester.pumpWidget(
      MaterialApp(
        home: ReaderScreen(viewModel: viewModel, externalLinkOpener: opener),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const ValueKey('reader-open-source')));
    expect(opener.opened, <String>[linkReport.sourceUri]);
    viewModel.dispose();
  });

  testWidgets('guarded report route renders reader only for scoped resource', (
    tester,
  ) async {
    await tester.pumpWidget(
      CortexResearchApp(
        session: SessionState(
          isActive: true,
          scopedResourceIds: {ReaderFixtures.reportId},
        ),
        initialPath: AppRoutes.report(ReaderFixtures.reportId),
      ),
    );
    await tester.pumpAndSettle();

    expect(
      find.text('Reliable Retrieval for Small Research Teams'),
      findsWidgets,
    );
    expect(find.byKey(const ValueKey('reader-status')), findsOneWidget);
  });
}

class _RecordingLinkOpener implements ExternalLinkOpener {
  final List<String> opened = <String>[];

  @override
  Future<void> open(String uri) async {
    opened.add(uri);
  }
}
