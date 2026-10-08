// Part of settings_workflow_screen: aksi penyimpanan dan mutasi pengaturan.

part of 'settings_workflow_screen.dart';

extension _SettingsActions on _CoreSettingsWorkflowScreenState {
  Future<void> _saveSettings(SettingsWorkflowData data) async {
    final limits = data.configuration.limits;
    final minimum = int.tryParse(_minimumReports.text);
    final maximum = int.tryParse(_maximumReports.text);
    if (minimum == null ||
        maximum == null ||
        minimum < limits.minReports ||
        maximum > limits.maxReports ||
        minimum > maximum) {
      _setState(
        () => _failure = SettingsWorkflowFailure(
          'Kuota harus berada pada ${limits.minReports}-${limits.maxReports} dan minimum tidak boleh melebihi maksimum.',
        ),
      );
      return;
    }
    await _mutate(
      () => widget.repository.saveSettings(
        settings: data.settings,
        fetchTime: _fetchTime.text.trim(),
        notificationTime: _notificationTime.text.trim(),
        reminderTime: _reminderTime.text.trim(),
        minReports: minimum,
        maxReports: maximum,
        trainingHelp: _trainingHelp,
        defaultPipelineVersion: _defaultPipelineVersion,
      ),
    );
  }

  Future<void> _createCategory() async {
    if (_categoryName.text.trim().isEmpty) {
      _setState(() => _failure = const SettingsWorkflowFailure('Nama kategori wajib diisi.'));
      return;
    }
    await _mutate(
      () => widget.repository.createCategory(
        name: _categoryName.text,
        description: _categoryDescription.text,
      ),
    );
    if (mounted && _failure == null) {
      _categoryName.clear();
      _categoryDescription.clear();
    }
  }

  void _addTopic(String? categoryId, SettingsConfiguration configuration) {
    if (categoryId == null) return;
    if (_topicIds.length >= configuration.limits.maxTopics) {
      _setState(
        () => _failure = SettingsWorkflowFailure(
          'Batas ${configuration.limits.maxTopics} topik telah tercapai.',
        ),
      );
      return;
    }
    _setState(() => _topicIds = <String>[..._topicIds, categoryId]);
  }

  void _reorderTopics(int oldIndex, int newIndex) {
    _setState(() {
      if (newIndex > oldIndex) newIndex -= 1;
      final moved = _topicIds.removeAt(oldIndex);
      _topicIds.insert(newIndex, moved);
    });
  }

  Future<void> _createPlan(SettingsConfiguration configuration) async {
    if (configuration.plans.length >= configuration.limits.maxPlans) {
      _setState(
        () => _failure = SettingsWorkflowFailure(
          'Batas ${configuration.limits.maxPlans} rencana telah tercapai.',
        ),
      );
      return;
    }
    final minimum = int.tryParse(_planMinimum.text);
    final maximum = int.tryParse(_planMaximum.text);
    if (minimum == null ||
        maximum == null ||
        minimum < configuration.limits.minReports ||
        maximum > configuration.limits.maxReports ||
        minimum > maximum ||
        _planCategoryIds.isEmpty) {
      _setState(
        () => _failure = const SettingsWorkflowFailure(
          'Isi rentang tanggal, minimal satu topik, dan kuota rencana yang valid.',
        ),
      );
      return;
    }
    await _mutate(
      () => widget.repository.createPlan(
        startDate: _planStart.text.trim(),
        endDate: _planEnd.text.trim(),
        categoryIds: _planCategoryIds.toList(growable: false),
        minReports: minimum,
        maxReports: maximum,
      ),
    );
  }

  void _reorderRoute(GeminiRouteConfiguration route, int oldIndex, int newIndex) {
    _setState(() {
      if (newIndex > oldIndex) newIndex -= 1;
      final order = List<String>.of(route.modelOrder);
      final moved = order.removeAt(oldIndex);
      order.insert(newIndex, moved);
      _routeEdits[route.routeKey] = GeminiRouteConfiguration(
        routeKey: route.routeKey,
        modelOrder: order,
        version: route.version,
      );
    });
  }

  Future<void> _pickModel() async {
    try {
      final picked = await widget.modelArtifactPicker.pickOnnx();
      if (!mounted || picked == null) return;
      _setState(() {
        _pickedModel = picked;
        _notice = 'Berkas dipilih dan belum diunggah.';
      });
    } on SettingsWorkflowFailure catch (failure) {
      if (mounted) _setState(() => _failure = failure);
    }
  }

  Future<void> _uploadModel(SettingsWorkflowData data) async {
    final file = _pickedModel;
    if (file == null || _manifest.text.trim().isEmpty || _metrics.text.trim().isEmpty) {
      _setState(
        () => _failure = const SettingsWorkflowFailure(
          'Pilih ONNX serta isi manifest dan metrics JSON sebelum unggah.',
        ),
      );
      return;
    }
    await _mutate(
      () => widget.repository.uploadModel(
        configuration: data.configuration,
        file: file,
        manifestJson: _manifest.text,
        metricsJson: _metrics.text,
      ),
    );
    if (mounted && _failure == null) {
      _setState(() => _pickedModel = null);
      _manifest.clear();
      _metrics.clear();
    }
  }
}
