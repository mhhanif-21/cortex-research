// Purpose: menyediakan transport Android produksi untuk Core API bertipe.
// Hanya metadata permintaan dan badan JSON yang melintasi lapisan ini; badan respons mentah dan detail soket tidak pernah mencapai kode presentasi.

import 'api_models.dart';
import 'core_api_client.dart';
import 'core_http_transport.dart';
export 'core_http_transport.dart';
export 'platform_transport_export_stub.dart'
    if (dart.library.io) 'platform_transport_io.dart'
    if (dart.library.html) 'platform_transport_web.dart';

/// Generic JSON Core client. Feature adapters must request a concrete JSON
/// shape and decode it before exposing it to a screen.
class HttpCoreApiClient implements CoreApiClient, MultipartCoreApiClient {
  HttpCoreApiClient({required CoreHttpTransport transport})
    : _transport = transport;

  final CoreHttpTransport _transport;

  @override
  Future<ApiResult<T>> fetch<T>(ApiQuery<T> query) => _execute<T>(
    CoreHttpRequest(
      method: 'GET',
      path: query.path,
      headers: query.metadata.toHeaders(),
    ),
  );

  @override
  Future<ApiResult<T>> send<T>(ApiCommand<T> command) => _execute<T>(
    CoreHttpRequest(
      method: command.method,
      path: command.path,
      headers: command.metadata.toHeaders(),
      body: command.body,
    ),
  );

  @override
  Future<ApiResult<T>> sendMultipart<T>(ApiMultipartCommand<T> command) =>
      _execute<T>(
        CoreHttpRequest(
          method: command.method,
          path: command.path,
          headers: command.metadata.toHeaders(),
          body: CoreMultipartBody(fields: command.fields, file: command.file),
        ),
      );

  Future<ApiResult<T>> _execute<T>(CoreHttpRequest request) async {
    try {
      final response = await _transport.execute(request);
      if (response.statusCode < 200 || response.statusCode >= 300) {
        return ApiResult<T>.failure(
          ApiError.fromStatusCode(
            response.statusCode,
            serverMessage:
                (response.statusCode == 400 || response.statusCode == 422)
                ? _extractServerMessage(response.body)
                : null,
          ),
        );
      }
      return ApiResult<T>.success(response.body as T?);
    } on CoreTransportException {
      return ApiResult<T>.failure(ApiError.fromStatusCode(503));
    } on Object {
      return ApiResult<T>.failure(ApiError.fromStatusCode(500));
    }
  }

  static String? _extractServerMessage(Object? body) {
    if (body is Map) {
      final error = body['error'];
      if (error is Map) {
        final details = error['details'];
        if (details is Map) {
          final errors = details['errors'];
          if (errors is List && errors.isNotEmpty && errors.first is Map) {
            final firstMsg = errors.first['msg'];
            if (firstMsg is String && firstMsg.trim().isNotEmpty) {
              return firstMsg.trim();
            }
          }
        }
        final msg = error['message'];
        if (msg is String && msg.trim().isNotEmpty) {
          return msg.trim();
        }
      }
      final msg = body['message'] ?? body['detail'];
      if (msg is String && msg.trim().isNotEmpty) {
        return msg.trim();
      }
    }
    return null;
  }
}
