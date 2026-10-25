// Mengelola pemulihan sandi PKCE yang terikat perangkat dan callback Android.

import 'dart:convert';
import 'dart:math';

import 'package:crypto/crypto.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import 'supabase_auth.dart';

/// Menyimpan satu permintaan recovery tertunda secara aman.
abstract interface class RecoveryRequestStore {
  /// Membaca verifier dan waktu permintaan.
  Future<String?> read();

  /// Menulis permintaan sebelum email dikirim.
  Future<void> write(String value);

  /// Mengonsumsi permintaan agar callback tidak dapat dipakai ulang.
  Future<void> clear();
}

/// Menggunakan keystore platform agar verifier bertahan pada cold start.
class SecureRecoveryRequestStore implements RecoveryRequestStore {
  /// Memakai secure storage aplikasi yang sama dengan sesi.
  SecureRecoveryRequestStore({FlutterSecureStorage? storage})
    : _storage = storage ?? FlutterSecureStorage();
  final FlutterSecureStorage _storage;
  static const _key = 'cortex.auth.recovery_request';

  /// Membaca permintaan tanpa mengeksposnya pada UI atau log.
  @override
  Future<String?> read() => _storage.read(key: _key);

  /// Menyimpan verifier privat pada penyimpanan aman.
  @override
  Future<void> write(String value) => _storage.write(key: _key, value: value);

  /// Menghapus verifier setelah callback atau pembatalan.
  @override
  Future<void> clear() => _storage.delete(key: _key);
}

/// Menahan sesi recovery terpisah sampai sandi baru berhasil dikirim.
class PasswordRecoveryController extends ChangeNotifier {
  /// Memakai callback tetap aplikasi dan masa permintaan maksimum satu jam.
  PasswordRecoveryController({
    required this.auth,
    RecoveryRequestStore? store,
    DateTime Function()? clock,
  }) : _store = store ?? SecureRecoveryRequestStore(),
       _clock = clock ?? DateTime.now;
  static final callbackUri = Uri.parse(
    'com.cortexresearch.client://auth/recovery',
  );
  final SupabaseAuthSessionManager auth;
  final RecoveryRequestStore _store;
  final DateTime Function() _clock;
  AuthSession? _recoverySession;
  int _generation = 0;
  bool _processing = false;
  Future<void> _storageQueue = Future<void>.value();

  /// Mengurutkan verifier agar logout tidak dilangkahi operasi tulis lama.
  Future<T> _storage<T>(Future<T> Function() action) {
    final next = _storageQueue.then((_) => action());
    _storageQueue = next.then<void>(
      (_) {},
      onError: (Object _, StackTrace _) {},
    );
    return next;
  }

  bool get isReady => _recoverySession?.isUsable == true;

  /// Menghasilkan verifier acak tanpa memasukkan kredensial pada callback URL.
  Future<AuthOperationStatus> request(String email) async {
    final generation = ++_generation;
    _recoverySession = null;
    final random = Random.secure();
    final verifier = base64UrlEncode(
      List<int>.generate(32, (_) => random.nextInt(256)),
    ).replaceAll('=', '');
    try {
      await _storage(
        () => _store.write(
          jsonEncode({
            'verifier': verifier,
            'created_at': _clock().toUtc().toIso8601String(),
          }),
        ),
      );
      if (generation != _generation) return AuthOperationStatus.noSession;
      final result = await auth.recoverPassword(
        email: email,
        redirectUri: callbackUri,
        codeChallenge: base64UrlEncode(
          sha256.convert(ascii.encode(verifier)).bytes,
        ).replaceAll('=', ''),
      );
      if (result != AuthOperationStatus.success) await _storage(_store.clear);
      return result;
    } on Object {
      return AuthOperationStatus.unavailable;
    }
  }

  /// Memvalidasi alamat sebelum menukar kode satu kali dengan verifier perangkat.
  Future<bool> accept(Uri uri) async {
    if (_processing ||
        uri.scheme != callbackUri.scheme ||
        uri.host != callbackUri.host ||
        uri.path != callbackUri.path ||
        uri.userInfo.isNotEmpty ||
        uri.hasPort ||
        uri.hasFragment ||
        uri.queryParametersAll['code']?.length != 1 ||
        (uri.queryParameters['code']?.isEmpty ?? true) ||
        uri.queryParameters.containsKey('error')) {
      return false;
    }
    _processing = true;
    final generation = _generation;
    try {
      final raw = await _storage(() async {
        if (generation != _generation) return null;
        final value = await _store.read();
        await _store.clear();
        return value;
      });
      if (raw == null) return false;
      final data = jsonDecode(raw) as Map<String, dynamic>;
      final created = DateTime.parse(data['created_at'] as String);
      final age = _clock().toUtc().difference(created);
      if (age.isNegative || age >= const Duration(hours: 1)) return false;
      final session = await auth.exchangeRecoveryCode(
        uri.queryParameters['code']!,
        data['verifier'] as String,
      );
      if (generation != _generation || session == null) return false;
      _recoverySession = session;
      notifyListeners();
      return true;
    } on Object {
      return false;
    } finally {
      _processing = false;
    }
  }

  /// Mengirim sandi baru hanya dengan sesi recovery yang telah divalidasi.
  Future<AuthOperationStatus> complete(String password) async {
    final session = _recoverySession;
    if (session == null || !session.isUsable) {
      return AuthOperationStatus.noSession;
    }
    final generation = _generation;
    final status = await auth.updatePasswordWithToken(
      token: session.accessToken,
      newPassword: password,
    );
    if (generation != _generation) return AuthOperationStatus.noSession;
    if (status == AuthOperationStatus.success ||
        status == AuthOperationStatus.noSession) {
      _recoverySession = null;
    }
    return status;
  }

  /// Membatalkan permintaan saat logout atau pergantian akun.
  Future<void> cancel() async {
    _generation++;
    _recoverySession = null;
    try {
      await _storage(_store.clear);
    } on Object {
      /* State recovery dalam memori sudah dibatalkan. */
    }
  }
}
