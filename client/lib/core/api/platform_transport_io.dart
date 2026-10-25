// Purpose: mengirim permintaan HTTP melalui HttpClient pada Android dan runtime Dart IO.
// Adapter ini mengubah kegagalan soket dan batas waktu menjadi galat transport lintas platform.

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'core_http_transport.dart';

/// Menjalankan HTTP melalui HttpClient pada Android dan platform IO.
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

  /// Mengirim JSON atau multipart dan menormalkan kegagalan jaringan.
  @override
  Future<CoreHttpResponse> execute(CoreHttpRequest request) async {
    try {
      final target = _baseUri.resolve(
        request.path.startsWith('/') ? request.path.substring(1) : request.path,
      );
      final outbound = await _client
          .openUrl(request.method, target)
          .timeout(_requestTimeout);
      outbound.followRedirects = false;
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
      return CoreHttpResponse(
        statusCode: inbound.statusCode,
        body: _decodeBody(text),
      );
    } on TimeoutException {
      throw const CoreTransportException(isTimeout: true);
    } on SocketException {
      throw const CoreTransportException();
    } on HttpException {
      throw const CoreTransportException();
    }
  }

  /// Menulis field serta byte file dengan boundary multipart yang valid.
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

  /// Menghapus karakter yang dapat merusak header bagian multipart.
  String _safePartName(String value) =>
      value.replaceAll(RegExp(r'[\r\n"\\/]'), '_');

  /// Mengubah JSON respons menjadi objek atau null untuk badan kosong.
  Object? _decodeBody(String text) {
    if (text.trim().isEmpty) return null;
    try {
      return jsonDecode(text);
    } on FormatException {
      return null;
    }
  }
}
