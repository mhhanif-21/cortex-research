// Helper kanonik dekode payload JSON agar repositori klien tidak menyalin logika yang sama.

import 'dart:convert';

import 'request_ids.dart';

/// Mengubah nilai menjadi map JSON bertipe aman; melempar FormatException bila tidak valid.
Map<String, Object?> requireJsonObject(Object? value) {
  if (value is Map<String, Object?>) return value;
  if (value is! Map) throw FormatException('Expected JSON object');
  final result = <String, Object?>{};
  for (final entry in value.entries) {
    if (entry.key is! String) {
      throw FormatException('Expected JSON string keys');
    }
    result[entry.key as String] = entry.value;
  }
  return result;
}

/// Mengembalikan map kosong untuk nilai null; selain itu memakai aturan requireJsonObject.
Map<String, Object?> requireJsonObjectOrEmpty(Object? value) {
  if (value == null) return const <String, Object?>{};
  return requireJsonObject(value);
}

/// Membaca map JSON secara toleran; map kosong bila nilai bukan objek.
Map<String, Object?> readJsonObject(Object? value) {
  if (value is! Map) return const <String, Object?>{};
  final result = <String, Object?>{};
  for (final entry in value.entries) {
    if (entry.key is String) result[entry.key as String] = entry.value;
  }
  return result;
}

/// Mengambil string wajib yang tidak kosong; melempar FormatException bila tidak valid.
String requireJsonString(Map<String, Object?> value, String key) {
  final item = value[key];
  if (item is! String || item.trim().isEmpty) {
    throw FormatException('Expected non-empty string at $key');
  }
  return item.trim();
}

/// Mengambil string opsional; null hanya bila field tidak ada, selain itu wajib valid.
String? requireJsonStringOrNull(Map<String, Object?> value, String key) {
  if (value[key] == null) return null;
  return requireJsonString(value, key);
}

/// Mengambil string opsional yang bila ada wajib bertipe string; kosong menjadi null.
String? requireJsonNullableString(Map<String, Object?> value, String key) {
  final item = value[key];
  if (item == null) return null;
  if (item is! String) {
    throw FormatException('Expected string at $key');
  }
  final trimmed = item.trim();
  return trimmed.isEmpty ? null : trimmed;
}

/// Mengambil string secara toleran; null bila field tidak ada, kosong, atau bukan string.
String? readJsonString(Map<String, Object?> value, String key) =>
    readJsonStringValue(value[key]);

/// Membaca nilai string secara toleran; null bila bukan string atau kosong.
String? readJsonStringValue(Object? value) {
  if (value is! String) return null;
  final trimmed = value.trim();
  return trimmed.isEmpty ? null : trimmed;
}

/// Mengambil integer wajib; melempar FormatException bila field bukan integer.
int requireJsonInt(Map<String, Object?> value, String key) {
  final item = value[key];
  if (item is! int) throw FormatException('Expected int at $key');
  return item;
}

/// Mengambil integer opsional; melempar FormatException bila ada tetapi bukan integer.
int? requireJsonIntOrNull(Map<String, Object?> value, String key) {
  if (value[key] == null) return null;
  return requireJsonInt(value, key);
}

/// Mengambil UUID wajib; melempar FormatException bila tidak sesuai format kanonik.
String requireJsonUuid(Map<String, Object?> value, String key) {
  final candidate = requireJsonString(value, key);
  if (!isUuidValue(candidate)) {
    throw FormatException('Expected UUID at $key');
  }
  return candidate;
}

/// Mengambil UUID opsional; null hanya bila field tidak ada.
String? requireJsonUuidOrNull(Map<String, Object?> value, String key) {
  if (value[key] == null) return null;
  return requireJsonUuid(value, key);
}

/// Mengambil UUID opsional secara toleran; null bila bukan string UUID valid.
String? readJsonUuid(Map<String, Object?> value, String key) {
  final item = value[key];
  if (item is! String || !isUuidValue(item)) return null;
  return item;
}

/// Mengambil timestamp wajib sebagai UTC; melempar FormatException bila tidak dapat diparse.
DateTime requireJsonDateTimeUtc(Map<String, Object?> value, String key) {
  final parsed = DateTime.tryParse(requireJsonString(value, key));
  if (parsed == null) {
    throw FormatException('Expected ISO-8601 timestamp at $key');
  }
  return parsed.toUtc();
}

/// Mengambil timestamp opsional sebagai UTC; null hanya bila field tidak ada.
DateTime? requireJsonDateTimeUtcOrNull(Map<String, Object?> value, String key) {
  if (value[key] == null) return null;
  return requireJsonDateTimeUtc(value, key);
}

/// Mengambil timestamp secara toleran; null bila field hilang, bukan string, atau tidak valid.
DateTime? readJsonDateTimeUtc(Map<String, Object?> value, String key) {
  final item = value[key];
  if (item is! String) return null;
  return DateTime.tryParse(item)?.toUtc();
}

/// Mendekode daftar string JSON yang mungkin berupa list atau string berisi array.
List<String> jsonStringList(Object? value) {
  if (value == null) return const <String>[];
  if (value is String) {
    final trimmed = value.trim();
    if (trimmed.startsWith('[') && trimmed.endsWith(']')) {
      final decoded = decodeJsonStringList(trimmed);
      if (decoded != null) return decoded;
    }
    return trimmed.isEmpty
        ? const <String>[]
        : List<String>.unmodifiable(<String>[trimmed]);
  }
  if (value is! List) return const <String>[];
  final items = value
      .map((item) => item?.toString().trim() ?? '')
      .where((item) => item.isNotEmpty)
      .toList();
  if (items.length > 3 &&
      items.first == '[' &&
      (items.contains('"') || items.contains("'"))) {
    final decoded = decodeJsonStringList(items.join(''));
    if (decoded != null) return decoded;
  }
  return List<String>.unmodifiable(items);
}

/// Mendekode daftar string wajib; melempar FormatException bila tipe tidak didukung.
List<String> requireJsonStringList(Object? value) {
  if (value is String || value is List) return jsonStringList(value);
  throw FormatException('Expected list of strings');
}

/// Mencoba mendekode string JSON menjadi daftar string; null bila bukan array valid.
List<String>? decodeJsonStringList(String source) {
  try {
    final decoded = jsonDecode(source);
    if (decoded is! List) return null;
    return List<String>.unmodifiable(
      decoded
          .map((item) => item?.toString().trim() ?? '')
          .where((item) => item.isNotEmpty),
    );
  } on FormatException {
    return null;
  }
}
