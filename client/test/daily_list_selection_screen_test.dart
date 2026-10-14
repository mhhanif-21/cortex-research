// Purpose: memverifikasi jumlah aktual, batas daftar, dan label keputusan pada pemilihan harian.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_repository.dart';
import 'package:cortex_research_client/features/today/daily_list_selection_screen.dart';
import 'support/fake_core_api_client.dart';

void main() {
  const localDate = '2026-10-12';

  ApiRequestMetadata metadata({String? idempotencyKey}) => ApiRequestMetadata(
    correlationId: '11111111-1111-1111-1111-111111111111',
    idempotencyKey: idempotencyKey,
  );

  Map<String, Object?> paper(int index) {
    final id = index.toString().padLeft(12, '0');
    final item = <String, Object?>{
      'id': '11111111-1111-1111-1111-$id',
      'arxiv_id': '2610.${index.toString().padLeft(5, '0')}',
      'title': 'Paper $index',
      'authors': <String>['Researcher'],
      'abstract_en': 'Abstract $index',
      'abstract_id': 'Abstrak $index',
      'status': 'PENDING_TRIAGE',
      'version': 1,
      'updated_at': '2026-10-12T00:00:00Z',
      'category_name': 'Computer Science',
      'decision': 'undecided',
      'decision_actor': 'unknown',
    };
    if (index == 1) {
      item['decision'] = 'selected';
      item['decision_actor'] = 'user';
    } else if (index == 2) {
      item['decision'] = 'skipped';
      item['decision_actor'] = 'llm';
    }
    return item;
  }

  Future<void> pumpSelection(
    WidgetTester tester,
    List<Map<String, Object?>> papers, {
    bool canSelect = true,
  }) async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/daily-lists/$localDate',
        ApiResult<Object?>.success(<String, Object?>{
          'items': papers,
          'can_select': canSelect,
        }),
      );
    final repository = CoreWorkflowRepository(
      client: client,
      metadataFactory: metadata,
      nowUtc: () => DateTime.utc(2026, 10, 12),
    );
    await tester.pumpWidget(
      MaterialApp(
        home: DailyListSelectionScreen(
          repository: repository,
          targetDate: localDate,
          onTriageRequested: (_) {},
        ),
      ),
    );
    await tester.pumpAndSettle();
  }

  testWidgets('shows the actual count below ten and user or LLM decisions', (
    tester,
  ) async {
    await pumpSelection(tester, <Map<String, Object?>>[
      paper(1),
      paper(2),
      paper(3),
    ]);

    expect(find.byType(Checkbox), findsNWidgets(3));
    expect(
      find.byKey(
        const ValueKey('core-today-card-11111111-1111-1111-1111-000000000001'),
      ),
      findsOneWidget,
    );
    expect(find.text('Selected by you'), findsOneWidget);
    expect(find.text('Skipped by LLM'), findsOneWidget);
    expect(find.text('Selected by LLM'), findsNothing);
  });

  testWidgets('caps the visible selectable offer list at ten papers', (
    tester,
  ) async {
    await pumpSelection(
      tester,
      List<Map<String, Object?>>.generate(11, (index) => paper(index + 1)),
    );

    expect(find.text('Select today’s offers · $localDate'), findsOneWidget);
    expect(find.text('Paper 10'), findsOneWidget);
    expect(find.text('Paper 11'), findsNothing);
    expect(find.byType(Checkbox), findsNWidgets(10));
  });

  testWidgets('expired daily list is read-only', (tester) async {
    await pumpSelection(tester, <Map<String, Object?>>[
      paper(1),
    ], canSelect: false);

    expect(find.byKey(const ValueKey('daily-list-read-only')), findsOneWidget);
    expect(
      tester.widget<Checkbox>(find.byType(Checkbox).first).onChanged,
      isNull,
    );
    expect(find.byKey(const ValueKey('core-today-generate')), findsNothing);
    expect(
      find.byKey(
        const ValueKey(
          'core-today-review-11111111-1111-1111-1111-000000000001',
        ),
      ),
      findsNothing,
    );
  });
}
