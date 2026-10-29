// Purpose: menyediakan sign-in kata sandi Supabase Auth, pemulihan sesi, dan penyegaran tanpa mengekspos kredensial auth ke kode fitur maupun UI.
// Token akses/refresh hanya disimpan melalui plugin penyimpanan aman platform; badan respons dan galat penyedia tidak dikembalikan ke lapisan presentasi.

import 'dart:async';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter/foundation.dart';

import '../api/core_http_transport.dart';
import '../api/json_codec.dart';

part 'supabase_auth_operations.dart';

class AuthSession {
  const AuthSession({
    required this.accessToken,
    required this.refreshToken,
    required this.expiresAtUtc,
    this.userId,
    this.email,
  });

  final String accessToken;
  final String refreshToken;
  final DateTime expiresAtUtc;
  final String? userId;
  final String? email;

  bool get isUsable {
    final refreshWindow = DateTime.now().toUtc().add(
      const Duration(seconds: 30),
    );
    return accessToken.trim().isNotEmpty && expiresAtUtc.isAfter(refreshWindow);
  }

  AuthSession copyWith({
    String? accessToken,
    String? refreshToken,
    DateTime? expiresAtUtc,
    String? userId,
    String? email,
  }) {
    return AuthSession(
      accessToken: accessToken ?? this.accessToken,
      refreshToken: refreshToken ?? this.refreshToken,
      expiresAtUtc: expiresAtUtc ?? this.expiresAtUtc,
      userId: userId ?? this.userId,
      email: email ?? this.email,
    );
  }
}

abstract interface class AuthSessionStore {
  Future<AuthSession?> read();

  Future<void> write(AuthSession session);

  Future<void> clear();
}

enum AuthSignInFailure {
  invalidCredentials,
  rateLimited,
  unavailable,
  emailNotVerified,
}

/// Status aman hasil operasi auth (daftar, kirim ulang, reset, ubah sandi).
///
/// Tidak pernah memuat token, kode HTTP, atau pesan mentah penyedia.
enum AuthOperationStatus {
  success,
  verificationRequired,
  alreadyRegistered,
  invalidCredentials,
  emailNotVerified,
  rateLimited,
  invalidInput,
  noSession,
  unavailable,
}

/// Android/iOS secure storage backed by OS keystore/keychain facilities.
class FlutterSecureAuthSessionStore implements AuthSessionStore {
  FlutterSecureAuthSessionStore({FlutterSecureStorage? storage})
    : _storage = storage ?? FlutterSecureStorage();

  static const _accessTokenKey = 'cortex.auth.access_token';
  static const _refreshTokenKey = 'cortex.auth.refresh_token';
  static const _expiresAtKey = 'cortex.auth.expires_at';
  static const _userIdKey = 'cortex.auth.user_id';
  static const _emailKey = 'cortex.auth.email';

  final FlutterSecureStorage _storage;

  @override
  Future<AuthSession?> read() async {
    final accessToken = await _storage.read(key: _accessTokenKey);
    final refreshToken = await _storage.read(key: _refreshTokenKey);
    final expiresAt = await _storage.read(key: _expiresAtKey);
    if (accessToken == null || refreshToken == null || expiresAt == null) {
      return null;
    }
    final parsedExpiresAt = DateTime.tryParse(expiresAt)?.toUtc();
    if (parsedExpiresAt == null ||
        accessToken.trim().isEmpty ||
        refreshToken.trim().isEmpty) {
      return null;
    }
    return AuthSession(
      accessToken: accessToken,
      refreshToken: refreshToken,
      expiresAtUtc: parsedExpiresAt,
      userId: await _storage.read(key: _userIdKey),
      email: await _storage.read(key: _emailKey),
    );
  }

  @override
  Future<void> write(AuthSession session) async {
    await _storage.write(key: _accessTokenKey, value: session.accessToken);
    await _storage.write(key: _refreshTokenKey, value: session.refreshToken);
    await _storage.write(key: _emailKey, value: session.email);
    await _storage.write(
      key: _expiresAtKey,
      value: session.expiresAtUtc.toUtc().toIso8601String(),
    );
    if (session.userId == null || session.userId!.isEmpty) {
      await _storage.delete(key: _userIdKey);
    } else {
      await _storage.write(key: _userIdKey, value: session.userId);
    }
  }

  @override
  Future<void> clear() async {
    await Future.wait(<Future<void>>[
      _storage.delete(key: _accessTokenKey),
      _storage.delete(key: _refreshTokenKey),
      _storage.delete(key: _expiresAtKey),
      _storage.delete(key: _userIdKey),
      _storage.delete(key: _emailKey),
    ]);
  }
}

/// Deterministic store used by client tests; never used by production bootstrap.
class MemoryAuthSessionStore implements AuthSessionStore {
  AuthSession? session;

  @override
  Future<AuthSession?> read() async => session;

  @override
  Future<void> write(AuthSession value) async => session = value;

  @override
  Future<void> clear() async => session = null;
}

class AuthFailure implements Exception {
  const AuthFailure(this.statusCode, this.message, {this.errorCode});

  final int statusCode;
  final String message;

  /// Kode galat penyedia yang dipakai secara internal untuk klasifikasi aman.
  final String? errorCode;

  @override
  String toString() => message;
}

/// Mengelola sesi dan memberi tahu perubahan batas akun atau penolakan akses.
class SupabaseAuthSessionManager extends ChangeNotifier {
  SupabaseAuthSessionManager({
    required String anonKey,
    required CoreHttpTransport transport,
    required AuthSessionStore store,
    Duration requestTimeout = const Duration(seconds: 15),
  }) : _anonKey = anonKey,
       _transport = transport,
       _store = store,
       _requestTimeout = requestTimeout;

  final String _anonKey;
  final CoreHttpTransport _transport;
  final AuthSessionStore _store;
  final Duration _requestTimeout;
  AuthSession? _session;
  int _accountGeneration = 0;
  int _operationGeneration = 0;
  Future<bool>? _refreshing;
  Future<void> _storageQueue = Future<void>.value();
  bool _accessRevoked = false;

  int get accountGeneration => _accountGeneration;
  bool get accessRevoked => _accessRevoked;

  /// Menjalankan operasi penyimpanan berurutan agar logout mengalahkan write lama.
  Future<void> _storeOperation(Future<void> Function() action) {
    final next = _storageQueue.then((_) => action());
    _storageQueue = next.catchError((Object _) {});
    return next;
  }

  /// Menghapus sesi ditolak tanpa menunggu endpoint logout penyedia.
  Future<void> rejectSession({bool accessRevoked = false}) async {
    _accessRevoked = accessRevoked;
    await _clear();
  }

  AuthSignInFailure? _lastSignInFailure;
  String? _pendingVerificationEmail;

  AuthSession? get session => _session;
  String? get accessToken =>
      _session?.isUsable == true ? _session!.accessToken : null;
  String? get userId => _session?.userId;
  bool get isSignedIn => accessToken != null;
  AuthSignInFailure? get lastSignInFailure => _lastSignInFailure;

  Future<bool> restore() async {
    try {
      final restored = await _store.read();
      if (restored != null) {
        _session = restored;
        _accountGeneration++;
        notifyListeners();
      }
      if (_session == null) return false;
      if (_session!.isUsable) return true;
      return await refresh();
    } on AuthFailure {
      return false;
    } on Object {
      // Storage/plugin failures are intentionally presented as signed-out;
      // no platform or token details may reach the UI.
      return false;
    }
  }

  Future<bool> signIn({required String email, required String password}) async {
    _lastSignInFailure = null;
    final generation = ++_operationGeneration;
    try {
      final next = await _authenticate(
        path: '/auth/v1/token?grant_type=password',
        body: <String, Object?>{'email': email.trim(), 'password': password},
      );
      if (generation != _operationGeneration) return false;
      await _replace(next);
      return generation == _operationGeneration;
    } on AuthFailure catch (error) {
      _lastSignInFailure = switch (error.statusCode) {
        400 || 401 when error.errorCode == 'email_not_confirmed' =>
          AuthSignInFailure.emailNotVerified,
        400 || 401 => AuthSignInFailure.invalidCredentials,
        429 => AuthSignInFailure.rateLimited,
        _ => AuthSignInFailure.unavailable,
      };
      return false;
    } on Object {
      _lastSignInFailure = AuthSignInFailure.unavailable;
      return false;
    }
  }

  /// Memastikan sesi dapat dipakai atau menyegarkannya bila kedaluwarsa.
  Future<bool> ensureUsable() async {
    if (_session == null) return false;
    if (_session!.isUsable) return true;
    return refresh();
  }

  /// Mutualisasi refresh mencegah rotasi token ganda pada permintaan bersamaan.
  Future<bool> refresh() {
    final existing = _refreshing;
    if (existing != null) return existing;
    late final Future<bool> pending;
    pending = _refresh().whenComplete(() {
      if (identical(_refreshing, pending)) _refreshing = null;
    });
    _refreshing = pending;
    return pending;
  }

  /// Memasang token baru hanya bila sesi peminta masih menjadi sesi aktif.
  Future<bool> _refresh() async {
    final current = _session;
    final refreshToken = current?.refreshToken;
    final generation = _operationGeneration;
    if (refreshToken == null || refreshToken.trim().isEmpty) return false;
    try {
      final next = await _authenticate(
        path: '/auth/v1/token?grant_type=refresh_token',
        body: <String, Object?>{'refresh_token': refreshToken},
        fallbackRefreshToken: refreshToken,
      );
      if (generation != _operationGeneration || _session != current) {
        return false;
      }
      if (next.userId != null &&
          current?.userId != null &&
          next.userId != current!.userId) {
        await _clear();
        return false;
      }
      await _replace(
        next.copyWith(
          userId: next.userId ?? current?.userId,
          email: next.email ?? current?.email,
        ),
      );
      return generation == _operationGeneration;
    } on AuthFailure catch (error) {
      if (generation == _operationGeneration &&
          (error.statusCode == 400 ||
              error.statusCode == 401 ||
              error.statusCode == 403)) {
        await _clear();
      }
      return false;
    } on Object {
      return false;
    }
  }

  /// Memutus akses lokal segera lalu mencoba mencabut sesi pada penyedia.
  Future<void> signOut() async {
    final token = _session?.accessToken;
    await _clear();
    if (token == null) return;
    try {
      await _transport
          .execute(
            CoreHttpRequest(
              method: 'POST',
              path: '/auth/v1/logout',
              headers: <String, String>{
                'apikey': _anonKey,
                'Authorization': 'Bearer $token',
              },
            ),
          )
          .timeout(_requestTimeout);
    } on Object {
      // Sesi lokal sudah dihapus meskipun jaringan tidak tersedia.
    }
  }

  Future<AuthSession> _authenticate({
    required String path,
    required Map<String, Object?> body,
    String? fallbackRefreshToken,
  }) async {
    final response = await _transport
        .execute(
          CoreHttpRequest(
            method: 'POST',
            path: path,
            headers: <String, String>{
              'apikey': _anonKey,
              'Content-Type': 'application/json',
            },
            body: body,
          ),
        )
        .timeout(_requestTimeout);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw AuthFailure(
        response.statusCode,
        _safeAuthMessage(response.statusCode),
        errorCode: _errorCodeFromBody(response.body),
      );
    }
    return _sessionFromPayload(
      response.body,
      fallbackRefreshToken: fallbackRefreshToken,
    );
  }

  Future<void> _replace(AuthSession next) async {
    final generation = _operationGeneration;
    await _storeOperation(() => _store.write(next));
    if (generation != _operationGeneration) return;
    final changed = _session == null || _session?.userId != next.userId;
    _session = next;
    _accessRevoked = false;
    if (changed) {
      _accountGeneration++;
      notifyListeners();
    }
  }

  Future<void> _clear() async {
    _operationGeneration++;
    _refreshing = null;
    _session = null;
    _accountGeneration++;
    notifyListeners();
    try {
      await _storeOperation(_store.clear);
    } on Object {
      // State memori tetap terputus ketika fasilitas penyimpanan gagal.
    }
  }

  AuthSession _sessionFromPayload(
    Object? payload, {
    String? fallbackRefreshToken,
  }) {
    final value = _objectMap(payload);
    final accessToken = _string(value['access_token']);
    final refreshToken =
        _string(value['refresh_token']) ?? _string(fallbackRefreshToken);
    if (accessToken == null || refreshToken == null) {
      throw const AuthFailure(500, 'Authentication response is invalid.');
    }

    final now = DateTime.now().toUtc();
    final expiresAtSeconds = _number(value['expires_at']);
    final expiresInSeconds = _number(value['expires_in']);
    final expiresAt = expiresAtSeconds != null
        ? DateTime.fromMillisecondsSinceEpoch(
            (expiresAtSeconds * 1000).round(),
            isUtc: true,
          )
        : now.add(Duration(seconds: (expiresInSeconds ?? 3600).round()));
    final user = value['user'];
    final userId = user is Map ? _string(user['id']) : null;
    return AuthSession(
      accessToken: accessToken,
      refreshToken: refreshToken,
      expiresAtUtc: expiresAt,
      userId: userId,
      email: user is Map ? _string(user['email']) : null,
    );
  }

  static String _safeAuthMessage(int statusCode) {
    if (statusCode == 400 || statusCode == 401) {
      return 'Email atau kata sandi tidak valid.';
    }
    if (statusCode == 429) return 'Percobaan masuk terlalu sering.';
    if (statusCode >= 500) return 'Layanan autentikasi sedang tidak tersedia.';
    return 'Autentikasi belum dapat diselesaikan.';
  }

  static Map<String, Object?> _objectMap(Object? value) {
    try {
      return requireJsonObject(value);
    } on FormatException {
      throw const AuthFailure(500, 'Authentication response is invalid.');
    }
  }

  /// Membaca peta JSON dengan aman tanpa melempar saat bentuk tidak sesuai.
  static Map<String, Object?>? _tryObjectMap(Object? value) {
    try {
      return requireJsonObject(value);
    } on FormatException {
      return null;
    }
  }

  /// Mengambil kode galat penyedia untuk klasifikasi internal yang aman.
  static String? _errorCodeFromBody(Object? body) {
    final value = _tryObjectMap(body);
    if (value == null) return null;
    for (final candidate in <Object?>[
      value['error_code'],
      value['error'],
      value['code'],
      value['msg'],
    ]) {
      if (candidate is String && candidate.trim().isNotEmpty) {
        return candidate.trim().toLowerCase();
      }
    }
    return null;
  }

  static String? _string(Object? value) =>
      value is String && value.trim().isNotEmpty ? value : null;

  static num? _number(Object? value) => value is num ? value : null;
}
