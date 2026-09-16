import 'package:flutter/material.dart';
import 'explore_models.dart';
import 'explore_view_model.dart';
import '../../core/navigation/app_routes.dart';

class ExploreScreen extends StatefulWidget {
  const ExploreScreen({super.key, required this.viewModel});
  final ExploreViewModel viewModel;

  @override
  State<ExploreScreen> createState() => _ExploreScreenState();
}

class _ExploreScreenState extends State<ExploreScreen> {
  String? _selectedCategory;
  double _maxResults = 10;

  @override
  void initState() {
    super.initState();
    widget.viewModel.addListener(_onViewModelChanged);
    _selectedCategory = widget.viewModel.lastCategoryKey ?? availableCategories.first.key;
    _maxResults = widget.viewModel.lastMaxResults.toDouble();
  }

  @override
  void dispose() {
    widget.viewModel.removeListener(_onViewModelChanged);
    super.dispose();
  }

  void _onViewModelChanged() {
    if (widget.viewModel.state == ExploreScreenState.generated) {
      final genResult = widget.viewModel.generateResult;
      if (genResult != null && genResult.generatedPapers.isNotEmpty) {
        final first = genResult.generatedPapers.first;
        if (mounted) {
          if (genResult.generatedCount > 1) {
            ScaffoldMessenger.of(context).showSnackBar(
              SnackBar(
                content: Text(
                  '${genResult.generatedCount} paper masuk antrean. Paper lainnya dapat dilihat di menu Pending.',
                ),
              ),
            );
          }
          Navigator.of(context).pushReplacementNamed(
            AppRoutes.reportGenerate(first.paperId),
            arguments: first.jobId,
          );
          return;
        }
      }
    }
    setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Jelajahi Paper'),
      ),
      body: _buildBody(),
    );
  }

  Widget _buildBody() {
    switch (widget.viewModel.state) {
      case ExploreScreenState.initial:
        return _buildInitialState();
      case ExploreScreenState.loading:
        return _buildLoadingState();
      case ExploreScreenState.results:
        return _buildResultsState();
      case ExploreScreenState.empty:
        return _buildEmptyState();
      case ExploreScreenState.generating:
        return _buildGeneratingState();
      case ExploreScreenState.generated:
        return _buildGeneratedState();
      case ExploreScreenState.error:
        return _buildErrorState();
    }
  }

  Widget _buildInitialState() {
    return Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 600),
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(24.0),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const Text(
                'Cari paper berdasarkan kategori riset Anda dari arsip arXiv terbaru.',
                style: TextStyle(fontSize: 16),
              ),
              const SizedBox(height: 32),
              DropdownButtonFormField<String>(
                decoration: const InputDecoration(
                  labelText: 'Kategori',
                  border: OutlineInputBorder(),
                ),
                initialValue: _selectedCategory,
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
              const SizedBox(height: 32),
              Text(
                'Jumlah maksimal paper: ${_maxResults.toInt()}',
                style: Theme.of(context).textTheme.titleMedium,
              ),
              Slider(
                value: _maxResults,
                min: 1,
                max: 10,
                divisions: 9,
                label: _maxResults.toInt().toString(),
                onChanged: (val) => setState(() => _maxResults = val),
              ),
              const SizedBox(height: 48),
              FilledButton.icon(
                icon: const Icon(Icons.search),
                label: const Padding(
                  padding: EdgeInsets.all(16.0),
                  child: Text('Cari Paper'),
                ),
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

  Widget _buildLoadingState() {
    final catName = availableCategories.firstWhere((c) => c.key == widget.viewModel.lastCategoryKey, orElse: () => availableCategories.first).name;
    return Center(
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          const CircularProgressIndicator(),
          const SizedBox(height: 24),
          Text('Mencari paper di arXiv...', style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 8),
          Text(catName, style: Theme.of(context).textTheme.bodyMedium),
        ],
      ),
    );
  }

  Widget _buildResultsState() {
    final result = widget.viewModel.searchResult!;
    final selectedCount = widget.viewModel.selectedCount;

    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.all(16.0),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                '${result.candidates.length} paper ditemukan · ${result.categoryName}',
                style: Theme.of(context).textTheme.titleLarge,
              ),
              const SizedBox(height: 8),
              if (result.totalExcluded > 0 || result.totalNoHtml > 0)
                Wrap(
                  spacing: 8,
                  children: [
                    if (result.totalExcluded > 0)
                      Chip(label: Text('${result.totalExcluded} paper dilewati')),
                    if (result.totalNoHtml > 0)
                      Chip(label: Text('${result.totalNoHtml} tanpa sumber HTML')),
                  ],
                ),
              const SizedBox(height: 16),
              const Text('Pilih paper yang ingin dibuatkan laporan analisis.'),
              Row(
                children: [
                  TextButton(
                    onPressed: widget.viewModel.selectAll,
                    child: const Text('Pilih Semua'),
                  ),
                  TextButton(
                    onPressed: widget.viewModel.deselectAll,
                    child: const Text('Batal Pilih Semua'),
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
            separatorBuilder: (context, index) => const Divider(height: 1),
            itemBuilder: (context, index) {
              final candidate = result.candidates[index];
              final isSelected = widget.viewModel.selectedIds.contains(candidate.candidateId);
              return Semantics(
                selected: isSelected,
                child: InkWell(
                  onTap: () => widget.viewModel.toggleCandidate(candidate.candidateId),
                  child: Padding(
                    padding: const EdgeInsets.all(16.0),
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Checkbox(
                          value: isSelected,
                          onChanged: (val) {
                            if (val != null) widget.viewModel.toggleCandidate(candidate.candidateId);
                          },
                        ),
                        const SizedBox(width: 16),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                candidate.title,
                                style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 16),
                              ),
                              const SizedBox(height: 4),
                              Text(
                                '${candidate.authors.take(3).join(', ')}${candidate.authors.length > 3 ? ' et al.' : ''} · ${candidate.publishedAt.year}-${candidate.publishedAt.month.toString().padLeft(2, '0')}-${candidate.publishedAt.day.toString().padLeft(2, '0')}',
                                style: Theme.of(context).textTheme.bodySmall,
                              ),
                              const SizedBox(height: 8),
                              _ExpandableAbstract(abstractEn: candidate.abstractEn),
                              const SizedBox(height: 8),
                              Container(
                                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                                decoration: BoxDecoration(
                                  color: Theme.of(context).colorScheme.primaryContainer.withAlpha(50),
                                  borderRadius: BorderRadius.circular(6),
                                  border: Border.all(color: Theme.of(context).colorScheme.primary.withAlpha(60)),
                                ),
                                child: Text(
                                  'arXiv:${candidate.arxivId}',
                                  style: TextStyle(
                                    fontSize: 11,
                                    fontWeight: FontWeight.w600,
                                    color: Theme.of(context).colorScheme.primary,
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
            },
          ),
        ),
        const Divider(height: 1),
        Padding(
          padding: const EdgeInsets.all(16.0),
          child: Row(
            mainAxisAlignment: MainAxisAlignment.end,
            children: [
              OutlinedButton(
                onPressed: () {
                  _selectedCategory = widget.viewModel.lastCategoryKey;
                  _maxResults = widget.viewModel.lastMaxResults.toDouble();
                  widget.viewModel.resetToForm();
                },
                child: const Text('Cari Lagi'),
              ),
              const SizedBox(width: 16),
              FilledButton(
                onPressed: selectedCount > 0 ? widget.viewModel.generateSelected : null,
                child: Text('Buat Laporan $selectedCount Paper'),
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
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Icon(Icons.inbox_outlined, size: 64, color: Theme.of(context).colorScheme.outline),
          const SizedBox(height: 24),
          Text('Tidak ada paper baru ditemukan', style: Theme.of(context).textTheme.titleLarge),
          if (result != null && result.totalExcluded > 0) ...[
            const SizedBox(height: 8),
            Text('${result.totalExcluded} paper dilewati karena sudah pernah diproses.'),
          ],
          const SizedBox(height: 24),
          OutlinedButton(
            onPressed: widget.viewModel.resetToForm,
            child: const Text('Cari Lagi'),
          ),
        ],
      ),
    );
  }

  Widget _buildGeneratingState() {
    return Center(
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          const CircularProgressIndicator(),
          const SizedBox(height: 24),
          Text(
            'Mengirim ${widget.viewModel.selectedCount} paper untuk pembuatan laporan...',
            style: Theme.of(context).textTheme.titleMedium,
          ),
        ],
      ),
    );
  }

  Widget _buildGeneratedState() {
    final result = widget.viewModel.generateResult!;
    return Center(
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Icon(Icons.check_circle_outline, size: 64, color: Theme.of(context).colorScheme.primary),
          const SizedBox(height: 24),
          Text(
            '${result.generatedCount} paper berhasil dikirim untuk pembuatan laporan.',
            style: Theme.of(context).textTheme.titleLarge,
            textAlign: TextAlign.center,
          ),
          if (result.skippedCount > 0) ...[
            const SizedBox(height: 8),
            Text('${result.skippedCount} paper lainnya disimpan dan tidak akan ditawarkan lagi.'),
          ],
          const SizedBox(height: 32),
          FilledButton(
            onPressed: () {
              Navigator.of(context).pushReplacementNamed(AppRoutes.pending);
            },
            child: const Text('Lihat Status di Tertunda'),
          ),
          const SizedBox(height: 16),
          OutlinedButton(
            onPressed: widget.viewModel.resetToForm,
            child: const Text('Cari Paper Lagi'),
          ),
        ],
      ),
    );
  }

  Widget _buildErrorState() {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(32.0),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Icon(Icons.error_outline, size: 64, color: Theme.of(context).colorScheme.error),
            const SizedBox(height: 24),
            Text('Terjadi Kesalahan', style: Theme.of(context).textTheme.titleLarge),
            const SizedBox(height: 8),
            Text('Terjadi kesalahan saat memproses permintaan. Silakan coba lagi.', textAlign: TextAlign.center),
            const SizedBox(height: 24),
            OutlinedButton(
              onPressed: widget.viewModel.resetToForm,
              child: const Text('Coba Lagi'),
            ),
          ],
        ),
      ),
    );
  }
}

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
          style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                color: Theme.of(context).colorScheme.onSurfaceVariant,
              ),
        ),
        InkWell(
          onTap: () => setState(() => _expanded = !_expanded),
          child: Padding(
            padding: const EdgeInsets.only(top: 4.0, bottom: 4.0),
            child: Text(
              _expanded ? 'Tampilkan lebih sedikit' : 'Selengkapnya',
              style: TextStyle(
                color: Theme.of(context).colorScheme.primary,
                fontWeight: FontWeight.bold,
                fontSize: 12,
              ),
            ),
          ),
        ),
      ],
    );
  }
}
