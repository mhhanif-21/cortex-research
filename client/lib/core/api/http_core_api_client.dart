// Purpose: menyediakan transport Android produksi untuk Core API bertipe.
// Hanya metadata permintaan dan badan JSON yang melintasi lapisan ini; badan respons mentah dan detail soket tidak pernah mencapai kode presentasi.

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'api_models.dart';
import 'core_api_client.dart';

class CoreHttpRequest {
  const CoreHttpRequest({
    required this.method,
    required this.path,
    required this.headers,
    this.body,
  });

  final String method;
  final String path;
  final Map<String, String> headers;
  final Object? body;
}

/// Transport-only multipart envelope. Feature code supplies the typed command
/// and never handles socket boundaries or access-token headers.
class CoreMultipartBody {
  const CoreMultipartBody({required this.fields, required this.file});

  final Map<String, String> fields;
  final ApiMultipartFile file;
}

class CoreHttpResponse {
  const CoreHttpResponse({required this.statusCode, this.body});

  final int statusCode;
  final Object? body;
}

abstract interface class CoreHttpTransport {
  Future<CoreHttpResponse> execute(CoreHttpRequest request);
}

/// Android/desktop transport. The app injects the authenticated metadata; this
/// class does not own access tokens or persist secrets.
class IoCoreHttpTransport implements CoreHttpTransport {
  IoCoreHttpTransport({
    required Uri baseUri,
    HttpClient? client,
    Duration connectionTimeout = const Duration(seconds: 15),
    Duration requestTimeout = const Duration(seconds: 30),
  }) : _baseUri = baseUri,
       _client = (client ?? HttpClient())
         ..connectionTimeout = connectionTimeout,
       _requestTimeout = requestTimeout;

  final Uri _baseUri;
  final HttpClient _client;
  final Duration _requestTimeout;

  @override
  Future<CoreHttpResponse> execute(CoreHttpRequest request) async {
    final target = _baseUri.resolve(
      request.path.startsWith('/') ? request.path.substring(1) : request.path,
    );
    final outbound = await _client
        .openUrl(request.method, target)
        .timeout(_requestTimeout);
    request.headers.forEach(outbound.headers.set);
    if (request.body case CoreMultipartBody multipart) {
      await _writeMultipart(outbound, multipart);
    } else if (request.body != null) {
      outbound.headers.contentType = ContentType.json;
      outbound.write(jsonEncode(request.body));
    }
    final inbound = await outbound.close().timeout(_requestTimeout);
    final text = await utf8.decoder
        .bind(inbound)
        .join()
        .timeout(_requestTimeout);
    Object? decoded;
    if (text.trim().isNotEmpty) {
      try {
        decoded = jsonDecode(text);
      } on FormatException {
        // A successful 204 response has no payload. Any malformed successful
        // response is rejected by the feature adapter's typed decoder.
        decoded = null;
      }
    }
    return CoreHttpResponse(statusCode: inbound.statusCode, body: decoded);
  }

  Future<void> _writeMultipart(
    HttpClientRequest outbound,
    CoreMultipartBody body,
  ) async {
    final boundary = 'cortex-${DateTime.now().microsecondsSinceEpoch}';
    outbound.headers.contentType = ContentType(
      'multipart',
      'form-data',
      parameters: <String, String>{'boundary': boundary},
    );
    void writeText(String value) => outbound.add(utf8.encode(value));
    for (final entry in body.fields.entries) {
      writeText('--$boundary\r\n');
      writeText(
        'Content-Disposition: form-data; name="${_safePartName(entry.key)}"\r\n\r\n',
      );
      writeText(entry.value);
      writeText('\r\n');
    }
    final file = body.file;
    writeText('--$boundary\r\n');
    writeText(
      'Content-Disposition: form-data; name="${_safePartName(file.fieldName)}"; '
      'filename="${_safePartName(file.fileName)}"\r\n',
    );
    writeText('Content-Type: ${file.contentType}\r\n\r\n');
    outbound.add(file.bytes);
    writeText('\r\n--$boundary--\r\n');
  }

  String _safePartName(String value) =>
      value.replaceAll(RegExp(r'[\r\n"\\/]'), '_');
}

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
    } on SocketException {
      return ApiResult<T>.failure(ApiError.fromStatusCode(503));
    } on TimeoutException {
      return ApiResult<T>.failure(ApiError.fromStatusCode(503));
    } on HttpException {
      return ApiResult<T>.failure(ApiError.fromStatusCode(503));
    } on FormatException {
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
