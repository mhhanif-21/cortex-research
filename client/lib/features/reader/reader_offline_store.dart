// Membatasi umur, kapasitas, dan akses cache laporan terenkripsi per akun.

import 'dart:convert';

import 'cached_reader_report.dart';
import 'reader_cache_cipher.dart';
import 'reader_cache_files.dart';

export 'cached_reader_report.dart';
export 'reader_cache_files.dart';

/// Menetapkan operasi cache privat tanpa membawa token atau header autentikasi.
abstract interface class ReaderCacheStore {
  /// Membaca report akun yang masih berlaku.
  Future<CachedReaderReport?> read({
    required String accountId,
    required String reportId,
  });

  /// Menyimpan report sesuai batas kapasitas.
  Future<void> write({
    required String accountId,
    required String reportId,
    required CachedReaderReport report,
  });

  /// Menghapus satu report yang ditolak atau dihapus server.
  Future<void> delete({required String accountId, required String reportId});

  /// Menghapus seluruh report serta kunci enkripsi akun.
  Future<void> clearAccount(String accountId);
}

/// Mengurutkan operasi cache agar logout dan invalidasi tidak dilangkahi write lama.
class FileReaderCacheStore implements ReaderCacheStore {
  /// Membatasi cache tujuh hari, dua puluh laporan, dan 25 MiB per akun.
  FileReaderCacheStore({
    ReaderCacheFileStore? fileStore,
    ReaderCacheCipher? cipher,
    DateTime Function()? clock,
    this.maxAge = const Duration(days: 7),
    this.maxEntries = 20,
    this.maxBytes = 25 * 1024 * 1024,
    this.maxReportBytes = 5 * 1024 * 1024,
  }) : _files = fileStore ?? PathProviderReaderCacheFileStore(),
       _cipher = cipher ?? ReaderCacheCipher(),
       _clock = clock ?? DateTime.now;

  final ReaderCacheFileStore _files;
  final ReaderCacheCipher _cipher;
  final DateTime Function() _clock;
  final Duration maxAge;
  final int maxEntries;
  final int maxBytes;
  final int maxReportBytes;
  Future<void> _queue = Future<void>.value();
  static final _identifier = RegExp(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$');

  /// Memvalidasi identifier sebelum menyentuh direktori perangkat.
  bool _safe(String value) => _identifier.hasMatch(value);

  /// Menangani berkas rusak atau penyimpanan penuh sebagai cache tidak tersedia.
  Future<T> _run<T>(Future<T> Function() operation, T fallback) {
    final next = _queue
        .then((_) => operation())
        .catchError((Object _) => fallback);
    _queue = next.then<void>((_) {});
    return next;
  }

  /// Menghapus payload kedaluwarsa, rusak, atau dipindahkan lintas scope.
  Future<CachedReaderReport?> _read(String account, String report) async {
    final name = '$account/$report.json';
    try {
      final raw = await _files.read(name);
      if (raw == null) return null;
      if (utf8.encode(raw).length > maxReportBytes) {
        throw const FormatException();
      }
      final cached = CachedReaderReport.fromJson(
        await _cipher.decrypt(account, report, raw),
      );
      final age = cached == null
          ? null
          : _clock().toUtc().difference(cached.savedAt.toUtc());
      if (cached == null ||
          cached.reportId != report ||
          age! >= maxAge ||
          age < const Duration(minutes: -5)) {
        throw const FormatException();
      }
      return cached;
    } on Object {
      await _files.delete(name);
      return null;
    }
  }

  /// Membaca hanya salinan valid dari akun yang diminta.
  @override
  Future<CachedReaderReport?> read({
    required String accountId,
    required String reportId,
  }) => !_safe(accountId) || !_safe(reportId)
      ? Future.value(null)
      : _run(() => _read(accountId, reportId), null);

  /// Memeriksa seluruh entri untuk eviksi tertua dan membersihkan write terputus.
  Future<void> _prune(String account) async {
    final entries = <({String name, DateTime savedAt, int bytes})>[];
    for (final name in await _files.list(account)) {
      if (!name.endsWith('.json')) {
        await _files.delete(name);
        continue;
      }
      final report = name.substring(account.length + 1, name.length - 5);
      if (!_safe(report)) continue;
      final cached = await _read(account, report);
      if (cached == null) continue;
      final raw = await _files.read(name);
      entries.add((
        name: name,
        savedAt: cached.savedAt,
        bytes: raw == null ? 0 : utf8.encode(raw).length,
      ));
    }
    entries.sort((a, b) {
      final age = a.savedAt.compareTo(b.savedAt);
      return age != 0 ? age : a.name.compareTo(b.name);
    });
    var bytes = entries.fold<int>(0, (sum, item) => sum + item.bytes);
    var remaining = entries.length;
    for (final entry in entries) {
      if (remaining <= maxEntries && bytes <= maxBytes) break;
      await _files.delete(entry.name);
      bytes -= entry.bytes;
      remaining--;
    }
  }

  /// Menulis ciphertext secara atomik lalu menerapkan batas umur dan kapasitas.
  @override
  Future<void> write({
    required String accountId,
    required String reportId,
    required CachedReaderReport report,
  }) => _run<void>(() async {
    if (!_safe(accountId) || !_safe(reportId) || report.reportId != reportId) {
      return;
    }
    final encoded = await _cipher.encrypt(
      accountId,
      reportId,
      jsonEncode(report.toJson()),
    );
    if (utf8.encode(encoded).length > maxReportBytes ||
        utf8.encode(encoded).length > maxBytes) {
      return;
    }
    await _files.write('$accountId/$reportId.json', encoded);
    await _prune(accountId);
  }, null);

  /// Menghapus cache tanpa membiarkan kegagalan I/O mencapai UI.
  @override
  Future<void> delete({required String accountId, required String reportId}) =>
      _run<void>(() async {
        if (_safe(accountId) && _safe(reportId)) {
          await _files.delete('$accountId/$reportId.json');
        }
      }, null);

  /// Menghapus kunci dahulu agar ciphertext tidak dapat dipakai bila penghapusan gagal.
  @override
  Future<void> clearAccount(String accountId) => _run<void>(() async {
    if (!_safe(accountId)) return;
    await _cipher.clear(accountId);
    for (final name in await _files.list(accountId)) {
      await _files.delete(name);
    }
  }, null);
}
