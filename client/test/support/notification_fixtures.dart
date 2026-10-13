// Fixture bersama pengujian notifikasi, lencana shell, dan alasan audit.
// Boundary: data deterministik pengujian; tidak pernah dikompilasi ke produksi.

import 'package:cortex_research_client/core/api/api_models.dart';

/// Metadata permintaan deterministik untuk repository workflow pada pengujian.
ApiRequestMetadata notificationMetadata({String? idempotencyKey}) {
  return ApiRequestMetadata(
    correlationId: 'correlation-1',
    idempotencyKey: idempotencyKey,
  );
}

/// Membangun satu item notifikasi backend lengkap dengan metadata umur 24 jam.
Map<String, Object?> backendNotificationItem({
  required String id,
  required String eventType,
  required String title,
  required String body,
  required String deepLink,
  String? readAt,
  List<String> paperTitles = const <String>[],
}) {
  return <String, Object?>{
    'id': id,
    'event_type': eventType,
    'title': title,
    'body': body,
    'deep_link': deepLink,
    'correlation_id': 'correlation-1',
    'created_at': '2026-08-17T00:00:00Z',
    'age_hours': 3,
    'is_expired': false,
    'read_at': readAt,
    'paper_titles': paperTitles,
  };
}
