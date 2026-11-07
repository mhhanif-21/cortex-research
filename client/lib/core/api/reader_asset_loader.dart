// Mengambil gambar privat melalui satu redirect Storage yang diperiksa eksplisit.

import 'dart:async';
import 'dart:typed_data';

import 'package:http/http.dart' as http;

import '../auth/supabase_auth.dart';
import 'request_ids.dart';

/// Memuat byte gambar terbatas pada origin Core dan masa hidup akun peminta.
class ReaderAssetLoader {
  /// Mengikat transport gambar pada generasi akun, bukan snapshot bearer.
  ReaderAssetLoader({
    required this.baseUri,
    required this.session,
    this.storageUri,
    this.studioRoomId,
    http.Client? client,
    this.maxBytes = 8 * 1024 * 1024,
    this.timeout = const Duration(seconds: 30),
  }) : _client = client ?? http.Client(),
       _generation = session.accountGeneration;
  final Uri baseUri;
  final Uri? storageUri;
  final String? studioRoomId;
  final SupabaseAuthSessionManager session;
  final http.Client _client;
  final int _generation;
  final int maxBytes;
  final Duration timeout;
  bool _closed = false;
  final _activeRequests = <Completer<void>>{};

  /// Menolak origin asing, query bertanda tangan, dan path selain aset report.
  bool _allowed(Uri uri) =>
      uri.origin == baseUri.origin &&
      uri.userInfo.isEmpty &&
      !uri.hasQuery &&
      !uri.hasFragment &&
      RegExp(
        studioRoomId == null
            ? '^/v1/reports/$uuidPattern/assets/$uuidPattern\$'
            : '^/v1/format-studio/rooms/${RegExp.escape(studioRoomId!)}/assets/$uuidPattern\$',
      ).hasMatch(uri.path);

  /// Membatasi tujuan signed URL ke endpoint object Storage proyek yang sama.
  bool _allowedStorage(Uri uri) {
    final configured = storageUri;
    final segments = uri.pathSegments;
    return configured != null &&
        uri.scheme == 'https' &&
        uri.origin == configured.origin &&
        uri.userInfo.isEmpty &&
        !uri.hasFragment &&
        segments.length >= 6 &&
        segments.take(4).join('/') == 'storage/v1/object/sign' &&
        segments
            .skip(4)
            .every(
              (part) =>
                  part.isNotEmpty &&
                  part != '.' &&
                  part != '..' &&
                  !part.contains('/') &&
                  !part.contains('\\'),
            ) &&
        (uri.queryParameters['token']?.isNotEmpty ?? false);
  }

  /// Memastikan byte dari akun lama tidak diteruskan ke widget gambar.
  void _checkAccount() {
    if (_closed || _generation != session.accountGeneration) {
      throw StateError('Image session is no longer active.');
    }
  }

  /// Memuat gambar dan mengulang paling banyak sekali setelah penolakan bearer.
  Future<Uint8List> load(Uri uri) async {
    if (!_allowed(uri)) {
      throw const FormatException('Image address is not allowed.');
    }
    final aborted = Completer<void>();
    _activeRequests.add(aborted);
    final deadline = Timer(timeout, () {
      if (!aborted.isCompleted) aborted.complete();
    });
    try {
      return await _load(uri, aborted.future).timeout(timeout);
    } finally {
      deadline.cancel();
      if (!aborted.isCompleted) aborted.complete();
      _activeRequests.remove(aborted);
    }
  }

  /// Membaca stream dengan batas byte, tipe gambar, dan redirect tertutup.
  Future<Uint8List> _load(Uri uri, Future<void> aborted) async {
    _checkAccount();
    if (!await session.ensureUsable()) {
      throw StateError('Image session is unavailable.');
    }
    for (var attempt = 0; attempt < 2; attempt++) {
      _checkAccount();
      final token = session.accessToken;
      final request = http.AbortableRequest('GET', uri, abortTrigger: aborted)
        ..followRedirects = false
        ..headers['Authorization'] = 'Bearer $token';
      var response = await _client.send(request).timeout(timeout);
      _checkAccount();
      if (response.statusCode == 401 && attempt == 0) {
        await response.stream.listen(null).cancel();
        final refreshed =
            token != session.accessToken || await session.refresh();
        if (refreshed) continue;
        throw StateError('Image session could not be refreshed.');
      }
      if (response.statusCode == 307) {
        final location = response.headers['location'];
        await response.stream.listen(null).cancel();
        final target = location == null ? null : Uri.tryParse(location);
        if (target == null || !_allowedStorage(target)) {
          throw const FormatException('Image redirect is not allowed.');
        }
        _checkAccount();
        final download = http.AbortableRequest(
          'GET',
          target,
          abortTrigger: aborted,
        )..followRedirects = false;
        response = await _client.send(download).timeout(timeout);
        _checkAccount();
      }
      if (response.statusCode != 200) {
        await response.stream.listen(null).cancel();
        throw StateError('Image could not be loaded.');
      }
      final type = response.headers['content-type']
          ?.split(';')
          .first
          .trim()
          .toLowerCase();
      if (!const {
            'image/jpeg',
            'image/png',
            'image/webp',
            'image/gif',
          }.contains(type) ||
          (response.contentLength ?? 0) > maxBytes) {
        await response.stream.listen(null).cancel();
        throw const FormatException('Image payload is not supported.');
      }
      final bytes = BytesBuilder(copy: false);
      await for (final chunk in response.stream.timeout(timeout)) {
        _checkAccount();
        if (bytes.length + chunk.length > maxBytes) {
          throw const FormatException('Image is too large.');
        }
        bytes.add(chunk);
      }
      _checkAccount();
      if (bytes.isEmpty) throw const FormatException('Image is empty.');
      return bytes.takeBytes();
    }
    throw StateError('Image access was denied.');
  }

  /// Mengakhiri koneksi gambar ketika scope akun dibuang.
  void close() {
    _closed = true;
    for (final aborted in _activeRequests) {
      if (!aborted.isCompleted) aborted.complete();
    }
    _client.close();
  }
}
