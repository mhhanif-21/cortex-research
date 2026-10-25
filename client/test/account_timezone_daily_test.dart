// Memverifikasi Today dan fallback kalender menurut zona akun termasuk batas DST.

import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/utils/account_calendar.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_repository.dart';
import 'package:cortex_research_client/features/today/core_today_repository.dart';

import 'support/fake_core_api_client.dart';

/// Membentuk metadata request terisolasi tanpa scope atau token produksi.
ApiRequestMetadata _metadata({String? idempotencyKey}) =>
    const ApiRequestMetadata(correlationId: 'account-calendar');

void main() {
  for (final scenario
      in <({String zone, String instant, String today, String yesterday})>[
        (
          zone: 'Asia/Jakarta',
          instant: '2026-10-21T18:00:00Z',
          today: '2026-10-22',
          yesterday: '2026-10-21',
        ),
        (
          zone: 'America/Los_Angeles',
          instant: '2026-10-21T01:00:00Z',
          today: '2026-10-20',
          yesterday: '2026-10-19',
        ),
        (
          zone: 'America/New_York',
          instant: '2026-03-09T04:30:00Z',
          today: '2026-03-09',
          yesterday: '2026-03-08',
        ),
        (
          zone: 'America/New_York',
          instant: '2026-11-02T05:30:00Z',
          today: '2026-11-02',
          yesterday: '2026-11-01',
        ),
        (
          zone: 'Pacific/Kiritimati',
          instant: '2026-12-31T11:00:00Z',
          today: '2027-01-01',
          yesterday: '2026-12-31',
        ),
        (
          zone: 'US/Aleutian',
          instant: '2026-10-21T01:00:00Z',
          today: '2026-10-20',
          yesterday: '2026-10-19',
        ),
        (
          zone: 'UTC',
          instant: '2026-01-01T00:00:00Z',
          today: '2026-01-01',
          yesterday: '2025-12-31',
        ),
      ]) {
    test(
      '${scenario.zone} ${scenario.instant} resolves both daily repositories and yesterday once',
      () async {
        for (final workflow in [true, false]) {
          final client = FakeCoreApiClient()
            ..respondWith<Object?>(
              '/v1/settings',
              ApiResult<Object?>.success({'timezone': scenario.zone}),
            )
            ..respondWith<Object?>(
              '/v1/daily-lists/${scenario.today}',
              ApiResult<Object?>.success({'items': []}),
            )
            ..respondWith<Object?>(
              '/v1/daily-lists/${scenario.yesterday}',
              ApiResult<Object?>.success({'items': []}),
            );
          final now = DateTime.parse(scenario.instant);
          if (workflow) {
            final result = await CoreWorkflowRepository(
              client: client,
              metadataFactory: _metadata,
              nowUtc: () => now,
            ).loadToday();
            expect(result.state, CoreWorkflowState.empty);
          } else {
            final result = await CoreTodayRepository(
              client: client,
              metadataFactory: _metadata,
              nowUtc: () => now,
            ).refresh();
            expect(result.isSuccess, isTrue);
          }
          expect(client.requests.map((request) => request.path), [
            '/v1/settings',
            '/v1/daily-lists/${scenario.today}',
            '/v1/daily-lists/${scenario.yesterday}',
          ]);
        }
      },
    );
  }

  test('DST spring and fall offsets follow the IANA transition', () {
    expect(
      AccountCalendar.localTime(
        DateTime.parse('2026-03-08T06:59:00Z'),
        'America/New_York',
      ).hour,
      1,
    );
    expect(
      AccountCalendar.localTime(
        DateTime.parse('2026-03-08T07:00:00Z'),
        'America/New_York',
      ).hour,
      3,
    );
    expect(
      AccountCalendar.localTime(
        DateTime.parse('2026-11-01T05:30:00Z'),
        'America/New_York',
      ).timeZoneOffset,
      const Duration(hours: -4),
    );
    expect(
      AccountCalendar.localTime(
        DateTime.parse('2026-11-01T06:30:00Z'),
        'America/New_York',
      ).timeZoneOffset,
      const Duration(hours: -5),
    );
  });

  test(
    'missing daily list uses the same captured account day for its single fallback',
    () async {
      final client = FakeCoreApiClient()
        ..respondWith<Object?>(
          '/v1/settings',
          ApiResult<Object?>.success({'timezone': 'America/New_York'}),
        )
        ..respondWith<Object?>(
          '/v1/daily-lists/2026-03-09',
          ApiResult<Object?>.failure(ApiError.fromStatusCode(404)),
        )
        ..respondWith<Object?>(
          '/v1/daily-lists/2026-03-08',
          ApiResult<Object?>.failure(ApiError.fromStatusCode(404)),
        );
      final result = await CoreWorkflowRepository(
        client: client,
        metadataFactory: _metadata,
        nowUtc: () => DateTime.parse('2026-03-09T04:30:00Z'),
      ).loadToday();
      expect(result.state, CoreWorkflowState.empty);
      expect(client.requests, hasLength(3));
    },
  );

  test(
    'timezone setting changes are read again on the next implicit request',
    () async {
      final client = FakeCoreApiClient()
        ..respondWith<Object?>(
          '/v1/settings',
          ApiResult<Object?>.success({'timezone': 'Asia/Jakarta'}),
        )
        ..respondWith<Object?>(
          '/v1/daily-lists/2026-10-21',
          ApiResult<Object?>.success({'items': []}),
        )
        ..respondWith<Object?>(
          '/v1/daily-lists/2026-10-20',
          ApiResult<Object?>.success({'items': []}),
        )
        ..respondWith<Object?>(
          '/v1/daily-lists/2026-10-19',
          ApiResult<Object?>.success({'items': []}),
        );
      final repository = CoreWorkflowRepository(
        client: client,
        metadataFactory: _metadata,
        nowUtc: () => DateTime.parse('2026-10-21T01:00:00Z'),
      );
      await repository.loadToday();
      client.respondWith<Object?>(
        '/v1/settings',
        ApiResult<Object?>.success({'timezone': 'America/Los_Angeles'}),
      );
      await repository.loadToday();
      expect(client.requests.map((request) => request.path), [
        '/v1/settings',
        '/v1/daily-lists/2026-10-21',
        '/v1/daily-lists/2026-10-20',
        '/v1/settings',
        '/v1/daily-lists/2026-10-20',
        '/v1/daily-lists/2026-10-19',
      ]);
    },
  );

  test(
    'explicit history date neither resolves timezone nor falls back to another date',
    () async {
      final client = FakeCoreApiClient()
        ..respondWith<Object?>(
          '/v1/daily-lists/2026-09-20',
          ApiResult<Object?>.success({'items': []}),
        );
      await CoreWorkflowRepository(
        client: client,
        metadataFactory: _metadata,
      ).loadToday(targetDate: '2026-09-20');
      await CoreTodayRepository(
        client: client,
        metadataFactory: _metadata,
      ).refresh(targetDate: '2026-09-20');
      expect(
        client.requests.map((request) => request.path),
        List.filled(2, '/v1/daily-lists/2026-09-20'),
      );
    },
  );

  for (final error in [
    ApiError.fromStatusCode(401),
    ApiError.fromStatusCode(403),
    ApiError.offline(),
  ]) {
    test(
      'settings ${error.kind.name} does not silently guess a Jakarta date',
      () async {
        final client = FakeCoreApiClient()
          ..respondWith<Object?>(
            '/v1/settings',
            ApiResult<Object?>.failure(error),
          );
        final result = await CoreWorkflowRepository(
          client: client,
          metadataFactory: _metadata,
        ).loadToday();
        expect(result.isReady, isFalse);
        expect(client.requests.single.path, '/v1/settings');
      },
    );
  }
}
