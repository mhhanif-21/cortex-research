// Menyediakan transport dan penyimpanan terisolasi untuk regresi sesi/cache.

import 'dart:convert';

import 'package:cortex_research_client/core/api/core_http_transport.dart';
import 'package:cortex_research_client/core/auth/password_recovery.dart';
import 'package:cortex_research_client/core/auth/supabase_auth.dart';
import 'package:cortex_research_client/features/reader/reader_cache_cipher.dart';
import 'package:cortex_research_client/features/reader/reader_offline_store.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_models.dart';

/// Menyimpan ciphertext dalam memori tanpa mengakses perangkat pengembang.
class MemoryReaderCacheFiles implements ReaderCacheFileStore {
  final files = <String, String>{};
  bool failWrites = false;

  /// Membaca payload uji yang ada.
  @override
  Future<String?> read(String name) async => files[name];

  /// Menirukan kegagalan sebelum commit atomik saat dibutuhkan skenario uji.
  @override
  Future<void> write(String name, String content) async {
    if (failWrites) throw const FormatException('Storage is full.');
    files[name] = content;
  }

  /// Menghapus satu payload uji.
  @override
  Future<void> delete(String name) async => files.remove(name);

  /// Menginventarisasi hanya berkas milik akun yang diminta.
  @override
  Future<List<String>> list(String accountId) async =>
      files.keys.where((name) => name.startsWith('$accountId/')).toList();
}

/// Menyimpan kunci AES uji terpisah dari ciphertext laporan.
class MemoryReaderCacheKeys implements ReaderCacheKeyStore {
  final keys = <String, String>{};

  /// Membaca kunci akun uji.
  @override
  Future<String?> read(String accountId) async => keys[accountId];

  /// Menyimpan kunci akun uji.
  @override
  Future<void> write(String accountId, String key) async =>
      keys[accountId] = key;

  /// Menghapus kunci akun uji.
  @override
  Future<void> delete(String accountId) async => keys.remove(accountId);
}

/// Membuat cache dengan algoritma kriptografi produksi dan penyimpanan terisolasi.
FileReaderCacheStore isolatedReaderCache({
  MemoryReaderCacheFiles? files,
  MemoryReaderCacheKeys? keys,
  DateTime Function()? clock,
  int maxEntries = 20,
  int maxBytes = 25 * 1024 * 1024,
}) => FileReaderCacheStore(
  fileStore: files ?? MemoryReaderCacheFiles(),
  cipher: ReaderCacheCipher(keyStore: keys ?? MemoryReaderCacheKeys()),
  clock: clock,
  maxEntries: maxEntries,
  maxBytes: maxBytes,
);

/// Menyimpan permintaan recovery untuk menguji cold start dan konsumsi verifier.
class MemoryRecoveryRequests implements RecoveryRequestStore {
  String? value;

  /// Membaca verifier tertunda.
  @override
  Future<String?> read() async => value;

  /// Menulis verifier tertunda.
  @override
  Future<void> write(String next) async => value = next;

  /// Mengonsumsi verifier tertunda.
  @override
  Future<void> clear() async => value = null;
}

/// Mengarahkan permintaan auth pada respons eksplisit tiap skenario.
class SessionTestTransport implements CoreHttpTransport {
  /// Memakai handler agar pengujian dapat menunda atau menolak permintaan.
  SessionTestTransport(this.handler);
  final Future<CoreHttpResponse> Function(CoreHttpRequest) handler;
  final requests = <CoreHttpRequest>[];

  /// Mencatat permintaan tanpa mencatatnya ke log aplikasi.
  @override
  Future<CoreHttpResponse> execute(CoreHttpRequest request) {
    requests.add(request);
    return handler(request);
  }
}

/// Membuat respons sesi yang lengkap untuk pengujian protokol Supabase.
CoreHttpResponse sessionResponse(
  String account, {
  String token = 'access',
  int expiresIn = 3600,
}) => CoreHttpResponse(
  statusCode: 200,
  body: <String, Object?>{
    'access_token': token,
    'refresh_token': 'refresh-$account',
    'expires_in': expiresIn,
    'user': {'id': account},
  },
);

/// Membuat manajer sesi dengan masa hidup yang benar-benar belum kedaluwarsa.
Future<SupabaseAuthSessionManager> restoredTestSession(
  SessionTestTransport transport, {
  String account = 'account-a',
  String token = 'access',
}) async {
  final auth = SupabaseAuthSessionManager(
    anonKey: 'test-public-key',
    transport: transport,
    store: MemoryAuthSessionStore()
      ..session = AuthSession(
        accessToken: token,
        refreshToken: 'refresh-$account',
        userId: account,
        expiresAtUtc: DateTime.now().toUtc().add(const Duration(hours: 1)),
      ),
  );
  await auth.restore();
  return auth;
}

/// Menyediakan artefak eksplisit untuk memeriksa enkripsi, TTL, dan batas akses.
ReportArtifactRead cacheTestArtifact(
  String reportId, {
  String body = 'Private generated report',
}) => ReportArtifactRead(
  reportId: reportId,
  paperId: 'paper-1',
  pipelineVersion: proseSummaryV1,
  markdownContent: '# Report\n\n$body',
  generatedAt: DateTime.utc(2026, 10, 21),
  signal: const {'category': 'cs.AI'},
);

/// Membaca verifier privat hanya untuk assertion protokol pada pengujian.
String recoveryVerifier(MemoryRecoveryRequests store) =>
    (jsonDecode(store.value!) as Map<String, dynamic>)['verifier'] as String;
