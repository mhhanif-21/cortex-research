// Bagian state utama layar explore: siklus hidup, navigasi app bar, dan hub.
part of 'explore_screen.dart';

class _ExploreScreenState extends State<ExploreScreen>
    with _ExploreStateBuilders {
  @override
  void initState() {
    super.initState();
    widget.viewModel.addListener(_onViewModelChanged);
  }

  @override
  void dispose() {
    widget.viewModel.removeListener(_onViewModelChanged);
    if (widget.ownsViewModel) widget.viewModel.dispose();
    super.dispose();
  }

  /// Mengganti listener bila composition root mengganti scope view model.
  @override
  void didUpdateWidget(ExploreScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.viewModel != widget.viewModel) {
      oldWidget.viewModel.removeListener(_onViewModelChanged);
      if (oldWidget.ownsViewModel) oldWidget.viewModel.dispose();
      widget.viewModel.addListener(_onViewModelChanged);
    }
  }

  void _onViewModelChanged() {
    if (mounted) setState(() {});
  }

  String _appBarTitle() {
    return switch (widget.viewModel.state) {
      ExploreScreenState.results => 'Search Results',
      ExploreScreenState.generated => 'Report Submitted',
      _ => 'Explore',
    };
  }

  bool get _appBarBackEnabled =>
      widget.viewModel.state != ExploreScreenState.generating;

  VoidCallback? get _appBarBack {
    if (!_appBarBackEnabled) return null;
    return () {
      if (widget.viewModel.state != ExploreScreenState.initial) {
        widget.viewModel.resetToForm();
        return;
      }
      Navigator.of(context).pop();
    };
  }

  @override
  Widget build(BuildContext context) {
    if (widget.openCategoriesDirectly &&
        widget.viewModel.state == ExploreScreenState.initial) {
      return ExploreCategoriesOverviewScreen(
        viewModel: widget.viewModel,
        closeOnSelection: false,
      );
    }
    return Scaffold(
      appBar: AppBar(
        leading: _appBarBackEnabled
            ? IconButton(
                icon: const Icon(Icons.arrow_back_ios_new_rounded, size: 18),
                color: Theme.of(context).colorScheme.onSurfaceVariant,
                onPressed: _appBarBack,
              )
            : const SizedBox.shrink(),
        automaticallyImplyLeading: false,
        title: Text(
          _appBarTitle(),
          style: Theme.of(context).textTheme.titleLarge,
        ),
      ),
      body: AnimatedSwitcher(
        duration: const Duration(milliseconds: 220),
        switchInCurve: Curves.easeOut,
        switchOutCurve: Curves.easeIn,
        child: KeyedSubtree(
          key: ValueKey(widget.viewModel.state.name),
          child: _buildBody(),
        ),
      ),
    );
  }

  Widget _buildBody() {
    return switch (widget.viewModel.state) {
      ExploreScreenState.initial => _buildHub(),
      ExploreScreenState.loading => _buildLoadingState(),
      ExploreScreenState.results => _buildResultsState(),
      ExploreScreenState.empty => _buildEmptyState(),
      ExploreScreenState.generating => _buildGeneratingState(),
      ExploreScreenState.generated => _buildGeneratedState(),
      ExploreScreenState.error => _buildErrorState(),
    };
  }

  Widget _buildHub() {
    return Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 520),
        child: SingleChildScrollView(
          padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 32),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              Text(
                'Search recent arXiv papers by research category.',
                style: Theme.of(context).textTheme.bodyMedium,
              ),
              const SizedBox(height: 28),
              if (widget.onExamplesSelected == null)
                _ActionCard(
                  icon: Icons.explore_rounded,
                  title: 'Submit via arXiv ID / Link',
                  subtitle: 'Submit a specific paper for analysis',
                  onTap: () =>
                      Navigator.of(context).pushNamed(AppRoutes.manualArxiv),
                ),
              const SizedBox(height: 14),
              _ActionCard(
                icon: Icons.category_rounded,
                title: 'Browse by category',
                subtitle: 'Search arXiv by category and select papers',
                onTap: _browseCategories,
              ),
              if (widget.viewModel.hasHoldingArea) ...<Widget>[
                const SizedBox(height: 18),
                OutlinedButton.icon(
                  key: const ValueKey('explore-resume-holding'),
                  onPressed: widget.viewModel.restoreHoldingArea,
                  icon: const Icon(Icons.restore_rounded, size: 18),
                  label: const Text('Back to search results'),
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}
