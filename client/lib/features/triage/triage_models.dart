// Purpose: define deterministic client-side triage mutations and local outbox state.
// Boundary: this MVP models local staging only; server reconciliation is out of scope for T04.

import '../today/today_models.dart';

enum TriageAction { accept, reject, defer }

enum TriageMutationStatus { staged, pendingSync, cancelled }

class TriageMutation {
  const TriageMutation({
    required this.id,
    required this.paperId,
    required this.action,
    required this.baseVersion,
    required this.status,
    this.interestScore,
    this.scoreSource,
  });

  final String id;
  final String paperId;
  final TriageAction action;
  final int baseVersion;
  final int? interestScore;
  final String? scoreSource;
  final TriageMutationStatus status;

  TriageMutation copyWith({TriageMutationStatus? status}) {
    return TriageMutation(
      id: id,
      paperId: paperId,
      action: action,
      baseVersion: baseVersion,
      interestScore: interestScore,
      scoreSource: scoreSource,
      status: status ?? this.status,
    );
  }
}

abstract interface class TriageOutbox {
  Future<void> stage(TriageMutation mutation);

  Future<void> release(String mutationId);

  Future<void> cancel(String mutationId);
}

/// Deterministic local outbox used by the mobile MVP and widget tests.
class FakeTriageOutbox implements TriageOutbox {
  final Map<String, TriageMutation> _mutations = <String, TriageMutation>{};

  List<TriageMutation> get stagedMutations => _mutations.values
      .where((mutation) => mutation.status == TriageMutationStatus.staged)
      .toList(growable: false);

  List<TriageMutation> get pendingSyncMutations => _mutations.values
      .where((mutation) => mutation.status == TriageMutationStatus.pendingSync)
      .toList(growable: false);

  List<TriageMutation> get cancelledMutations => _mutations.values
      .where((mutation) => mutation.status == TriageMutationStatus.cancelled)
      .toList(growable: false);

  @override
  Future<void> stage(TriageMutation mutation) async {
    _mutations[mutation.id] = mutation;
  }

  @override
  Future<void> release(String mutationId) async {
    final mutation = _mutations[mutationId];
    if (mutation == null || mutation.status != TriageMutationStatus.staged)
      return;
    _mutations[mutationId] = mutation.copyWith(
      status: TriageMutationStatus.pendingSync,
    );
  }

  @override
  Future<void> cancel(String mutationId) async {
    final mutation = _mutations[mutationId];
    if (mutation == null || mutation.status != TriageMutationStatus.staged)
      return;
    _mutations[mutationId] = mutation.copyWith(
      status: TriageMutationStatus.cancelled,
    );
  }
}

class TriagePolicy {
  const TriagePolicy({
    this.undoWindow = const Duration(seconds: 5),
    this.acceptQuotaAvailable = true,
  });

  final Duration undoWindow;
  final bool acceptQuotaAvailable;
}

class TriageViewState {
  const TriageViewState({
    required this.paper,
    required this.isOffline,
    this.statusMessage = 'Siap ditriase.',
    this.validationError,
    this.pendingMutationId,
    this.showUndo = false,
    this.isBusy = false,
  });

  final DailyPaper paper;
  final bool isOffline;
  final String statusMessage;
  final String? validationError;
  final String? pendingMutationId;
  final bool showUndo;
  final bool isBusy;

  TriageViewState copyWith({
    DailyPaper? paper,
    String? statusMessage,
    String? validationError,
    bool clearValidationError = false,
    String? pendingMutationId,
    bool clearPendingMutation = false,
    bool? showUndo,
    bool? isBusy,
  }) {
    return TriageViewState(
      paper: paper ?? this.paper,
      isOffline: isOffline,
      statusMessage: statusMessage ?? this.statusMessage,
      validationError: clearValidationError
          ? null
          : (validationError ?? this.validationError),
      pendingMutationId: clearPendingMutation
          ? null
          : (pendingMutationId ?? this.pendingMutationId),
      showUndo: showUndo ?? this.showUndo,
      isBusy: isBusy ?? this.isBusy,
    );
  }
}
