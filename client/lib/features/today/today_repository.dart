// Purpose: memisahkan sumber cache dan penyegaran Today dari state presentasi.
// MVP ini memakai fixture lokal deterministik; penyimpanan dan adaptor API produksi tetap pekerjaan integrasi lanjutan.

import '../../core/api/api_models.dart';
import 'today_models.dart';

abstract interface class TodayRepository {
  Future<List<DailyPaper>> loadCached();

  Future<ApiResult<TodaySnapshot>> refresh({String? targetDate});
}
