// Memverifikasi layar audit menampilkan alasan skip AI pada segmen skipped.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/features/audit/audit_screen.dart';
import 'package:cortex_research_client/features/audit/skipped_papers_port.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_repository.dart';
import 'support/fake_core_api_client.dart';
import 'support/notification_fixtures.dart';

const _withReasonId = '88888888-8888-8888-8888-888888888888';
const _withoutReasonId = 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee';

class _FakeSkippedPapersPort implements SkippedPapersPort {
  const _FakeSkippedPapersPort();

  @override
  Future<SkippedPapersSnapshot> loadSkipped() async => SkippedPapersSnapshot(
    state: SkippedPapersState.ready,
    totalCount: 2,
    groups: <SkippedDailyGroup>[
      SkippedDailyGroup(
        localDate: DateTime(2026, 8, 17),
        papers: const <SkippedPaper>[
          SkippedPaper(
            paperId: _withReasonId,
            title: 'Instruction Tuning Data Mixtures for Small Language Models',
            category: 'cs.CL',
            arxivId: '2610.04412',
            reason: 'Mostly about model compression and data mixing.',
            selectedCount: 3,
          ),
          SkippedPaper(
            paperId: _withoutReasonId,
            title: 'Gradient Noise Scales in Long-Horizon Training',
            category: 'cs.LG',
          ),
        ],
      ),
    ],
  );
}

void main() {
  testWidgets('audit screen shows the LLM skip reason when present', (
    tester,
  ) async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/papers?status=rejected&page_size=100',
        ApiResult<Object?>.success(<String, Object?>{'items': <Object?>[]}),
      );
    final repository = CoreWorkflowRepository(
      client: client,
      metadataFactory: notificationMetadata,
    );

    await tester.pumpWidget(
      MaterialApp(
        home: AuditScreen(
          repository: repository,
          skippedPort: const _FakeSkippedPapersPort(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(
      find.byKey(const ValueKey('audit-reason-$_withReasonId')),
      findsOneWidget,
    );
    expect(
      find.text('Mostly about model compression and data mixing.'),
      findsOneWidget,
    );
    expect(
      find.byKey(const ValueKey('audit-reason-$_withoutReasonId')),
      findsNothing,
    );
  });
}
