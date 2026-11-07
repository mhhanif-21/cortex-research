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
      return NotFoundScreen(
        onGoToToday: () => Navigator.of(
          context,
        ).pushNamedAndRemoveUntil(AppRoutes.today, (route) => false),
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
        externalLinkOpener: _readerLinks(context),
        formatRepository: widget.productionRuntime?.studioRepository,
        onGenerateReferenceRequested: widget.productionRuntime == null
            ? null
            : (paperId, reference) => _generateReference(
                context,
                widget.productionRuntime!,
                paperId,
                reference,
              ),
        onCreateFormat: () async {
          await Navigator.of(context).pushNamed(AppRoutes.createFormat);
        },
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
    if (path == AppRoutes.formats) return _buildFormatManager(context, runtime);
    if (path == AppRoutes.createFormat) {
      return _buildStudioRoom(context, runtime, null);
    }
    if (path.startsWith('/format-studio/rooms/')) {
      final parts = Uri.parse(path).pathSegments;
      return parts.length == 5
          ? _buildStudioPreview(context, runtime, parts[2], parts[4], arguments)
          : _buildStudioRoom(context, runtime, parts[2]);
    }
    if (decision.path == AppRoutes.welcome) {
      final accountId = runtime.auth.userId;
      if (accountId == null || accountId.trim().isEmpty) {
        return _buildPrimaryArea(context, AppRoutes.today);
      }
      return OnboardingWelcomeScreen(
        accountId: accountId,
        settingsRepository: runtime.settingsWorkflowRepository,
        progressStore: _welcomeProgress,
        onFinished: () => Navigator.of(
          context,
        ).pushNamedAndRemoveUntil(AppRoutes.today, (_) => false),
        onBrowseCategories: () => openExplore(context),
      );
    }
    if (decision.path == AppRoutes.help) {
      return HelpHomeScreen(
        onBack: () => Navigator.of(context).maybePop(),
        onOpenGuide: () => Navigator.of(context).pushNamed(AppRoutes.helpGuide),
        onOpenFaq: () => Navigator.of(context).pushNamed(AppRoutes.helpFaq),
        onOpenAbout: () => Navigator.of(context).pushNamed(AppRoutes.helpAbout),
        onOpenPrivacy: () =>
            Navigator.of(context).pushNamed(AppRoutes.helpPrivacy),
      );
    }
    if (decision.path == AppRoutes.helpGuide) {
      if (arguments is int) {
        return GuideArticleScreen(
          chapterNumber: arguments,
          onBack: () => Navigator.of(context).maybePop(),
          onOpenChapter: (chapter) => Navigator.of(
            context,
          ).pushNamed(AppRoutes.helpGuide, arguments: chapter),
        );
      }
      return UserGuideScreen(
        onBack: () => Navigator.of(context).maybePop(),
        onOpenArticle: (chapter) => Navigator.of(
          context,
        ).pushNamed(AppRoutes.helpGuide, arguments: chapter),
      );
    }
    if (decision.path == AppRoutes.helpFaq) {
      return FaqScreen(onBack: () => Navigator.of(context).maybePop());
    }
    if (decision.path == AppRoutes.helpAbout) {
      return AboutScreen(
        onBack: () => Navigator.of(context).maybePop(),
        onOpenGuide: () => Navigator.of(context).pushNamed(AppRoutes.helpGuide),
        onOpenPrivacy: () =>
            Navigator.of(context).pushNamed(AppRoutes.helpPrivacy),
      );
    }
    if (decision.path == AppRoutes.helpPrivacy) {
      return PrivacyPolicyScreen(
        onBack: () => Navigator.of(context).maybePop(),
      );
    }
    if (decision.path == AppRoutes.changePassword) {
      return ChangePasswordScreen(
        repository: CoreAuthRepository(auth: runtime.auth),
        onBack: () => Navigator.of(context).maybePop(),
      );
    }
    if (decision.path == AppRoutes.systemServiceError) {
      return ServiceErrorScreen(
        onRetry: () => Navigator.of(context).maybePop(),
      );
    }
    if (decision.path == AppRoutes.settingsAccount) {
      return SettingsAccountScreen(
        accountLabel: runtime.auth.session?.email ?? 'Account',
        onSignOutRequested: () => unawaited(_signOut()),
        onHelp: () => Navigator.of(context).pushNamed(AppRoutes.help),
        onAbout: () => Navigator.of(context).pushNamed(AppRoutes.helpAbout),
      );
    }
    if (_primaryTabPaths.contains(decision.path)) {
      return _buildPrimaryArea(context, decision.path);
    }
    if (decision.path == AppRoutes.notifications) {
      return NotificationBadgeScope(
        controller: _notificationBadgeController,
        child: NotificationInboxScreen(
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
            final date = authorized.resourceId;
            if (date == null) {
              Navigator.of(context).pushNamed(AppRoutes.today);
              return;
            }
            final route = event.isExpiredDailyList
                ? AppRoutes.dailyListHistory(date)
                : AppRoutes.dailyListSelection(date);
            Navigator.of(context).pushNamed(route);
          },
        ),
      );
    }
    if (decision.path == AppRoutes.accessRevoked) {
      return AccessRevokedScreen(onSignOut: () => unawaited(_signOut()));
    }
    if (path.startsWith('/daily-lists/')) {
      final routeValue = path.substring('/daily-lists/'.length).trim();
      if (routeValue.endsWith('/select')) {
        final dateStr = routeValue.substring(
          0,
          routeValue.length - '/select'.length,
        );
        return DailyListSelectionScreen(
          formatRepository: runtime.studioRepository,
          onCreateFormat: () async {
            await Navigator.of(context).pushNamed(AppRoutes.createFormat);
          },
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
      return ManualArxivScreen(
        formatRepository: runtime.studioRepository,
        onCreateFormat: () async {
          await Navigator.of(context).pushNamed(AppRoutes.createFormat);
        },
        repository: runtime.workflowRepository,
        settingsRepository: runtime.settingsWorkflowRepository,
      );
    }
    if (path.startsWith('/audit/skipped/')) {
      final paperId = path.substring('/audit/skipped/'.length).trim();
      return AuditSkippedDetailScreen(
        paperId: paperId,
        onGenerateReport: (paper) => Navigator.of(
          context,
        ).pushNamed(AppRoutes.reportGenerate(paper.paperId)),
      );
    }
    if (path == AppRoutes.audit) {
      return AuditScreen(
        repository: runtime.workflowRepository,
        skippedPort: const UnavailableSkippedPapersPort(),
        onOpenPaper: (paper) => Navigator.of(
          context,
        ).pushNamed(AppRoutes.auditSkippedDetail(paper.paperId)),
      );
    }
    if (path == AppRoutes.explore) {
      return ExploreScreen(
        openCategoriesDirectly: true,
        ownsViewModel: true,
        formatRepository: runtime.studioRepository,
        onCreateFormat: () async {
          await Navigator.of(context).pushNamed(AppRoutes.createFormat);
        },
        viewModel: ExploreViewModel(
          repository: runtime.exploreRepository,
          useAccountDefault: true,
        ),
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
