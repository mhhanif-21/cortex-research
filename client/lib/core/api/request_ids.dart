// Purpose: menghasilkan pengenal korelasi dan idempotensi yang aman protokol.
// Pengenal bersifat opaque tanpa data pengguna atau penyedia, aman dikirim ke Core untuk pelacakan dan deduplikasi.

import 'dart:math';

final Random _secureRandom = Random.secure();

/// Returns a UUID v4 suitable for the Core `X-Correlation-ID` header.
String newCorrelationId() {
  final bytes = List<int>.generate(16, (_) => _secureRandom.nextInt(256));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  final hex = bytes.map((value) => value.toRadixString(16).padLeft(2, '0'));
  final value = hex.join();
  return '${value.substring(0, 8)}-${value.substring(8, 12)}-'
      '${value.substring(12, 16)}-${value.substring(16, 20)}-'
      '${value.substring(20)}';
}

/// Returns a stable-enough opaque key for a client mutation.
String newIdempotencyKey(String prefix) =>
    '$prefix-${newCorrelationId()}-${DateTime.now().microsecondsSinceEpoch}';

/// Pola regex UUID kanonik yang dipakai parser, rute, dan validator klien.
const String uuidPattern =
    r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}';

final RegExp _uuidRegex = RegExp('^$uuidPattern\$');

/// Memvalidasi string UUID kanonik yang dipakai seluruh klien.
bool isUuidValue(String value) => _uuidRegex.hasMatch(value);
