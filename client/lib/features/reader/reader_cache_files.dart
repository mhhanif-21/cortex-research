// Menyediakan operasi berkas cache privat dan penggantian berkas secara atomik.

import 'dart:io';
import 'dart:math';

import 'package:path_provider/path_provider.dart';

/// Menetapkan operasi berkas untuk cache perangkat yang dapat diinventarisasi.
abstract interface class ReaderCacheFileStore {
  /// Membaca berkas atau null bila tidak ada.
  Future<String?> read(String name);

  /// Mengganti berkas secara atomik.
  Future<void> write(String name, String content);

  /// Menghapus berkas bila tersedia.
  Future<void> delete(String name);

  /// Menyebutkan seluruh berkas pada direktori satu akun.
  Future<List<String>> list(String accountId);
}

/// Menyimpan ciphertext pada direktori privat aplikasi, tanpa akses publik.
class PathProviderReaderCacheFileStore implements ReaderCacheFileStore {
  /// Mengizinkan direktori terisolasi pada pengujian operasi berkas nyata.
  PathProviderReaderCacheFileStore({
    Future<Directory> Function()? directoryProvider,
  }) : _directoryProvider = directoryProvider ?? getApplicationSupportDirectory;
  final Future<Directory> Function() _directoryProvider;

  /// Menyusun path internal yang sudah divalidasi oleh cache store.
  Future<File> _fileFor(String name) async =>
      File('${(await _directoryProvider()).path}/reader_cache/$name');

  /// Membaca tanpa membuat direktori ketika cache belum tersedia.
  @override
  Future<String?> read(String name) async {
    final file = await _fileFor(name);
    return await file.exists() ? file.readAsString() : null;
  }

  /// Melakukan flush lalu rename agar kegagalan tulis tidak merusak salinan lama.
  @override
  Future<void> write(String name, String content) async {
    final target = await _fileFor(name);
    await target.parent.create(recursive: true);
    final temporary = File(
      '${target.path}.${Random.secure().nextInt(1 << 32)}.tmp',
    );
    try {
      await temporary.writeAsString(content, flush: true);
      await temporary.rename(target.path);
    } finally {
      if (await temporary.exists()) await temporary.delete();
    }
  }

  /// Menghapus salinan tanpa error ketika berkas sudah tidak ada.
  @override
  Future<void> delete(String name) async {
    final file = await _fileFor(name);
    if (await file.exists()) await file.delete();
  }

  /// Mengabaikan symlink serta subdirektori pada inventaris berkas akun.
  @override
  Future<List<String>> list(String accountId) async {
    final directory = (await _fileFor('$accountId/placeholder')).parent;
    if (!await directory.exists()) return <String>[];
    return <String>[
      await for (final entity in directory.list(followLinks: false))
        if (entity is File) '$accountId/${entity.uri.pathSegments.last}',
    ];
  }
}
