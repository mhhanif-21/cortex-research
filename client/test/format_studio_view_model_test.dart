/// Memverifikasi pemulihan editor dan penolakan respons setelah batas akun berubah.
library;

import 'dart:async';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/features/format_studio/studio_draft_store.dart';
import 'package:cortex_research_client/features/format_studio/studio_repository.dart';
import 'package:cortex_research_client/features/format_studio/studio_view_model.dart';
import 'format_studio_repository_test.dart'
    show RecordingClient, roomId, commandId;

const accountId = '9cf8ccea-9f36-4a71-b663-8dea6c280d3f';

/// Membaca snapshot yang dikendalikan tanpa mengubah command request yang dicatat.
Map<String, Object?> roomPayload() => {
  'id': roomId,
  'version': 3,
  'spec_version': 0,
  'state': 'drafting',
  'messages': [],
  'example_details': [],
  'runs': [],
  'preview_run_ids': [],
  'capabilities': {'can_message': true},
  'active_command': null,
};

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => FlutterSecureStorage.setMockInitialValues({}));
  test(
    'restore keeps unsent editor and outbox separate without submitting either',
    () async {
      final store = StudioDraftStore();
      await store.save(
        accountId,
        roomId,
        StudioDraft(
          text: 'Unsent feedback',
          outbox: {
            'request_id': commandId,
            'expected_version': 3,
            'action': 'messages',
            'payload': {'text': 'Previously sent'},
          },
        ),
      );
      final client = RecordingClient()..response = roomPayload();
      final vm = StudioViewModel(
        repository: StudioRepository(
          client: client,
          metadataFactory: ({String? idempotencyKey}) => ApiRequestMetadata(
            correlationId: commandId,
            idempotencyKey: idempotencyKey,
          ),
        ),
        store: store,
        accountId: accountId,
        roomId: roomId,
        isAccountActive: () => true,
      );
      vm.setForeground(false);
      await vm.initialize();
      expect(vm.draft, 'Unsent feedback');
      expect(vm.hasUncertainSubmission, isTrue);
      expect(client.commands, isEmpty);
      await vm.edit('New feedback');
      expect(
        (await store.load(accountId, roomId)).outbox!['request_id'],
        commandId,
      );
      vm.dispose();
    },
  );
  test(
    'response arriving after account switch cannot replace the room',
    () async {
      var active = true;
      final client = DelayedClient();
      final vm = StudioViewModel(
        repository: StudioRepository(
          client: client,
          metadataFactory: ({String? idempotencyKey}) =>
              const ApiRequestMetadata(correlationId: commandId),
        ),
        store: StudioDraftStore(),
        accountId: accountId,
        roomId: roomId,
        isAccountActive: () => active,
      );
      final load = vm.refresh();
      active = false;
      client.pending.complete(ApiResult.success(roomPayload()));
      await load;
      expect(vm.room, isNull);
      vm.dispose();
    },
  );
  test(
    'view model finds latest artifact messages and exposes space state',
    () async {
      final payload = roomPayload();
      payload['messages'] = [
        {
          'id': commandId,
          'role': 'assistant',
          'text': 'Draft ready',
          'artifact_type': 'format_draft',
          'specification_snapshot': {'name': 'Draft Format'},
        },
        {
          'id': '76ea852d-bc48-4cb9-923f-e95b0b2e2d96',
          'role': 'assistant',
          'text': 'Example ready',
          'artifact_type': 'example_report',
          'run_id': 'run-123',
          'status': 'ready',
        },
      ];
      final client = RecordingClient()..response = payload;
      final vm = StudioViewModel(
        repository: StudioRepository(
          client: client,
          metadataFactory: ({String? idempotencyKey}) =>
              const ApiRequestMetadata(correlationId: commandId),
        ),
        store: StudioDraftStore(),
        accountId: accountId,
        roomId: roomId,
        isAccountActive: () => true,
      );
      await vm.refresh();
      expect(vm.hasFormatSpace, isTrue);
      expect(vm.hasExampleSpace, isTrue);
      expect(
        vm.latestFormatDraftMessage?.specificationSnapshot?['name'],
        'Draft Format',
      );
      expect(vm.latestExampleReportMessage?.runId, 'run-123');
      vm.dispose();
    },
  );
  test(
    'background example queue allows immediate optimistic chat submission',
    () async {
      final payload = roomPayload();
      payload['active_command'] = {
        'id': commandId,
        'room_id': roomId,
        'kind': 'attach',
        'status': 'running',
      };
      final client = RecordingClient()..response = payload;
      final vm = StudioViewModel(
        repository: StudioRepository(
          client: client,
          metadataFactory: ({String? idempotencyKey}) =>
              const ApiRequestMetadata(correlationId: commandId),
        ),
        store: StudioDraftStore(),
        accountId: accountId,
        roomId: roomId,
        isAccountActive: () => true,
      )..setForeground(false);
      await vm.refresh();
      vm.enqueueExamples(['2401.00001v1', '2402.00002v1']);
      expect(vm.pendingExamples, ['2401.00001v1', '2402.00002v1']);
      await vm.edit('Buatkan format Problem Method Solution');
      await vm.send();
      expect(vm.pendingUserMessage, 'Buatkan format Problem Method Solution');
      expect(vm.draft, isEmpty);
      expect(vm.isAwaitingResponse, isTrue);
      vm.dispose();
    },
  );
}

/// Menunda respons transport untuk menguji pergantian akun saat request berjalan.
class DelayedClient extends RecordingClient {
  final pending = Completer<ApiResult<Object?>>();

  @override
  Future<ApiResult<T>> fetch<T>(ApiQuery<T> query) async {
    final result = await pending.future;
    return result.isSuccess
        ? ApiResult.success(result.value as T?)
        : ApiResult.failure(result.error!);
  }
}
