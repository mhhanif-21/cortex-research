// Purpose: render the authenticated settings, route, model, and reader
// preference controls from durable Core data.
// Boundary: edits are never treated as saved until Core accepts them; conflicts
// and safe server failures stay visible instead of falling back to fixtures.

import 'package:flutter/material.dart';

import '../reader/reader_models.dart';
import '../reader/reader_preferences.dart';
import '../report_pipeline/report_pipeline_models.dart';
import 'core_settings_workflow_repository.dart';
import 'model_artifact_picker.dart';
import 'settings_workflow_models.dart';

part 'settings_workflow_screen_sections.dart';
part 'settings_workflow_screen_actions.dart';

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
  String _defaultPipelineVersion = htmlSinglePaperV2;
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

  // Pemicu rebuild internal agar dapat dipanggil dari berkas part.
  void _setState(VoidCallback callback) => setState(callback);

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
    _defaultPipelineVersion = data.settings.defaultPipelineVersion;
        _defaultPipelineVersion = data.settings.defaultPipelineVersion;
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
        _notice = 'Perubahan berhasil disimpan.';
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
            tooltip: 'Muat ulang dari server',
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
          _sectionTitle('Jadwal dan Kuota'),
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
            'Minimum laporan (${data.configuration.limits.minReports}-${data.configuration.limits.maxReports})',
            'settings-min-reports',
          ),
          const SizedBox(height: 12),
          _numberField(
            _maximumReports,
            'Maksimum laporan (${data.configuration.limits.minReports}-${data.configuration.limits.maxReports})',
            'settings-max-reports',
          ),
          const SizedBox(height: 12),
          _reportFormatDropdown(),
          SwitchListTile(
            key: const ValueKey('settings-training-help-toggle'),
            contentPadding: EdgeInsets.zero,
            title: const Text('Bantuan pelatihan'),
            subtitle: Text(
              _trainingHelp
                  ? 'Skor minat dapat diisi secara manual.'
                  : 'Sistem akan menggunakan skor proxy otomatis sesuai konfigurasi.',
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
              child: const Text('Simpan Jadwal dan Kuota'),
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

  // Pemilih format laporan default yang dipakai pada pembuatan otomatis harian.
  Widget _reportFormatDropdown() => DropdownButtonFormField<String>(
    key: const ValueKey('settings-default-format'),
    isExpanded: true,
    initialValue: supportedPipelineVersions.contains(_defaultPipelineVersion)
        ? _defaultPipelineVersion
        : htmlSinglePaperV2,
    decoration: const InputDecoration(labelText: 'Format laporan default'),
    items: supportedPipelineVersions
        .map(
          (version) => DropdownMenuItem<String>(
            value: version,
            child: Text(reportFormatLabels[version] ?? version),
          ),
        )
        .toList(growable: false),
    onChanged: _saving
        ? null
        : (value) {
            if (value != null) {
              setState(() => _defaultPipelineVersion = value);
            }
          },
  );
}
