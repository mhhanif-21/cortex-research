// Purpose: verify the audit screen exposes the LLM decision reason.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_repository.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_screens.dart';
import 'support/fake_core_api_client.dart';
import 'support/notification_fixtures.dart';

void main() {
  testWidgets('audit screen shows the LLM decision reason', (tester) async {
    const auditId = '88888888-8888-8888-8888-888888888888';
    const withoutReasonId = 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee';
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/audit/triage',
        ApiResult<Object?>.success(<Object?>[
          <String, Object?>{
            'id': auditId,
            'event_type': 'triage_accepted',
            'entity_id': null,
            'reason': 'Skor minat tinggi dari seleksi LLM.',
            'correlation_id': '99999999-9999-9999-9999-999999999999',
            'created_at': '2026-08-17T00:00:00Z',
          },
          <String, Object?>{
            'id': withoutReasonId,
            'event_type': 'triage_rejected',
            'entity_id': null,
            'reason': null,
            'correlation_id': '99999999-9999-9999-9999-999999999998',
            'created_at': '2026-08-16T00:00:00Z',
          },
        ]),
      )
      ..respondWith<Object?>(
        '/v1/papers?status=rejected&page_size=100',
        ApiResult<Object?>.success(<String, Object?>{'items': <Object?>[]}),
      );
    final repository = CoreWorkflowRepository(
      client: client,
      metadataFactory: notificationMetadata,
    );

    await tester.pumpWidget(
      MaterialApp(home: CoreAuditScreen(repository: repository)),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('audit-reason-$auditId')), findsOneWidget);
    expect(
      find.text('Reason: Skor minat tinggi dari seleksi LLM.'),
      findsOneWidget,
    );
    expect(
      find.byKey(const ValueKey('audit-reason-$withoutReasonId')),
      findsNothing,
    );
  });
}
