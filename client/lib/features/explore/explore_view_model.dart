// Purpose: mengoordinasikan sesi pencarian kustom, pemilihan area simpan, dan generasi.

import 'package:flutter/foundation.dart';
import 'core_explore_repository.dart';
import 'explore_models.dart';
import '../report_pipeline/report_pipeline_models.dart';

class ExploreViewModel extends ChangeNotifier {
  ExploreViewModel({required CoreExploreRepository repository})
    : _repository = repository {
    _restoreHoldingArea();
  }
  final CoreExploreRepository _repository;

  ExploreScreenState _state = ExploreScreenState.initial;
  ExploreScreenState get state => _state;

  ExploreSearchResult? _searchResult;
  ExploreSearchResult? get searchResult => _searchResult;

  ExploreGenerateResult? _generateResult;
  ExploreGenerateResult? get generateResult => _generateResult;

  String _errorMessage = '';
  String get errorMessage => _errorMessage;

  final Set<String> _selectedIds = {};
  Set<String> get selectedIds => Set.unmodifiable(_selectedIds);
  int get selectedCount => _selectedIds.length;

  /// Menandakan holding area sesi backend masih dapat dipulihkan.
  bool get hasHoldingArea => _repository.holdingArea != null;

  String? lastCategoryKey;
  int lastMaxResults = 10;

  String selectedPipelineVersion = htmlSinglePaperV2;

  void selectPipelineVersion(String pipelineVersion) {
    if (!supportedPipelineVersions.contains(pipelineVersion)) return;
    selectedPipelineVersion = pipelineVersion;
    notifyListeners();
  }

  /// Memulihkan hasil pencarian yang masih tersimpan pada sesi backend.
  void restoreHoldingArea() {
    if (_repository.holdingArea == null) return;
    _restoreHoldingArea();
    notifyListeners();
  }

  void _restoreHoldingArea() {
    final holdingArea = _repository.holdingArea;
    if (holdingArea == null) return;
    _searchResult = holdingArea;
    _selectedIds
      ..clear()
      ..addAll(_repository.holdingSelection);
    lastCategoryKey = holdingArea.categoryKey;
    _state = holdingArea.candidates.isEmpty
        ? ExploreScreenState.empty
        : ExploreScreenState.results;
  }

  void toggleCandidate(String candidateId) {
    if (_selectedIds.contains(candidateId)) {
      _selectedIds.remove(candidateId);
    } else {
      _selectedIds.add(candidateId);
    }
    _repository.syncHoldingSelection(_selectedIds);
    notifyListeners();
  }

  void selectAll() {
    if (_searchResult != null) {
      _selectedIds.addAll(_searchResult!.candidates.map((c) => c.candidateId));
      _repository.syncHoldingSelection(_selectedIds);
      notifyListeners();
    }
  }

  void deselectAll() {
    _selectedIds.clear();
    _repository.syncHoldingSelection(_selectedIds);
    notifyListeners();
  }

  Future<void> search({
    required String categoryKey,
    required int maxResults,
  }) async {
    _state = ExploreScreenState.loading;
    _errorMessage = '';
    _searchResult = null;
    lastCategoryKey = categoryKey;
    lastMaxResults = maxResults;
    notifyListeners();
    try {
      final result = await _repository.search(
        categoryKey: categoryKey,
        maxResults: maxResults,
      );
      _searchResult = result;
      _selectedIds.clear();
      _state = result.candidates.isEmpty
          ? ExploreScreenState.empty
          : ExploreScreenState.results;
    } catch (e) {
      _state = ExploreScreenState.error;
      _errorMessage = e.toString();
    }
    notifyListeners();
  }

  Future<void> generateSelected() async {
    if (_selectedIds.isEmpty || _searchResult == null) return;
    _state = ExploreScreenState.generating;
    notifyListeners();
    try {
      final result = await _repository.generate(
        sessionId: _searchResult!.sessionId,
        candidateIds: _selectedIds.toList(),
        pipelineVersion: selectedPipelineVersion,
      );
      _generateResult = result;
      _selectedIds.clear();
      _state = ExploreScreenState.generated;
    } catch (e) {
      _state = ExploreScreenState.error;
      _errorMessage = e.toString();
    }
    notifyListeners();
  }

  void resetToForm() {
    _state = ExploreScreenState.initial;
    _generateResult = null;
    _errorMessage = '';
    notifyListeners();
  }
}
