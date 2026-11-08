/// Snapshot publik Studio dengan payload generik hanya untuk aturan dan dokumen.
library;

import '../../core/api/json_codec.dart';

/// Command yang diterima server dan belum tentu selesai dijalankan worker.
class StudioCommand {
  /// Menyimpan identitas pekerjaan tanpa payload internal penyedia.
  const StudioCommand({
    required this.id,
    required this.roomId,
    required this.status,
    required this.kind,
    this.failureCode,
  });

  final String id;
  final String roomId;
  final String status;
  final String kind;
  final String? failureCode;

  /// Memastikan polling berhenti pada keberhasilan, kegagalan atau jeda.
  bool get isActive => status == 'queued' || status == 'running';

  /// Memvalidasi envelope command sebelum state UI diperbarui.
  factory StudioCommand.fromJson(Map<String, Object?> json) => StudioCommand(
    id: requireJsonUuid(json, 'id'),
    roomId: requireJsonUuid(json, 'room_id'),
    status: requireJsonString(json, 'status'),
    kind: requireJsonString(json, 'kind'),
    failureCode: requireJsonStringOrNull(json, 'failure_code'),
  );
}

/// Pesan teridentifikasi tanpa membuat waktu buatan untuk riwayat lama.
class StudioMessage {
  /// Mengikat isi percakapan pada ID yang stabil dari server.
  const StudioMessage({
    required this.id,
    required this.role,
    required this.text,
    this.intent,
    this.artifactType,
    this.specificationSnapshot,
    this.updatedSections = const <String>[],
    this.runId,
    this.status,
    this.specVersion,
    this.createdAt,
  });

  final String id;
  final String role;
  final String text;
  final String? intent;
  final String? artifactType;
  final Map<String, Object?>? specificationSnapshot;
  final List<String> updatedSections;
  final String? runId;
  final String? status;
  final int? specVersion;
  final DateTime? createdAt;

  /// Menandakan pesan memuat ruang draf format untuk ditampilkan atau dibuka.
  bool get hasFormatSpace =>
      artifactType == 'format_draft' && specificationSnapshot != null;

  /// Menandakan pesan memuat contoh laporan yang selesai dan dapat dibuka di pembaca.
  bool get hasExampleSpace =>
      artifactType == 'example_report' && runId != null && status == 'ready';

  /// Mendekode pesan dengan timestamp historis yang boleh tidak tersedia.
  factory StudioMessage.fromJson(Map<String, Object?> json) {
    final updatedSecs = json['updated_sections'];
    final sections = updatedSecs is List
        ? List<String>.unmodifiable(updatedSecs.whereType<String>())
        : const <String>[];
    final specSnapshot = json['specification_snapshot'];

    return StudioMessage(
      id: requireJsonUuid(json, 'id'),
      role: requireJsonString(json, 'role'),
      text: json['text'] is String
          ? json['text'] as String
          : throw const FormatException('Invalid message'),
      intent: requireJsonStringOrNull(json, 'intent'),
      artifactType: requireJsonStringOrNull(json, 'artifact_type'),
      specificationSnapshot: specSnapshot is Map
          ? Map<String, Object?>.unmodifiable(
              specSnapshot.cast<String, Object?>(),
            )
          : null,
      updatedSections: sections,
      runId: requireJsonStringOrNull(json, 'run_id'),
      status: requireJsonStringOrNull(json, 'status'),
      specVersion: json['spec_version'] is int
          ? json['spec_version'] as int
          : null,
      createdAt: json['created_at'] == null
          ? null
          : DateTime.parse(requireJsonString(json, 'created_at')),
    );
  }
}

/// Room ringkas yang memisahkan batch preview terkini dari seluruh riwayat run.
class StudioRoom {
  /// Menyimpan snapshot immutable untuk satu versi room terautentikasi.
  const StudioRoom({
    required this.id,
    required this.version,
    required this.specVersion,
    required this.state,
    required this.messages,
    required this.examples,
    required this.runs,
    required this.previewRunIds,
    required this.capabilities,
    this.activeCommand,
    this.specification,
    this.summary,
    this.published,
  });

  final String id;
  final int version;
  final int specVersion;
  final String state;
  final List<StudioMessage> messages;
  final List<Map<String, Object?>> examples;
  final List<Map<String, Object?>> runs;
  final List<String> previewRunIds;
  final Map<String, Object?> capabilities;
  final StudioCommand? activeCommand;
  final Map<String, Object?>? specification;
  final Map<String, Object?>? summary;
  final Map<String, Object?>? published;

  /// Memvalidasi versi serta daftar publik tanpa menerima checkpoint internal.
  factory StudioRoom.fromJson(Map<String, Object?> json) {
    final version = requireJsonInt(json, 'version');
    if (version < 1) throw const FormatException('Invalid room version');
    List<Map<String, Object?>> objects(String key) {
      final value = json[key];
      if (value is! List) throw FormatException('Expected list at $key');
      return List.unmodifiable(
        value.map(
          (item) => Map<String, Object?>.unmodifiable(requireJsonObject(item)),
        ),
      );
    }

    Map<String, Object?>? optional(String key) => json[key] == null
        ? null
        : Map.unmodifiable(requireJsonObject(json[key]));
    final ids = json['preview_run_ids'];
    if (ids is! List || ids.any((item) => item is! String)) {
      throw const FormatException('Invalid preview batch');
    }
    return StudioRoom(
      id: requireJsonUuid(json, 'id'),
      version: version,
      specVersion: requireJsonInt(json, 'spec_version'),
      state: requireJsonString(json, 'state'),
      messages: List.unmodifiable(
        objects('messages').map(StudioMessage.fromJson),
      ),
      examples: objects('example_details'),
      runs: objects('runs'),
      previewRunIds: List<String>.unmodifiable(ids),
      capabilities: Map.unmodifiable(requireJsonObject(json['capabilities'])),
      activeCommand: json['active_command'] == null
          ? null
          : StudioCommand.fromJson(requireJsonObject(json['active_command'])),
      specification: optional('specification'),
      summary: optional('summary'),
      published: optional('published'),
    );
  }
}
