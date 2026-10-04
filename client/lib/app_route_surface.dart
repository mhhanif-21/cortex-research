// Bagian dari app.dart: resolusi permukaan rute aplikasi.
part of 'app.dart';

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
    if (!widget.enableLocalFallback && widget.productionRuntime == null) {
      return _configurationUnavailable();
    }
    if (decision.path == AppRoutes.login) {
      return _buildLogin(context);
    }
    if (decision.path == AppRoutes.settings) {
      final runtime = widget.productionRuntime;
      if (runtime != null) {
        return _buildPrimaryArea(
          context,
          decision.path,
          CoreSettingsWorkflowScreen(
            repository: runtime.settingsWorkflowRepository,
            readerPreferences: _readerPreferences,
          ),
        );
      }
      final initial = const SettingsSnapshot(
        timezone: 'Asia/Jakarta',
        fetchTime: '08:00',
        notificationTime: '09:00',
        goal: 'Understanding AI research advances',
        topic: 'agentic AI',
        category: 'machine-learning',
        trainingHelp: false,
      );
      return _buildPrimaryArea(
        context,
        decision.path,
        SettingsScreen(
          controller: SettingsController(
            repository:
                widget.productionRuntime?.settingsRepository ??
                FakeSettingsRepository(saved: initial),
            initial: initial,
          ),
          readerPreferences: _readerPreferences,
          onExploreRequested: widget.productionRuntime == null
              ? null
              : () => Navigator.of(context).push(
                    slideRoute(
                      ExploreScreen(
                        viewModel: ExploreViewModel(
                          repository:
                              widget.productionRuntime!.exploreRepository,
                        ),
                      ),
                    ),
                  ),
          onNotificationsRequested: () => Navigator.of(context).push(
            slideRoute(
              NotificationScreen(
                viewModel: NotificationViewModel(
                  repository: _notificationRepository,
                ),
                session: _session,
              ),
            ),
          ),
        ),
      );
    }
    if (decision.path == AppRoutes.notifications) {
      final runtime = widget.productionRuntime;
      if (runtime != null) {
        return CoreNotificationWorkflowScreen(
          repository: runtime.workflowRepository,
          session: _session,
        );
      }
      return NotificationScreen(
        viewModel: NotificationViewModel(repository: _notificationRepository),
        session: _session,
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
      final dateStr = path.substring('/daily-lists/'.length).trim();
      final repository = widget.productionRuntime?.todayRepository ??
          (widget.enableLocalFallback ? FakeTodayRepository() : null);
      if (repository == null) {
        return _configurationUnavailable();
      }
      return DailyListHistoryScreen(
        targetDate: dateStr,
        repository: repository,
      );
    }
    if (path == AppRoutes.today) {
      final runtime = widget.productionRuntime;
      if (runtime != null) {
        return _buildPrimaryArea(
          context,
          decision.path,
          CoreTodayWorkflowScreen(
            repository: runtime.workflowRepository,
            onTriageRequested: (paperId) => Navigator.of(
              context,
            ).pushNamed(AppRoutes.triage(paperId)),
          ),
        );
      }
      return _buildPrimaryArea(
        context,
        decision.path,
        TodayScreen(
          viewModel: TodayViewModel(
            repository:
                widget.productionRuntime?.todayRepository ??
                FakeTodayRepository(),
          ),
          onExploreRequested: widget.productionRuntime == null
              ? null
              : () => Navigator.of(context).push(
                    slideRoute(
                      ExploreScreen(
                        viewModel: ExploreViewModel(
                          repository:
                              widget.productionRuntime!.exploreRepository,
                        ),
                      ),
                    ),
                  ),
          onNotificationsRequested: () => Navigator.of(context).push(
            slideRoute(
              NotificationScreen(
                viewModel:
                    NotificationViewModel(repository: _notificationRepository),
                session: _session,
              ),
            ),
          ),
        ),
      );
    }
    if (path == AppRoutes.pending) {
      return _buildPrimaryArea(
        context,
        decision.path,
        PendingScreen(
          viewModel: PendingViewModel(
            repository:
                widget.productionRuntime?.pendingRepository ??
                FakePendingRepository(),
          ),
          onReportGenerationRequested: widget.productionRuntime == null
              ? null
              : (paperId, jobId) => Navigator.of(context).pushNamed(
                    AppRoutes.reportGenerate(paperId),
                    arguments: jobId,
                  ),
          onExploreRequested: widget.productionRuntime == null
              ? null
              : () => Navigator.of(context).push(
                    slideRoute(
                      ExploreScreen(
                        viewModel: ExploreViewModel(
                          repository:
                              widget.productionRuntime!.exploreRepository,
                        ),
                      ),
                    ),
                  ),
          onNotificationsRequested: () => Navigator.of(context).push(
            slideRoute(
              NotificationScreen(
                viewModel: NotificationViewModel(
                  repository: _notificationRepository,
                ),
                session: _session,
              ),
            ),
          ),
        ),
      );
    }
    if (path == AppRoutes.library) {
      return _buildPrimaryArea(
        context,
        decision.path,
        LibraryScreen(
          viewModel: LibraryViewModel(
            repository:
                widget.productionRuntime?.libraryRepository ??
                FakeLibraryRepository(),
          ),
          onExploreRequested: widget.productionRuntime == null
              ? null
              : () => Navigator.of(context).push(
                    slideRoute(
                      ExploreScreen(
                        viewModel: ExploreViewModel(
                          repository:
                              widget.productionRuntime!.exploreRepository,
                        ),
                      ),
                    ),
                  ),
          onNotificationsRequested: () => Navigator.of(context).push(
            slideRoute(
              NotificationScreen(
                viewModel: NotificationViewModel(
                  repository: _notificationRepository,
                ),
                session: _session,
              ),
            ),
          ),
        ),
      );
    }
    if (path.startsWith(AppRoutes.reportGenerationPrefix)) {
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
        ),
        autoStart: arguments is _AutoStartReport,
      );
    }
    if (path.startsWith('/reports/')) {
      final reportId = path.substring('/reports/'.length);
      return ReaderScreen(
        viewModel: ReaderViewModel(
          repository: _readerRepository(),
          reportId: reportId,
          preferencesStore: _readerPreferences,
        ),
      );
    }
    if (path.startsWith('/today/triage/')) {
      final paperId = path.substring('/today/triage/'.length);
      final runtime = widget.productionRuntime;
      if (runtime != null) {
        return CoreTriageWorkflowScreen(
          repository: runtime.workflowRepository,
          paperId: paperId,
          onReportRequested: (acceptedPaperId) => Navigator.of(
            context,
          ).pushNamed(
            AppRoutes.reportGenerate(acceptedPaperId),
            arguments: const _AutoStartReport(),
          ),
        );
      }
      final paper = _findPaper(paperId);
      if (paper == null) {
        return const Scaffold(
          body: StatusView(
            label: 'Paper not found',
            message: 'This paper is not available in the current workspace.',
            icon: Icons.search_off,
          ),
        );
      }
      return TriageScreen(
        viewModel: TriageViewModel(
          paper: paper,
          outbox: FakeTriageOutbox(),
          trainingHelpEnabled: true,
        ),
        onReportGenerationRequested: _hasReportPipelineConnection
            ? (acceptedPaperId) => Navigator.of(
                context,
              ).pushNamed(AppRoutes.reportGenerate(acceptedPaperId))
            : null,
      );
    }
    if (path == AppRoutes.manualArxiv) {
      final runtime = widget.productionRuntime;
      if (runtime == null) return _configurationUnavailable();
      return ManualArxivScreen(repository: runtime.workflowRepository);
    }
    if (path == AppRoutes.audit) {
      final runtime = widget.productionRuntime;
      if (runtime == null) return _configurationUnavailable();
      return CoreAuditScreen(repository: runtime.workflowRepository);
    }
    if (path == AppRoutes.explore) {
      final runtime = widget.productionRuntime;
      if (runtime == null) return _configurationUnavailable();
      return ExploreScreen(
        viewModel: ExploreViewModel(
          repository: runtime.exploreRepository,
        ),
      );
    }
    return Scaffold(
      appBar: AppBar(title: Text(_titleFor(path))),
      body: StatusView(
        label: 'Ready',
        message: 'Page is ready.',
        icon: Icons.check_circle_outline,
      ),
    );
  }
}
