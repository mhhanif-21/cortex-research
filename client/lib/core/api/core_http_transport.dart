// Purpose: mendefinisikan kontrak HTTP bertipe yang bebas dari API platform.
// Model ini dipakai Core, Auth, serta adapter Android dan browser tanpa mengimpor dart:io.

import 'api_models.dart';

/// Membawa permintaan HTTP tanpa detail implementasi platform.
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

/// Membawa field dan byte file untuk unggahan multipart.
class CoreMultipartBody {
  const CoreMultipartBody({required this.fields, required this.file});

  final Map<String, String> fields;
  final ApiMultipartFile file;
}

/// Membawa status dan payload hasil HTTP yang telah didekode adapter.
class CoreHttpResponse {
  const CoreHttpResponse({required this.statusCode, this.body});

  final int statusCode;
  final Object? body;
}

/// Menetapkan operasi jaringan yang dapat dipenuhi adapter platform.
abstract interface class CoreHttpTransport {
  /// Menjalankan satu permintaan dan mengembalikan respons terstruktur.
  Future<CoreHttpResponse> execute(CoreHttpRequest request);
}

/// Menyamakan kegagalan jaringan agar klien Core tidak bergantung platform.
class CoreTransportException implements Exception {
  const CoreTransportException({this.isTimeout = false});

  final bool isTimeout;
}
