// Purpose: render the authenticated F134 settings, route, model, and reader
// preference controls from durable Core data.
// Boundary: edits are never treated as saved until Core accepts them; conflicts
// and safe server failures stay visible instead of falling back to fixtures.

import 'package:flutter/material.dart';

import '../reader/reader_models.dart';
import '../reader/reader_preferences.dart';
import 'core_settings_workflow_repository.dart';
import 'model_artifact_picker.dart';
import 'settings_workflow_models.dart';

class CoreSettingsWorkflowScreen extends StatefulWidget {
  const CoreSettingsWorkflowScreen({
    super.key,
    required this.repository,
    required this.readerPreferences,
    ModelArtifactPicker? modelArtifactPicker,
  }) : modelArtifactPicker =
           modelArtifactPicker ?? const FilePickerModelArtifactPicker();

  final CoreSettingsWorkflowRepository repository;
  final ReaderPreferencesStore readerPreferences;
  final ModelArtifactPicker modelArtifactPicker;

  @override
  State<CoreSettingsWorkflowScreen> createState() =>
      _CoreSettingsWorkflowScreenState();
}

class _CoreSettingsWorkflowScreenState
    extends State<CoreSettingsWorkflowScreen> {
  final _fetchTime = TextEditingController();
  final _notificationTime = TextEditingController();
  final _reminderTime = TextEditingController();
  final _minimumReports = TextEditingController();
  final _maximumReports = TextEditingController();
  final _goal = TextEditingController();
  final _categoryName = TextEditingController();
  final _categoryDescription = TextEditingController();
  final _planStart = TextEditingController();
  final _planEnd = TextEditingController();
  final _planMinimum = TextEditingController();
  final _planMaximum = TextEditingController();
  final _manifest = TextEditingController();
  final _metrics = TextEditingController();

  SettingsWorkflowData? _data;
  SettingsWorkflowFailure? _failure;
  String? _notice;
  bool _loading = true;
  bool _saving = false;
  bool _trainingHelp = false;
  List<String> _topicIds = <String>[];
  final Set<String> _planCategoryIds = <String>{};
  final Map<String, GeminiRouteConfiguration> _routeEdits =
      <String, GeminiRouteConfiguration>{};
  PickedOnnxFile? _pickedModel;

  @override
  void initState() {
    super.initState();
    widget.readerPreferences.addListener(_refresh);
    _load();
  }

  @override
  void dispose() {
    widget.readerPreferences.removeListener(_refresh);
    _fetchTime.dispose();
    _notificationTime.dispose();
    _reminderTime.dispose();
    _minimumReports.dispose();
    _maximumReports.dispose();
    _goal.dispose();
    _categoryName.dispose();
    _categoryDescription.dispose();
    _planStart.dispose();
    _planEnd.dispose();
    _planMinimum.dispose();
    _planMaximum.dispose();
    _manifest.dispose();
    _metrics.dispose();
    super.dispose();
  }

  void _refresh() {
    if (mounted) setState(() {});
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _failure = null;
    });
    try {
      final data = await widget.repository.load();
      if (!mounted) return;
      setState(() {
        _data = data;
        _fetchTime.text = data.settings.fetchTime;
        _notificationTime.text = data.settings.notificationTime;
        _reminderTime.text = data.settings.reminderTime;
        _minimumReports.text = '${data.settings.minReports}';
        _maximumReports.text = '${data.settings.maxReports}';
        _goal.text = data.configuration.currentGoal ?? '';
        _planMinimum.text = '${data.configuration.limits.minReports}';
        _planMaximum.text = '${data.configuration.limits.maxReports}';
        _trainingHelp = data.settings.trainingHelp;
        _topicIds = data.configuration.topicSlots
            .map((slot) => slot.categoryId)
            .toList(growable: false);
        _planCategoryIds
          ..clear()
          ..addAll(_topicIds);
        _routeEdits
          ..clear()
          ..addEntries(
            data.modelRoutes.map(
              (route) => MapEntry<String, GeminiRouteConfiguration>(
                route.routeKey,
                route,
              ),
            ),
          );
        _loading = false;
      });
    } on SettingsWorkflowFailure catch (failure) {
      if (!mounted) return;
      setState(() {
        _failure = failure;
        _loading = false;
      });
    }
  }

  Future<void> _mutate(Future<void> Function() operation) async {
    setState(() {
      _saving = true;
      _failure = null;
      _notice = null;
    });
    try {
      await operation();
      final refreshed = await widget.repository.load();
      if (!mounted) return;
      setState(() {
        _apply(refreshed);
        _notice = 'Perubahan tersimpan di Core.';
      });
    } on SettingsWorkflowFailure catch (failure) {
      if (!mounted) return;
      setState(() => _failure = failure);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  void _apply(SettingsWorkflowData data) {
    _data = data;
    _fetchTime.text = data.settings.fetchTime;
    _notificationTime.text = data.settings.notificationTime;
    _reminderTime.text = data.settings.reminderTime;
    _minimumReports.text = '${data.settings.minReports}';
    _maximumReports.text = '${data.settings.maxReports}';
    _goal.text = data.configuration.currentGoal ?? '';
    _planMinimum.text = '${data.configuration.limits.minReports}';
    _planMaximum.text = '${data.configuration.limits.maxReports}';
    _trainingHelp = data.settings.trainingHelp;
    _topicIds = data.configuration.topicSlots
        .map((slot) => slot.categoryId)
        .toList(growable: false);
    _planCategoryIds
      ..clear()
      ..addAll(_topicIds);
    _routeEdits
      ..clear()
      ..addEntries(
        data.modelRoutes.map(
          (route) => MapEntry<String, GeminiRouteConfiguration>(
            route.routeKey,
            route,
          ),
        ),
      );
  }

  @override
  Widget build(BuildContext context) {
    if (_loading) {
      return Scaffold(
        body: Center(
          child: Semantics(
            liveRegion: true,
            label: 'Memuat pengaturan dari Core',
            child: const CircularProgressIndicator(),
          ),
        ),
      );
    }
    final data = _data;
    if (data == null) return _failureScreen();
    return Scaffold(
      appBar: AppBar(
        title: const Text('Pengaturan'),
        actions: <Widget>[
          IconButton(
            key: const ValueKey('settings-reload'),
            tooltip: 'Muat ulang dari Core',
            onPressed: _saving ? null : _load,
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      body: ListView(
        key: const ValueKey('core-settings-scroll'),
        padding: const EdgeInsets.all(16),
        children: <Widget>[
          if (_notice != null || _failure != null) _statusBanner(),
          _sectionTitle('Jadwal dan quota'),
          Text('Semua waktu menggunakan ${data.settings.timezone}.'),
          const SizedBox(height: 12),
          _textField(_fetchTime, 'Waktu ambil paper', 'settings-fetch-time'),
          const SizedBox(height: 12),
          _textField(
            _notificationTime,
            'Waktu notifikasi awal',
            'settings-notification-time',
          ),
          const SizedBox(height: 12),
          _textField(
            _reminderTime,
            'Waktu notifikasi pengingat',
            'settings-reminder-time',
          ),
          const SizedBox(height: 12),
          _numberField(
            _minimumReports,
            'Minimum report (${data.configuration.limits.minReports}-${data.configuration.limits.maxReports})',
            'settings-min-reports',
          ),
          const SizedBox(height: 12),
          _numberField(
            _maximumReports,
            'Maksimum report (${data.configuration.limits.minReports}-${data.configuration.limits.maxReports})',
            'settings-max-reports',
          ),
          SwitchListTile(
            key: const ValueKey('settings-training-help-toggle'),
            contentPadding: EdgeInsets.zero,
            title: const Text('Bantuan pelatihan'),
            subtitle: Text(
              _trainingHelp
                  ? 'Skor minat dapat diisi secara manual.'
                  : 'Core akan memakai skor proxy sesuai route yang dikonfigurasi.',
            ),
            value: _trainingHelp,
            onChanged: _saving
                ? null
                : (value) => setState(() => _trainingHelp = value),
          ),
          Align(
            alignment: Alignment.centerLeft,
            child: FilledButton(
              key: const ValueKey('settings-save-server'),
              onPressed: _saving ? null : () => _saveSettings(data),
              child: const Text('Simpan jadwal dan quota'),
            ),
          ),
          const Divider(height: 36),
          _goalSection(data),
          const Divider(height: 36),
          _categoriesSection(data),
          const Divider(height: 36),
          _topicsSection(data),
          const Divider(height: 36),
          _plansSection(data),
          const Divider(height: 36),
          _modelRoutesSection(data),
          const Divider(height: 36),
          _modelUploadSection(data),
          const Divider(height: 36),
          _readerPreferencesSection(),
          const SizedBox(height: 32),
        ],
      ),
    );
  }

  Widget _failureScreen() {
    final failure = _failure;
    return Scaffold(
      appBar: AppBar(title: const Text('Pengaturan')),
      body: Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: <Widget>[
              const Icon(Icons.cloud_off_outlined, size: 44),
              const SizedBox(height: 12),
              Text(failure?.message ?? 'Pengaturan belum dapat dimuat.'),
              const SizedBox(height: 12),
              FilledButton(onPressed: _load, child: const Text('Muat ulang')),
            ],
          ),
        ),
      ),
    );
  }

  Widget _statusBanner() {
    final failure = _failure;
    final message = failure?.message ?? _notice!;
    return Semantics(
      liveRegion: true,
      label: message,
      child: Card(
        color: failure == null ? null : Theme.of(context).colorScheme.errorContainer,
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(message),
              if (failure?.isConflict ?? false)
                TextButton(
                  key: const ValueKey('settings-conflict-reload'),
                  onPressed: _saving ? null : _load,
                  child: const Text('Muat ulang versi terbaru'),
                ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _sectionTitle(String label) => Padding(
    padding: const EdgeInsets.only(bottom: 8),
    child: Text(
      label,
      style: const TextStyle(fontSize: 21, fontWeight: FontWeight.bold),
    ),
  );

  Widget _textField(
    TextEditingController controller,
    String label,
    String key,
  ) => TextField(
    key: ValueKey(key),
    controller: controller,
    enabled: !_saving,
    decoration: InputDecoration(labelText: label),
  );

  Widget _numberField(
    TextEditingController controller,
    String label,
    String key,
  ) => TextField(
    key: ValueKey(key),
    controller: controller,
    enabled: !_saving,
    keyboardType: TextInputType.number,
    decoration: InputDecoration(labelText: label),
  );

  Widget _goalSection(SettingsWorkflowData data) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        _sectionTitle('Tujuan riset'),
        _textField(_goal, 'Tujuan riset saat ini', 'settings-goal'),
        const SizedBox(height: 8),
        FilledButton.tonal(
          key: const ValueKey('settings-save-goal'),
          onPressed: _saving
              ? null
              : () => _mutate(() => widget.repository.replaceGoal(_goal.text)),
          child: const Text('Simpan tujuan riset'),
        ),
      ],
    );
  }

  Widget _categoriesSection(SettingsWorkflowData data) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        _sectionTitle('Kategori'),
        _textField(_categoryName, 'Nama kategori baru', 'settings-category-name'),
        const SizedBox(height: 8),
        _textField(
          _categoryDescription,
          'Deskripsi (opsional)',
          'settings-category-description',
        ),
        const SizedBox(height: 8),
        FilledButton.tonal(
          key: const ValueKey('settings-create-category'),
          onPressed: _saving ? null : _createCategory,
          child: const Text('Tambah kategori'),
        ),
        const SizedBox(height: 12),
        if (data.configuration.categories.isEmpty)
          const Text('Belum ada kategori dari Core.')
        else
          ...data.configuration.categories.map(
            (category) => ListTile(
              key: ValueKey('settings-category-${category.id}'),
              contentPadding: EdgeInsets.zero,
              title: Text(category.name),
              subtitle: Text(
                category.archived
                    ? 'Diarsipkan'
                    : category.isLocked
                    ? 'Dikunci'
                    : (category.description ?? 'Tanpa deskripsi'),
              ),
              trailing: Wrap(
                spacing: 4,
                children: <Widget>[
                  IconButton(
                    tooltip: category.isLocked ? 'Buka kunci' : 'Kunci',
                    onPressed: _saving || category.archived
                        ? null
                        : () => _mutate(
                              () => widget.repository.setCategoryState(
                                category: category,
                                locked: !category.isLocked,
                              ),
                            ),
                    icon: Icon(category.isLocked ? Icons.lock : Icons.lock_open),
                  ),
                  IconButton(
                    tooltip: category.archived ? 'Pulihkan' : 'Arsipkan',
                    onPressed: _saving
                        ? null
                        : () => _mutate(
                              () => widget.repository.setCategoryState(
                                category: category,
                                archived: !category.archived,
                              ),
                            ),
                    icon: Icon(
                      category.archived ? Icons.unarchive : Icons.archive_outlined,
                    ),
                  ),
                ],
              ),
            ),
          ),
      ],
    );
  }

  Widget _topicsSection(SettingsWorkflowData data) {
    final configuration = data.configuration;
    final selectable = configuration.availableCategories
        .where((category) => !_topicIds.contains(category.id))
        .toList(growable: false);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        _sectionTitle('Topik berperingkat'),
        Text(
          '${_topicIds.length}/${configuration.limits.maxTopics} topik · '
          '${configuration.limits.activeTopicSlots} peringkat teratas aktif.',
        ),
        if (selectable.isNotEmpty) ...<Widget>[
          const SizedBox(height: 8),
          DropdownButtonFormField<String>(
            key: const ValueKey('settings-add-topic'),
            value: null,
            decoration: const InputDecoration(labelText: 'Tambahkan kategori ke topik'),
            items: selectable
                .map(
                  (category) => DropdownMenuItem<String>(
                    value: category.id,
                    child: Text(category.name),
                  ),
                )
                .toList(growable: false),
            onChanged: _saving ? null : (categoryId) => _addTopic(categoryId, configuration),
          ),
        ],
        const SizedBox(height: 8),
        if (_topicIds.isEmpty)
          const Text('Belum ada topik. Tambahkan kategori dari daftar di atas.')
        else
          ReorderableListView.builder(
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            itemCount: _topicIds.length,
            onReorder: _saving ? (_, __) {} : _reorderTopics,
            itemBuilder: (context, index) {
              final categoryId = _topicIds[index];
              final category = configuration.categoryById(categoryId);
              final active = index < configuration.limits.activeTopicSlots;
              return ListTile(
                key: ValueKey('settings-topic-$categoryId'),
                leading: ReorderableDragStartListener(
                  index: index,
                  child: const Icon(Icons.drag_handle),
                ),
                title: Text('${index + 1}. ${category?.name ?? categoryId}'),
                subtitle: Text(
                  active
                      ? 'Slot aktif harian'
                      : 'Di luar slot aktif; dapat dipin sementara',
                ),
                trailing: Wrap(
                  children: <Widget>[
                    if (!active)
                      IconButton(
                        key: ValueKey('settings-pin-topic-$categoryId'),
                        tooltip: 'Pin sementara',
                        onPressed: _saving
                            ? null
                            : () => _mutate(
                                  () => widget.repository.pinTopic(categoryId),
                                ),
                        icon: const Icon(Icons.push_pin_outlined),
                      ),
                    IconButton(
                      tooltip: 'Hapus dari topik',
                      onPressed: _saving
                          ? null
                          : () => setState(() => _topicIds.removeAt(index)),
                      icon: const Icon(Icons.remove_circle_outline),
                    ),
                  ],
                ),
              );
            },
          ),
        const SizedBox(height: 8),
        FilledButton.tonal(
          key: const ValueKey('settings-save-topics'),
          onPressed: _saving || _topicIds.isEmpty
              ? null
              : () => _mutate(() => widget.repository.replaceTopics(_topicIds)),
          child: const Text('Simpan urutan topik'),
        ),
      ],
    );
  }

  Widget _plansSection(SettingsWorkflowData data) {
    final configuration = data.configuration;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        _sectionTitle('Rencana topik'),
        Text('${configuration.plans.length}/${configuration.limits.maxPlans} rencana tersimpan.'),
        ...configuration.plans.map(
          (plan) => ListTile(
            key: ValueKey('settings-plan-${plan.id}'),
            contentPadding: EdgeInsets.zero,
            title: Text('${plan.startDate} — ${plan.endDate}'),
            subtitle: Text(
              '${plan.categoryIds.length} topik · '
              '${plan.generationConfig['min_reports']}-${plan.generationConfig['max_reports']} report',
            ),
          ),
        ),
        const SizedBox(height: 8),
        _textField(_planStart, 'Mulai (YYYY-MM-DD)', 'settings-plan-start'),
        const SizedBox(height: 8),
        _textField(_planEnd, 'Selesai (YYYY-MM-DD)', 'settings-plan-end'),
        const SizedBox(height: 8),
        _numberField(_planMinimum, 'Minimum report rencana', 'settings-plan-min'),
        const SizedBox(height: 8),
        _numberField(_planMaximum, 'Maksimum report rencana', 'settings-plan-max'),
        const SizedBox(height: 8),
        Wrap(
          spacing: 8,
          children: configuration.availableCategories
              .map(
                (category) => FilterChip(
                  key: ValueKey('settings-plan-category-${category.id}'),
                  label: Text(category.name),
                  selected: _planCategoryIds.contains(category.id),
                  onSelected: _saving
                      ? null
                      : (selected) => setState(() {
                            if (selected) {
                              _planCategoryIds.add(category.id);
                            } else {
                              _planCategoryIds.remove(category.id);
                            }
                          }),
                ),
              )
              .toList(growable: false),
        ),
        const SizedBox(height: 8),
        FilledButton.tonal(
          key: const ValueKey('settings-create-plan'),
          onPressed: _saving ? null : () => _createPlan(configuration),
          child: const Text('Simpan rencana topik'),
        ),
      ],
    );
  }

  Widget _modelRoutesSection(SettingsWorkflowData data) {
    final routes = _routeEdits.values.toList(growable: false)
      ..sort((left, right) => left.routeKey.compareTo(right.routeKey));
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        _sectionTitle('Urutan model Gemini'),
        const Text(
          'Setiap route memakai tepat empat model allowlisted yang unik. Urutan disimpan per route.',
        ),
        const SizedBox(height: 8),
        ...routes.map((route) => _routeEditor(route)),
      ],
    );
  }

  Widget _routeEditor(GeminiRouteConfiguration route) {
    return Card(
      key: ValueKey('settings-route-${route.routeKey}'),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(route.routeKey, style: const TextStyle(fontWeight: FontWeight.bold)),
            ReorderableListView.builder(
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              itemCount: route.modelOrder.length,
              onReorder: _saving ? (_, __) {} : (from, to) => _reorderRoute(route, from, to),
              itemBuilder: (context, index) => ListTile(
                key: ValueKey('settings-route-${route.routeKey}-${route.modelOrder[index]}'),
                leading: ReorderableDragStartListener(
                  index: index,
                  child: const Icon(Icons.drag_handle),
                ),
                title: Text('${index + 1}. ${route.modelOrder[index]}'),
              ),
            ),
            Align(
              alignment: Alignment.centerRight,
              child: TextButton(
                key: ValueKey('settings-save-route-${route.routeKey}'),
                onPressed: _saving
                    ? null
                    : () => _mutate(() => widget.repository.saveModelRoute(route)),
                child: const Text('Simpan urutan route'),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _modelUploadSection(SettingsWorkflowData data) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        _sectionTitle('Model personalisasi'),
        const Text('Pilih ONNX privat, lalu masukkan manifest dan metrics JSON yang telah divalidasi.'),
        const SizedBox(height: 8),
        OutlinedButton.icon(
          key: const ValueKey('settings-pick-onnx'),
          onPressed: _saving ? null : _pickModel,
          icon: const Icon(Icons.upload_file),
          label: Text(_pickedModel == null ? 'Pilih berkas ONNX' : _pickedModel!.name),
        ),
        const SizedBox(height: 8),
        _textField(_manifest, 'Manifest JSON', 'settings-model-manifest'),
        const SizedBox(height: 8),
        _textField(_metrics, 'Metrics JSON', 'settings-model-metrics'),
        const SizedBox(height: 8),
        FilledButton.tonal(
          key: const ValueKey('settings-upload-model'),
          onPressed: _saving ? null : () => _uploadModel(data),
          child: const Text('Unggah dan validasi model'),
        ),
        const SizedBox(height: 12),
        if (data.modelStatuses.isEmpty)
          const Text('Belum ada model dari Core.')
        else
          ...data.modelStatuses.map(
            (model) => ListTile(
              key: ValueKey('settings-model-${model.artifactId}-${model.artifactVersion}'),
              contentPadding: EdgeInsets.zero,
              title: Text('${model.artifactId} · ${model.artifactVersion}'),
              subtitle: Text(
                model.active
                    ? 'Aktif · assignment v${model.assignmentVersion}'
                    : model.lifecycleState,
              ),
              trailing: model.lifecycleState == 'registered'
                  ? TextButton(
                      key: ValueKey('settings-activate-${model.artifactId}-${model.artifactVersion}'),
                      onPressed: _saving
                          ? null
                          : () => _mutate(
                                () => widget.repository.activateModel(
                                  model: model,
                                  expectedPreviousAssignmentVersion:
                                      data.activeModelAssignmentVersion,
                                ),
                              ),
                      child: const Text('Aktifkan'),
                    )
                  : null,
            ),
          ),
        if (data.modelStatuses.any((status) => status.active))
          Align(
            alignment: Alignment.centerLeft,
            child: OutlinedButton(
              key: const ValueKey('settings-rollback-model'),
              onPressed: _saving
                  ? null
                  : () => _mutate(
                        () => widget.repository.rollbackModel(
                          data.activeModelAssignmentVersion,
                        ),
                      ),
              child: const Text('Rollback model aktif'),
            ),
          ),
      ],
    );
  }

  Widget _readerPreferencesSection() {
    final preferences = widget.readerPreferences.preferences;
    final percent = (preferences.fontScale * 100).round();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        _sectionTitle('Preferensi reader'),
        DropdownButtonFormField<ReaderTheme>(
          key: const ValueKey('settings-reader-theme'),
          value: preferences.theme,
          decoration: const InputDecoration(labelText: 'Tema reader'),
          items: ReaderTheme.values
              .map(
                (theme) => DropdownMenuItem<ReaderTheme>(
                  value: theme,
                  child: Text(theme.name),
                ),
              )
              .toList(growable: false),
          onChanged: (theme) {
            if (theme != null) widget.readerPreferences.setTheme(theme);
          },
        ),
        const SizedBox(height: 12),
        Semantics(
          label: 'Ukuran teks reader $percent persen',
          value: '$percent persen',
          child: Slider(
            key: const ValueKey('settings-reader-font-scale'),
            min: 1,
            max: 2,
            divisions: 4,
            value: preferences.fontScale,
            semanticFormatterCallback: (_) => '$percent persen',
            onChanged: widget.readerPreferences.setFontScale,
          ),
        ),
        Text('Ukuran teks: $percent%'),
        if (widget.readerPreferences.syncError != null)
          Text(widget.readerPreferences.syncError!),
      ],
    );
  }

  Future<void> _saveSettings(SettingsWorkflowData data) async {
    final limits = data.configuration.limits;
    final minimum = int.tryParse(_minimumReports.text);
    final maximum = int.tryParse(_maximumReports.text);
    if (minimum == null ||
        maximum == null ||
        minimum < limits.minReports ||
        maximum > limits.maxReports ||
        minimum > maximum) {
      setState(
        () => _failure = SettingsWorkflowFailure(
          'Quota harus berada pada ${limits.minReports}-${limits.maxReports} dan minimum tidak boleh melebihi maksimum.',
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
      ),
    );
  }

  Future<void> _createCategory() async {
    if (_categoryName.text.trim().isEmpty) {
      setState(() => _failure = const SettingsWorkflowFailure('Nama kategori wajib diisi.'));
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
      setState(
        () => _failure = SettingsWorkflowFailure(
          'Batas ${configuration.limits.maxTopics} topik dari Core telah tercapai.',
        ),
      );
      return;
    }
    setState(() => _topicIds = <String>[..._topicIds, categoryId]);
  }

  void _reorderTopics(int oldIndex, int newIndex) {
    setState(() {
      if (newIndex > oldIndex) newIndex -= 1;
      final moved = _topicIds.removeAt(oldIndex);
      _topicIds.insert(newIndex, moved);
    });
  }

  Future<void> _createPlan(SettingsConfiguration configuration) async {
    if (configuration.plans.length >= configuration.limits.maxPlans) {
      setState(
        () => _failure = SettingsWorkflowFailure(
          'Batas ${configuration.limits.maxPlans} rencana dari Core telah tercapai.',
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
      setState(
        () => _failure = const SettingsWorkflowFailure(
          'Isi rentang tanggal, minimal satu topik, dan quota rencana yang valid.',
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
    setState(() {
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
      setState(() {
        _pickedModel = picked;
        _notice = 'Berkas dipilih dan belum diunggah.';
      });
    } on SettingsWorkflowFailure catch (failure) {
      if (mounted) setState(() => _failure = failure);
    }
  }

  Future<void> _uploadModel(SettingsWorkflowData data) async {
    final file = _pickedModel;
    if (file == null || _manifest.text.trim().isEmpty || _metrics.text.trim().isEmpty) {
      setState(
        () => _failure = const SettingsWorkflowFailure(
          'Pilih ONNX serta isi manifest dan metrics JSON sebelum upload.',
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
      setState(() => _pickedModel = null);
      _manifest.clear();
      _metrics.clear();
    }
  }
}
