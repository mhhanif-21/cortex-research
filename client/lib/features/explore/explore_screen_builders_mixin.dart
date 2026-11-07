// Bagian builder tampilan layar explore: katalog, pemuatan, hasil, dan galat.
part of 'explore_screen.dart';

mixin _ExploreStateBuilders on State<ExploreScreen> {
  /// Membuka katalog kategori; layar katalog memulai pencarian topik terpilih.
  Future<void> _browseCategories() async {
    if (widget.openCategoriesDirectly) {
      widget.viewModel.resetToForm();
      return;
    }
    await Navigator.of(context).push<void>(
      MaterialPageRoute(
        builder: (context) =>
            ExploreCategoriesOverviewScreen(viewModel: widget.viewModel),
      ),
    );
  }

  /// Mengulang pencarian terakhir dengan kategori dan batas hasil yang sama.
  Future<void> _retrySearch() async {
    final categoryKey = widget.viewModel.lastCategoryKey;
    if (categoryKey == null) {
      await _browseCategories();
      return;
    }
    await widget.viewModel.search(
      categoryKey: categoryKey,
      maxResults: widget.viewModel.lastMaxResults,
      categoryLabel: widget.viewModel.lastCategoryLabel,
    );
  }

  Future<void> _searchAgain() async {
    widget.viewModel.resetToForm();
    if (!widget.openCategoriesDirectly) await _browseCategories();
  }

  Widget _buildLoadingState() {
    final label =
        widget.viewModel.lastCategoryLabel ??
        widget.viewModel.lastCategoryKey ??
        'arXiv';
    return Center(
      key: const ValueKey('explore-search-loading'),
      child: Padding(
        padding: const EdgeInsets.all(32),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: <Widget>[
            const CircularProgressIndicator(),
            const SizedBox(height: 28),
            Text(
              'Searching papers on arXiv...',
              style: Theme.of(context).textTheme.headlineSmall,
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 8),
            Text(
              label,
              style: Theme.of(context).textTheme.bodyMedium,
              textAlign: TextAlign.center,
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildResultsState() {
    final result = widget.viewModel.searchResult!;
    final selectedCount = widget.viewModel.selectedCount;
    final colors = Theme.of(context).colorScheme;

    return Column(
      key: const ValueKey('explore-search-results'),
      children: <Widget>[
        Container(
          color: colors.surface,
          padding: const EdgeInsets.fromLTRB(16, 14, 16, 12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              Text(
                '${result.candidates.length} papers found · ${result.categoryName}',
                style: Theme.of(context).textTheme.titleLarge,
              ),
              if (result.totalExcluded > 0 ||
                  result.totalNoHtml > 0) ...<Widget>[
                const SizedBox(height: 8),
                Wrap(
                  spacing: 8,
                  runSpacing: 6,
                  children: <Widget>[
                    if (result.totalExcluded > 0)
                      _InfoChip('${result.totalExcluded} papers skipped'),
                    if (result.totalNoHtml > 0)
                      _InfoChip('${result.totalNoHtml} without HTML source'),
                  ],
                ),
              ],
              const SizedBox(height: 10),
              Wrap(
                spacing: 16,
                runSpacing: 6,
                children: <Widget>[
                  TextButton(
                    style: TextButton.styleFrom(
                      foregroundColor: colors.primary,
                      padding: EdgeInsets.zero,
                      minimumSize: const Size(0, 0),
                      tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                    ),
                    onPressed: widget.viewModel.selectAll,
                    child: Text(
                      'Select all',
                      style: Theme.of(
                        context,
                      ).textTheme.labelLarge?.copyWith(color: colors.primary),
                    ),
                  ),
                  TextButton(
                    style: TextButton.styleFrom(
                      foregroundColor: colors.onSurfaceVariant,
                      padding: EdgeInsets.zero,
                      minimumSize: const Size(0, 0),
                      tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                    ),
                    onPressed: widget.viewModel.deselectAll,
                    child: Text(
                      'Deselect all',
                      style: Theme.of(context).textTheme.labelLarge?.copyWith(
                        color: colors.onSurfaceVariant,
                      ),
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
        const Divider(height: 1),
        Expanded(
          child: ListView.separated(
            physics: const AlwaysScrollableScrollPhysics(),
            itemCount: result.candidates.length,
            separatorBuilder: (_, _) => const Divider(height: 1),
            itemBuilder: (context, index) {
              final candidate = result.candidates[index];
              final isSelected = widget.viewModel.selectedIds.contains(
                candidate.candidateId,
              );
              return _CandidateTile(
                candidate: candidate,
                isSelected: isSelected,
                onToggle: () =>
                    widget.viewModel.toggleCandidate(candidate.candidateId),
              );
            },
          ),
        ),
        const Divider(height: 1),
        Container(
          color: colors.surface,
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 20),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              if (widget.onExamplesSelected == null) ...[
                _SectionLabel('Report format'),
                const SizedBox(height: 6),
                if (widget.formatRepository != null)
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    title: Text(
                      widget.viewModel.selectedFormat?.name ??
                          'Account default',
                    ),
                    trailing: const Icon(Icons.expand_more),
                    onTap: () => showFormatCatalogDialog(
                      context,
                      load: widget.formatRepository!.catalog,
                      current:
                          widget.viewModel.selectedFormat?.reference.identity,
                      onCreate: widget.onCreateFormat,
                      onSave: (option) async {
                        widget.viewModel.selectReportFormat(option);
                      },
                    ),
                  ),
                if (widget.formatRepository == null)
                  DropdownButtonFormField<String>(
                    key: const ValueKey('explore-format-dropdown'),
                    isExpanded: true,
                    decoration: const InputDecoration(),
                    initialValue: widget.viewModel.selectedPipelineVersion,
                    dropdownColor: colors.surfaceContainer,
                    style: Theme.of(context).textTheme.bodyMedium,
                    items: supportedPipelineVersions
                        .map(
                          (version) => DropdownMenuItem<String>(
                            value: version,
                            child: Text(reportFormatLabels[version] ?? version),
                          ),
                        )
                        .toList(growable: false),
                    onChanged: (value) {
                      if (value != null) {
                        widget.viewModel.selectPipelineVersion(value);
                      }
                    },
                  ),
              ],
              const SizedBox(height: 10),
              Row(
                children: <Widget>[
                  OutlinedButton(
                    onPressed: _searchAgain,
                    child: const Text('Search again'),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: FilledButton(
                      onPressed: selectedCount > 0
                          ? () {
                              final select = widget.onExamplesSelected;
                              if (select != null) {
                                select(
                                  result.candidates
                                      .where(
                                        (paper) => widget.viewModel.selectedIds
                                            .contains(paper.candidateId),
                                      )
                                      .toList(),
                                );
                              } else {
                                widget.viewModel.generateSelected();
                              }
                            }
                          : null,
                      style: FilledButton.styleFrom(
                        backgroundColor: colors.primary,
                        foregroundColor: colors.onPrimary,
                        disabledBackgroundColor: colors.surfaceContainer,
                        disabledForegroundColor: colors.onSurfaceVariant,
                      ),
                      child: Text(
                        widget.onExamplesSelected == null
                            ? 'Create Report ($selectedCount papers)'
                            : 'Add examples ($selectedCount)',
                      ),
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _buildEmptyState() {
    final result = widget.viewModel.searchResult;
    return Center(
      key: const ValueKey('explore-search-empty'),
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(40),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: <Widget>[
            Icon(
              Icons.inbox_outlined,
              size: 56,
              color: context._onSurfaceFaint,
            ),
            const SizedBox(height: 20),
            Text(
              'No new papers found',
              style: Theme.of(context).textTheme.headlineSmall,
              textAlign: TextAlign.center,
            ),
            if (result != null && result.totalExcluded > 0) ...<Widget>[
              const SizedBox(height: 10),
              Text(
                '${result.totalExcluded} papers skipped — already processed.',
                style: Theme.of(context).textTheme.bodyMedium,
                textAlign: TextAlign.center,
              ),
            ],
            const SizedBox(height: 28),
            OutlinedButton(
              onPressed: _searchAgain,
              child: const Text('Search again'),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildGeneratingState() {
    return Center(
      key: const ValueKey('explore-generating'),
      child: Padding(
        padding: const EdgeInsets.all(40),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: <Widget>[
            const CircularProgressIndicator(),
            const SizedBox(height: 28),
            Text(
              'Submitting ${widget.viewModel.selectedCount} papers for report generation...',
              style: Theme.of(context).textTheme.headlineSmall,
              textAlign: TextAlign.center,
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildGeneratedState() {
    final result = widget.viewModel.generateResult!;
    final colors = Theme.of(context).colorScheme;
    return Center(
      key: const ValueKey('explore-generated'),
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(40),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: <Widget>[
            Icon(
              Icons.check_circle_outline_rounded,
              size: 60,
              color: context._success,
            ),
            const SizedBox(height: 20),
            Text(
              '${result.generatedCount} papers successfully submitted for report generation.',
              style: Theme.of(context).textTheme.headlineSmall,
              textAlign: TextAlign.center,
            ),
            if (result.skippedCount > 0) ...<Widget>[
              const SizedBox(height: 10),
              Text(
                '${result.skippedCount} other papers saved and will not be offered again.',
                style: Theme.of(context).textTheme.bodyMedium,
                textAlign: TextAlign.center,
              ),
            ],
            if (result.generatedPapers.isNotEmpty) ...<Widget>[
              const SizedBox(height: 24),
              Align(
                alignment: Alignment.centerLeft,
                child: Text(
                  'Submitted Reports',
                  style: Theme.of(context).textTheme.titleLarge,
                ),
              ),
              const SizedBox(height: 8),
              ...result.generatedPapers.map(
                (paper) => Container(
                  key: ValueKey('explore-generated-paper-${paper.paperId}'),
                  width: double.infinity,
                  margin: const EdgeInsets.only(bottom: 8),
                  padding: const EdgeInsets.symmetric(
                    horizontal: 12,
                    vertical: 10,
                  ),
                  decoration: BoxDecoration(
                    color: colors.surface,
                    border: Border.all(color: colors.outlineVariant),
                    borderRadius: BorderRadius.circular(10),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Text(
                        paper.title.isEmpty ? paper.paperId : paper.title,
                        style: Theme.of(context).textTheme.titleMedium,
                      ),
                      const SizedBox(height: 3),
                      TextButton(
                        onPressed: () => Navigator.of(context).pushNamed(
                          AppRoutes.reportGenerate(paper.paperId),
                          arguments: paper.jobId,
                        ),
                        child: const Text('View progress'),
                      ),
                    ],
                  ),
                ),
              ),
            ],
            const SizedBox(height: 32),
            SizedBox(
              width: double.infinity,
              child: FilledButton(
                onPressed: () => Navigator.of(
                  context,
                ).pushReplacementNamed(AppRoutes.pending),
                style: FilledButton.styleFrom(
                  backgroundColor: colors.primary,
                  foregroundColor: colors.onPrimary,
                ),
                child: const Text('View in Activity'),
              ),
            ),
            const SizedBox(height: 12),
            SizedBox(
              width: double.infinity,
              child: OutlinedButton(
                onPressed: () => Navigator.of(context).pop(),
                child: const Text('Done'),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildErrorState() {
    return Center(
      key: const ValueKey('explore-search-error'),
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(40),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: <Widget>[
            Icon(Icons.error_outline_rounded, size: 56, color: context._danger),
            const SizedBox(height: 20),
            Text(
              'An Error Occurred',
              style: Theme.of(context).textTheme.headlineSmall,
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 10),
            Text(
              widget.viewModel.errorMessage.isNotEmpty
                  ? widget.viewModel.errorMessage
                  : 'An error occurred while processing your request. Please try again.',
              style: Theme.of(context).textTheme.bodyMedium,
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 28),
            OutlinedButton(
              onPressed:
                  widget.viewModel.searchResult != null &&
                      widget.viewModel.selectedCount > 0
                  ? widget.viewModel.generateSelected
                  : _retrySearch,
              child: const Text('Try again'),
            ),
          ],
        ),
      ),
    );
  }
}
