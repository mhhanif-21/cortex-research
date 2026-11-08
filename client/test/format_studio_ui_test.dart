/// Memverifikasi layar Studio memakai data API nyata dari batas transport pengujian.
library;

import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/features/format_studio/studio_repository.dart';
import 'package:cortex_research_client/features/format_studio/studio_room_screen.dart';
import 'package:cortex_research_client/features/format_studio/studio_sheet_format.dart';
import 'package:cortex_research_client/features/format_studio/format_manager_screen.dart';
import 'support/fake_core_api_client.dart';
import 'support/theme_conformance.dart';

const account = '9cf8ccea-9f36-4a71-b663-8dea6c280d3f';
const roomId = '19a0059d-7429-404f-8b0f-96e015f10e92';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => FlutterSecureStorage.setMockInitialValues({}));
  StudioRepository repository(FakeCoreApiClient client) => StudioRepository(
    client: client,
    metadataFactory: ({String? idempotencyKey}) => ApiRequestMetadata(
      correlationId: account,
      idempotencyKey: idempotencyKey,
    ),
  );

  testWidgets(
    'empty chat renders in six themes without creating a server room',
    (tester) async {
      final client = FakeCoreApiClient();
      await pumpForAllThemes(
        tester,
        (_) => StudioRoomScreen(
          key: UniqueKey(),
          repository: repository(client),
          accountId: account,
          isAccountActive: () => true,
          onPickExamples: (_, _) async => null,
          onPreview: (_, _) async {},
          onReview: (_) async => false,
        ),
      );
      expect(find.text('Make research easier to read'), findsOneWidget);
      expect(find.text('Add examples'), findsOneWidget);
      expect(client.requests, isEmpty);
      await tester.tap(find.text('Problem and solution'));
      await tester.pumpAndSettle();
      expect(find.text('Problem and solution'), findsNWidgets(2));
      expect(client.requests, isEmpty);
    },
  );

  testWidgets(
    'manager separates published formats from drafts and refreshes after opening',
    (tester) async {
      final client = FakeCoreApiClient()
        ..respondWith(
          '/v1/report-formats',
          ApiResult.success({
            'items': [
              {
                'kind': 'custom',
                'pipeline_version': 'custom_format_v1',
                'format_id': roomId,
                'format_key': roomId,
                'name': 'Problem and solution',
                'revision': 5,
              },
            ],
          }),
        )
        ..respondWith(
          '/v1/format-studio/rooms?limit=30&offset=0',
          ApiResult.success({
            'items': [
              {'id': roomId, 'name': 'Published room', 'state': 'published'},
              {'id': account, 'name': 'Working draft', 'state': 'drafting'},
            ],
          }),
        );
      String? opened;
      await pumpForAllThemes(
        tester,
        (_) => FormatManagerScreen(
          key: UniqueKey(),
          repository: repository(client),
          onCreate: () async {},
          onOpenRoom: (id) async => opened = id,
          onOpenFormat: (_) async {},
        ),
      );
      expect(find.text('Problem and solution'), findsOneWidget);
      await tester.tap(find.text('Drafts'));
      await tester.pumpAndSettle();
      expect(find.text('Working draft'), findsOneWidget);
      expect(find.text('Published room'), findsNothing);
      await tester.tap(find.text('Working draft'));
      await tester.pumpAndSettle();
      expect(opened, account);
      expect(client.requests.where((item) => item.method != 'GET'), isEmpty);
    },
  );

  testWidgets(
    'format sheet renders section description, points, user notes, and table/figure badges',
    (tester) async {
      await pumpForAllThemes(
        tester,
        (_) => Scaffold(
          body: StudioSheetFormat(
            key: UniqueKey(),
            specVersion: 2,
            specification: const {
              'name': 'Problem Method Solution',
              'language': 'Indonesian',
              'instructions': 'Ringkasan terstruktur riset.',
              'sections': [
                {
                  'id': 'problem',
                  'title': 'Problem',
                  'instructions':
                      'Bagian ini akan berisi rumusan masalah utama.',
                  'min_words': 120,
                  'max_words': 250,
                  'required_topics': [
                    'Keterbatasan metode lama',
                    'Skala beban komputasi',
                  ],
                  'user_notes': 'Gunakan bahasa lugas dan soroti bottleneck.',
                  'figures': 'never',
                  'tables': 'auto',
                },
              ],
            },
          ),
        ),
      );
      expect(find.text('01. Problem'), findsOneWidget);
      expect(
        find.text('Bagian ini akan berisi rumusan masalah utama.'),
        findsOneWidget,
      );
      expect(find.text('Keterbatasan metode lama'), findsOneWidget);
      expect(
        find.text('Gunakan bahasa lugas dan soroti bottleneck.'),
        findsOneWidget,
      );
      expect(find.text('Gambar: Tidak disertakan'), findsOneWidget);
      expect(find.text('Tabel: Bisa diisi (Otomatis)'), findsOneWidget);
    },
  );
}
