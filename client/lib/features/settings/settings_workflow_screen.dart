// Purpose: menampilkan jadwal daily, katalog subkategori aktif, dan preferensi aplikasi.
// Data operasional dimuat lewat Core; port usage, bahasa, dan notifikasi tampil jujur saat belum tersedia.

import 'package:flutter/material.dart';

import '../../core/theme/app_appearance_scope.dart';
import '../../core/ui/app_state_views.dart';
import '../../core/widgets/primary_navigation_shell.dart';
import '../reader/reader_preferences.dart';
import 'core_settings_workflow_repository.dart';
import 'model_artifact_picker.dart';
import 'settings_account_section.dart';
import 'settings_appearance_section.dart';
import 'settings_language_view.dart';
import 'settings_notifications_view.dart';
import '../notifications/notification_preference_port.dart';
import 'settings_ports.dart';
import 'settings_reports_section.dart';
import 'settings_research_section.dart';
import 'settings_usage_view.dart';
import 'settings_widgets.dart';
import 'settings_workflow_models.dart';

class CoreSettingsWorkflowScreen extends StatefulWidget {
  const CoreSettingsWorkflowScreen({
    super.key,
    required this.repository,
    required this.readerPreferences,
    ModelArtifactPicker? modelArtifactPicker,
    this.onExploreRequested,
    this.onNotificationsRequested,
    this.usageSummary = const UnavailableUsageSummaryPort(),
    this.languagePreference = const UnavailableLanguagePreferencePort(),
    this.notificationPreference = const UnavailableNotificationPreferencePort(),
    this.onAccountRequested,
    this.onUsageRequested,
    this.onLanguageRequested,
    this.onSignOutRequested,
  }) : modelArtifactPicker =
           modelArtifactPicker ?? const FilePickerModelArtifactPicker();

  final CoreSettingsWorkflowRepository repository;
  final ReaderPreferencesStore readerPreferences;
  final ModelArtifactPicker modelArtifactPicker;
  final VoidCallback? onExploreRequested;
  final VoidCallback? onNotificationsRequested;
  final UsageSummaryPort usageSummary;
  final LanguagePreferencePort languagePreference;
  final NotificationPreferencePort notificationPreference;
  final VoidCallback? onAccountRequested;
  final VoidCallback? onUsageRequested;
  final VoidCallback? onLanguageRequested;
  final VoidCallback? onSignOutRequested;

  @override
  State<CoreSettingsWorkflowScreen> createState() =>
      _CoreSettingsWorkflowScreenState();
}

class _CoreSettingsWorkflowScreenState
    extends State<CoreSettingsWorkflowScreen> {
  SettingsWorkflowData? _data;
  SettingsWorkflowFailure? _failure;
  NotificationPreferenceSnapshot? _notificationSnapshot;
  String? _notice;
  TimeOfDay? _dailyTime;
  final Set<String> _selectedKeys = <String>{};
  bool _loading = true;
  bool _saving = false;
  bool _notificationBusy = false;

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
      final notification = await widget.notificationPreference.load();
      if (!mounted) return;
      setState(() {
        _data = data;
        _notificationSnapshot = notification;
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

  String _formatTime(TimeOfDay time) =>
      '${time.hour.toString().padLeft(2, '0')}:${time.minute.toString().padLeft(2, '0')}';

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

  /// Membuka pemilih waktu Material dan menyimpan setelah pengguna menekan OK.
  Future<void> _chooseDailyTime() async {
    final data = _data;
    if (data == null) return;
    final initial = _dailyTime ?? _parseTime(data.settings.fetchTime);
    final selected = await showTimePicker(
      context: context,
      initialTime: initial,
    );
    if (selected == null || !mounted) return;
    await _saveDailyTime(selected);
  }

  /// Menyimpan waktu harian; nilai lokal tidak berubah bila simpan gagal.
  Future<void> _saveDailyTime(TimeOfDay time) async {
    final data = _data;
    if (data == null) return;
    setState(() {
      _saving = true;
      _failure = null;
      _notice = null;
    });
    try {
      await widget.repository.saveDailyTime(
        settings: data.settings,
        fetchTime: _formatTime(time),
      );
      final reloaded = await widget.repository.load();
      if (!mounted) return;
      setState(() {
        _data = reloaded;
        _dailyTime = _parseTime(reloaded.settings.fetchTime);
        _selectedKeys
          ..clear()
          ..addAll(_activeSubcategoryKeys(reloaded));
        _notice = 'Daily time saved.';
      });
    } on SettingsWorkflowFailure catch (failure) {
      if (mounted) setState(() => _failure = failure);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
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
    setState(() {
      _saving = true;
      _failure = null;
      _notice = null;
    });
    try {
      await widget.repository.replaceCategorySelection(
        _selectedKeys.toList(growable: false),
      );
      final reloaded = await widget.repository.load();
      if (!mounted) return;
      setState(() {
        _data = reloaded;
        _dailyTime = _parseTime(reloaded.settings.fetchTime);
        _selectedKeys
          ..clear()
          ..addAll(_activeSubcategoryKeys(reloaded));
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

  Future<void> _setNotification(NotificationKind kind, bool enabled) async {
    setState(() {
      _notificationBusy = true;
      _failure = null;
      _notice = null;
    });
    final snapshot = await widget.notificationPreference.setEnabled(
      kind,
      enabled,
    );
    if (!mounted) return;
    setState(() {
      _notificationBusy = false;
      _notificationSnapshot = snapshot;
      if (snapshot.state == NotificationPreferenceState.ready) {
        _notice = 'Notification preferences saved.';
      } else {
        _failure = SettingsWorkflowFailure(
          snapshot.message.isEmpty
              ? 'Notification settings are not available yet.'
              : snapshot.message,
        );
      }
    });
  }

  void _openUsage() {
    if (widget.onUsageRequested != null) {
      widget.onUsageRequested!();
      return;
    }
    showSettingsUsageSheet(context, port: widget.usageSummary);
  }

  void _openLanguage() {
    if (widget.onLanguageRequested != null) {
      widget.onLanguageRequested!();
      return;
    }
    showSettingsLanguageSheet(context, port: widget.languagePreference);
  }

  Widget _appearanceSection(BuildContext context) {
    final store = AppAppearanceScope.maybeOf(context);
    if (store == null) return const SizedBox.shrink();
    final preferences = store.preferences;
    return SettingsAppearanceSection(
      preferences: preferences,
      enabled: !_saving,
      onThemeModeChanged: (mode) =>
          _saveAppearance(() => store.setThemeMode(mode)),
      onColorThemeChanged: (theme) =>
          _saveAppearance(() => store.setColorTheme(theme)),
      onFontFamilyChanged: (family) =>
          _saveAppearance(() => store.setFontFamily(family)),
      onFontSizeChanged: (size) =>
          _saveAppearance(() => store.setFontSize(size)),
    );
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
      body: SingleChildScrollView(
        key: const ValueKey('core-settings-scroll'),
        padding: const EdgeInsets.only(bottom: 96),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            if (_notice != null || _failure != null) _statusBanner(),
            SettingsResearchSection(
              data: data,
              dailyTime: _dailyTime,
              saving: _saving,
              selectedKeys: _selectedKeys,
              onChooseTime: _chooseDailyTime,
              onToggleSubcategory: _toggleSubcategory,
              onSaveCategories: _saveCategories,
            ),
            SettingsReportsSection(
              defaultFormatLabel: data.settings.defaultPipelineVersion,
              onUsage: _openUsage,
            ),
            _appearanceSection(context),
            _languageRow(),
            SettingsNotificationsView(
              snapshot: _notificationSnapshot,
              busy: _notificationBusy,
              onChanged: _setNotification,
            ),
            SettingsAccountSection(
              accountLabel: _accountLabel(data),
              onSignOutRequested: widget.onSignOutRequested,
            ),
          ],
        ),
      ),
    );
  }

  Widget _languageRow() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        const SettingsSectionLabel(label: 'Language'),
        SettingsRow(
          key: const ValueKey('settings-language-entry'),
          title: 'App language',
          value: 'View',
          onTap: _openLanguage,
        ),
      ],
    );
  }

  String _accountLabel(SettingsWorkflowData data) {
    final userId = data.configuration.userId.trim();
    return userId.isEmpty ? 'Not available' : userId;
  }

  Widget _statusBanner() {
    final failure = _failure;
    return Padding(
      padding: const EdgeInsets.fromLTRB(20, 12, 20, 0),
      child: AppStatusBanner(
        key: const ValueKey('settings-status'),
        message: failure?.message ?? _notice!,
        tone: failure == null ? AppStatusTone.success : AppStatusTone.error,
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
