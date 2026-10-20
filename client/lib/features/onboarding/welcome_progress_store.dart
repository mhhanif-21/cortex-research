// Menyimpan status penyelesaian wizard onboarding per akun secara lokal.
// Backend belum memiliki flag onboarding sehingga status dijaga di perangkat.

import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// Menyediakan akses key-value untuk adapter penyimpanan progres onboarding.
abstract interface class WelcomeProgressKeyValueStore {
  /// Membaca nilai untuk kunci yang diberikan.
  Future<String?> read(String key);

  /// Menulis nilai secara durable untuk kunci yang diberikan.
  Future<void> write(String key, String value);
}

/// Menghubungkan penyimpanan progres dengan secure storage platform.
class FlutterSecureWelcomeProgressKeyValueStore
    implements WelcomeProgressKeyValueStore {
  /// Memakai adapter plugin yang diberikan atau membuat adapter platform.
  FlutterSecureWelcomeProgressKeyValueStore({FlutterSecureStorage? storage})
    : _storage = storage ?? FlutterSecureStorage();

  final FlutterSecureStorage _storage;

  /// Membaca nilai tersimpan dari secure storage.
  @override
  Future<String?> read(String key) => _storage.read(key: key);

  /// Menulis nilai tersimpan ke secure storage.
  @override
  Future<void> write(String key, String value) =>
      _storage.write(key: key, value: value);
}

/// Antarmuka status penyelesaian wizard onboarding per akun.
abstract interface class WelcomeProgressStore {
  /// Menandakan apakah wizard sudah diselesaikan untuk akun tersebut.
  Future<bool> isCompleted(String accountId);

  /// Menandai wizard sebagai selesai untuk akun tersebut.
  Future<void> markCompleted(String accountId);
}

/// Menyimpan status wizard pada secure storage dengan kunci per akun.
class FlutterSecureWelcomeProgressStore implements WelcomeProgressStore {
  /// Memakai penyimpanan yang diberikan atau secure storage platform.
  FlutterSecureWelcomeProgressStore({WelcomeProgressKeyValueStore? storage})
    : _storage = storage ?? FlutterSecureWelcomeProgressKeyValueStore();

  static const _keyPrefix = 'cortex.onboarding.welcome.v1.';
  static const _completedValue = 'completed';

  final WelcomeProgressKeyValueStore _storage;

  /// Membentuk kunci unik per akun agar status tidak tercampur.
  String _keyFor(String accountId) => '$_keyPrefix$accountId';

  /// Membaca status; kegagalan baca dianggap belum selesai tanpa menandai.
  @override
  Future<bool> isCompleted(String accountId) async {
    if (accountId.trim().isEmpty) return false;
    try {
      final value = await _storage.read(_keyFor(accountId));
      return value == _completedValue;
    } on Object {
      return false;
    }
  }

  /// Menyimpan status selesai untuk akun yang diberikan.
  @override
  Future<void> markCompleted(String accountId) async {
    if (accountId.trim().isEmpty) return;
    await _storage.write(_keyFor(accountId), _completedValue);
  }
}
