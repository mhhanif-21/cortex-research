// Bagian dari app.dart: resolusi permukaan rute aplikasi.

part of 'app.dart';

/// Rute yang dirender sebagai tab utama di dalam satu IndexedStack shell.
const _primaryTabPaths = <String>{
  AppRoutes.today,
  AppRoutes.pending,
  AppRoutes.library,
  AppRoutes.settings,
};

extension _RouteSurfaceBuilder on _CortexResearchAppState {
  Widget _buildRouteSurface(
    BuildContext context,
    String path,
    RouteDecision decision,
    Object? arguments,
  ) {
    if (decision.kind == RouteDecisionKind.redirect) {
      if (decision.path == AppRoutes.login) {
        return _buildLogin(context);
      }
      return const Scaffold(
        body: StatusView(
          label: 'Sign in required',
          message: 'Please sign in to continue.',
          icon: Icons.login,
        ),
      );
    }
    if (decision.kind == RouteDecisionKind.notFound) {
      return const Scaffold(
        body: StatusView(
          label: 'Not Found',
          message: 'This page is not available.',
          icon: Icons.search_off,
        ),
      );
    }
    if (decision.path == AppRoutes.login) {
      return _buildLogin(context);
    }
    if (path.startsWith(AppRoutes.reportGenerationPrefix)) {
      return _buildReportGeneration(context, path, arguments);
    }
    if (path.startsWith('/reports/')) {
      final reportId = path.substring('/reports/'.length);
      return ReaderScreen(
        viewModel: ReaderViewModel(
          repository: _readerRepository(),
          reportId: reportId,
          preferencesStore: _readerPreferences,
        ),
        reportFormatsApi: _reportFormatsApi,
        reportMetadataFactory: _reportRequestMetadataFactory,
        onGenerateFormatRequested: (paperId, pipelineVersion) =>
            _generateAnotherFormat(context, paperId, pipelineVersion),
      );
    }
    final runtime = widget.productionRuntime;
    if (runtime == null) {
      return _configurationUnavailable();
    }
    if (_primaryTabPaths.contains(decision.path)) {
      return _buildPrimaryArea(context, decision.path);
    }
    if (decision.path == AppRoutes.notifications) {
      return NotificationInboxScreen(
        repository: runtime.notificationRepository,
        session: _session,
        onDailyListRequested: (event) {
          final authorized = NotificationDeepLinkAuthorizer().authorizeEvent(
            event,
            _session,
          );
          if (!authorized.isAllowed) {
            Navigator.of(context).pushNamed('/not-found');
            return;
          }
          final date =
              authorized.resourceId ?? jakartaDate(event.createdAt.toUtc());
          final route = event.isExpiredDailyList
              ? AppRoutes.dailyListHistory(date)
              : AppRoutes.dailyListSelection(date);
          Navigator.of(context).pushNamed(route);
        },
      );
    }
    if (decision.path == AppRoutes.accessRevoked) {
      return const Scaffold(
        body: StatusView(
          label: 'Access Revoked',
          message: 'Workspace access is no longer available.',
          icon: Icons.lock_outline,
        ),
      );
    }
    if (path.startsWith('/export/')) {
      return const Scaffold(
        body: StatusView(
          label: 'Export Ready',
          message: 'Export available after authorisation.',
          icon: Icons.download_done,
        ),
      );
    }
    if (path.startsWith('/daily-lists/')) {
      final routeValue = path.substring('/daily-lists/'.length).trim();
      if (routeValue.endsWith('/select')) {
        final dateStr = routeValue.substring(
          0,
          routeValue.length - '/select'.length,
        );
        return DailyListSelectionScreen(
          repository: runtime.workflowRepository,
          onTriageRequested: (paperId) =>
              Navigator.of(context).pushNamed(AppRoutes.triage(paperId)),
          targetDate: dateStr,
        );
      }
      return DailyListHistoryScreen(
        targetDate: routeValue,
        repository: runtime.todayRepository,
      );
    }
    if (path.startsWith('/today/triage/')) {
      final paperId = path.substring('/today/triage/'.length);
      return CoreTriageWorkflowScreen(
        repository: runtime.workflowRepository,
        paperId: paperId,
        onReportRequested: (acceptedPaperId) => Navigator.of(context).pushNamed(
          AppRoutes.reportGenerate(acceptedPaperId),
          arguments: const _AutoStartReport(),
        ),
      );
    }
    if (path == AppRoutes.manualArxiv) {
      return ManualArxivScreen(repository: runtime.workflowRepository);
    }
    if (path == AppRoutes.audit) {
      return CoreAuditScreen(repository: runtime.workflowRepository);
    }
    if (path == AppRoutes.explore) {
      return ExploreScreen(
        viewModel: ExploreViewModel(repository: runtime.exploreRepository),
      );
    }
    return Scaffold(
      appBar: AppBar(title: Text(_titleFor(path))),
      body: const StatusView(
        label: 'Ready',
        message: 'Page is ready.',
        icon: Icons.check_circle_outline,
      ),
    );
  }

  Widget _buildReportGeneration(
    BuildContext context,
    String path,
    Object? arguments,
  ) {
    final paperId = path.substring(AppRoutes.reportGenerationPrefix.length);
    final reportApi = _reportPipelineApi;
    final metadataFactory = _reportRequestMetadataFactory;
    if (reportApi == null || metadataFactory == null) {
      return const Scaffold(
        body: StatusView(
          label: 'Service Unavailable',
          message:
              'Report service connection has not been configured for this app.',
          icon: Icons.cloud_off_outlined,
        ),
      );
    }
    return ReportGenerationScreen(
      viewModel: ReportGenerationViewModel(
        paperId: paperId,
        api: reportApi,
        metadataFactory: metadataFactory,
        initialJob: _initialJob(paperId, arguments),
        pipelineVersion: arguments is _AutoStartReport
            ? arguments.pipelineVersion
            : null,
      ),
      autoStart: arguments is _AutoStartReport,
    );
  }
}
