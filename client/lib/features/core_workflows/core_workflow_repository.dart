// Purpose: map authenticated Core workflow endpoints to presentation-safe data.
// Boundary: all tenant and user scope is derived by Core from the access token;
// no client request contains tenant IDs, credentials, or provider payloads.

import 'dart:convert';

import '../../core/api/api_models.dart';
import '../../core/api/core_api_client.dart';
import '../../core/api/request_ids.dart';
import '../notifications/notification_models.dart';
part 'core_workflow_repository_part.dart';

typedef WorkflowMetadataFactory = ApiRequestMetadata Function({
  String? idempotencyKey,
});

enum CoreWorkflowState { ready, empty, offline, failure, unauthorized, validation, conflict }

class CoreWorkflowResult<T> {
  const CoreWorkflowResult._({required this.state, this.value, this.message = ''});

  final CoreWorkflowState state;
  final T? value;
  final String message;

  bool get isReady => state == CoreWorkflowState.ready;

  factory CoreWorkflowResult.ready(T value) =>
      CoreWorkflowResult<T>._(state: CoreWorkflowState.ready, value: value);

  factory CoreWorkflowResult.empty() => CoreWorkflowResult<T>._(
    state: CoreWorkflowState.empty,
  );

  factory CoreWorkflowResult.failure(ApiError? error) => CoreWorkflowResult<T>._(
    state: _stateForError(error),
    message: error?.message ?? 'Layanan Core belum tersedia.',
  );
}

class WorkflowPaper {
  const WorkflowPaper({
    required this.id,
    required this.title,
    required this.authors,
    required this.abstractText,
    required this.sourceUrl,
    required this.status,
    required this.version,
    required this.updatedAt,
  });

  final String id;
  final List<String> authors;
  final String title;
  final String abstractText;
  final String sourceUrl;
  final String status;
  final int version;
  final DateTime updatedAt;
}

class WorkflowTriageResult {
  const WorkflowTriageResult({
    required this.paperId,
    required this.action,
    required this.version,
    this.undoToken,
  });

  final String paperId;
  final String action;
  final int version;
  final String? undoToken;
}

class ManualArxivOutcome {
  const ManualArxivOutcome({
    required this.outcome,
    required this.paperId,
    this.jobId,
    this.reportId,
  });

  final String outcome;
  final String? paperId;
  final String? jobId;
  final String? reportId;
}

class ManualArxivPreview {
  const ManualArxivPreview({
    required this.identifier,
    required this.revision,
    required this.title,
    required this.authors,
    required this.abstractEn,
    required this.publishedAt,
    required this.withdrawn,
    required this.hasHtmlSource,
    required this.existingStatus,
    this.sourceMode,
    this.reportId,
    this.paperId,
    this.jobId,
    this.message,
  });

  final String identifier;
  final String revision;
  final String title;
  final List<String> authors;
  final String abstractEn;
  final DateTime publishedAt;
  final bool withdrawn;
  final bool hasHtmlSource;
  final String existingStatus;
  final String? sourceMode;
  final String? reportId;
  final String? paperId;
  final String? jobId;
  final String? message;
}

class AuditRecord {
  const AuditRecord({
    required this.id,
    required this.eventType,
    required this.createdAt,
    this.reason,
    this.entityId,
  });

  final String id;
  final String eventType;
  final DateTime createdAt;
  final String? reason;
  final String? entityId;
}

CoreWorkflowState _stateForError(ApiError? error) =>
    CoreWorkflowRepository._stateForError(error);
