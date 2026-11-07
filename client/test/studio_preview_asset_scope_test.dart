/// Memverifikasi loader gambar Studio menolak room asing dan endpoint laporan biasa.
library;

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:cortex_research_client/core/api/core_http_transport.dart';
import 'package:cortex_research_client/core/api/reader_asset_loader.dart';
import 'support/session_cache_test_support.dart';

void main() {
  test('Studio image loader confines bearer to its room and Core origin', () async {
    final auth = await restoredTestSession(
      SessionTestTransport(
        (_) async => const CoreHttpResponse(statusCode: 200),
      ),
    );
    var calls = 0;
    final loader = ReaderAssetLoader(
      baseUri: Uri.parse('https://core.example/'),
      session: auth,
      studioRoomId: '19a0059d-7429-404f-8b0f-96e015f10e92',
      client: MockClient((request) async {
        calls++;
        expect(request.headers['Authorization'], isNotNull);
        return http.Response.bytes(
          [1, 2, 3],
          200,
          headers: {'content-type': 'image/png'},
        );
      }),
    );
    addTearDown(loader.close);
    const path =
        '/v1/format-studio/rooms/19a0059d-7429-404f-8b0f-96e015f10e92/assets/9cf8ccea-9f36-4a71-b663-8dea6c280d3f';
    expect(await loader.load(Uri.parse('https://core.example$path')), [
      1,
      2,
      3,
    ]);
    for (final value in [
      'https://other.example$path',
      'https://core.example${path.replaceFirst('19a0059d-7429-404f-8b0f-96e015f10e92', 'f2cef60a-c868-4256-bad6-ef2547abc896')}',
      'https://core.example/v1/reports/19a0059d-7429-404f-8b0f-96e015f10e92/assets/9cf8ccea-9f36-4a71-b663-8dea6c280d3f',
    ]) {
      await expectLater(loader.load(Uri.parse(value)), throwsFormatException);
    }
    expect(calls, 1);
  });
}
