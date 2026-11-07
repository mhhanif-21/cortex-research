/// Memeriksa layar chat pada font besar, layar kecil dan keyboard terbuka.
library;

import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/features/format_studio/studio_repository.dart';
import 'package:cortex_research_client/features/format_studio/studio_room_screen.dart';
import 'support/fake_core_api_client.dart';
import 'support/theme_conformance.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => FlutterSecureStorage.setMockInitialValues({}));
  for (final keyboard in [0.0, 250.0]) {
    testWidgets(
      'chat remains usable at 320 pixels with text scale two and keyboard $keyboard',
      (tester) async {
        final client = FakeCoreApiClient();
        final repository = StudioRepository(
          client: client,
          metadataFactory: ({String? idempotencyKey}) =>
              const ApiRequestMetadata(correlationId: 'test'),
        );
        await pumpForAllThemes(
          tester,
          (context) => MediaQuery(
            data: MediaQuery.of(
              context,
            ).copyWith(viewInsets: EdgeInsets.only(bottom: keyboard)),
            child: StudioRoomScreen(
              key: UniqueKey(),
              repository: repository,
              accountId: '9cf8ccea-9f36-4a71-b663-8dea6c280d3f',
              isAccountActive: () => true,
              onPickExamples: (_, _) async => null,
              onPreview: (_, _) async {},
              onReview: (_) async => false,
            ),
          ),
          size: const Size(320, 640),
          textScale: 2,
        );
        expect(find.byType(TextField), findsOneWidget);
        expect(find.byTooltip('Send message'), findsOneWidget);
        expect(client.requests, isEmpty);
      },
    );
    testWidgets(
      'populated paused room remains usable with large text and keyboard $keyboard',
      (tester) async {
        const roomId = '19a0059d-7429-404f-8b0f-96e015f10e92';
        final client = FakeCoreApiClient()
          ..respondWith(
            '/v1/format-studio/rooms/$roomId?include_documents=false',
            ApiResult.success({
              'id': roomId,
              'version': 3,
              'spec_version': 1,
              'state': 'paused_quota',
              'messages': [
                {
                  'id': 'f2cef60a-c868-4256-bad6-ef2547abc896',
                  'role': 'assistant',
                  'text':
                      'Your progress is saved. Continue when AI is available.',
                },
              ],
              'example_details': [
                for (var index = 1; index <= 3; index++)
                  {
                    'reference': '2401.0000${index}v1',
                    'title':
                        'A long research paper example title with supporting evidence',
                  },
              ],
              'runs': [],
              'preview_run_ids': [],
              'capabilities': {'can_message': true, 'can_continue': true},
            }),
          );
        final repository = StudioRepository(
          client: client,
          metadataFactory: ({String? idempotencyKey}) =>
              const ApiRequestMetadata(correlationId: roomId),
        );
        await pumpForAllThemes(
          tester,
          (context) => MediaQuery(
            data: MediaQuery.of(
              context,
            ).copyWith(viewInsets: EdgeInsets.only(bottom: keyboard)),
            child: StudioRoomScreen(
              key: UniqueKey(),
              repository: repository,
              roomId: roomId,
              accountId: '9cf8ccea-9f36-4a71-b663-8dea6c280d3f',
              isAccountActive: () => true,
              onPickExamples: (_, _) async => null,
              onPreview: (_, _) async {},
              onReview: (_) async => false,
            ),
          ),
          size: const Size(320, 640),
          textScale: 2,
        );
        expect(find.text('Continue'), findsOneWidget);
        expect(find.byType(TextField), findsOneWidget);
        expect(
          client.requests.every((request) => request.method == 'GET'),
          isTrue,
        );
      },
    );
  }
}
