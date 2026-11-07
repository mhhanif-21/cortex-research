/// Memverifikasi retry setelah respons tak pasti serta penghentian status proses.
library;

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/features/format_studio/studio_draft_store.dart';
import 'package:cortex_research_client/features/format_studio/studio_repository.dart';
import 'package:cortex_research_client/features/format_studio/studio_view_model.dart';
import 'support/fake_core_api_client.dart';

const roomId = '19a0059d-7429-404f-8b0f-96e015f10e92';
const accountId = '9cf8ccea-9f36-4a71-b663-8dea6c280d3f';
const commandId = 'f2cef60a-c868-4256-bad6-ef2547abc896';
const roomPath = '/v1/format-studio/rooms/$roomId?include_documents=false';
const messagesPath = '/v1/format-studio/rooms/$roomId/messages';

/// Membentuk respons snapshot pada batas HTTP pengujian, bukan data runtime.
Map<String, Object?> snapshot({bool active = false}) => {
  'id': roomId,
  'version': 2,
  'spec_version': 0,
  'state': 'drafting',
  'messages': [],
  'example_details': [],
  'runs': [],
  'preview_run_ids': [],
  'capabilities': {'can_message': !active},
  'active_command': active ? command('running') : null,
};

/// Menyajikan status command yang dikendalikan jaringan pengujian.
Map<String, Object?> command(String status) => {
  'id': commandId,
  'room_id': roomId,
  'kind': 'chat',
  'status': status,
};

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => FlutterSecureStorage.setMockInitialValues({}));
  StudioViewModel model(FakeCoreApiClient client) => StudioViewModel(
    repository: StudioRepository(
      client: client,
      metadataFactory: ({String? idempotencyKey}) => ApiRequestMetadata(
        correlationId: commandId,
        idempotencyKey: idempotencyKey,
      ),
    ),
    store: StudioDraftStore(),
    accountId: accountId,
    roomId: roomId,
    isAccountActive: () => true,
  );

  test(
    'ambiguous acceptance retries same request and retains newly typed feedback',
    () async {
      final client = FakeCoreApiClient()
        ..respondWith(roomPath, ApiResult.success(snapshot()))
        ..respondWith(
          messagesPath,
          ApiResult<Object?>.failure(ApiError.offline()),
        );
      final vm = model(client)..setForeground(false);
      addTearDown(vm.dispose);
      await vm.initialize();
      await vm.edit('First message');
      await vm.send();
      expect(vm.hasUncertainSubmission, isTrue);
      final first = client.requests.last.body;
      await vm.edit('New feedback while retrying');
      client.respondWith(messagesPath, ApiResult.success(command('queued')));
      client.respondWith(roomPath, ApiResult.success(snapshot(active: true)));
      await vm.retrySubmission();
      final posts = client.requests
          .where((request) => request.method == 'POST')
          .toList();
      expect(posts, hasLength(2));
      expect(posts.last.body, first);
      expect(vm.draft, 'New feedback while retrying');
      expect(vm.hasUncertainSubmission, isFalse);
      expect((await StudioDraftStore().load(accountId, roomId)).text, vm.draft);
    },
  );

  test(
    'confirmed rejection stays discardable after refresh without losing editor text',
    () async {
      final client = FakeCoreApiClient()
        ..respondWith(roomPath, ApiResult.success(snapshot()))
        ..respondWith(
          messagesPath,
          ApiResult<Object?>.failure(ApiError.fromStatusCode(409)),
        );
      final vm = model(client)..setForeground(false);
      addTearDown(vm.dispose);
      await vm.initialize();
      await vm.edit('Keep this feedback');
      await vm.send();
      expect(vm.canDiscardRejectedSubmission, isTrue);
      await vm.refresh();
      expect(vm.canDiscardRejectedSubmission, isTrue);
      await vm.discardRejectedSubmission();
      expect(vm.hasUncertainSubmission, isFalse);
      expect(vm.draft, 'Keep this feedback');
    },
  );

  test(
    'room completion fetches terminal command instead of retaining generating status',
    () async {
      final client = FakeCoreApiClient()
        ..respondWith(roomPath, ApiResult.success(snapshot(active: true)));
      final vm = model(client)..setForeground(false);
      addTearDown(vm.dispose);
      await vm.refresh();
      expect(vm.command!.isActive, isTrue);
      client.respondWith(roomPath, ApiResult.success(snapshot()));
      client.respondWith(
        '/v1/format-studio/commands/$commandId',
        ApiResult.success(command('failed')),
      );
      await vm.refresh();
      expect(vm.command!.status, 'failed');
      expect(vm.command!.isActive, isFalse);
      expect(vm.error, isNotNull);
    },
  );
}
