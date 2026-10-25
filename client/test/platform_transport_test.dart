// Purpose: memverifikasi kontrak transport HTTP dan sesi autentikasi lintas platform.
// Cakupan meliputi JSON, multipart, timeout, refresh bearer, serta logout lokal.

import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/api/authenticated_core_api_client.dart';
import 'package:cortex_research_client/core/api/http_core_api_client.dart';
import 'package:cortex_research_client/core/auth/supabase_auth.dart';
import 'package:cortex_research_client/core/api/platform_transport_web.dart';
import 'package:cortex_research_client/core/auth/browser_auth_session_store.dart';

/// Menjalankan skenario batas transport dan autentikasi lintas platform.
void main() {
  test('browser session store retains page state and clears it', () async {
    final store = BrowserAuthSessionStore();
    final session = AuthSession(
      accessToken: 'browser-access',
      refreshToken: 'browser-refresh',
      expiresAtUtc: DateTime.now().toUtc().add(const Duration(hours: 1)),
    );

    await store.write(session);

    expect(await store.read(), same(session));
    await store.clear();
    expect(await store.read(), isNull);
  });

  test('JSON request preserves method, headers, and structured body', () async {
    final transport = _QueueTransport(<CoreHttpResponse>[
      const CoreHttpResponse(
        statusCode: 200,
        body: <String, Object?>{'ok': true},
      ),
    ]);
    final client = HttpCoreApiClient(transport: transport);

    final result = await client.send<Object?>(
      const ApiCommand<Object?>(
        path: '/v1/settings',
        metadata: ApiRequestMetadata(
          accessToken: 'session-token',
          correlationId: 'transport-json',
        ),
        body: <String, Object?>{'theme': 'dark'},
      ),
    );

    expect(result.value, <String, Object?>{'ok': true});
    expect(transport.requests.single.method, 'POST');
    expect(
      transport.requests.single.headers['Authorization'],
      'Bearer session-token',
    );
    expect(transport.requests.single.body, <String, Object?>{'theme': 'dark'});
  });

  test('multipart request retains fields and in-memory file bytes', () async {
    final transport = _QueueTransport(<CoreHttpResponse>[
      const CoreHttpResponse(statusCode: 204),
    ]);
    final client = HttpCoreApiClient(transport: transport);

    final result = await client.sendMultipart<Object?>(
      ApiMultipartCommand<Object?>(
        path: '/v1/settings/model',
        metadata: const ApiRequestMetadata(correlationId: 'transport-file'),
        fields: const <String, String>{'model_id': 'model-1'},
        file: const ApiMultipartFile(
          fieldName: 'artifact',
          fileName: 'weights.onnx',
          contentType: 'application/octet-stream',
          bytes: <int>[7, 8, 9],
        ),
      ),
    );

    expect(result.isSuccess, isTrue);
    final multipart = transport.requests.single.body! as CoreMultipartBody;
    expect(multipart.fields, const <String, String>{'model_id': 'model-1'});
    expect(multipart.file.bytes, <int>[7, 8, 9]);
    expect(multipart.file.fileName, 'weights.onnx');
  });

  test('transport timeout maps to a safe unavailable result', () async {
    final client = HttpCoreApiClient(transport: _TimeoutTransport());

    final result = await client.fetch<Object?>(
      const ApiQuery<Object?>(
        path: '/v1/settings',
        metadata: ApiRequestMetadata(correlationId: 'transport-timeout'),
      ),
    );

    expect(result.isSuccess, isFalse);
    expect(result.error?.kind, ApiErrorKind.offline);
  });

  test('browser adapter sends JSON through the injected HTTP client', () async {
    final httpClient = _CaptureHttpClient('{"saved":true}');
    final transport = BrowserCoreHttpTransport(
      baseUri: Uri.parse('https://api.example.invalid/v1/'),
      client: httpClient,
    );

    final response = await transport.execute(
      const CoreHttpRequest(
        method: 'POST',
        path: '/settings',
        headers: <String, String>{'Authorization': 'Bearer browser-token'},
        body: <String, Object?>{'theme': 'dark'},
      ),
    );

    final sent = httpClient.requests.single as http.Request;
    expect(sent.url.toString(), 'https://api.example.invalid/v1/settings');
    expect(sent.headers['Authorization'], 'Bearer browser-token');
    expect(sent.headers['Content-Type'], 'application/json');
    expect(jsonDecode(sent.body), <String, Object?>{'theme': 'dark'});
    expect(response.statusCode, 201);
    expect(response.body, <String, Object?>{'saved': true});
  });

  test('browser adapter creates multipart fields and file metadata', () async {
    final httpClient = _CaptureHttpClient('{}');
    final transport = BrowserCoreHttpTransport(
      baseUri: Uri.parse('https://api.example.invalid/'),
      client: httpClient,
    );

    await transport.execute(
      const CoreHttpRequest(
        method: 'POST',
        path: '/models',
        headers: <String, String>{'Authorization': 'Bearer browser-token'},
        body: CoreMultipartBody(
          fields: <String, String>{'model_id': 'model-1'},
          file: ApiMultipartFile(
            fieldName: 'artifact',
            fileName: 'weights.onnx',
            contentType: 'application/octet-stream',
            bytes: <int>[4, 5, 6],
          ),
        ),
      ),
    );

    final sent = httpClient.requests.single as http.MultipartRequest;
    final uploaded = sent.files.single;
    expect(sent.fields, <String, String>{'model_id': 'model-1'});
    expect(uploaded.field, 'artifact');
    expect(uploaded.filename, 'weights.onnx');
    expect(uploaded.contentType.mimeType, 'application/octet-stream');
    expect(await uploaded.finalize().toBytes(), <int>[4, 5, 6]);
    expect(sent.headers['Authorization'], 'Bearer browser-token');
    expect(sent.headers.containsKey('Content-Type'), isFalse);
  });

  test(
    'browser adapter reports request timeout as a transport timeout',
    () async {
      final transport = BrowserCoreHttpTransport(
        baseUri: Uri.parse('https://api.example.invalid/'),
        client: _TimeoutHttpClient(),
      );

      await expectLater(
        transport.execute(
          const CoreHttpRequest(
            method: 'GET',
            path: '/settings',
            headers: <String, String>{},
          ),
        ),
        throwsA(
          isA<CoreTransportException>().having(
            (error) => error.isTimeout,
            'timeout marker',
            isTrue,
          ),
        ),
      );
    },
  );

  test(
    '401 refresh retries with new bearer and logout clears local session',
    () async {
      final transport = _QueueTransport(<CoreHttpResponse>[
        const CoreHttpResponse(statusCode: 401),
        _authResponse('access-new', 'refresh-new'),
        const CoreHttpResponse(
          statusCode: 200,
          body: <String, Object?>{'ok': true},
        ),
        const CoreHttpResponse(statusCode: 204),
      ]);
      final store = MemoryAuthSessionStore()
        ..session = AuthSession(
          userId: 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
          accessToken: 'access-old',
          refreshToken: 'refresh-old',
          expiresAtUtc: DateTime.now().toUtc().add(const Duration(hours: 1)),
        );
      final auth = SupabaseAuthSessionManager(
        anonKey: 'public-test-key',
        transport: transport,
        store: store,
      );
      expect(await auth.restore(), isTrue);
      final client = AuthenticatedCoreApiClient(
        delegate: HttpCoreApiClient(transport: transport),
        session: auth,
      );

      final result = await client.fetch<Object?>(
        const ApiQuery<Object?>(
          path: '/v1/settings',
          metadata: ApiRequestMetadata(correlationId: 'transport-refresh'),
        ),
      );
      await auth.signOut();

      expect(result.isSuccess, isTrue);
      expect(
        transport.requests[0].headers['Authorization'],
        'Bearer access-old',
      );
      expect(
        transport.requests[2].headers['Authorization'],
        'Bearer access-new',
      );
      expect(transport.requests.last.path, '/auth/v1/logout');
      expect(auth.isSignedIn, isFalse);
      expect(await store.read(), isNull);
    },
  );
}

/// Membentuk payload sesi terstruktur untuk respons autentikasi uji.
CoreHttpResponse _authResponse(String accessToken, String refreshToken) =>
    CoreHttpResponse(
      statusCode: 200,
      body: <String, Object?>{
        'access_token': accessToken,
        'refresh_token': refreshToken,
        'expires_in': 3600,
        'user': <String, Object?>{'id': 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'},
      },
    );

/// Menyajikan respons berurutan dan merekam permintaan transport.
class _QueueTransport implements CoreHttpTransport {
  _QueueTransport(this.responses);

  final List<CoreHttpResponse> responses;
  final List<CoreHttpRequest> requests = <CoreHttpRequest>[];

  @override
  /// Mengembalikan respons berikutnya sesuai urutan permintaan.
  Future<CoreHttpResponse> execute(CoreHttpRequest request) async {
    requests.add(request);
    return responses.removeAt(0);
  }
}

/// Menghasilkan kegagalan timeout transport yang dinormalisasi.
class _TimeoutTransport implements CoreHttpTransport {
  @override
  /// Menolak permintaan dengan penanda timeout lintas platform.
  Future<CoreHttpResponse> execute(CoreHttpRequest request) =>
      Future<CoreHttpResponse>.error(
        const CoreTransportException(isTimeout: true),
      );
}

/// Merekam request HTTP dan mengembalikan respons JSON terkontrol.
class _CaptureHttpClient extends http.BaseClient {
  _CaptureHttpClient(this.responseBody);

  final String responseBody;
  final List<http.BaseRequest> requests = <http.BaseRequest>[];

  /// Menyimpan request dan mengirim respons JSON yang sudah ditentukan.
  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) async {
    requests.add(request);
    return http.StreamedResponse(
      Stream<List<int>>.value(utf8.encode(responseBody)),
      201,
      request: request,
    );
  }
}

/// Mengembalikan timeout klien agar adapter menguji normalisasi lintas platform.
class _TimeoutHttpClient extends http.BaseClient {
  /// Menahan respons agar pengujian dapat mengamati batas waktu adapter.
  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) =>
      Future<http.StreamedResponse>.error(
        TimeoutException('HTTP request timeout'),
      );
}
