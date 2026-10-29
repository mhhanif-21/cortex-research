// Memverifikasi email berasal dari provider dan bertahan dalam penyimpanan sesi.
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/core/auth/supabase_auth.dart';
import 'package:cortex_research_client/core/api/core_http_transport.dart';

/// Menguji parser identitas, restore dan penolakan metadata milik akun lain.
void main() {
  for (final matches in [true, false]) {
    test('legacy session email lookup matches account=$matches', () async {
      final store = MemoryAuthSessionStore()
        ..session = AuthSession(
          accessToken: 'test-token',
          refreshToken: 'test-refresh',
          userId: 'owner',
          expiresAtUtc: DateTime.now().toUtc().add(const Duration(hours: 1)),
        );
      final auth = SupabaseAuthSessionManager(
        anonKey: 'test-key',
        store: store,
        transport: _IdentityTransport(matches),
      );
      await auth.restore();
      final result = await auth.loadAccountEmail();
      expect(result, matches ? 'owner@example.com' : null);
      final restored = SupabaseAuthSessionManager(
        anonKey: 'test-key',
        store: store,
        transport: _IdentityTransport(matches),
      );
      await restored.restore();
      expect(restored.session?.email, result);
      auth.dispose();
      restored.dispose();
    });
  }
}

/// Menyediakan respons identitas pada batas HTTP tanpa mengganti logika sesi.
class _IdentityTransport implements CoreHttpTransport {
  /// Mengikat skenario kepemilikan respons provider.
  _IdentityTransport(this.matches);
  final bool matches;

  /// Mengembalikan user provider yang cocok atau tidak cocok dengan sesi aktif.
  @override
  Future<CoreHttpResponse> execute(CoreHttpRequest request) async =>
      CoreHttpResponse(
        statusCode: 200,
        body: {'id': matches ? 'owner' : 'other', 'email': 'owner@example.com'},
      );
}
