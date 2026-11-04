// Purpose: menampilkan katalog kategori dan subkategori Explore dari server.
// Layar mengembalikan subkategori terpilih agar pemanggil memulai pencarian nyata.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_fields.dart';
import '../../core/ui/app_rows.dart';
import '../../core/ui/app_state_views.dart';
import 'explore_models.dart';
import 'explore_view_model.dart';

/// Layar katalog yang menampilkan seluruh grup dan pencarian topik lintas grup.
class ExploreCategoriesOverviewScreen extends StatefulWidget {
  const ExploreCategoriesOverviewScreen({
    super.key,
    required this.viewModel,
    this.closeOnSelection = true,
  });
  final bool closeOnSelection;

  final ExploreViewModel viewModel;

  @override
  State<ExploreCategoriesOverviewScreen> createState() =>
      _ExploreCategoriesOverviewScreenState();
}

class _ExploreCategoriesOverviewScreenState
    extends State<ExploreCategoriesOverviewScreen> {
  final TextEditingController _search = TextEditingController();
  String _query = '';

  @override
  void initState() {
    super.initState();
    // Pemuatan ditunda ke akhir frame agar tidak memicu build ganda saat mount.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) widget.viewModel.loadCatalogIfNeeded();
    });
  }

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  /// Membuka layar subkategori dan menutup katalog setelah topik dipilih.
  Future<void> _openGroup(ExploreCatalogGroup group) async {
    final selected = await Navigator.of(context).push<bool>(
      MaterialPageRoute(
        builder: (context) => ExploreSubcategoriesScreen(
          viewModel: widget.viewModel,
          group: group,
        ),
      ),
    );
    if (selected == true && mounted && widget.closeOnSelection) {
      Navigator.of(context).pop();
    }
  }

  /// Memulai pencarian nyata untuk subkategori lalu menutup katalog.
  void _selectSubcategory(ExploreCatalogSubcategory subcategory) {
    widget.viewModel.search(
      categoryKey: subcategory.key,
      maxResults: widget.viewModel.lastMaxResults,
      categoryLabel: subcategory.label,
    );
    if (widget.closeOnSelection) Navigator.of(context).pop();
  }

  /// Menyaring grup dan subkategori berdasarkan kueri pencarian aktif.
  List<ExploreCatalogGroup> _matchingGroups(ExploreCatalog catalog) {
    final query = _query.trim().toLowerCase();
    if (query.isEmpty) return catalog.groups;
    final groups = <ExploreCatalogGroup>[];
    for (final group in catalog.groups) {
      final matches = group.subcategories
          .where((subcategory) {
            final haystack =
                '${subcategory.label} ${subcategory.arxivCategory} ${group.label}'
                    .toLowerCase();
            return haystack.contains(query);
          })
          .toList(growable: false);
      if (matches.isNotEmpty) {
        groups.add(
          ExploreCatalogGroup(
            key: group.key,
            label: group.label,
            subcategories: matches,
          ),
        );
      }
    }
    return groups;
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Categories')),
      body: AnimatedBuilder(
        animation: widget.viewModel,
        builder: (context, _) => _buildBody(context),
      ),
    );
  }

  Widget _buildBody(BuildContext context) {
    return switch (widget.viewModel.catalogState) {
      ExploreCatalogLoadState.idle ||
      ExploreCatalogLoadState.loading => _buildLoading(context),
      ExploreCatalogLoadState.empty => Center(
        child: AppEmptyState(
          key: const ValueKey('explore-catalog-empty'),
          icon: Icons.category_outlined,
          title: 'No categories available',
          message:
              'The category catalog is empty right now. Refresh to try again.',
          actionLabel: 'Try again',
          onAction: widget.viewModel.loadCatalog,
        ),
      ),
      ExploreCatalogLoadState.error => Center(
        child: AppErrorState(
          key: const ValueKey('explore-catalog-error'),
          message: widget.viewModel.catalogErrorMessage,
          onRetry: widget.viewModel.loadCatalog,
        ),
      ),
      ExploreCatalogLoadState.loaded => _buildCatalog(
        context,
        widget.viewModel.catalog!,
      ),
    };
  }

  Widget _buildLoading(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Center(
      key: const ValueKey('explore-catalog-loading'),
      child: Padding(
        padding: const EdgeInsets.all(32),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: <Widget>[
            const CircularProgressIndicator(),
            const SizedBox(height: 20),
            Text(
              'Loading categories...',
              textAlign: TextAlign.center,
              style: TextStyle(fontSize: 15, color: tokens.ink2),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildCatalog(BuildContext context, ExploreCatalog catalog) {
    final tokens = context.appThemeTokens;
    final groups = _matchingGroups(catalog);
    final topicCount = groups.fold<int>(
      0,
      (total, group) => total + group.subcategories.length,
    );
    return ListView(
      key: const ValueKey('explore-catalog-overview'),
      padding: const EdgeInsets.only(bottom: 32),
      children: <Widget>[
        if (!widget.closeOnSelection && widget.viewModel.hasHoldingArea)
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 12, 20, 0),
            child: OutlinedButton.icon(
              onPressed: widget.viewModel.restoreHoldingArea,
              icon: const Icon(Icons.restore_rounded),
              label: const Text('Back to search results'),
            ),
          ),

        Padding(
          padding: const EdgeInsets.fromLTRB(20, 16, 20, 0),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(
                'Choose where your papers come from',
                style: TextStyle(fontSize: 13, color: tokens.inkSoft),
              ),
              const SizedBox(height: 12),
              Row(
                children: <Widget>[
                  Expanded(
                    child: Text(
                      'Subcategories',
                      style: TextStyle(
                        fontSize: 13,
                        fontWeight: FontWeight.w600,
                        color: tokens.inkSoft,
                      ),
                    ),
                  ),
                  Text(
                    '$topicCount topics',
                    style: TextStyle(
                      fontSize: 18,
                      fontWeight: FontWeight.w700,
                      color: tokens.copper,
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
          child: AppSearchField(
            key: const ValueKey('explore-catalog-search'),
            controller: _search,
            hint: 'Search topics in all categories',
            onChanged: (value) => setState(() => _query = value),
          ),
        ),
        if (_query.trim().isEmpty) ...<Widget>[
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 16, 20, 6),
            child: Text(
              'All categories',
              style: TextStyle(
                fontSize: 13,
                fontWeight: FontWeight.w600,
                color: tokens.inkSoft,
              ),
            ),
          ),
          for (final group in catalog.groups)
            AppListRow(
              key: ValueKey('explore-catalog-group-${group.key}'),
              title: group.label,
              subtitle: group.subcategories
                  .take(3)
                  .map((subcategory) => subcategory.label)
                  .join(', '),
              trailing: Row(
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  Text(
                    '${group.subcategories.length} topics',
                    style: TextStyle(fontSize: 12, color: tokens.inkSoft),
                  ),
                  const SizedBox(width: 4),
                  Icon(Icons.chevron_right, size: 18, color: tokens.inkFaint),
                ],
              ),
              onTap: () => _openGroup(group),
            ),
        ] else if (groups.isEmpty)
          _buildNoMatch(context, catalog)
        else ...<Widget>[
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 10, 20, 0),
            child: Text(
              '$topicCount topics in ${groups.length} categories',
              style: TextStyle(fontSize: 12, color: tokens.inkSoft),
            ),
          ),
          for (final group in groups) ...<Widget>[
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 16, 20, 6),
              child: Text(
                '${group.label} · ${group.subcategories.length} matches',
                style: TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w600,
                  color: tokens.inkSoft,
                ),
              ),
            ),
            for (final subcategory in group.subcategories)
              AppListRow(
                key: ValueKey('explore-catalog-subcategory-${subcategory.key}'),
                title: subcategory.label,
                subtitle: 'arXiv · ${subcategory.arxivCategory}',
                trailing: Text(
                  'Search',
                  style: TextStyle(
                    fontSize: 12.5,
                    fontWeight: FontWeight.w600,
                    color: tokens.copper,
                  ),
                ),
                onTap: () => _selectSubcategory(subcategory),
              ),
          ],
        ],
      ],
    );
  }

  Widget _buildNoMatch(BuildContext context, ExploreCatalog catalog) {
    final tokens = context.appThemeTokens;
    final suggestions = catalog.subcategories.take(3).toList(growable: false);
    return Padding(
      key: const ValueKey('explore-catalog-search-empty'),
      padding: const EdgeInsets.fromLTRB(24, 40, 24, 24),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Icon(Icons.search_off, size: 40, color: tokens.inkSoft),
          const SizedBox(height: 16),
          Text(
            'No topic matches',
            style: TextStyle(
              fontSize: 22,
              fontWeight: FontWeight.w700,
              color: tokens.ink,
            ),
          ),
          const SizedBox(height: 8),
          Text(
            'Topics are broad areas like Neuroscience or Genomics, not single '
            'species or methods. Try a broader word.',
            style: TextStyle(fontSize: 14, height: 1.55, color: tokens.ink2),
          ),
          if (suggestions.isNotEmpty) ...<Widget>[
            const SizedBox(height: 16),
            Text(
              'Try instead',
              style: TextStyle(
                fontSize: 13,
                fontWeight: FontWeight.w600,
                color: tokens.inkSoft,
              ),
            ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: <Widget>[
                for (final subcategory in suggestions)
                  AppChip(
                    label: subcategory.label,
                    tone: AppChipTone.filter,
                    onTap: () => _selectSubcategory(subcategory),
                  ),
              ],
            ),
          ],
          const SizedBox(height: 20),
          AppPrimaryButton(
            label: 'Browse all categories',
            tone: AppButtonTone.secondary,
            expand: true,
            onPressed: () {
              _search.clear();
              setState(() => _query = '');
            },
          ),
        ],
      ),
    );
  }
}

/// Layar subkategori untuk satu grup katalog, termasuk pencarian di dalam grup.
class ExploreSubcategoriesScreen extends StatefulWidget {
  const ExploreSubcategoriesScreen({
    super.key,
    required this.viewModel,
    required this.group,
  });

  final ExploreViewModel viewModel;
  final ExploreCatalogGroup group;

  @override
  State<ExploreSubcategoriesScreen> createState() =>
      _ExploreSubcategoriesScreenState();
}

class _ExploreSubcategoriesScreenState
    extends State<ExploreSubcategoriesScreen> {
  final TextEditingController _search = TextEditingController();
  String _query = '';

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final query = _query.trim().toLowerCase();
    final matches = widget.group.subcategories
        .where((subcategory) {
          if (query.isEmpty) return true;
          return '${subcategory.label} ${subcategory.arxivCategory}'
              .toLowerCase()
              .contains(query);
        })
        .toList(growable: false);
    return Scaffold(
      appBar: AppBar(title: Text(widget.group.label)),
      body: ListView(
        key: const ValueKey('explore-subcategories'),
        padding: const EdgeInsets.only(bottom: 32),
        children: <Widget>[
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 16, 20, 0),
            child: Text(
              'Pick a topic to search recent arXiv papers.',
              style: TextStyle(fontSize: 13, color: tokens.inkSoft),
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
            child: AppSearchField(
              key: const ValueKey('explore-subcategory-search'),
              controller: _search,
              hint: 'Search name or topic',
              onChanged: (value) => setState(() => _query = value),
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 10, 20, 6),
            child: Text(
              '${matches.length} of ${widget.group.subcategories.length} topics',
              style: TextStyle(fontSize: 12, color: tokens.inkSoft),
            ),
          ),
          if (matches.isEmpty)
            Padding(
              key: const ValueKey('explore-subcategory-search-empty'),
              padding: const EdgeInsets.fromLTRB(20, 32, 20, 0),
              child: AppEmptyState(
                icon: Icons.search_off,
                title: 'No topic matches',
                message: 'Try a broader word inside ${widget.group.label}.',
              ),
            )
          else
            for (final subcategory in matches)
              AppListRow(
                key: ValueKey('explore-subcategory-${subcategory.key}'),
                title: subcategory.label,
                subtitle: 'arXiv · ${subcategory.arxivCategory}',
                trailing: Text(
                  'Search',
                  style: TextStyle(
                    fontSize: 12.5,
                    fontWeight: FontWeight.w600,
                    color: tokens.copper,
                  ),
                ),
                onTap: () {
                  widget.viewModel.search(
                    categoryKey: subcategory.key,
                    maxResults: widget.viewModel.lastMaxResults,
                    categoryLabel: subcategory.label,
                  );
                  Navigator.of(context).pop(true);
                },
              ),
        ],
      ),
    );
  }
}
