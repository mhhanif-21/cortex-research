// Purpose: parse and authorize the notification deep-link allowlist.
// Security boundary: invalid or cross-scope targets become a generic safe state.

import '../../core/navigation/app_routes.dart';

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
  static final RegExp _uuidPath = RegExp(r'^[0-9a-fA-F-]{36}$');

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
      if (_uuidPath.hasMatch(resourceId)) {
        return NotificationDeepLinkTarget(
          kind: NotificationDeepLinkKind.report,
          routeName: AppRoutes.report(resourceId),
          resourceId: resourceId,
        );
      }
    }
    if (uri.path.startsWith('/export/') && uri.queryParameters.isEmpty) {
      final resourceId = uri.path.substring('/export/'.length);
      if (_uuidPath.hasMatch(resourceId)) {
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

  const NotificationDeepLinkDecision.safeFailure()
      : this._(isAllowed: false);

  final bool isAllowed;
  final String? routeName;
  final String? resourceId;
}

class NotificationDeepLinkAuthorizer {
  NotificationDeepLinkAuthorizer({
    NotificationDeepLinkParser? parser,
    RouteGuard? routeGuard,
  })  : _parser = parser ?? NotificationDeepLinkParser(),
        _routeGuard = routeGuard ?? RouteGuard();

  final NotificationDeepLinkParser _parser;
  final RouteGuard _routeGuard;

  NotificationDeepLinkDecision authorize(
    String rawLink,
    SessionState session,
  ) {
    final target = _parser.parse(rawLink);
    if (target == null) return const NotificationDeepLinkDecision.safeFailure();
    final decision = _routeGuard.resolve(target.routeName, session);
    if (decision.kind != RouteDecisionKind.allow) {
      return const NotificationDeepLinkDecision.safeFailure();
    }
    return NotificationDeepLinkDecision.allowed(
      target.routeName,
      resourceId: target.resourceId,
    );
  }
}
