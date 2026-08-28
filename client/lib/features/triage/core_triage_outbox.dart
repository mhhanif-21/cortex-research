// Purpose: stage triage locally and submit the mutation to the authenticated
// Core command endpoint when the undo window releases it.
// Boundary: this is a small production bridge for T03. Durable encrypted
// outbox replay and conflict UI remain the S7 synchronization boundary.

import '../../core/api/api_models.dart';
import '../../core/api/core_api_client.dart';
import 'triage_models.dart';

typedef TriageRequestMetadataFactory =
    ApiRequestMetadata Function({String? idempotencyKey});

class TriageSyncFailure implements Exception {
  const TriageSyncFailure(this.message);

  final String message;

  @override
  String toString() => message;
}

class CoreTriageOutbox implements TriageOutbox {
  CoreTriageOutbox({
    required CoreApiClient client,
    required TriageRequestMetadataFactory metadataFactory,
  }) : _client = client,
       _metadataFactory = metadataFactory;

  final CoreApiClient _client;
  final TriageRequestMetadataFactory _metadataFactory;
  final Map<String, TriageMutation> _mutations = <String, TriageMutation>{};

  Iterable<TriageMutation> get pendingMutations => _mutations.values.where(
    (mutation) => mutation.status == TriageMutationStatus.staged,
  );

  @override
  Future<void> stage(TriageMutation mutation) async {
    _mutations[mutation.id] = mutation;
  }

  @override
  Future<void> release(String mutationId) async {
    final mutation = _mutations[mutationId];
    if (mutation == null || mutation.status != TriageMutationStatus.staged) {
      return;
    }
    final metadata = _metadataFactory(
      idempotencyKey: mutation.id,
    ).copyWith(idempotencyHeaderName: 'Idempotency-Key');
    final result = await _client.send<Object?>(
      ApiCommand<Object?>(
        path: '/v1/papers/${mutation.paperId}/triage',
        metadata: metadata,
        body: <String, Object?>{
          'action': mutation.action.name,
          'interest_score': mutation.interestScore,
          'score_source': mutation.scoreSource,
          'client_mutation_id': mutation.id,
          'base_version': mutation.baseVersion,
        },
      ),
    );
    if (!result.isSuccess) {
      throw TriageSyncFailure(
        result.error?.message ?? 'Aksi triase belum tersinkronisasi.',
      );
    }
    _mutations[mutationId] = mutation.copyWith(
      status: TriageMutationStatus.pendingSync,
    );
  }

  @override
  Future<void> cancel(String mutationId) async {
    final mutation = _mutations[mutationId];
    if (mutation == null || mutation.status != TriageMutationStatus.staged) {
      return;
    }
    _mutations[mutationId] = mutation.copyWith(
      status: TriageMutationStatus.cancelled,
    );
  }
}
