/// Memverifikasi kontrak HTTP Studio tanpa menganggap penerimaan sebagai selesai.
library;

import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/api/core_api_client.dart';
import 'package:cortex_research_client/features/format_studio/studio_repository.dart';

const roomId = '19a0059d-7429-404f-8b0f-96e015f10e92';
const commandId = 'f2cef60a-c868-4256-bad6-ef2547abc896';

/// Menyediakan respons batas transport serta mencatat request aktual repository.
class RecordingClient implements CoreApiClient {
  Object? response;
  ApiError? error;
  final queries = <ApiQuery<Object?>>[];
  final commands = <ApiCommand<Object?>>[];

  @override
  Future<ApiResult<T>> fetch<T>(ApiQuery<T> query) async {
    queries.add(query as ApiQuery<Object?>);
    return error == null
        ? ApiResult.success(response as T?)
        : ApiResult.failure(error!);
  }

  @override
  Future<ApiResult<T>> send<T>(ApiCommand<T> command) async {
    commands.add(command as ApiCommand<Object?>);
    return error == null
        ? ApiResult.success(response as T?)
        : ApiResult.failure(error!);
  }
}

void main() {
  late RecordingClient client;
  late StudioRepository repository;
  var token = 'first';
  setUp(() {
    token = 'first';
    client = RecordingClient();
    repository = StudioRepository(
      client: client,
      metadataFactory: ({String? idempotencyKey}) => ApiRequestMetadata(
        correlationId: commandId,
        accessToken: token,
        idempotencyKey: idempotencyKey,
      ),
    );
  });
  test(
    'accepted command remains active and replay preserves intent and current auth',
    () async {
      client.response = {
        'id': commandId,
        'room_id': roomId,
        'kind': 'chat',
        'status': 'queued',
      };
      Future<void> submit() async {
        final result = await repository.submit(
          roomId: roomId,
          requestId: commandId,
          expectedVersion: 3,
          action: 'messages',
          payload: {'text': 'Try this format'},
        );
        expect(result.value!.isActive, isTrue);
      }

      await submit();
      token = 'refreshed';
      await submit();
      expect(client.commands.first.body, client.commands.last.body);
      expect(client.commands.last.metadata.accessToken, 'refreshed');
      expect(client.commands.last.metadata.idempotencyKey, commandId);
    },
  );
  for (final status in [409, 422, 503]) {
    test(
      'preserves typed failure $status instead of manufacturing room data',
      () async {
        client.error = ApiError.fromStatusCode(status);
        final result = await repository.room(roomId);
        expect(result.error, same(client.error));
        expect(result.value, isNull);
      },
    );
  }
  test(
    'compact room retains active command and nullable historical timestamps',
    () async {
      client.response = {
        'id': roomId,
        'version': 3,
        'spec_version': 0,
        'state': 'drafting',
        'messages': [
          {'id': commandId, 'role': 'user', 'text': 'Make a brief'},
        ],
        'example_details': [],
        'runs': [],
        'preview_run_ids': [],
        'capabilities': {'can_message': false},
        'active_command': {
          'id': commandId,
          'room_id': roomId,
          'kind': 'chat',
          'status': 'running',
        },
      };
      final result = await repository.room(roomId);
      expect(result.value!.activeCommand!.isActive, isTrue);
      expect(result.value!.messages.single.createdAt, isNull);
      expect(client.queries.single.path, contains('include_documents=false'));
    },
  );
  test(
    'decodes artifact metadata, specification snapshot and space getters',
    () async {
      client.response = {
        'id': roomId,
        'version': 4,
        'spec_version': 2,
        'state': 'drafting',
        'messages': [
          {
            'id': commandId,
            'role': 'assistant',
            'text': 'Format draft updated',
            'intent': 'revise',
            'artifact_type': 'format_draft',
            'specification_snapshot': {
              'name': 'Custom Research',
              'instructions': 'Write thoroughly',
              'sections': [],
              'length_rules': [],
            },
            'updated_sections': ['sec1', 'sec2'],
            'spec_version': 2,
          },
          {
            'id': '8f6c31be-497b-4024-81ae-2ca1a6781fbc',
            'role': 'assistant',
            'text': 'Example report ready',
            'intent': 'preview',
            'artifact_type': 'example_report',
            'run_id': '45c60205-d142-4dc9-983c-f44bc7b172a5',
            'status': 'ready',
            'spec_version': 2,
          },
        ],
        'example_details': [],
        'runs': [],
        'preview_run_ids': [],
        'capabilities': {'can_message': true},
      };
      final result = await repository.room(roomId);
      final messages = result.value!.messages;
      expect(messages.first.hasFormatSpace, isTrue);
      expect(messages.first.hasExampleSpace, isFalse);
      expect(messages.first.updatedSections, ['sec1', 'sec2']);
      expect(messages.first.specificationSnapshot!['name'], 'Custom Research');

      expect(messages.last.hasFormatSpace, isFalse);
      expect(messages.last.hasExampleSpace, isTrue);
      expect(messages.last.runId, '45c60205-d142-4dc9-983c-f44bc7b172a5');
    },
  );
  test('invalid IDs and envelope overrides never reach transport', () async {
    expect((await repository.room('bad')).isSuccess, isFalse);
    expect(
      (await repository.submit(
        roomId: roomId,
        requestId: commandId,
        expectedVersion: 1,
        action: 'messages',
        payload: {'request_id': 'override'},
      )).isSuccess,
      isFalse,
    );
    expect(client.commands, isEmpty);
    expect(client.queries, isEmpty);
  });
  test('malformed server data returns a failure', () async {
    client.response = {'id': roomId};
    expect((await repository.room(roomId)).isSuccess, isFalse);
  });
}
