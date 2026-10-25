// Mengenkripsi cache privat dengan AES-GCM dan kunci akun pada secure storage.

import 'dart:convert';

import 'package:cryptography/cryptography.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// Memisahkan penyimpanan kunci akun dari berkas cache yang terenkripsi.
abstract interface class ReaderCacheKeyStore {
  /// Membaca kunci akun yang ada.
  Future<String?> read(String accountId);

  /// Menyimpan kunci akun yang baru dibuat.
  Future<void> write(String accountId, String key);

  /// Menghapus kunci akun saat cache dibersihkan.
  Future<void> delete(String accountId);
}

/// Menggunakan keystore platform untuk kunci enkripsi cache perangkat.
class SecureReaderCacheKeyStore implements ReaderCacheKeyStore {
  /// Memakai fasilitas aman platform yang telah dipakai sesi autentikasi.
  SecureReaderCacheKeyStore({FlutterSecureStorage? storage})
    : _storage = storage ?? FlutterSecureStorage();
  final FlutterSecureStorage _storage;

  /// Membaca kunci terpisah per akun.
  @override
  Future<String?> read(String accountId) =>
      _storage.read(key: 'cortex.cache.$accountId');

  /// Menulis kunci tanpa memasukkannya ke berkas cache.
  @override
  Future<void> write(String accountId, String key) =>
      _storage.write(key: 'cortex.cache.$accountId', value: key);

  /// Menghapus kunci untuk membuat salinan ciphertext lama tidak terbaca.
  @override
  Future<void> delete(String accountId) =>
      _storage.delete(key: 'cortex.cache.$accountId');
}

/// Mengikat ciphertext pada nama akun dan report melalui authenticated data.
class ReaderCacheCipher {
  /// Memakai AES-256-GCM dengan nonce acak baru untuk setiap penulisan.
  ReaderCacheCipher({ReaderCacheKeyStore? keyStore})
    : _keys = keyStore ?? SecureReaderCacheKeyStore();
  final ReaderCacheKeyStore _keys;
  final _algorithm = AesGcm.with256bits();

  /// Mengenkripsi payload dengan kunci yang dibuat hanya bila belum tersedia.
  Future<String> encrypt(String account, String report, String value) async {
    var encoded = await _keys.read(account);
    if (encoded == null) {
      encoded = base64Encode(
        await (await _algorithm.newSecretKey()).extractBytes(),
      );
      await _keys.write(account, encoded);
    }
    final box = await _algorithm.encrypt(
      utf8.encode(value),
      secretKey: SecretKey(base64Decode(encoded)),
      aad: utf8.encode('$account/$report'),
    );
    return base64Encode(box.concatenation());
  }

  /// Menolak berkas lama, perubahan ciphertext, dan pemindahan lintas akun/report.
  Future<String> decrypt(String account, String report, String value) async {
    final encoded = await _keys.read(account);
    if (encoded == null) {
      throw const FormatException('Cache key is unavailable.');
    }
    final bytes = await _algorithm.decrypt(
      SecretBox.fromConcatenation(
        base64Decode(value),
        nonceLength: 12,
        macLength: 16,
      ),
      secretKey: SecretKey(base64Decode(encoded)),
      aad: utf8.encode('$account/$report'),
    );
    return utf8.decode(bytes);
  }

  /// Menghapus kunci akun setelah seluruh operasi cache sebelumnya selesai.
  Future<void> clear(String account) => _keys.delete(account);
}
