// Purpose: memetakan endpoint alur Core terautentikasi ke data aman presentasi.
// Seluruh cakupan tenant dan pengguna diturunkan Core dari token akses; tidak ada permintaan klien yang memuat ID tenant, kredensial, atau muatan penyedia.

import '../../core/api/api_models.dart';
import '../../core/api/core_api_client.dart';
import '../../core/api/json_codec.dart';
import '../../core/api/request_ids.dart';
import '../report_formats/report_format_reference.dart';
import '../../core/utils/account_calendar.dart';
import '../notifications/notification_models.dart';
import '../today/dashboard_models.dart';
part 'core_workflow_repository_part.dart';
part 'core_workflow_repository_notifications_part.dart';
part 'core_workflow_repository_summary_part.dart';

typedef WorkflowMetadataFactory =
    ApiRequestMetadata Function({String? idempotencyKey});

enum CoreWorkflowState {
  ready,
  empty,
  offline,
  failure,
  unauthorized,
  validation,
  conflict,
}

class CoreWorkflowResult<T> {
  const CoreWorkflowResult._({
    required this.state,
    this.value,
    this.message = '',
  });

  final CoreWorkflowState state;
  final T? value;
  final String message;

  bool get isReady => state == CoreWorkflowState.ready;

  factory CoreWorkflowResult.ready(T value) =>
      CoreWorkflowResult<T>._(state: CoreWorkflowState.ready, value: value);

  factory CoreWorkflowResult.empty() =>
      CoreWorkflowResult<T>._(state: CoreWorkflowState.empty);

  factory CoreWorkflowResult.failure(ApiError? error) =>
      CoreWorkflowResult<T>._(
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
    this.topic = '',
    this.category = '',
    this.translationStatus,
    this.decision = 'undecided',
    this.decisionActor = 'unknown',
  });

  final String id;
  final List<String> authors;
  final String title;
  final String abstractText;
  final String sourceUrl;
  final String status;
  final int version;
  final DateTime updatedAt;
  final String topic;
  final String category;
  final String? translationStatus;
  final String decision;
  final String decisionActor;
}

/// Hasil muat daftar harian beserta tanggal lokal yang berhasil dimuat.
class DailyListSnapshot {
  const DailyListSnapshot({
    required this.localDate,
    required this.papers,
    bool canSelect = false,
    this.expiresAt,
    this.finalizedBy,
    this.isFallback = false,
  }) : _canSelect = canSelect;

  final String localDate;
  final List<WorkflowPaper> papers;
  final bool _canSelect;
  final DateTime? expiresAt;
  final String? finalizedBy;
  final bool isFallback;

  /// Mempertahankan keputusan server serta menutup pilihan saat deadline persisten terlewati.
  bool get canSelect =>
      _canSelect &&
      finalizedBy == null &&
      (expiresAt == null || DateTime.now().toUtc().isBefore(expiresAt!));

  /// Menjelaskan alasan penutupan tanpa menyamakan finalisasi dan menunggu seleksi otomatis.
  String get selectionMessage {
    if (finalizedBy == 'user') {
      return 'Your paper selection has been submitted.';
    }
    if (finalizedBy == 'llm') {
      return 'Automatic selection is complete. See notifications for the results.';
    }
    if (expiresAt != null && !DateTime.now().toUtc().isBefore(expiresAt!)) {
      return 'The 24-hour selection window has ended. Automatic selection is pending.';
    }
    return 'Selection is unavailable. Refresh to check the latest status.';
  }
}

/// Ringkasan hasil generate batch laporan daftar harian.
class DailyGenerationOutcome {
  const DailyGenerationOutcome({
    required this.generatedCount,
    required this.skippedCount,
  });

  final int generatedCount;
  final int skippedCount;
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

class ManualArxivVersionOption {
  const ManualArxivVersionOption({
    required this.revision,
    required this.isResolved,
  });

  final String revision;
  final bool isResolved;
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
    this.abstractId,
    this.translationStatus,
    this.versionOptions = const <ManualArxivVersionOption>[],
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
  final String? abstractId;
  final String? translationStatus;
  final List<ManualArxivVersionOption> versionOptions;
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
