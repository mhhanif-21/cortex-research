// Purpose: implement CLS-048 notification ingestion, deduplication, and routing.

import '../../core/navigation/app_routes.dart';
import 'notification_deeplink.dart';
import 'notification_models.dart';
import 'notification_repository.dart';

class NotificationHandler {
  NotificationHandler({
    required NotificationRepository repository,
    NotificationDeepLinkAuthorizer? authorizer,
  })  : _repository = repository,
        _authorizer = authorizer ?? NotificationDeepLinkAuthorizer();

  final NotificationRepository _repository;
  final NotificationDeepLinkAuthorizer _authorizer;

  Future<NotificationPayloadResult> handle(
    Map<String, Object?> payload, {
    required bool pushSucceeds,
  }) async {
    final result = NotificationEvent.tryParse(payload);
    if (!result.isValid) return result;
    await _repository.persistBeforePush(
      result.event!,
      pushSucceeds: pushSucceeds,
    );
    return result;
  }

  NotificationDeepLinkDecision authorize(
    NotificationEvent event,
    SessionState session,
  ) {
    return _authorizer.authorize(event.deepLink, session);
  }
}
