// Fake Core API client untuk pengujian; tidak dikompilasi ke paket produksi.
// Boundary: mencatat metadata permintaan tetapi tidak pernah memanggil provider.

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/api/core_api_client.dart';

class RecordedRequest {
  const RecordedRequest({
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

class FakeCoreApiClient implements CoreApiClient {
  final List<RecordedRequest> requests = <RecordedRequest>[];
  final Map<String, ApiResult<Object?>> responses =
      <String, ApiResult<Object?>>{};

  void respondWith<T>(String path, ApiResult<T> result) {
    responses[path] = result as ApiResult<Object?>;
  }

  @override
  Future<ApiResult<T>> fetch<T>(ApiQuery<T> query) async {
    requests.add(
      RecordedRequest(
        method: 'GET',
        path: query.path,
        headers: query.metadata.toHeaders(),
      ),
    );
    return _response<T>(query.path);
  }

  @override
  Future<ApiResult<T>> send<T>(ApiCommand<T> command) async {
    requests.add(
      RecordedRequest(
        method: command.method,
        path: command.path,
        headers: command.metadata.toHeaders(),
        body: command.body,
      ),
    );
    return _response<T>(command.path);
  }

  ApiResult<T> _response<T>(String path) {
    final response = responses[path];
    if (response == null) {
      return ApiResult<T>.success(null);
    }
    return response as ApiResult<T>;
  }
}
