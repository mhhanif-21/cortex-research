/// Repository Studio memakai transport autentikasi bersama tanpa menyimpan bearer.
library;

import '../../core/api/api_models.dart';
import '../../core/api/core_api_client.dart';
import '../../core/api/json_codec.dart';
import '../../core/api/request_ids.dart';
import '../report_formats/report_format_catalog.dart';
import '../report_formats/report_format_reference.dart';
import 'studio_models.dart';

typedef StudioMetadataFactory =
    ApiRequestMetadata Function({String? idempotencyKey});

/// Menyediakan command asinkron dan pembacaan metadata sebagai operasi berbeda.
class StudioRepository {
  /// Mengikat client akun aktif dengan metadata yang dibuat pada setiap request.
  const StudioRepository({
    required CoreApiClient client,
    required StudioMetadataFactory metadataFactory,
  }) : _client = client,
       _metadata = metadataFactory;

  final CoreApiClient _client;
  final StudioMetadataFactory _metadata;

  /// Menghapus contoh aktif dengan versi room tanpa menyentuh aset riwayat.
  Future<ApiResult<StudioRoom>> removeExample(
    String roomId,
    String reference,
    int version,
  ) async {
    if (!isUuidValue(roomId) || version < 1) return _invalid();
    return _decode(
      await _client.send<Object?>(
        ApiCommand(
          path:
              '/v1/format-studio/rooms/$roomId/examples/${Uri.encodeComponent(reference)}?expected_version=$version',
          method: 'DELETE',
          metadata: _metadata(),
        ),
      ),
      (value) => StudioRoom.fromJson(requireJsonObject(value)),
    );
  }

  /// Menyimpan nama melalui mutasi metadata deterministik tanpa command model.
  Future<ApiResult<StudioRoom>> rename(
    String roomId,
    String name,
    int version,
  ) async {
    if (!isUuidValue(roomId) ||
        version < 1 ||
        name.trim().isEmpty ||
        name.trim().length > 100) {
      return _invalid();
    }
    return _decode(
      await _client.send<Object?>(
        ApiCommand(
          path: '/v1/format-studio/rooms/$roomId/name',
          method: 'PUT',
          metadata: _metadata(),
          body: {'expected_version': version, 'name': name.trim()},
        ),
      ),
      (value) => StudioRoom.fromJson(requireJsonObject(value)),
    );
  }

  /// Memuat satu halaman draft tanpa mengarang jumlah total server.
  Future<ApiResult<List<Map<String, Object?>>>> rooms({int offset = 0}) async {
    if (offset < 0 || offset > 10000) return _invalid();
    final result = await _client.fetch<Object?>(
      ApiQuery(
        path: '/v1/format-studio/rooms?limit=30&offset=$offset',
        metadata: _metadata(),
      ),
    );
    return _decode(result, (value) {
      final items = requireJsonObject(value)['items'];
      if (items is! List) throw const FormatException('Invalid rooms page');
      return List<Map<String, Object?>>.unmodifiable(
        items.map((item) {
          final room = requireJsonObject(item);
          requireJsonUuid(room, 'id');
          return Map<String, Object?>.unmodifiable(room);
        }),
      );
    });
  }

  /// Membaca revisi immutable ketika pengguna memeriksa aturan format lama.
  Future<ApiResult<Map<String, Object?>>> revision(
    String formatId,
    int revision,
  ) async {
    if (!isUuidValue(formatId) || revision < 1) return _invalid();
    return _decode(
      await _client.fetch<Object?>(
        ApiQuery(
          path: '/v1/report-formats/$formatId/revisions/$revision',
          metadata: _metadata(),
        ),
      ),
      requireJsonObject,
    );
  }

  /// Mengarsipkan format melalui server agar laporan lama tetap tersedia.
  Future<ApiResult<void>> archive(String formatId) async {
    if (!isUuidValue(formatId)) return _invalid();
    final result = await _client.send<Object?>(
      ApiCommand(
        path: '/v1/report-formats/$formatId',
        method: 'DELETE',
        metadata: _metadata(),
      ),
    );
    return result.isSuccess
        ? ApiResult.success(null)
        : ApiResult.failure(result.error!);
  }

  /// Memuat katalog nyata dan mempertahankan identitas custom yang berbeda.
  Future<ApiResult<List<ReportFormatOption>>> catalog() async {
    final result = await _client.fetch<Object?>(
      ApiQuery(path: '/v1/report-formats', metadata: _metadata()),
    );
    return _decode(result, decodeReportFormatCatalog);
  }

  /// Membuat draft memakai identitas intent yang sama saat respons tidak pasti.
  Future<ApiResult<StudioRoom>> create(String requestId) async {
    if (!isUuidValue(requestId)) return _invalid();
    final result = await _client.send<Object?>(
      ApiCommand(
        path: '/v1/format-studio/rooms',
        metadata: _metadata(idempotencyKey: requestId),
        body: {'request_id': requestId},
      ),
    );
    return _decode(
      result,
      (value) => StudioRoom.fromJson(requireJsonObject(value)),
    );
  }

  /// Memuat snapshot ringkas untuk polling dan pemulihan setelah app ditutup.
  Future<ApiResult<StudioRoom>> room(String roomId) async {
    if (!isUuidValue(roomId)) return _invalid();
    final result = await _client.fetch<Object?>(
      ApiQuery(
        path: '/v1/format-studio/rooms/$roomId?include_documents=false',
        metadata: _metadata(),
      ),
    );
    return _decode(
      result,
      (value) => StudioRoom.fromJson(requireJsonObject(value)),
    );
  }

  /// Mengambil status command tanpa menyimpulkan sukses dari HTTP 202.
  Future<ApiResult<StudioCommand>> command(String commandId) async {
    if (!isUuidValue(commandId)) return _invalid();
    final result = await _client.fetch<Object?>(
      ApiQuery(
        path: '/v1/format-studio/commands/$commandId',
        metadata: _metadata(),
      ),
    );
    return _decode(
      result,
      (value) => StudioCommand.fromJson(requireJsonObject(value)),
    );
  }

  /// Mengambil hanya dokumen preview yang sedang dibuka pengguna.
  Future<ApiResult<Map<String, Object?>>> preview(
    String roomId,
    String runId,
  ) async {
    if (!isUuidValue(roomId) || !isUuidValue(runId)) return _invalid();
    final result = await _client.fetch<Object?>(
      ApiQuery(
        path: '/v1/format-studio/rooms/$roomId/previews/$runId',
        metadata: _metadata(),
      ),
    );
    return _decode(
      result,
      (value) => requireJsonObject(requireJsonObject(value)['document']),
    );
  }

  /// Mengirim intent berversi dengan request ID milik caller untuk replay aman.
  Future<ApiResult<StudioCommand>> submit({
    required String roomId,
    required String requestId,
    required int expectedVersion,
    required String action,
    Map<String, Object?> payload = const {},
  }) async {
    if (!isUuidValue(roomId) ||
        !isUuidValue(requestId) ||
        expectedVersion < 1 ||
        !const {
          'messages',
          'examples',
          'continue',
          'summary',
          'publish',
        }.contains(action) ||
        payload.containsKey('request_id') ||
        payload.containsKey('expected_version')) {
      return _invalid();
    }
    final result = await _client.send<Object?>(
      ApiCommand(
        path: '/v1/format-studio/rooms/$roomId/$action',
        metadata: _metadata(idempotencyKey: requestId),
        body: {
          ...payload,
          'request_id': requestId,
          'expected_version': expectedVersion,
        },
      ),
    );
    return _decode(
      result,
      (value) => StudioCommand.fromJson(requireJsonObject(value)),
    );
  }

  /// Meneruskan galat transport utuh dan menolak payload yang tidak dapat didekode.
  ApiResult<T> _decode<T>(
    ApiResult<Object?> result,
    T Function(Object?) decode,
  ) {
    if (!result.isSuccess) return ApiResult.failure(result.error!);
    try {
      return ApiResult.success(decode(result.value));
    } on FormatException {
      return ApiResult.failure(ApiError.fromStatusCode(500));
    }
  }

  /// Menghasilkan galat input lokal tanpa mengirim request dengan ID cacat.
  ApiResult<T> _invalid<T>() => ApiResult.failure(ApiError.fromStatusCode(422));
}
