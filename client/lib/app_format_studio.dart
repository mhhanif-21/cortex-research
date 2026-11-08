/// Komposisi layar Studio dengan navigasi dan sumber daya akun aktif.
part of 'app.dart';

extension _StudioSurface on _CortexResearchAppState {
  /// Membangun layar nyata setelah pemeriksaan sesi dan scope.
  Widget _buildFormatManager(
    BuildContext context,
    ProductionClientRuntime runtime,
  ) => FormatManagerScreen(
    repository: runtime.studioRepository,
    onCreate: () async {
      await Navigator.of(context).pushNamed(AppRoutes.createFormat);
    },
    onOpenRoom: (roomId) async {
      await Navigator.of(context).pushNamed(AppRoutes.studioRoom(roomId));
    },
    onOpenFormat: (format) async {
      await Navigator.of(context).push<void>(
        MaterialPageRoute(
          builder: (_) => FormatDetailScreen(
            repository: runtime.studioRepository,
            format: format,
            onEdit: (roomId) async {
              await Navigator.of(
                context,
              ).pushNamed(AppRoutes.studioRoom(roomId));
            },
          ),
        ),
      );
    },
  );

  /// Mengikat room baru dan existing tanpa request jaringan pada startup Home.
  Widget _buildStudioRoom(
    BuildContext context,
    ProductionClientRuntime runtime,
    String? roomId,
  ) {
    final account = runtime.auth.userId;
    if (account == null) return _configurationUnavailable();
    final generation = runtime.auth.accountGeneration;
    return StudioRoomScreen(
      repository: runtime.studioRepository,
      accountId: account,
      roomId: roomId,
      isAccountActive: () => generation == runtime.auth.accountGeneration,
      assetBaseUri: runtime.config.coreApiUri,
      assetLoaderFactory: runtime.studioAssetLoader,
      onPickExamples: (id, remaining) =>
          _pickStudioExamples(context, runtime, id, remaining),
      onPreview: (room, runId) async {
        await Navigator.of(context).pushNamed(
          AppRoutes.studioPreview(room.id, runId),
          arguments: room.specification?['name'] as String?,
        );
      },
      onReview: (room) async =>
          await Navigator.of(context).push<bool>(
            MaterialPageRoute(
              builder: (_) => StudioReviewScreen(
                repository: runtime.studioRepository,
                snapshot: room,
                accountId: account,
                isAccountActive: () =>
                    generation == runtime.auth.accountGeneration,
              ),
            ),
          ) ??
          false,
    );
  }

  /// Menyediakan dua sumber contoh yang disetujui tanpa upload atau generasi biasa.
  Future<List<String>?> _pickStudioExamples(
    BuildContext context,
    ProductionClientRuntime runtime,
    String roomId,
    int remaining,
  ) async {
    final choice = await showAppSheet<String>(
      context,
      title: 'Choose examples',
      builder: (sheet) => Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          ListTile(
            leading: const Icon(Icons.explore_outlined),
            title: const Text('Explore arXiv'),
            subtitle: const Text('Find papers by research category'),
            onTap: () => Navigator.pop(sheet, 'explore'),
          ),
          ListTile(
            leading: const Icon(Icons.link),
            title: const Text('arXiv ID or link'),
            subtitle: const Text('Choose a specific paper and revision'),
            onTap: () => Navigator.pop(sheet, 'arxiv'),
          ),
        ],
      ),
    );
    if (!context.mounted || choice == null) return null;
    if (choice == 'arxiv') {
      final paper = await Navigator.of(context).push<ManualArxivPreview>(
        MaterialPageRoute(
          builder: (picker) => ManualArxivScreen(
            repository: runtime.workflowRepository,
            onExampleSelected: (paper) => Navigator.pop(picker, paper),
          ),
        ),
      );
      return paper == null ? null : ['${paper.identifier}${paper.revision}'];
    }
    final model = ExploreViewModel(
      repository: runtime.exampleExploreRepository(roomId),
      selectionLimit: remaining,
    );
    try {
      final papers = await Navigator.of(context).push<List<ExploreCandidate>>(
        MaterialPageRoute(
          builder: (picker) => ExploreScreen(
            viewModel: model,
            onExamplesSelected: (papers) => Navigator.pop(picker, papers),
          ),
        ),
      );
      return papers
          ?.map((paper) => '${paper.arxivId}${paper.revision}')
          .toList(growable: false);
    } finally {
      model.dispose();
    }
  }

  /// Membuat pembaca readonly dengan pemuat aset privat yang dibatasi satu room.
  Widget _buildStudioPreview(
    BuildContext context,
    ProductionClientRuntime runtime,
    String roomId,
    String runId,
    Object? arguments,
  ) => StudioPreviewScreen(
    repository: runtime.studioRepository,
    roomId: roomId,
    runId: runId,
    formatName: arguments is String ? arguments : 'Example report',
    assetLoader: runtime.studioAssetLoader(roomId),
    assetBaseUri: runtime.config.coreApiUri,
    preferences: _readerPreferences,
    externalLinkOpener: _readerLinks(context),
  );

  /// Memulai pekerjaan dari referensi terpilih dan membuka tracking job sebenarnya.
  Future<void> _generateReference(
    BuildContext context,
    ProductionClientRuntime runtime,
    String paperId,
    ResolvedFormatReference reference,
  ) async {
    final result = await runtime.reportPipelineApi.submitReference(
      paperId: paperId,
      reference: reference,
      metadata: runtime.metadata(
        idempotencyKey: newIdempotencyKey('report-format'),
      ),
    );
    if (!context.mounted) return;
    if (!result.isSuccess) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('The report could not be started. Please try again.'),
        ),
      );
      return;
    }
    final job = result.value!;
    await Navigator.of(context).pushNamed(
      AppRoutes.reportGenerate(paperId),
      arguments: ReportGenerationState(
        jobId: job.jobId,
        paperId: paperId,
        pipelineVersion: job.pipelineVersion,
        status: job.status,
        formatId: job.formatId,
        formatRevision: job.formatRevision,
      ),
    );
  }

  /// Menghubungkan aksi sumber Reader dengan intent Android serta pesan kegagalan.
  ExternalLinkOpener _readerLinks(BuildContext context) =>
      AndroidReaderLinkOpener(
        onUnavailable: () {
          if (context.mounted) {
            ScaffoldMessenger.of(context).showSnackBar(
              const SnackBar(
                content: Text(
                  'This source link could not be opened on this device.',
                ),
              ),
            );
          }
        },
      );
}
