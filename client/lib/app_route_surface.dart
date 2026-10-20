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
        viewModel: ReaderViewModel(
          repository: _readerRepository(),
          reportId: reportId,
          preferencesStore: _readerPreferences,
        ),
        reportFormatsApi: _reportFormatsApi,
        exportPort: const UnavailableExportPort(),
        highlightPort: const UnavailableReaderHighlightPort(),
        reportMetadataFactory: _reportRequestMetadataFactory,
        onGenerateFormatRequested: (paperId, pipelineVersion) =>
            _generateAnotherFormat(context, paperId, pipelineVersion),
      );
    }
    final runtime = widget.productionRuntime;
    if (runtime == null) {
      return _configurationUnavailable();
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
        onOpenFeedback: () =>
            Navigator.of(context).pushNamed(AppRoutes.helpFeedback),
        onOpenReportProblem: () =>
            Navigator.of(context).pushNamed(AppRoutes.helpReportProblem),
        onOpenData: () => Navigator.of(context).pushNamed(AppRoutes.helpData),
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
    if (decision.path == AppRoutes.helpData) {
      return PrivacyDataScreen(
        port: const UnavailableAccountDataPort(),
        onBack: () => Navigator.of(context).maybePop(),
        onOpenPrivacy: () =>
            Navigator.of(context).pushNamed(AppRoutes.helpPrivacy),
      );
    }
    if (decision.path == AppRoutes.helpFeedback) {
      return SendFeedbackScreen(
        port: const UnavailableFeedbackPort(),
        onBack: () => Navigator.of(context).maybePop(),
        onBackToHelp: () => Navigator.of(context).maybePop(),
      );
    }
    if (decision.path == AppRoutes.helpReportProblem) {
      return ReportProblemScreen(
        port: const UnavailableFeedbackPort(),
        onBack: () => Navigator.of(context).maybePop(),
        onBackToHelp: () => Navigator.of(context).maybePop(),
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
    if (decision.path == AppRoutes.systemMaintenance) {
      return const MaintenanceScreen();
    }
    if (decision.path == AppRoutes.systemUpdateRequired) {
      return const UpdateRequiredScreen();
    }
    if (decision.path == AppRoutes.settingsAccount) {
      return SettingsAccountScreen(
        accountLabel: runtime.auth.userId ?? 'Account',
        onSignOutRequested: () => unawaited(_signOut(context)),
        onHelp: () => Navigator.of(context).pushNamed(AppRoutes.help),
        onSendFeedback: () =>
            Navigator.of(context).pushNamed(AppRoutes.helpFeedback),
        onPrivacy: () => Navigator.of(context).pushNamed(AppRoutes.helpData),
        onAbout: () => Navigator.of(context).pushNamed(AppRoutes.helpAbout),
      );
    }
    if (decision.path == AppRoutes.settingsUsage) {
      return const SettingsUsageScreen(port: UnavailableUsageSummaryPort());
    }
    if (decision.path == AppRoutes.settingsLanguage) {
      return SettingsLanguageScreen(
        port: const UnavailableLanguagePreferencePort(),
        onDone: () => Navigator.of(context).maybePop(),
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
            final date =
                authorized.resourceId ?? jakartaDate(event.createdAt.toUtc());
            final route = event.isExpiredDailyList
                ? AppRoutes.dailyListHistory(date)
                : AppRoutes.dailyListSelection(date);
            Navigator.of(context).pushNamed(route);
          },
        ),
      );
    }
    if (decision.path == AppRoutes.accessRevoked) {
      return AccessRevokedScreen(onSignOut: () => unawaited(_signOut(context)));
    }
    if (path.startsWith('/export/')) {
      final jobId = path.substring('/export/'.length).trim();
      return ExportJobScreen(jobId: jobId);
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
      return ManualArxivScreen(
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
        restorePort: const UnavailableRestorePaperPort(),
        onOpenPaper: (paper) => Navigator.of(
          context,
        ).pushNamed(AppRoutes.auditSkippedDetail(paper.paperId)),
      );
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
