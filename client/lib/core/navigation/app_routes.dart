// Purpose: define the allowlisted mobile route registry and safe route guard.
// Security boundary: invalid, unauthenticated, or cross-scope resource routes
// resolve to a generic safe state without revealing resource existence.

class AppRoutes {
  static const login = '/login';
  static const legacyOnboarding = '/onboarding';

  /// Retained as a source-compatible alias while all guard redirects now use
  /// the login-only route.
  static const onboarding = '/onboarding';
  static const today = '/today';
  static const pending = '/pending';
  static const library = '/library';
  static const settings = '/settings';
  static const notifications = '/notifications';
  static const manualArxiv = '/papers/manual';
  static const audit = '/audit';
  static const explore = '/explore';
  static const accessRevoked = '/access-revoked';
  static const reportGenerationPrefix = '/reports/generate/';

  static String report(String reportId) => '/reports/$reportId';

  static String reportGenerate(String paperId) =>
      '$reportGenerationPrefix$paperId';

  static String export(String jobId) => '/export/$jobId';

  static String triage(String paperId) => '/today/triage/$paperId';

  static String dailyListHistory(String date) => '/daily-lists/$date';
}

class SessionState {
  const SessionState({
    required this.isActive,
    this.isSetupComplete = true,
    this.scopedResourceIds = const {},
    this.allowServerScopedResources = false,
  });

  final bool isActive;
  final bool isSetupComplete;
  final Set<String> scopedResourceIds;
  final bool allowServerScopedResources;

  bool canAccess(String resourceId) => scopedResourceIds.contains(resourceId);

  SessionState copyWith({
    bool? isActive,
    bool? isSetupComplete,
    Set<String>? scopedResourceIds,
    bool? allowServerScopedResources,
  }) {
    return SessionState(
      isActive: isActive ?? this.isActive,
      isSetupComplete: isSetupComplete ?? this.isSetupComplete,
      scopedResourceIds: scopedResourceIds ?? this.scopedResourceIds,
      allowServerScopedResources:
          allowServerScopedResources ?? this.allowServerScopedResources,
    );
  }
}

enum RouteDecisionKind { allow, redirect, notFound }

class RouteDecision {
  const RouteDecision({required this.kind, required this.path});

  final RouteDecisionKind kind;
  final String path;
}

class RouteGuard {
  static final RegExp _reportRoute = RegExp(r'^/reports/([0-9a-fA-F-]{36})$');
  static final RegExp _reportGenerationRoute = RegExp(
    r'^/reports/generate/([0-9a-fA-F-]{36})$',
  );
  static final RegExp _exportRoute = RegExp(r'^/export/([0-9a-fA-F-]{36})$');
  static final RegExp _triageRoute = RegExp(
    r'^/today/triage/([0-9a-fA-F-]{36})$',
  );

  static const _protectedRoutes = <String>{
    AppRoutes.today,
    AppRoutes.pending,
    AppRoutes.library,
    AppRoutes.settings,
    AppRoutes.notifications,
    AppRoutes.manualArxiv,
    AppRoutes.audit,
    AppRoutes.explore,
  };

  RouteDecision resolve(String path, SessionState session) {
    if (path == AppRoutes.legacyOnboarding) {
      return const RouteDecision(
        kind: RouteDecisionKind.redirect,
        path: AppRoutes.login,
      );
    }
    if (path == AppRoutes.login) {
      return const RouteDecision(
        kind: RouteDecisionKind.allow,
        path: AppRoutes.login,
      );
    }
    if (path == AppRoutes.accessRevoked) {
      return const RouteDecision(
        kind: RouteDecisionKind.allow,
        path: AppRoutes.accessRevoked,
      );
    }
    if (!session.isActive) {
      return const RouteDecision(
        kind: RouteDecisionKind.redirect,
        path: AppRoutes.login,
      );
    }
    if (session.isActive && session.isSetupComplete) {
      if (_protectedRoutes.contains(path)) {
        return RouteDecision(kind: RouteDecisionKind.allow, path: path);
      }
      if (path.startsWith(AppRoutes.library)) {
        return const RouteDecision(kind: RouteDecisionKind.allow, path: AppRoutes.library);
      }
      if (path.startsWith('/daily-lists/')) {
        return RouteDecision(kind: RouteDecisionKind.allow, path: path);
      }
      if (path.startsWith('/papers/')) {
        return const RouteDecision(kind: RouteDecisionKind.allow, path: AppRoutes.pending);
      }
    }
    if (_protectedRoutes.contains(path)) {
      return const RouteDecision(
        kind: RouteDecisionKind.redirect,
        path: AppRoutes.login,
      );
    }
    final reportMatch = _reportRoute.firstMatch(path);
    final reportGenerationMatch = _reportGenerationRoute.firstMatch(path);
    final exportMatch = _exportRoute.firstMatch(path);
    final triageMatch = _triageRoute.firstMatch(path);
    final resourceId =
        reportMatch?.group(1) ??
        reportGenerationMatch?.group(1) ??
        exportMatch?.group(1) ??
        triageMatch?.group(1);
    if (resourceId != null &&
        (session.canAccess(resourceId) ||
            (session.isActive && session.allowServerScopedResources))) {
      return RouteDecision(kind: RouteDecisionKind.allow, path: path);
    }
    return const RouteDecision(
      kind: RouteDecisionKind.notFound,
      path: '/not-found',
    );
  }
}
