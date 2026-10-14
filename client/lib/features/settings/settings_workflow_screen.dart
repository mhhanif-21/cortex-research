// Purpose: menampilkan jadwal daily, katalog subkategori aktif, dan preferensi tampilan reader.
// Nilai operasional tetap dimuat dan disimpan melalui Core agar pengaturan berlaku lintas sesi.

import 'package:flutter/material.dart';

import '../../core/theme/app_appearance.dart';
import '../../core/theme/app_appearance_scope.dart';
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
        onNotificationsRequested: widget.onNotificationsRequested,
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
          _appearanceSection(context),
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
    child: Text(label, style: Theme.of(context).textTheme.headlineSmall),
  );

  /// Menampilkan preferensi tema dan tipografi global yang tersimpan per akun.
  Widget _appearanceSection(BuildContext context) {
    final store = AppAppearanceScope.maybeOf(context);
    if (store == null) return const SizedBox.shrink();
    final preferences = store.preferences;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        const Divider(height: 32),
        _sectionTitle('Application appearance'),
        Text('Theme', style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 8),
        SegmentedButton<AppThemeMode>(
          key: const ValueKey('settings-app-theme'),
          segments: const <ButtonSegment<AppThemeMode>>[
            ButtonSegment<AppThemeMode>(
              value: AppThemeMode.light,
              label: Text('Light'),
              icon: Icon(Icons.light_mode_outlined),
            ),
            ButtonSegment<AppThemeMode>(
              value: AppThemeMode.dark,
              label: Text('Dark'),
              icon: Icon(Icons.dark_mode_outlined),
            ),
          ],
          selected: <AppThemeMode>{preferences.themeMode},
          onSelectionChanged: _saving
              ? null
              : (selection) =>
                    _saveAppearance(() => store.setThemeMode(selection.single)),
        ),
        const SizedBox(height: 16),
        DropdownButtonFormField<AppFontFamily>(
          key: const ValueKey('settings-app-font-family'),
          initialValue: preferences.fontFamily,
          decoration: const InputDecoration(labelText: 'Font family'),
          items: AppFontFamily.values
              .map(
                (family) => DropdownMenuItem<AppFontFamily>(
                  value: family,
                  child: Text(family.label),
                ),
              )
              .toList(growable: false),
          onChanged: _saving
              ? null
              : (family) {
                  if (family != null) {
                    _saveAppearance(() => store.setFontFamily(family));
                  }
                },
        ),
        const SizedBox(height: 16),
        Text('Font size', style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 8),
        SegmentedButton<AppFontSize>(
          key: const ValueKey('settings-app-font-size'),
          segments: AppFontSize.values
              .map(
                (size) => ButtonSegment<AppFontSize>(
                  value: size,
                  label: Text(size.label),
                ),
              )
              .toList(growable: false),
          selected: <AppFontSize>{preferences.fontSize},
          onSelectionChanged: _saving
              ? null
              : (selection) =>
                    _saveAppearance(() => store.setFontSize(selection.single)),
        ),
      ],
    );
  }

  /// Menyimpan preferensi tampilan dan menampilkan hasilnya pada layar.
  Future<void> _saveAppearance(Future<void> Function() operation) async {
    setState(() {
      _saving = true;
      _failure = null;
      _notice = null;
    });
    try {
      await operation();
      if (mounted) setState(() => _notice = 'Appearance saved.');
    } on Object {
      if (mounted) {
        setState(
          () => _failure = const SettingsWorkflowFailure(
            'Appearance could not be saved.',
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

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
