// Purpose: mengirim request melalui klien HTTP yang dapat dipasok adapter browser.
// Implementasi ini memakai API package:http agar kontraknya dapat diuji tanpa browser.

import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:http_parser/http_parser.dart';

import 'core_http_transport.dart';

/// Menjalankan HTTP browser melalui klien package:http yang diinjeksi.
class BrowserCoreHttpTransport implements CoreHttpTransport {
  BrowserCoreHttpTransport({
    required Uri baseUri,
    required http.Client client,
    this.requestTimeout = const Duration(seconds: 30),
  }) : _baseUri = baseUri,
       _client = client;

  final Uri _baseUri;
  final http.Client _client;
  final Duration requestTimeout;

  /// Mengirim JSON atau multipart dan membatasi waktu tunggu permintaan.
  @override
  Future<CoreHttpResponse> execute(CoreHttpRequest request) async {
    try {
      final target = _baseUri.resolve(
        request.path.startsWith('/') ? request.path.substring(1) : request.path,
      );
      final outbound = _buildRequest(request, target);
      final inbound = await _client.send(outbound).timeout(requestTimeout);
      final text = await inbound.stream.bytesToString().timeout(requestTimeout);
      return CoreHttpResponse(
        statusCode: inbound.statusCode,
        body: _decodeBody(text),
      );
    } on TimeoutException {
      throw const CoreTransportException(isTimeout: true);
    } on Object {
      throw const CoreTransportException();
    }
  }

  /// Membentuk request JSON atau multipart berdasarkan tipe badan transport.
  http.BaseRequest _buildRequest(CoreHttpRequest request, Uri target) {
    if (request.body case CoreMultipartBody multipart) {
      final outbound = http.MultipartRequest(request.method, target)
        ..headers.addAll(request.headers)
        ..fields.addAll(multipart.fields)
        ..files.add(
          http.MultipartFile.fromBytes(
            multipart.file.fieldName,
            multipart.file.bytes,
            filename: multipart.file.fileName,
            contentType: MediaType.parse(multipart.file.contentType),
          ),
        );
      outbound.headers.removeWhere(
        (name, _) => name.toLowerCase() == 'content-type',
      );
      return outbound;
    }

    final outbound = http.Request(request.method, target)
      ..headers.addAll(request.headers);
    if (request.body != null) {
      outbound.headers.putIfAbsent('Content-Type', () => 'application/json');
      outbound.body = jsonEncode(request.body);
    }
    return outbound;
  }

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
