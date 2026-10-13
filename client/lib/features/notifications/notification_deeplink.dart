// Purpose: menguraikan dan mengotorisasi daftar izin deep-link notifikasi.
// Target tidak valid atau lintas cakupan menjadi status aman generik.

import '../../core/api/request_ids.dart';
import '../../core/navigation/app_routes.dart';
import 'notification_models.dart';

enum NotificationDeepLinkKind {
  today,
  dailyListHistory,
  pending,
  library,
  report,
  autonomousLibrary,
  accessRevoked,
  export,
}

class NotificationDeepLinkTarget {
  const NotificationDeepLinkTarget({
    required this.kind,
    required this.routeName,
    this.resourceId,
  });

  final NotificationDeepLinkKind kind;
  final String routeName;
  final String? resourceId;
}

class NotificationDeepLinkParser {
  NotificationDeepLinkTarget? parse(String rawLink) {
    final uri = Uri.tryParse(rawLink);
    if (uri == null || uri.scheme.isNotEmpty || uri.host.isNotEmpty) {
      return null;
    }
    if (uri.fragment.isNotEmpty) return null;

    if (uri.path == AppRoutes.today && uri.queryParameters.isEmpty) {
      return const NotificationDeepLinkTarget(
        kind: NotificationDeepLinkKind.today,
        routeName: AppRoutes.today,
      );
    }
    if (uri.path.startsWith('/daily-lists/')) {
      final dateStr = uri.path.substring('/daily-lists/'.length).trim();
      return NotificationDeepLinkTarget(
        kind: NotificationDeepLinkKind.dailyListHistory,
        routeName: AppRoutes.dailyListHistory(dateStr),
        resourceId: dateStr.isNotEmpty ? dateStr : null,
      );
    }
    if (uri.path == AppRoutes.pending || uri.path.startsWith('/papers/')) {
      return const NotificationDeepLinkTarget(
        kind: NotificationDeepLinkKind.pending,
        routeName: AppRoutes.pending,
      );
    }
    if (uri.path == AppRoutes.library) {
      if (uri.queryParameters.isEmpty) {
        return const NotificationDeepLinkTarget(
          kind: NotificationDeepLinkKind.library,
          routeName: AppRoutes.library,
        );
      }
      if (uri.queryParameters.length == 1 &&
          uri.queryParameters['source'] == 'autonomous') {
        return const NotificationDeepLinkTarget(
          kind: NotificationDeepLinkKind.autonomousLibrary,
          routeName: AppRoutes.library,
        );
      }
      return null;
    }
    if (uri.path == AppRoutes.accessRevoked && uri.queryParameters.isEmpty) {
      return const NotificationDeepLinkTarget(
        kind: NotificationDeepLinkKind.accessRevoked,
        routeName: AppRoutes.accessRevoked,
      );
    }
    if (uri.path.startsWith('/reports/') && uri.queryParameters.isEmpty) {
      final resourceId = uri.path.substring('/reports/'.length);
      if (isUuidValue(resourceId)) {
        return NotificationDeepLinkTarget(
          kind: NotificationDeepLinkKind.report,
          routeName: AppRoutes.report(resourceId),
          resourceId: resourceId,
        );
      }
    }
    if (uri.path.startsWith('/export/') && uri.queryParameters.isEmpty) {
      final resourceId = uri.path.substring('/export/'.length);
      if (isUuidValue(resourceId)) {
        return NotificationDeepLinkTarget(
          kind: NotificationDeepLinkKind.export,
          routeName: AppRoutes.export(resourceId),
          resourceId: resourceId,
        );
      }
    }
    return null;
  }
}

class NotificationDeepLinkDecision {
  const NotificationDeepLinkDecision._({
    required this.isAllowed,
    this.routeName,
    this.resourceId,
  });

  const NotificationDeepLinkDecision.allowed(
    String routeName, {
    String? resourceId,
  }) : this._(isAllowed: true, routeName: routeName, resourceId: resourceId);

  const NotificationDeepLinkDecision.safeFailure() : this._(isAllowed: false);

  final bool isAllowed;
  final String? routeName;
  final String? resourceId;
}

class NotificationDeepLinkAuthorizer {
  NotificationDeepLinkAuthorizer({
    NotificationDeepLinkParser? parser,
    RouteGuard? routeGuard,
  }) : _parser = parser ?? NotificationDeepLinkParser(),
       _routeGuard = routeGuard ?? RouteGuard();

  final NotificationDeepLinkParser _parser;
  final RouteGuard _routeGuard;

  NotificationDeepLinkDecision authorize(String rawLink, SessionState session) {
    final target = _parser.parse(rawLink);
    if (target == null) return const NotificationDeepLinkDecision.safeFailure();
    return _authorizeTarget(target, session);
  }

  /// Mengotorisasi event notifikasi dengan routing umur 24 jam untuk daftar harian.
  NotificationDeepLinkDecision authorizeEvent(
    NotificationEvent event,
    SessionState session,
  ) {
    final target = _parser.parse(event.deepLink);
    if (target == null) return const NotificationDeepLinkDecision.safeFailure();
    if (!event.isDailyListEvent) return _authorizeTarget(target, session);
    if (event.isExpiredDailyList) return _authorizeTarget(target, session);
    // Notifikasi daftar harian yang masih segar membuka halaman pemilihan paper;
    // metadata tanggal tetap diteruskan agar daftar yang dimuat sesuai deep link.
    return _authorizeResolved(target, AppRoutes.today, session);
  }

  NotificationDeepLinkDecision _authorizeTarget(
    NotificationDeepLinkTarget target,
    SessionState session,
  ) {
    return _authorizeResolved(target, target.routeName, session);
  }

  NotificationDeepLinkDecision _authorizeResolved(
    NotificationDeepLinkTarget target,
    String routeName,
    SessionState session,
  ) {
    final decision = _routeGuard.resolve(routeName, session);
    if (decision.kind != RouteDecisionKind.allow) {
      return const NotificationDeepLinkDecision.safeFailure();
    }
    return NotificationDeepLinkDecision.allowed(
      routeName,
      resourceId: target.resourceId,
    );
  }
}
