/// Memverifikasi preview readonly memakai Reader dan kembali ke percakapan melalui Feedback.
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/features/format_studio/studio_preview_screen.dart';
import 'package:cortex_research_client/features/format_studio/studio_repository.dart';
import 'package:cortex_research_client/features/format_studio/studio_sheet_report.dart';
import 'support/fake_core_api_client.dart';
import 'support/theme_conformance.dart';

const roomId = '19a0059d-7429-404f-8b0f-96e015f10e92';
const runId = 'f2cef60a-c868-4256-bad6-ef2547abc896';

/// Menyiapkan respons dokumen pada batas HTTP tanpa memakai cache laporan ordinary.
StudioRepository repository(FakeCoreApiClient client) {
  client.respondWith(
    '/v1/format-studio/rooms/$roomId/previews/$runId',
    ApiResult.success({
      'id': runId,
      'document': {
        'schema_version': 'report-document@1.0',
        'title': 'Source-backed preview',
        'source_identifier': '2401.00001v1',
        'sections': [
          {
            'id': 'problem',
            'title': 'Problem',
            'blocks': [
              {
                'type': 'paragraph',
                'text': '**Problem:** incomplete observations.',
                'evidence': [],
              },
            ],
          },
        ],
      },
    }),
  );
  return StudioRepository(
    client: client,
    metadataFactory: ({String? idempotencyKey}) =>
        const ApiRequestMetadata(correlationId: roomId),
  );
}

/// Mengikat pembaca preview pada room/run yang sama dengan route sumbernya.
Widget preview(StudioRepository repository) => StudioPreviewScreen(
  key: UniqueKey(),
  repository: repository,
  roomId: roomId,
  runId: runId,
  formatName: 'Problem and solution',
);

void main() {
  testWidgets(
    'preview renders on six themes without rating or delete controls',
    (tester) async {
      final client = FakeCoreApiClient();
      final repo = repository(client);
      await pumpForAllThemes(tester, (_) => preview(repo));
      expect(find.text('Feedback'), findsOneWidget);
      expect(find.text('Rate'), findsNothing);
      expect(find.byKey(const ValueKey('reader-more')), findsNothing);
      expect(
        find.byKey(const ValueKey('reader-inline-rating-submit')),
        findsNothing,
      );
      expect(find.byIcon(Icons.delete_outline), findsNothing);
      expect(find.text('Machine Learning'), findsNothing);
      expect(
        client.requests.every(
          (request) =>
              request.method == 'GET' && request.path.contains('/previews/'),
        ),
        isTrue,
      );
    },
  );

  testWidgets('Feedback returns from the preview to its conversation route', (
    tester,
  ) async {
    final repo = repository(FakeCoreApiClient());
    await tester.pumpWidget(
      MaterialApp(
        home: Builder(
          builder: (context) => Scaffold(
            body: TextButton(
              onPressed: () => Navigator.of(
                context,
              ).push(MaterialPageRoute(builder: (_) => preview(repo))),
              child: const Text('Open example'),
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.text('Open example'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Feedback'));
    await tester.pumpAndSettle();
    expect(find.text('Open example'), findsOneWidget);
    expect(find.text('Feedback'), findsNothing);
  });

  testWidgets(
    'StudioSheetReport loads and renders actual report document when superseded runs precede ready run',
    (tester) async {
      final client = FakeCoreApiClient();
      client.respondWith(
        '/v1/format-studio/rooms/$roomId/previews/$runId',
        ApiResult.success({
          'id': runId,
          'document': {
            'schema_version': 'report-document@1.0',
            'title': 'Evaluation of Sparse Attention',
            'source_identifier': '2401.00001v1',
            'sections': [
              {
                'id': 'problem',
                'title': 'Problem',
                'blocks': [
                  {
                    'type': 'paragraph',
                    'text':
                        'Quadratic attention complexity limits long context.',
                    'evidence': [
                      {
                        'quote':
                            'Standard attention scales quadratically with sequence length.',
                        'source_section_id': 'sec-1',
                      },
                    ],
                  },
                  {
                    'type': 'table',
                    'caption': 'Table 1: Latency Comparison',
                    'rows': [
                      ['Model', 'Latency (ms)'],
                      ['Sparse', '14.2'],
                    ],
                  },
                ],
              },
            ],
          },
        }),
      );
      final repo = StudioRepository(
        client: client,
        metadataFactory: ({String? idempotencyKey}) =>
            const ApiRequestMetadata(correlationId: roomId),
      );
      final runs = <Map<String, Object?>>[
        {
          'id': '00000000-0000-0000-0000-000000000001',
          'paper_id': '2401.00001v1',
          'status': 'superseded',
          'spec_version': 1,
        },
        {
          'id': runId,
          'paper_id': '2401.00001v1',
          'status': 'ready',
          'spec_version': 2,
        },
      ];

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: StudioSheetReport(
              runs: runs,
              initialRunId: runId,
              repository: repo,
              roomId: roomId,
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Evaluation of Sparse Attention'), findsOneWidget);
      expect(find.text('01. PROBLEM'), findsOneWidget);
      expect(
        find.text('Quadratic attention complexity limits long context.'),
        findsOneWidget,
      );
      expect(find.text('[Kutipan 1]'), findsOneWidget);
      expect(find.text('Table 1: Latency Comparison'), findsOneWidget);
      expect(find.text('Sparse'), findsOneWidget);
      expect(
        find.text('Laporan uji telah berhasil dibuat dan tervalidasi.'),
        findsNothing,
      );
    },
  );
}
