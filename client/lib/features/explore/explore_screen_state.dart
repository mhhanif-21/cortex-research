// Bagian state utama layar explore: siklus hidup, navigasi app bar, hub, dan form kategori.
part of 'explore_screen.dart';

class _ExploreScreenState extends State<ExploreScreen>
    with _ExploreStateBuilders {
  @override
  void initState() {
    super.initState();
    widget.viewModel.addListener(_onViewModelChanged);
    _selectedCategory =
        widget.viewModel.lastCategoryKey ?? availableCategories.first.key;
    _maxResults = widget.viewModel.lastMaxResults.toDouble();
  }

  @override
  void dispose() {
    widget.viewModel.removeListener(_onViewModelChanged);
    super.dispose();
  }

  void _onViewModelChanged() {
    if (mounted) setState(() {});
  }

  // AppBar helpers

  String _appBarTitle() {
    return switch (widget.viewModel.state) {
      ExploreScreenState.results => 'Search Results',
      ExploreScreenState.generated => 'Report Submitted',
      _ => 'Explore',
    };
  }

  bool _appBarBackEnabled() {
    return widget.viewModel.state != ExploreScreenState.generating;
  }

  VoidCallback? _appBarBack() {
    if (!_appBarBackEnabled()) return null;
    return () {
      // If we're showing category form on hub, go back to hub cards
      if (_showCategoryForm &&
          widget.viewModel.state == ExploreScreenState.initial) {
        setState(() => _showCategoryForm = false);
        return;
      }
      // If in results / empty / error / generated, reset to hub
      if (widget.viewModel.state != ExploreScreenState.initial) {
        widget.viewModel.resetToForm();
        setState(() => _showCategoryForm = false);
        return;
      }
      Navigator.of(context).pop();
    };
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        leading: _appBarBackEnabled()
            ? IconButton(
                icon: const Icon(Icons.arrow_back_ios_new_rounded, size: 18),
                color: Theme.of(context).colorScheme.onSurfaceVariant,
                onPressed: _appBarBack(),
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
          key: ValueKey(
            widget.viewModel.state == ExploreScreenState.initial
                ? (_showCategoryForm ? 'cat-form' : 'hub')
                : widget.viewModel.state.name,
          ),
          child: _buildBody(),
        ),
      ),
    );
  }

  Widget _buildBody() {
    return switch (widget.viewModel.state) {
      ExploreScreenState.initial =>
        _showCategoryForm ? _buildCategoryForm() : _buildHub(),
      ExploreScreenState.loading => _buildLoadingState(),
      ExploreScreenState.results => _buildResultsState(),
      ExploreScreenState.empty => _buildEmptyState(),
      ExploreScreenState.generating => _buildGeneratingState(),
      ExploreScreenState.generated => _buildGeneratedState(),
      ExploreScreenState.error => _buildErrorState(),
    };
  }

  // 1. HUB

  Widget _buildHub() {
    return Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 520),
        child: SingleChildScrollView(
          padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 32),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                'Search recent arXiv papers by research category.',
                style: Theme.of(context).textTheme.bodyMedium,
              ),
              const SizedBox(height: 28),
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
                onTap: () => setState(() => _showCategoryForm = true),
              ),
              if (widget.viewModel.hasHoldingArea) ...[
                const SizedBox(height: 18),
                OutlinedButton.icon(
                  key: const ValueKey('explore-resume-holding'),
                  onPressed: () {
                    setState(() => _showCategoryForm = false);
                    widget.viewModel.restoreHoldingArea();
                  },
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

  // 1b. Category search form (in-screen, pushed from hub card 2)

  Widget _buildCategoryForm() {
    return Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 520),
        child: SingleChildScrollView(
          padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 32),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              // Category picker
              _SectionLabel('Category'),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                decoration: const InputDecoration(),
                initialValue: _selectedCategory,
                dropdownColor: Theme.of(context).colorScheme.surfaceContainer,
                style: Theme.of(context).textTheme.bodyMedium,
                items: availableCategories.map((c) {
                  return DropdownMenuItem(value: c.key, child: Text(c.name));
                }).toList(),
                onChanged: (val) {
                  if (val != null) setState(() => _selectedCategory = val);
                },
              ),
              const SizedBox(height: 28),

              // Max papers slider
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  _SectionLabel('Max papers:'),
                  Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 10,
                      vertical: 3,
                    ),
                    decoration: BoxDecoration(
                      color: Theme.of(context).colorScheme.primaryContainer,
                      borderRadius: BorderRadius.circular(7),
                    ),
                    child: Text(
                      _maxResults.toInt().toString(),
                      style: Theme.of(context).textTheme.labelLarge?.copyWith(
                        color: Theme.of(context).colorScheme.primary,
                      ),
                    ),
                  ),
                ],
              ),
              SliderTheme(
                data: SliderTheme.of(context).copyWith(
                  activeTrackColor: Theme.of(context).colorScheme.primary,
                  inactiveTrackColor: Theme.of(
                    context,
                  ).colorScheme.surfaceContainer,
                  thumbColor: Theme.of(context).colorScheme.primary,
                  overlayColor: Theme.of(
                    context,
                  ).colorScheme.primary.withAlpha(30),
                  trackHeight: 3,
                ),
                child: Slider(
                  value: _maxResults,
                  min: 1,
                  max: 10,
                  divisions: 9,
                  label: _maxResults.toInt().toString(),
                  onChanged: (val) => setState(() => _maxResults = val),
                ),
              ),
              const SizedBox(height: 36),

              // Search button
              FilledButton.icon(
                icon: const Icon(Icons.search_rounded, size: 18),
                label: const Text('Search Papers'),
                onPressed: () {
                  if (_selectedCategory != null) {
                    widget.viewModel.search(
                      categoryKey: _selectedCategory!,
                      maxResults: _maxResults.toInt(),
                    );
                  }
                },
              ),
            ],
          ),
        ),
      ),
    );
  }
}
