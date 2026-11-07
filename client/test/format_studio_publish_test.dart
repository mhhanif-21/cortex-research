/// Memverifikasi persetujuan eksplisit, penolakan snapshot lama dan retry publikasi.
library;

import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/features/format_studio/studio_models.dart';
import 'package:cortex_research_client/features/format_studio/studio_repository.dart';
import 'package:cortex_research_client/features/format_studio/studio_review_screen.dart';
import 'support/fake_core_api_client.dart';

const roomId = '19a0059d-7429-404f-8b0f-96e015f10e92';
const commandId = 'f2cef60a-c868-4256-bad6-ef2547abc896';
const roomPath = '/v1/format-studio/rooms/$roomId?include_documents=false';
const publishPath = '/v1/format-studio/rooms/$roomId/publish';

/// Membentuk snapshot HTTP uji dengan aturan dan persetujuan yang saling terikat.
Map<String, Object?> snapshot({
  String hash = 'reviewed',
  bool published = false,
}) => {
  'id': roomId,
  'version': 3,
  'spec_version': 1,
  'state': published ? 'published' : 'awaiting_confirmation',
  'messages': [],
  'example_details': [],
  'runs': [],
  'preview_run_ids': [],
  'capabilities': {},
  'specification': {
    'name': 'Problem and solution',
    'language': 'Indonesian',
    'sections': [],
  },
  'summary': {'summary_hash': hash, 'spec_hash': 'specification'},
};

/// Mengembalikan command yang sudah diterima server pada batas transport uji.
Map<String, Object?> command(String status) => {
  'id': commandId,
  'room_id': roomId,
  'kind': 'publish',
  'status': status,
};

/// Membuka layar review melalui navigator nyata agar hasil pop dapat diamati.
Future<void> openReview(
  WidgetTester tester,
  FakeCoreApiClient client,
  ValueChanged<bool?> onResult,
) async {
  final repository = StudioRepository(
    client: client,
    metadataFactory: ({String? idempotencyKey}) => ApiRequestMetadata(
      correlationId: roomId,
      idempotencyKey: idempotencyKey,
    ),
  );
  await tester.pumpWidget(
    MaterialApp(
      home: Builder(
        builder: (context) => Scaffold(
          body: TextButton(
            onPressed: () async {
              onResult(
                await Navigator.of(context).push<bool>(
                  MaterialPageRoute(
                    builder: (_) => StudioReviewScreen(
                      repository: repository,
                      snapshot: StudioRoom.fromJson(snapshot()),
                      accountId: roomId,
                      isAccountActive: () => true,
                    ),
                  ),
                ),
              );
            },
            child: const Text('Open review'),
          ),
        ),
      ),
    ),
  );
  await tester.tap(find.text('Open review'));
  await tester.pumpAndSettle();
}

void main() {
  setUp(() => FlutterSecureStorage.setMockInitialValues({}));

  testWidgets(
    'uncertain publish retries same intent and closes only after persisted publication',
    (tester) async {
      final client = FakeCoreApiClient()
        ..respondWith(roomPath, ApiResult.success(snapshot()))
        ..respondWith(
          publishPath,
          ApiResult<Object?>.failure(ApiError.offline()),
        );
      bool? saved;
      await openReview(tester, client, (value) => saved = value);
      expect(find.text('Report language: Indonesian'), findsOneWidget);
      expect(
        client.requests.where((request) => request.method == 'POST'),
        isEmpty,
      );
      await tester.tap(find.byType(Checkbox));
      await tester.pump();
      await tester.tap(find.text('Save format'));
      await tester.pumpAndSettle();
      expect(saved, isNull);
      expect(find.text('Retry saving'), findsOneWidget);
      final initial = client.requests
          .lastWhere((request) => request.method == 'POST')
          .body;
      client
        ..respondWith(publishPath, ApiResult.success(command('queued')))
        ..respondWith(roomPath, ApiResult.success(snapshot(published: true)))
        ..respondWith(
          '/v1/format-studio/commands/$commandId',
          ApiResult.success(command('succeeded')),
        );
      await tester.tap(find.text('Retry saving'));
      await tester.pumpAndSettle();
      final posts = client.requests
          .where((request) => request.method == 'POST')
          .toList();
      expect(posts, hasLength(2));
      expect(posts.last.body, initial);
      expect(saved, isTrue);
      expect(find.text('Review format'), findsNothing);
    },
  );

  testWidgets('changed summary blocks saving the previously reviewed rules', (
    tester,
  ) async {
    final client = FakeCoreApiClient()
      ..respondWith(roomPath, ApiResult.success(snapshot(hash: 'new-rules')));
    await openReview(tester, client, (_) {});
    await tester.tap(find.byType(Checkbox));
    await tester.pump();
    expect(
      tester.widget<FilledButton>(find.byType(FilledButton)).onPressed,
      isNull,
    );
    expect(find.textContaining('This format changed.'), findsOneWidget);
    expect(
      client.requests.where((request) => request.method == 'POST'),
      isEmpty,
    );
    await tester.pageBack();
    await tester.pumpAndSettle();
  });
}
