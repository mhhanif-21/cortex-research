// Purpose: menampilkan jadwal daily, katalog subkategori aktif, dan preferensi tampilan reader.
// Nilai operasional tetap dimuat dan disimpan melalui Core agar pengaturan berlaku lintas sesi.

import 'package:flutter/material.dart';

import '../../core/widgets/primary_navigation_shell.dart';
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
    this.onExploreRequested,
    this.onNotificationsRequested,
  }) : modelArtifactPicker =
           modelArtifactPicker ?? const FilePickerModelArtifactPicker();

  final CoreSettingsWorkflowRepository repository;
  final ReaderPreferencesStore readerPreferences;
  final ModelArtifactPicker modelArtifactPicker;
  final VoidCallback? onExploreRequested;
  final VoidCallback? onNotificationsRequested;

  @override
  State<CoreSettingsWorkflowScreen> createState() =>
      _CoreSettingsWorkflowScreenState();
}

class _CoreSettingsWorkflowScreenState
    extends State<CoreSettingsWorkflowScreen> {
  SettingsWorkflowData? _data;
  SettingsWorkflowFailure? _failure;
  String? _notice;
  TimeOfDay? _dailyTime;
  final Set<String> _selectedKeys = <String>{};
  bool _loading = true;
  bool _saving = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    super.dispose();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _failure = null;
    });
    try {
      final data = await widget.repository.load();
      if (!mounted) {
        return;
      }
      setState(() {
        _data = data;
        _dailyTime = _parseTime(data.settings.fetchTime);
        _selectedKeys
          ..clear()
          ..addAll(_activeSubcategoryKeys(data));
        _loading = false;
      });
    } on SettingsWorkflowFailure catch (failure) {
      if (mounted) {
        setState(() {
          _failure = failure;
          _loading = false;
        });
      }
    }
  }

  TimeOfDay _parseTime(String value) {
    final parts = value.split(':');
    final hour = parts.isNotEmpty ? int.tryParse(parts.first) : null;
    final minute = parts.length > 1 ? int.tryParse(parts[1]) : null;
    if (hour == null || minute == null || hour > 23 || minute > 59) {
      return const TimeOfDay(hour: 7, minute: 0);
    }
    return TimeOfDay(hour: hour, minute: minute);
  }

  List<String> _activeSubcategoryKeys(SettingsWorkflowData data) {
    final active = <String>[];
    for (final slot in data.configuration.topicSlots) {
      if (!slot.isActive) continue;
      final category = data.configuration.categoryById(slot.categoryId);
      if (category == null) continue;
      final description = category.description;
      if (description != null && description.startsWith('system:')) {
        final parts = description.split(':');
        if (parts.length >= 3 &&
            data.categoryCatalog.subcategoryByKey(parts[1]) != null) {
          active.add(parts[1]);
          continue;
        }
      }
      for (final group in data.categoryCatalog.groups) {
        for (final subcategory in group.subcategories) {
          if (subcategory.name == category.name) active.add(subcategory.key);
        }
      }
    }
    return active.toSet().toList(growable: false);
  }

  Future<void> _chooseDailyTime() async {
    final selected = await showTimePicker(
      context: context,
      initialTime: _dailyTime ?? const TimeOfDay(hour: 7, minute: 0),
      helpText: 'Choose your daily research time',
    );
    if (selected != null && mounted) setState(() => _dailyTime = selected);
  }

  Future<void> _saveDailyTime() async {
    final data = _data;
    final time = _dailyTime;
    if (data == null || time == null) return;
    await _mutate(
      () => widget.repository.saveDailyTime(
        settings: data.settings,
        fetchTime:
            '${time.hour.toString().padLeft(2, '0')}:${time.minute.toString().padLeft(2, '0')}',
      ),
    );
  }

  Future<void> _saveCategories() async {
    if (_selectedKeys.isEmpty) {
      setState(
        () => _failure = const SettingsWorkflowFailure(
          'Select at least one active subcategory.',
        ),
      );
      return;
    }
    await _mutate(
      () => widget.repository.replaceCategorySelection(
        _selectedKeys.toList(growable: false),
      ),
    );
  }

  Future<void> _mutate(Future<void> Function() operation) async {
    setState(() {
      _saving = true;
      _failure = null;
      _notice = null;
    });
    try {
      await operation();
      final data = await widget.repository.load();
      if (!mounted) return;
      setState(() {
        _data = data;
        _dailyTime = _parseTime(data.settings.fetchTime);
        _selectedKeys
          ..clear()
          ..addAll(_activeSubcategoryKeys(data));
        _notice = 'Settings saved.';
      });
    } on SettingsWorkflowFailure catch (failure) {
      if (mounted) setState(() => _failure = failure);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  void _toggleSubcategory(String key, bool selected) {
    if (selected && _selectedKeys.length >= 10) {
      setState(
        () => _failure = const SettingsWorkflowFailure(
          'You can select up to 10 active subcategories.',
        ),
      );
      return;
    }
    if (!selected && _selectedKeys.length <= 1) {
      setState(
        () => _failure = const SettingsWorkflowFailure(
          'At least one active subcategory is required.',
        ),
      );
      return;
    }
    setState(() {
      _failure = null;
      if (selected) {
        _selectedKeys.add(key);
      } else {
        _selectedKeys.remove(key);
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    if (_loading) {
      return const Scaffold(body: Center(child: CircularProgressIndicator()));
    }
    final data = _data;
    if (data == null) {
      return _failureScreen();
    }
    return Scaffold(
      appBar: PrimaryTopBar(
        title: const Text('Settings'),
        onExploreRequested: widget.onExploreRequested,
        onNotificationsRequested: widget.onNotificationsRequested,
        actions: <Widget>[
          IconButton(
            key: const ValueKey('settings-reload'),
            tooltip: 'Refresh settings',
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
          _sectionTitle('Daily research'),
          Text('Timezone: ${data.settings.timezone}'),
          const SizedBox(height: 8),
          OutlinedButton.icon(
            key: const ValueKey('settings-daily-time-picker'),
            onPressed: _saving ? null : _chooseDailyTime,
            icon: const Icon(Icons.schedule),
            label: Text(
              'Daily time: ${(_dailyTime ?? _parseTime(data.settings.fetchTime)).format(context)}',
            ),
          ),
          Align(
            alignment: Alignment.centerLeft,
            child: FilledButton(
              key: const ValueKey('settings-save-daily-time'),
              onPressed: _saving ? null : _saveDailyTime,
              child: const Text('Save daily time'),
            ),
          ),
          const Divider(height: 32),
          _sectionTitle('Active subcategories'),
          Text(
            '${_selectedKeys.length}/10 active · Catalog: ${data.categoryCatalog.source}',
            key: const ValueKey('settings-catalog-count'),
          ),
          const SizedBox(height: 4),
          const Text(
            'Select up to 10 subcategories. Each active slot receives one paper offer per day.',
          ),
          ...data.categoryCatalog.groups.map(
            (group) => ExpansionTile(
              key: ValueKey('settings-catalog-group-${group.key}'),
              title: Text(group.name),
              children: group.subcategories
                  .map(
                    (subcategory) => CheckboxListTile(
                      key: ValueKey('settings-catalog-${subcategory.key}'),
                      value: _selectedKeys.contains(subcategory.key),
                      onChanged: _saving
                          ? null
                          : (value) => _toggleSubcategory(
                              subcategory.key,
                              value ?? false,
                            ),
                      title: Text(subcategory.name),
                      subtitle: Text(subcategory.arxivCategory),
                    ),
                  )
                  .toList(growable: false),
            ),
          ),
          Align(
            alignment: Alignment.centerLeft,
            child: FilledButton(
              key: const ValueKey('settings-save-selection'),
              onPressed: _saving || _selectedKeys.isEmpty
                  ? null
                  : _saveCategories,
              child: const Text('Save active subcategories'),
            ),
          ),
        ],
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

  Widget _statusBanner() {
    final failure = _failure;
    final message = failure?.message ?? _notice!;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Text(message, key: const ValueKey('settings-status')),
      ),
    );
  }

  Widget _failureScreen() => Scaffold(
    appBar: PrimaryTopBar(
      title: const Text('Settings'),
      onExploreRequested: widget.onExploreRequested,
      onNotificationsRequested: widget.onNotificationsRequested,
    ),
    body: Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: <Widget>[
            const Icon(Icons.cloud_off_outlined, size: 44),
            const SizedBox(height: 12),
            Text(_failure?.message ?? 'Settings could not be loaded.'),
            const SizedBox(height: 12),
            FilledButton(onPressed: _load, child: const Text('Retry')),
          ],
        ),
      ),
    ),
  );
}
