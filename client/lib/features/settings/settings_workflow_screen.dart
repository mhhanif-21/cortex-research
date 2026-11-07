// Menampilkan jadwal daily, katalog subkategori aktif, dan preferensi aplikasi.
// Data operasional dimuat lewat Core, sedangkan notifikasi mengikuti ketersediaan port.

import 'package:flutter/material.dart';

import '../../core/theme/app_appearance_scope.dart';
import '../../core/ui/app_state_views.dart';
import '../../core/widgets/primary_navigation_shell.dart';
import '../reader/reader_preferences.dart';
import 'core_settings_workflow_repository.dart';
import 'settings_account_section.dart';
import 'settings_appearance_section.dart';
import 'settings_reports_section.dart';
import 'settings_widgets.dart';
import 'settings_research_section.dart';
import 'settings_workflow_models.dart';
import 'category_selection_screen.dart';
import 'default_format_dialog.dart';
import '../format_studio/studio_repository.dart';
import '../report_formats/format_catalog_dialog.dart';
import '../report_formats/report_format_reference.dart';
import '../report_pipeline/report_pipeline_models.dart';

class CoreSettingsWorkflowScreen extends StatefulWidget {
  const CoreSettingsWorkflowScreen({
    super.key,
    required this.repository,
    required this.readerPreferences,
    this.onExploreRequested,
    this.onNotificationsRequested,
    this.onAccountRequested,
    this.onSignOutRequested,
    this.loadAccountEmail,
    this.onHelp,
    this.onAbout,
    this.onMyFormats,
    this.formatRepository,
    this.onCreateFormat,
  });

  final CoreSettingsWorkflowRepository repository;
  final ReaderPreferencesStore readerPreferences;
  final VoidCallback? onExploreRequested;
  final VoidCallback? onNotificationsRequested;
  final VoidCallback? onAccountRequested;
  final VoidCallback? onSignOutRequested;
  final Future<String?> Function()? loadAccountEmail;
  final VoidCallback? onHelp;
  final VoidCallback? onAbout;
  final VoidCallback? onMyFormats;
  final StudioRepository? formatRepository;
  final Future<void> Function()? onCreateFormat;

  @override
  State<CoreSettingsWorkflowScreen> createState() =>
      _CoreSettingsWorkflowScreenState();
}

class _CoreSettingsWorkflowScreenState
    extends State<CoreSettingsWorkflowScreen> {
  SettingsWorkflowData? _data;
  SettingsWorkflowFailure? _failure;
  TimeOfDay? _dailyTime;
  final Set<String> _selectedKeys = <String>{};
  String? _email;
  String? _customDefaultName;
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
      final email = await widget.loadAccountEmail?.call();
      if (!mounted) return;
      setState(() {
        _email = email;
        _data = data;
        _dailyTime = _parseTime(data.settings.fetchTime);
        _selectedKeys
          ..clear()
          ..addAll(_activeSubcategoryKeys(data));
        _loading = false;
      });
      _resolveDefaultName(data);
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

  /// Memilih waktu melalui Save atau Cancel sebelum mengirim perubahan jadwal.
  Future<void> _chooseDailyTime() async {
    final data = _data;
    if (data == null) return;
    final initial = _dailyTime ?? _parseTime(data.settings.fetchTime);
    final selected = await showTimePicker(
      context: context,
      initialTime: initial,
      helpText: 'Daily research time',
      confirmText: 'Save',
      cancelText: 'Cancel',
    );
    if (selected == null || !mounted) return;
    if (_formatTime(selected) != _formatTime(initial)) {
      await _saveDailyTime(selected);
    }
  }

  /// Menyimpan jadwal tersendiri dan mempertahankan waktu tersimpan bila request gagal.
  Future<void> _saveDailyTime(TimeOfDay time) async {
    final data = _data;
    if (data == null) return;
    setState(() {
      _saving = true;
      _failure = null;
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
      });
      _showSaved();
    } on SettingsWorkflowFailure catch (failure) {
      if (mounted) setState(() => _failure = failure);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  /// Membuka editor terisolasi dan mempertahankan draft waktu ketika kategori tersimpan.
  Future<void> _openCategories() async {
    final data = _data;
    if (data == null || _saving) return;
    final saved = await Navigator.of(context).push<bool>(
      MaterialPageRoute(
        builder: (_) => CategorySelectionScreen(
          catalog: data.categoryCatalog,
          initialKeys: Set<String>.of(_selectedKeys),
          onSave: widget.repository.replaceCategorySelection,
        ),
      ),
    );
    if (!mounted || saved != true) return;
    _showSaved();
    try {
      final fresh = await widget.repository.load();
      if (mounted) {
        setState(() {
          _data = fresh;
          _selectedKeys
            ..clear()
            ..addAll(_activeSubcategoryKeys(fresh));
        });
      }
    } on SettingsWorkflowFailure catch (failure) {
      if (mounted) setState(() => _failure = failure);
    }
  }

  /// Menampilkan nama default custom dari katalog tanpa memblokir Settings.
  Future<void> _resolveDefaultName(SettingsWorkflowData data) async {
    final id = data.settings.defaultCustomFormatId;
    final catalog = widget.formatRepository;
    if (id == null || catalog == null) return;
    final result = await catalog.catalog();
    if (!mounted || _data?.settings.defaultCustomFormatId != id) return;
    for (final option in result.value ?? const <ReportFormatOption>[]) {
      if (option.reference.identity.key == id) {
        setState(() => _customDefaultName = option.name);
      }
    }
  }

  /// Menyimpan format tanpa mengubah jadwal atau kategori akun.
  Future<void> _chooseDefaultFormat() async {
    final data = _data;
    if (data == null || _saving) return;
    final catalog = widget.formatRepository;
    bool? saved;
    if (catalog != null) {
      final custom = data.settings.defaultCustomFormatId;
      saved = await showFormatCatalogDialog(
        context,
        title: 'Default report format',
        confirmLabel: 'Save',
        current: FormatIdentity(
          key: custom ?? data.settings.defaultPipelineVersion,
          isCustom: custom != null,
        ),
        load: catalog.catalog,
        onCreate: widget.onCreateFormat,
        onSave: (option) => widget.repository.saveCustomDefault(
          settings: data.settings,
          formatId: option.reference.identity.isCustom
              ? option.reference.identity.key
              : null,
          builtinVersion: option.reference.identity.isCustom
              ? data.settings.defaultPipelineVersion
              : option.reference.identity.key,
        ),
      );
    } else {
      saved = await showDefaultFormatDialog(
        context,
        current: data.settings.defaultPipelineVersion,
        onSave: (version) => widget.repository.saveDefaultFormat(
          settings: data.settings,
          pipelineVersion: version,
        ),
      );
    }
    if (!mounted || saved != true) return;
    _showSaved();
    try {
      final fresh = await widget.repository.load();
      if (mounted) {
        setState(() {
          _data = fresh;
          _customDefaultName = null;
        });
        _resolveDefaultName(fresh);
      }
    } on SettingsWorkflowFailure catch (failure) {
      if (mounted) setState(() => _failure = failure);
    }
  }

  /// Menampilkan satu notifikasi sementara setelah operasi server berhasil.
  void _showSaved() {
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        const SnackBar(
          content: Text('Settings saved'),
          duration: Duration(seconds: 3),
        ),
      );
  }

  /// Menyimpan preferensi tampilan dan menampilkan hasilnya pada layar.
  Future<void> _saveAppearance(Future<void> Function() operation) async {
    setState(() {
      _saving = true;
      _failure = null;
    });
    try {
      await operation();
      if (mounted) _showSaved();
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
        showBrand: true,
        title: const Text('Settings'),
        eyebrow: 'Preferences',
        onNotificationsRequested: widget.onNotificationsRequested,
      ),
      body: SingleChildScrollView(
        key: const ValueKey('core-settings-scroll'),
        padding: const EdgeInsets.fromLTRB(16, 0, 16, 96),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            if (_failure != null) _statusBanner(),
            SettingsGroup(
              child: SettingsResearchSection(
                data: data,
                dailyTime: _dailyTime,
                saving: _saving,
                selectedKeys: _selectedKeys,
                onChooseTime: _chooseDailyTime,
                onOpenCategories: _openCategories,
              ),
            ),
            SettingsGroup(
              child: SettingsReportsSection(
                defaultFormatLabel: data.settings.defaultCustomFormatId != null
                    ? _customDefaultName ?? 'Custom format'
                    : reportFormatLabels[data
                              .settings
                              .defaultPipelineVersion] ??
                          data.settings.defaultPipelineVersion,
                onChooseFormat: _saving ? null : _chooseDefaultFormat,
                onMyFormats: widget.onMyFormats,
              ),
            ),
            SettingsGroup(child: _appearanceSection(context)),
            SettingsGroup(
              child: SettingsAccountSection(
                accountLabel: _email ?? 'Account',
                onHelp: widget.onHelp,
                onAbout: widget.onAbout,
                onSignOutRequested: widget.onSignOutRequested,
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _statusBanner() {
    final failure = _failure;
    return Padding(
      padding: const EdgeInsets.fromLTRB(20, 12, 20, 0),
      child: AppStatusBanner(
        key: const ValueKey('settings-status'),
        message: failure?.message ?? 'Settings could not be saved.',
        tone: failure == null ? AppStatusTone.success : AppStatusTone.error,
      ),
    );
  }

  Widget _failureScreen() => Scaffold(
    appBar: PrimaryTopBar(
      title: const Text('Settings'),
      eyebrow: 'Preferences',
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
