// Menghitung hari akun memakai zona IANA yang berasal dari pengaturan Core.

import 'package:timezone/data/latest_all.dart' as data;
import 'package:timezone/timezone.dart' as tz;

import '../api/api_models.dart';
import '../api/core_api_client.dart';
import '../api/json_codec.dart';
import 'date_time.dart';

/// Menahan tanggal hari ini dan kemarin dari satu pembacaan jam yang konsisten.
class AccountDay {
  /// Membentuk tanggal kalender tanpa mengurangi 24 jam dari instant berzona DST.
  AccountDay(DateTime local)
    : today = formatDateYmd(local),
      yesterday = formatDateYmd(
        DateTime.utc(local.year, local.month, local.day - 1),
      );
  final String today;
  final String yesterday;
}

/// Membaca zona akun setiap pemuatan implisit agar perubahan pengaturan langsung berlaku.
class AccountCalendar {
  /// Mengikat kalender pada client akun yang sama dengan repositori pemakainya.
  AccountCalendar({
    required CoreApiClient client,
    required ApiRequestMetadata Function() metadata,
    DateTime Function()? nowUtc,
  }) : _client = client,
       _metadata = metadata,
       _nowUtc = nowUtc ?? (() => DateTime.now().toUtc());
  final CoreApiClient _client;
  final ApiRequestMetadata Function() _metadata;
  final DateTime Function() _nowUtc;
  static bool _initialized = false;

  /// Mengubah waktu UTC ke zona IANA dengan fallback yang sama seperti scheduler.
  static DateTime localTime(DateTime instant, String timezone) {
    if (!_initialized) {
      data.initializeTimeZones();
      _initialized = true;
    }
    tz.Location location;
    try {
      location = tz.getLocation(timezone.trim());
    } on tz.LocationNotFoundException {
      location = tz.getLocation('Asia/Jakarta');
    }
    return tz.TZDateTime.from(instant.toUtc(), location);
  }

  /// Memastikan kegagalan pengaturan tidak diam-diam meminta tanggal WIB yang salah.
  Future<ApiResult<AccountDay>> loadDay() async {
    final response = await _client.fetch<Object?>(
      ApiQuery<Object?>(path: '/v1/settings', metadata: _metadata()),
    );
    if (!response.isSuccess) {
      return ApiResult<AccountDay>.failure(response.error!);
    }
    try {
      final timezone = requireJsonString(
        requireJsonObject(response.value),
        'timezone',
      );
      return ApiResult<AccountDay>.success(
        AccountDay(localTime(_nowUtc(), timezone)),
      );
    } on FormatException {
      return ApiResult<AccountDay>.failure(ApiError.fromStatusCode(500));
    }
  }
}
