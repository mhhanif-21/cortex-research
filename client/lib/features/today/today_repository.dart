// Purpose: separate Today cache and refresh sources from presentation state.
// Boundary: this MVP uses deterministic local fixtures; production storage/API
// adapters remain later integration work.

import '../../core/api/api_models.dart';
import 'today_models.dart';

abstract interface class TodayRepository {
  Future<List<DailyPaper>> loadCached();

  Future<ApiResult<TodaySnapshot>> refresh({String? targetDate});
}

class FakeTodayRepository implements TodayRepository {
  FakeTodayRepository({List<DailyPaper>? cachedPapers, this.refreshHandler})
      : cachedPapers = List<DailyPaper>.unmodifiable(cachedPapers ?? TodayFixtures.papers());

  final List<DailyPaper> cachedPapers;
  final Future<ApiResult<TodaySnapshot>> Function()? refreshHandler;
  int refreshCalls = 0;

  @override
  Future<List<DailyPaper>> loadCached() async => cachedPapers;

  @override
  Future<ApiResult<TodaySnapshot>> refresh({String? targetDate}) async {
    refreshCalls += 1;
    if (refreshHandler != null) {
      return refreshHandler!();
    }
    return ApiResult.success(
      TodaySnapshot(
        papers: cachedPapers,
        fetchedAtUtc: DateTime.utc(2026, 8, 17, 1),
      ),
    );
  }
}
