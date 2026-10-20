// Memverifikasi layar audit skipped, detail, rejected, dan aksi restore.
// Seluruh state jujur diuji pada enam kombinasi tema tanpa data karangan.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/features/audit/audit_screen.dart';
import 'package:cortex_research_client/features/audit/audit_skipped_detail_screen.dart';
import 'package:cortex_research_client/features/audit/restore_paper_port.dart';
import 'package:cortex_research_client/features/audit/skipped_papers_port.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_repository.dart';

import 'support/fake_core_api_client.dart';
import 'support/notification_fixtures.dart';
import 'support/theme_conformance.dart';

const _paperA = '11111111-1111-1111-1111-111111111111';
const _paperB = '22222222-2222-2222-2222-222222222222';
const _rejectedA = '33333333-3333-3333-3333-333333333333';

class _FakeSkippedPapersPort implements SkippedPapersPort {
  const _FakeSkippedPapersPort();

  @override
  Future<SkippedPapersSnapshot> loadSkipped() async => SkippedPapersSnapshot(
    state: SkippedPapersState.ready,
    totalCount: 2,
    groups: <SkippedDailyGroup>[
      SkippedDailyGroup(
        localDate: DateTime(2026, 10, 13),
        papers: const <SkippedPaper>[
          SkippedPaper(
            paperId: _paperA,
            title: 'Instruction Tuning Data Mixtures for Small Language Models',
            authors: <String>['D. Okafor', 'L. Rossi'],
            category: 'cs.CL',
            arxivId: '2610.04412',
            reason: 'Mostly about model compression and data mixing.',
            abstractText:
                'We study how the mixture of instruction data affects '
                'small language models under a fixed training budget.',
            dailyListDate: null,
            selectedCount: 3,
            formatLabel: 'Prose',
          ),
          SkippedPaper(
            paperId: _paperB,
            title: 'Gradient Noise Scales in Long-Horizon Training',
            category: 'cs.LG',
            arxivId: '2610.04590',
            reason: 'A training-dynamics study with little overlap.',
          ),
        ],
      ),
    ],
  );
}

class _RecordingRestorePort implements RestorePaperPort {
  _RecordingRestorePort({
    this.result = const RestorePaperResult(
      state: RestorePaperState.unavailable,
    ),
  });

  final RestorePaperResult result;
  final List<String> restoredIds = <String>[];

  @override
  Future<RestorePaperResult> restore(String paperId) async {
    restoredIds.add(paperId);
    return result;
  }
}

CoreWorkflowRepository _repositoryWithRejected({
  List<Map<String, Object?>> items = const <Map<String, Object?>>[],
}) {
  final client = FakeCoreApiClient()
    ..respondWith<Object?>(
      '/v1/papers?status=rejected&page_size=100',
      ApiResult<Object?>.success(<String, Object?>{'items': items}),
    );
  return CoreWorkflowRepository(
    client: client,
    metadataFactory: notificationMetadata,
  );
}

void main() {
  testWidgets('audit unavailable states render on all six theme combinations', (
    tester,
  ) async {
    await pumpForAllThemes(
      tester,
      (_) => AuditScreen(repository: _repositoryWithRejected()),
    );
    expect(
      find.byKey(const ValueKey('audit-skipped-unavailable')),
      findsOneWidget,
    );
  });

  testWidgets('audit skipped list groups papers by day and opens detail', (
    tester,
  ) async {
    SkippedPaper? opened;
    await tester.pumpWidget(
      MaterialApp(
        home: AuditScreen(
          repository: _repositoryWithRejected(),
          skippedPort: const _FakeSkippedPapersPort(),
          onOpenPaper: (paper) => opened = paper,
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('audit-skipped-list')), findsOneWidget);
    expect(find.text('Tue 13 Oct'), findsOneWidget);
    expect(find.text('2 skipped'), findsOneWidget);
    expect(find.text('2 papers · all time'), findsOneWidget);
    expect(find.text('Skipped by AI'), findsWidgets);

    await tester.tap(find.byKey(const ValueKey('audit-skipped-$_paperA')));
    await tester.pump();
    expect(opened?.paperId, _paperA);
  });

  testWidgets('skipped detail shows reason, abstract, and actions', (
    tester,
  ) async {
    await tester.pumpWidget(
      MaterialApp(
        home: AuditSkippedDetailScreen(
          paperId: _paperA,
          skippedPort: const _FakeSkippedPapersPort(),
          onGenerateReport: (_) {},
          onOpenArxiv: (_) {},
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('audit-skipped-detail')), findsOneWidget);
    expect(find.text('Why AI skipped it'), findsOneWidget);
    expect(
      find.textContaining('ranked below the 3 papers AI selected'),
      findsOneWidget,
    );
    expect(find.text('Abstract'), findsOneWidget);
    expect(find.text('Read full abstract'), findsOneWidget);
    expect(find.text('Generate report anyway'), findsOneWidget);
    expect(find.text('Open on arXiv'), findsOneWidget);

    await tester.tap(find.text('Read full abstract'));
    await tester.pumpAndSettle();
    expect(find.text('Read full abstract'), findsNothing);
  });

  testWidgets('skipped detail reports unavailable data honestly', (
    tester,
  ) async {
    await tester.pumpWidget(
      const MaterialApp(home: AuditSkippedDetailScreen(paperId: _paperA)),
    );
    await tester.pumpAndSettle();
    expect(
      find.byKey(const ValueKey('audit-skipped-detail-unavailable')),
      findsOneWidget,
    );
  });

  testWidgets('rejected list renders real papers and honest restore message', (
    tester,
  ) async {
    final repository = _repositoryWithRejected(
      items: <Map<String, Object?>>[
        <String, Object?>{
          'id': _rejectedA,
          'arxiv_id': '2610.10001',
          'title': 'Federated Optimization with Intermittent Clients',
          'authors': <String>['A. Author'],
          'abstract_en': 'Abstract.',
          'status': 'REJECTED',
          'version': 1,
          'updated_at': '2026-10-12T00:00:00Z',
          'decision': 'rejected',
          'decision_actor': 'user',
        },
      ],
    );
    await tester.pumpWidget(
      MaterialApp(
        home: AuditScreen(
          repository: repository,
          skippedPort: const _FakeSkippedPapersPort(),
          restorePort: _RecordingRestorePort(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.text('Rejected by you').last);
    await tester.pumpAndSettle();
    expect(
      find.text('Federated Optimization with Intermittent Clients'),
      findsOneWidget,
    );
    expect(find.text('Rejected by you · 12 Oct'), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('audit-restore-$_rejectedA')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('audit-restore-notice')), findsOneWidget);
  });

  testWidgets('restore success reloads the rejected list', (tester) async {
    final port = _RecordingRestorePort(
      result: const RestorePaperResult(state: RestorePaperState.ready),
    );
    final repository = _repositoryWithRejected(
      items: <Map<String, Object?>>[
        <String, Object?>{
          'id': _rejectedA,
          'arxiv_id': '2610.10001',
          'title': 'Federated Optimization with Intermittent Clients',
          'authors': <String>[],
          'abstract_en': 'Abstract.',
          'status': 'REJECTED',
          'version': 1,
          'updated_at': '2026-10-12T00:00:00Z',
          'decision': 'rejected',
          'decision_actor': 'user',
        },
      ],
    );
    await tester.pumpWidget(
      MaterialApp(
        home: AuditScreen(
          repository: repository,
          skippedPort: const _FakeSkippedPapersPort(),
          restorePort: port,
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.text('Rejected by you').last);
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('audit-restore-$_rejectedA')));
    await tester.pumpAndSettle();

    expect(port.restoredIds, <String>[_rejectedA]);
    expect(find.byKey(const ValueKey('audit-restore-notice')), findsNothing);
  });
}
