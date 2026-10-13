// Purpose: mendefinisikan mutasi triase sisi klien deterministik dan state outbox lokal.
// MVP ini hanya memodelkan penahapan lokal; rekonsiliasi server di luar lingkup T04.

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
