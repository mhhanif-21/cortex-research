import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';
import 'explore_models.dart';
import 'explore_view_model.dart';
import '../../core/navigation/app_routes.dart';
import '../../core/theme/app_theme.dart';

// ─── ExploreScreen ────────────────────────────────────────────────────────────

class ExploreScreen extends StatefulWidget {
  const ExploreScreen({super.key, required this.viewModel});
  final ExploreViewModel viewModel;

  @override
  State<ExploreScreen> createState() => _ExploreScreenState();
}

class _ExploreScreenState extends State<ExploreScreen> {
  // Category-search form state (persisted so 'Search again' restores last values)
  String? _selectedCategory;
  double _maxResults = 10;

  // Whether the hub has transitioned to the in-screen category-search form
  bool _showCategoryForm = false;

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

  // ── AppBar helpers ──────────────────────────────────────────────────────────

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
      backgroundColor: AppColors.background,
      appBar: AppBar(
        backgroundColor: AppColors.surface,
        leading: _appBarBackEnabled()
            ? IconButton(
                icon: const Icon(Icons.arrow_back_ios_new_rounded, size: 18),
                color: AppColors.inkSoft,
                onPressed: _appBarBack(),
              )
            : const SizedBox.shrink(),
        automaticallyImplyLeading: false,
        title: Text(
          _appBarTitle(),
          style: GoogleFonts.sourceSerif4(
            fontSize: 20,
            fontWeight: FontWeight.w600,
            color: AppColors.ink,
          ),
        ),
      ),
      body: AnimatedSwitcher(
        duration: const Duration(milliseconds: 220),
        switchInCurve: Curves.easeOut,
        switchOutCurve: Curves.easeIn,
        child: KeyedSubtree(
          key: ValueKey(widget.viewModel.state == ExploreScreenState.initial
              ? (_showCategoryForm ? 'cat-form' : 'hub')
              : widget.viewModel.state.name),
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

  // ── 1. HUB ─────────────────────────────────────────────────────────────────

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
                style: GoogleFonts.ibmPlexSans(
                  fontSize: 13.5,
                  color: AppColors.inkSoft,
                  height: 1.5,
                ),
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
            ],
          ),
        ),
      ),
    );
  }

  // ── 1b. Category search form (in-screen, pushed from hub card 2) ────────────

  Widget _buildCategoryForm() {
    return Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 520),
        child: SingleChildScrollView(
          padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 32),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              // ── Category picker ──
              _SectionLabel('Category'),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                decoration: const InputDecoration(),
                value: _selectedCategory,
                dropdownColor: AppColors.surface2,
                style: GoogleFonts.ibmPlexSans(
                  fontSize: 13.5,
                  color: AppColors.ink,
                ),
                items: availableCategories.map((c) {
                  return DropdownMenuItem(
                    value: c.key,
                    child: Text(c.name),
                  );
                }).toList(),
                onChanged: (val) {
                  if (val != null) setState(() => _selectedCategory = val);
                },
              ),
              const SizedBox(height: 28),

              // ── Max papers slider ──
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  _SectionLabel('Max papers:'),
                  Container(
                    padding: const EdgeInsets.symmetric(
                        horizontal: 10, vertical: 3),
                    decoration: BoxDecoration(
                      color: AppColors.copperTint,
                      borderRadius: BorderRadius.circular(7),
                    ),
                    child: Text(
                      _maxResults.toInt().toString(),
                      style: GoogleFonts.ibmPlexMono(
                        fontSize: 13,
                        fontWeight: FontWeight.w600,
                        color: AppColors.copper,
                      ),
                    ),
                  ),
                ],
              ),
              SliderTheme(
                data: SliderTheme.of(context).copyWith(
                  activeTrackColor: AppColors.copper,
                  inactiveTrackColor: AppColors.surface2,
                  thumbColor: AppColors.copper,
                  overlayColor: AppColors.copper.withAlpha(30),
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

              // ── Search button ──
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

  // ── 2. Loading ──────────────────────────────────────────────────────────────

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

  // ── 3. Results ──────────────────────────────────────────────────────────────

  Widget _buildResultsState() {
    final result = widget.viewModel.searchResult!;
    final selectedCount = widget.viewModel.selectedCount;

    return Column(
      children: [
        // ── Results header ──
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

        // ── Paper list ──
        Expanded(
          child: ListView.separated(
            physics: const AlwaysScrollableScrollPhysics(),
            itemCount: result.candidates.length,
            separatorBuilder: (_, __) =>
                Divider(height: 1, color: AppColors.borderSoft),
            itemBuilder: (context, index) {
              final candidate = result.candidates[index];
              final isSelected =
                  widget.viewModel.selectedIds.contains(candidate.candidateId);
              return _CandidateTile(
                candidate: candidate,
                isSelected: isSelected,
                onToggle: () =>
                    widget.viewModel.toggleCandidate(candidate.candidateId),
              );
            },
          ),
        ),

        // ── Sticky footer ──
        Divider(height: 1, color: AppColors.borderSoft),
        Container(
          color: AppColors.surface,
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 20),
          child: Row(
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
        ),
      ],
    );
  }

  // ── 4. Empty ────────────────────────────────────────────────────────────────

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

  // ── 5. Generating ───────────────────────────────────────────────────────────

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

  // ── 6. Generated ────────────────────────────────────────────────────────────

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
            const SizedBox(height: 32),
            SizedBox(
              width: double.infinity,
              child: FilledButton(
                onPressed: () =>
                    Navigator.of(context).pushReplacementNamed(AppRoutes.pending),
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

  // ── 7. Error ────────────────────────────────────────────────────────────────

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
              'An error occurred while processing your request. Please try again.',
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

// ─── Action card ──────────────────────────────────────────────────────────────

class _ActionCard extends StatefulWidget {
  const _ActionCard({
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.onTap,
  });

  final IconData icon;
  final String title;
  final String subtitle;
  final VoidCallback onTap;

  @override
  State<_ActionCard> createState() => _ActionCardState();
}

class _ActionCardState extends State<_ActionCard>
    with SingleTickerProviderStateMixin {
  bool _pressed = false;

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      onTapDown: (_) => setState(() => _pressed = true),
      onTapUp: (_) {
        setState(() => _pressed = false);
        widget.onTap();
      },
      onTapCancel: () => setState(() => _pressed = false),
      child: AnimatedScale(
        scale: _pressed ? 0.98 : 1.0,
        duration: const Duration(milliseconds: 100),
        curve: Curves.easeOut,
        child: Container(
          padding: const EdgeInsets.all(18),
          decoration: BoxDecoration(
            color: AppColors.surface,
            borderRadius: BorderRadius.circular(16),
            border: Border.all(color: AppColors.border, width: 1),
          ),
          child: Row(
            children: [
              // ── Icon container ──
              Container(
                width: 46,
                height: 46,
                decoration: BoxDecoration(
                  color: AppColors.surface2,
                  borderRadius: BorderRadius.circular(13),
                ),
                child: Icon(widget.icon, color: AppColors.copper, size: 22),
              ),
              const SizedBox(width: 16),
              // ── Text ──
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      widget.title,
                      style: GoogleFonts.sourceSerif4(
                        fontSize: 15,
                        fontWeight: FontWeight.w600,
                        color: AppColors.ink,
                      ),
                    ),
                    const SizedBox(height: 3),
                    Text(
                      widget.subtitle,
                      style: GoogleFonts.ibmPlexSans(
                        fontSize: 11.8,
                        color: AppColors.inkSoft,
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 10),
              const Icon(
                Icons.chevron_right_rounded,
                color: AppColors.inkFaint,
                size: 20,
              ),
            ],
          ),
        ),
      ),
    );
  }
}

// ─── Info chip (skipped / no-html) ───────────────────────────────────────────

class _InfoChip extends StatelessWidget {
  const _InfoChip(this.label);
  final String label;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: AppColors.surface2,
        borderRadius: BorderRadius.circular(20),
        border: Border.all(color: AppColors.border, width: 1),
      ),
      child: Text(
        label,
        style: GoogleFonts.ibmPlexSans(
          fontSize: 11.5,
          fontWeight: FontWeight.w500,
          color: AppColors.inkSoft,
        ),
      ),
    );
  }
}

// ─── Section label ────────────────────────────────────────────────────────────

class _SectionLabel extends StatelessWidget {
  const _SectionLabel(this.text);
  final String text;

  @override
  Widget build(BuildContext context) {
    return Text(
      text,
      style: GoogleFonts.ibmPlexSans(
        fontSize: 12,
        fontWeight: FontWeight.w600,
        color: AppColors.inkSoft,
        letterSpacing: 0.4,
      ),
    );
  }
}

// ─── Candidate tile ───────────────────────────────────────────────────────────

class _CandidateTile extends StatelessWidget {
  const _CandidateTile({
    required this.candidate,
    required this.isSelected,
    required this.onToggle,
  });

  final ExploreCandidate candidate;
  final bool isSelected;
  final VoidCallback onToggle;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      selected: isSelected,
      child: InkWell(
        onTap: onToggle,
        splashColor: AppColors.copper.withAlpha(20),
        highlightColor: AppColors.copper.withAlpha(10),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 14),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              // ── Checkbox ──
              Padding(
                padding: const EdgeInsets.only(top: 1),
                child: Checkbox(
                  value: isSelected,
                  activeColor: AppColors.copper,
                  checkColor: AppColors.onCopper,
                  side: const BorderSide(color: AppColors.border, width: 1.5),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(5),
                  ),
                  onChanged: (val) {
                    if (val != null) onToggle();
                  },
                ),
              ),
              const SizedBox(width: 10),

              // ── Paper details ──
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      candidate.title,
                      style: GoogleFonts.sourceSerif4(
                        fontSize: 14.5,
                        fontWeight: FontWeight.w600,
                        color: AppColors.ink,
                        height: 1.35,
                      ),
                    ),
                    const SizedBox(height: 5),
                    Text(
                      _formatAuthors(candidate),
                      style: GoogleFonts.ibmPlexMono(
                        fontSize: 11,
                        color: AppColors.inkSoft,
                      ),
                    ),
                    const SizedBox(height: 8),
                    _ExpandableAbstract(abstractEn: candidate.abstractEn),
                    const SizedBox(height: 8),
                    // ── arXiv ID pill ──
                    Container(
                      padding: const EdgeInsets.symmetric(
                          horizontal: 8, vertical: 3),
                      decoration: BoxDecoration(
                        color: AppColors.copperTint,
                        borderRadius: BorderRadius.circular(6),
                        border:
                            Border.all(color: AppColors.copper.withAlpha(60)),
                      ),
                      child: Text(
                        'arXiv:${candidate.arxivId}',
                        style: GoogleFonts.ibmPlexMono(
                          fontSize: 10.5,
                          fontWeight: FontWeight.w600,
                          color: AppColors.copper,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  String _formatAuthors(ExploreCandidate c) {
    final names = c.authors.take(3).join(', ');
    final suffix = c.authors.length > 3 ? ' et al.' : '';
    final date =
        '${c.publishedAt.year}-${c.publishedAt.month.toString().padLeft(2, '0')}-${c.publishedAt.day.toString().padLeft(2, '0')}';
    return '$names$suffix · $date';
  }
}

// ─── Expandable abstract ──────────────────────────────────────────────────────

class _ExpandableAbstract extends StatefulWidget {
  const _ExpandableAbstract({required this.abstractEn});
  final String abstractEn;

  @override
  State<_ExpandableAbstract> createState() => _ExpandableAbstractState();
}

class _ExpandableAbstractState extends State<_ExpandableAbstract> {
  bool _expanded = false;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          widget.abstractEn,
          maxLines: _expanded ? null : 3,
          overflow: _expanded ? null : TextOverflow.ellipsis,
          style: GoogleFonts.ibmPlexSans(
            fontSize: 12.5,
            color: AppColors.inkSoft,
            height: 1.5,
          ),
        ),
        GestureDetector(
          onTap: () => setState(() => _expanded = !_expanded),
          child: Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text(
              _expanded ? 'Show less' : 'Show more',
              style: GoogleFonts.ibmPlexSans(
                fontSize: 11.5,
                fontWeight: FontWeight.w600,
                color: AppColors.copper,
              ),
            ),
          ),
        ),
      ],
    );
  }
}
