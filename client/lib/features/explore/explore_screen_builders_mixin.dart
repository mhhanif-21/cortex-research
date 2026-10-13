// Bagian builder tampilan layar explore: pemuatan, hasil, kosong, generasi, dan galat.
part of 'explore_screen.dart';

mixin _ExploreStateBuilders on State<ExploreScreen> {
  // Category-search form state (persisted so 'Search again' restores last values)
  String? _selectedCategory;
  double _maxResults = 10;

  // Whether the hub has transitioned to the in-screen category-search form
  bool _showCategoryForm = false;

  // 2. Loading

  Widget _buildLoadingState() {
    final catName = availableCategories
        .firstWhere(
          (c) => c.key == widget.viewModel.lastCategoryKey,
          orElse: () => availableCategories.first,
        )
        .name;

    return Center(
      child: Padding(
        padding: const EdgeInsets.all(32),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            const CircularProgressIndicator(color: AppColors.copper),
            const SizedBox(height: 28),
            Text(
              'Searching papers on arXiv…',
              style: GoogleFonts.sourceSerif4(
                fontSize: 17,
                fontWeight: FontWeight.w600,
                color: AppColors.ink,
              ),
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 8),
            Text(
              catName,
              style: GoogleFonts.ibmPlexSans(
                fontSize: 13,
                color: AppColors.inkSoft,
              ),
              textAlign: TextAlign.center,
            ),
          ],
        ),
      ),
    );
  }

  // 3. Results

  Widget _buildResultsState() {
    final result = widget.viewModel.searchResult!;
    final selectedCount = widget.viewModel.selectedCount;

    return Column(
      children: [
        // Results header
        Container(
          color: AppColors.surface,
          padding: const EdgeInsets.fromLTRB(16, 14, 16, 12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                '${result.candidates.length} papers found · ${result.categoryName}',
                style: GoogleFonts.sourceSerif4(
                  fontSize: 16,
                  fontWeight: FontWeight.w600,
                  color: AppColors.ink,
                ),
              ),
              if (result.totalExcluded > 0 || result.totalNoHtml > 0) ...[
                const SizedBox(height: 8),
                Wrap(
                  spacing: 8,
                  runSpacing: 6,
                  children: [
                    if (result.totalExcluded > 0)
                      _InfoChip('${result.totalExcluded} papers skipped'),
                    if (result.totalNoHtml > 0)
                      _InfoChip('${result.totalNoHtml} without HTML source'),
                  ],
                ),
              ],
              const SizedBox(height: 10),
              Row(
                children: [
                  TextButton(
                    style: TextButton.styleFrom(
                      foregroundColor: AppColors.copper,
                      padding: EdgeInsets.zero,
                      minimumSize: const Size(0, 0),
                      tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                    ),
                    onPressed: widget.viewModel.selectAll,
                    child: Text(
                      'Select all',
                      style: GoogleFonts.ibmPlexSans(
                        fontSize: 12.5,
                        fontWeight: FontWeight.w600,
                        color: AppColors.copper,
                      ),
                    ),
                  ),
                  const SizedBox(width: 16),
                  TextButton(
                    style: TextButton.styleFrom(
                      foregroundColor: AppColors.inkSoft,
                      padding: EdgeInsets.zero,
                      minimumSize: const Size(0, 0),
                      tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                    ),
                    onPressed: widget.viewModel.deselectAll,
                    child: Text(
                      'Deselect all',
                      style: GoogleFonts.ibmPlexSans(
                        fontSize: 12.5,
                        fontWeight: FontWeight.w600,
                        color: AppColors.inkSoft,
                      ),
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
        Divider(height: 1, color: AppColors.borderSoft),

        // Paper list
        Expanded(
          child: ListView.separated(
            physics: const AlwaysScrollableScrollPhysics(),
            itemCount: result.candidates.length,
            separatorBuilder: (_, __) =>
                Divider(height: 1, color: AppColors.borderSoft),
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

        // Sticky footer
        Divider(height: 1, color: AppColors.borderSoft),
        Container(
          color: AppColors.surface,
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 20),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              _SectionLabel('Report format'),
              const SizedBox(height: 6),
              DropdownButtonFormField<String>(
                key: const ValueKey('explore-format-dropdown'),
                isExpanded: true,
                decoration: const InputDecoration(),
                initialValue: widget.viewModel.selectedPipelineVersion,
                dropdownColor: AppColors.surface2,
                style: GoogleFonts.ibmPlexSans(
                  fontSize: 13.5,
                  color: AppColors.ink,
                ),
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
              const SizedBox(height: 10),
              Row(
                children: [
                  OutlinedButton(
                    onPressed: () {
                      _selectedCategory = widget.viewModel.lastCategoryKey;
                      _maxResults = widget.viewModel.lastMaxResults.toDouble();
                      widget.viewModel.resetToForm();
                      setState(() => _showCategoryForm = true);
                    },
                    child: const Text('Search again'),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: FilledButton(
                      onPressed: selectedCount > 0
                          ? widget.viewModel.generateSelected
                          : null,
                      style: FilledButton.styleFrom(
                        backgroundColor: AppColors.copper,
                        foregroundColor: AppColors.onCopper,
                        disabledBackgroundColor: AppColors.surface2,
                        disabledForegroundColor: AppColors.inkFaint,
                      ),
                      child: Text('Create Report ($selectedCount papers)'),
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

  // 4. Empty

  Widget _buildEmptyState() {
    final result = widget.viewModel.searchResult;
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(40),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            const Icon(
              Icons.inbox_outlined,
              size: 56,
              color: AppColors.inkFaint,
            ),
            const SizedBox(height: 20),
            Text(
              'No new papers found',
              style: GoogleFonts.sourceSerif4(
                fontSize: 18,
                fontWeight: FontWeight.w600,
                color: AppColors.ink,
              ),
              textAlign: TextAlign.center,
            ),
            if (result != null && result.totalExcluded > 0) ...[
              const SizedBox(height: 10),
              Text(
                '${result.totalExcluded} papers skipped — already processed.',
                style: GoogleFonts.ibmPlexSans(
                  fontSize: 13,
                  color: AppColors.inkSoft,
                ),
                textAlign: TextAlign.center,
              ),
            ],
            const SizedBox(height: 28),
            OutlinedButton(
              onPressed: () {
                _selectedCategory = widget.viewModel.lastCategoryKey;
                _maxResults = widget.viewModel.lastMaxResults.toDouble();
                widget.viewModel.resetToForm();
                setState(() => _showCategoryForm = true);
              },
              child: const Text('Search again'),
            ),
          ],
        ),
      ),
    );
  }

  // 5. Generating

  Widget _buildGeneratingState() {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(40),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            const CircularProgressIndicator(color: AppColors.copper),
            const SizedBox(height: 28),
            Text(
              'Submitting ${widget.viewModel.selectedCount} papers for report generation...',
              style: GoogleFonts.sourceSerif4(
                fontSize: 17,
                fontWeight: FontWeight.w600,
                color: AppColors.ink,
              ),
              textAlign: TextAlign.center,
            ),
          ],
        ),
      ),
    );
  }

  // 6. Generated

  Widget _buildGeneratedState() {
    final result = widget.viewModel.generateResult!;
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(40),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            const Icon(
              Icons.check_circle_outline_rounded,
              size: 60,
              color: AppColors.sage,
            ),
            const SizedBox(height: 20),
            Text(
              '${result.generatedCount} papers successfully submitted for report generation.',
              style: GoogleFonts.sourceSerif4(
                fontSize: 17,
                fontWeight: FontWeight.w600,
                color: AppColors.ink,
              ),
              textAlign: TextAlign.center,
            ),
            if (result.skippedCount > 0) ...[
              const SizedBox(height: 10),
              Text(
                '${result.skippedCount} other papers saved and will not be offered again.',
                style: GoogleFonts.ibmPlexSans(
                  fontSize: 13,
                  color: AppColors.inkSoft,
                ),
                textAlign: TextAlign.center,
              ),
            ],
            if (result.generatedPapers.isNotEmpty) ...[
              const SizedBox(height: 24),
              Align(
                alignment: Alignment.centerLeft,
                child: Text(
                  'Submitted Reports',
                  style: GoogleFonts.sourceSerif4(
                    fontSize: 15,
                    fontWeight: FontWeight.w600,
                    color: AppColors.ink,
                  ),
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
                    color: AppColors.surface,
                    border: Border.all(color: AppColors.borderSoft),
                    borderRadius: BorderRadius.circular(10),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        paper.title.isEmpty ? paper.paperId : paper.title,
                        style: GoogleFonts.ibmPlexSans(
                          fontSize: 13,
                          fontWeight: FontWeight.w600,
                          color: AppColors.ink,
                        ),
                      ),
                      const SizedBox(height: 3),
                      Text(
                        'Job: ${paper.jobId}',
                        style: GoogleFonts.ibmPlexMono(
                          fontSize: 11,
                          color: AppColors.inkFaint,
                        ),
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
                  backgroundColor: AppColors.copper,
                  foregroundColor: AppColors.onCopper,
                ),
                child: const Text('View in Pending'),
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

  // 7. Error

  Widget _buildErrorState() {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(40),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            const Icon(
              Icons.error_outline_rounded,
              size: 56,
              color: AppColors.terracotta,
            ),
            const SizedBox(height: 20),
            Text(
              'An Error Occurred',
              style: GoogleFonts.sourceSerif4(
                fontSize: 18,
                fontWeight: FontWeight.w600,
                color: AppColors.ink,
              ),
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 10),
            Text(
              widget.viewModel.errorMessage.isNotEmpty
                  ? widget.viewModel.errorMessage
                  : 'An error occurred while processing your request. Please try again.',
              style: GoogleFonts.ibmPlexSans(
                fontSize: 13,
                color: AppColors.inkSoft,
              ),
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 28),
            OutlinedButton(
              onPressed: () {
                widget.viewModel.resetToForm();
                setState(() => _showCategoryForm = false);
              },
              child: const Text('Try again'),
            ),
          ],
        ),
      ),
    );
  }
}
