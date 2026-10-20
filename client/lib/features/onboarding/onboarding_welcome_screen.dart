// Menyelenggarakan wizard onboarding tiga langkah dengan penyimpanan nyata.
// Topics, format, dan waktu disimpan ke Core; progres lokal ditandai setelah selesai.

import 'package:flutter/material.dart';

import '../../core/navigation/primary_navigation.dart';
import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_state_views.dart';
import '../notifications/notification_preference_port.dart';
import '../report_pipeline/report_pipeline_models.dart';
import '../settings/core_settings_workflow_repository.dart';
import '../settings/settings_workflow_models.dart';
import 'onboarding_welcome_footer.dart';
import 'onboarding_welcome_models.dart';
import 'onboarding_welcome_steps.dart';
import 'welcome_progress_store.dart';

/// Menampilkan wizard onboarding tiga langkah yang terhubung ke Core.
class OnboardingWelcomeScreen extends StatefulWidget {
  /// Membuat wizard dengan dependensi repository, port, dan penyimpanan progres.
  const OnboardingWelcomeScreen({
    super.key,
    required this.accountId,
    required this.settingsRepository,
    required this.progressStore,
    required this.onFinished,
    this.notificationPreference = const UnavailableNotificationPreferencePort(),
    this.onBrowseCategories,
  });

  final String accountId;
  final CoreSettingsWorkflowRepository settingsRepository;
  final NotificationPreferencePort notificationPreference;
  final WelcomeProgressStore progressStore;
  final VoidCallback onFinished;
  final VoidCallback? onBrowseCategories;

  @override
  State<OnboardingWelcomeScreen> createState() =>
      _OnboardingWelcomeScreenState();
}

/// Mengelola muatan server, pilihan pengguna, dan penyelesaian wizard.
class _OnboardingWelcomeScreenState extends State<OnboardingWelcomeScreen> {
  SettingsWorkflowData? _data;
  NotificationPreferenceSnapshot? _notificationSnapshot;
  SettingsWorkflowFailure? _failure;
  String? _notice;
  final Set<String> _selectedKeys = <String>{};
  String? _selectedPipeline;
  TimeOfDay? _dailyTime;
  int _stepIndex = 0;
  bool _loading = true;
  bool _saving = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  /// Memuat pengaturan, katalog, dan snapshot notifikasi secara terpisah.
  Future<void> _load() async {
    setState(() {
      _loading = true;
      _failure = null;
      _notice = null;
    });
    try {
      final data = await widget.settingsRepository.load();
      NotificationPreferenceSnapshot? snapshot;
      try {
        snapshot = await widget.notificationPreference.load();
      } on Object {
        snapshot = null;
      }
      if (!mounted) return;
      setState(() {
        _data = data;
        _notificationSnapshot = snapshot;
        _selectedKeys
          ..clear()
          ..addAll(_activeSubcategoryKeys(data));
        _selectedPipeline = _initialPipeline(data);
        _dailyTime = parseOnboardingTime(data.settings.fetchTime);
        _stepIndex = 0;
        _loading = false;
      });
    } on SettingsWorkflowFailure catch (failure) {
      if (mounted) {
        setState(() {
          _failure = failure;
          _loading = false;
        });
      }
    } on Object {
      if (mounted) {
        setState(() {
          _failure = const SettingsWorkflowFailure(
            'Onboarding settings could not be loaded. Try again.',
          );
          _loading = false;
        });
      }
    }
  }

  /// Menyusun kunci subkategori aktif dari slot topik server.
  Set<String> _activeSubcategoryKeys(SettingsWorkflowData data) {
    final active = <String>{};
    for (final slot in data.configuration.topicSlots) {
      if (!slot.isActive) continue;
      final category = data.configuration.categoryById(slot.categoryId);
      if (category == null) continue;
      final description = category.description;
      if (description != null && description.startsWith('system:')) {
        final parts = description.split(':');
        if (parts.length >= 2 &&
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
    return active;
  }

  /// Menentukan format awal dari server atau format bawaan pertama.
  String _initialPipeline(SettingsWorkflowData data) {
    final version = data.settings.defaultPipelineVersion;
    return supportedPipelineVersions.contains(version)
        ? version
        : htmlSinglePaperV2;
  }

  /// Menambah atau menghapus topik dengan penegakan batas sepuluh pilihan.
  void _toggleTopic(String key) {
    final selected = _selectedKeys.contains(key);
    if (!selected && _selectedKeys.length >= onboardingMaxTopics) {
      setState(() {
        _failure = const SettingsWorkflowFailure(
          'You can select up to $onboardingMaxTopics topics.',
        );
        _notice = null;
      });
      return;
    }
    setState(() {
      if (selected) {
        _selectedKeys.remove(key);
      } else {
        _selectedKeys.add(key);
      }
      _failure = null;
      _notice = null;
    });
  }

  /// Menyimpan pilihan topik nyata lalu maju ke langkah format.
  Future<void> _saveTopics() async {
    if (_selectedKeys.isEmpty) return;
    setState(() {
      _saving = true;
      _failure = null;
      _notice = null;
    });
    try {
      await widget.settingsRepository.replaceCategorySelection(
        _selectedKeys.toList(growable: false),
      );
      final reloaded = await widget.settingsRepository.load();
      if (!mounted) return;
      setState(() {
        _data = reloaded;
        _selectedPipeline = _initialPipeline(reloaded);
        _dailyTime = parseOnboardingTime(reloaded.settings.fetchTime);
        _stepIndex = 1;
      });
    } on SettingsWorkflowFailure catch (failure) {
      if (mounted) setState(() => _failure = failure);
    } on Object {
      if (mounted) {
        setState(
          () => _failure = const SettingsWorkflowFailure(
            'Topics could not be saved. Try again.',
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  /// Menyimpan format default ke server lalu maju ke langkah notify.
  Future<void> _saveFormat() async {
    final data = _data;
    final pipeline = _selectedPipeline;
    if (data == null || pipeline == null) return;
    setState(() {
      _saving = true;
      _failure = null;
      _notice = null;
    });
    try {
      await widget.settingsRepository.saveSettings(
        settings: data.settings,
        fetchTime: data.settings.fetchTime,
        notificationTime: data.settings.notificationTime,
        reminderTime: data.settings.reminderTime,
        minReports: data.settings.minReports,
        maxReports: data.settings.maxReports,
        trainingHelp: data.settings.trainingHelp,
        defaultPipelineVersion: pipeline,
      );
      final reloaded = await widget.settingsRepository.load();
      if (!mounted) return;
      setState(() {
        _data = reloaded;
        _selectedPipeline = _initialPipeline(reloaded);
        _dailyTime = parseOnboardingTime(reloaded.settings.fetchTime);
        _stepIndex = 2;
      });
    } on SettingsWorkflowFailure catch (failure) {
      if (mounted) setState(() => _failure = failure);
    } on Object {
      if (mounted) {
        setState(
          () => _failure = const SettingsWorkflowFailure(
            'Default format could not be saved. Try again.',
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  /// Membuka pemilih waktu Material dan menyimpan pilihan setelah OK.
  Future<void> _pickDailyTime() async {
    final data = _data;
    if (data == null) return;
    final selected = await showTimePicker(
      context: context,
      initialTime:
          _dailyTime ??
          parseOnboardingTime(data.settings.fetchTime) ??
          TimeOfDay.now(),
      helpText: 'Daily list time',
    );
    if (selected == null || !mounted) return;
    await _saveDailyTime(selected);
  }

  /// Menyimpan waktu harian nyata dan mempertahankan nilai lama bila gagal.
  Future<void> _saveDailyTime(TimeOfDay time) async {
    final data = _data;
    if (data == null) return;
    setState(() {
      _saving = true;
      _failure = null;
      _notice = null;
    });
    try {
      await widget.settingsRepository.saveDailyTime(
        settings: data.settings,
        fetchTime: formatOnboardingTime(time),
      );
      final reloaded = await widget.settingsRepository.load();
      if (!mounted) return;
      setState(() {
        _data = reloaded;
        _dailyTime = parseOnboardingTime(reloaded.settings.fetchTime) ?? time;
        _notice = 'Daily time saved.';
      });
    } on SettingsWorkflowFailure catch (failure) {
      if (mounted) setState(() => _failure = failure);
    } on Object {
      if (mounted) {
        setState(
          () => _failure = const SettingsWorkflowFailure(
            'Daily time could not be saved. Try again.',
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  /// Menandai wizard selesai di perangkat lalu memanggil callback lead.
  Future<void> _finish() async {
    setState(() {
      _saving = true;
      _failure = null;
      _notice = null;
    });
    try {
      await widget.progressStore.markCompleted(widget.accountId);
      if (!mounted) return;
      widget.onFinished();
    } on Object {
      if (mounted) {
        setState(
          () => _failure = const SettingsWorkflowFailure(
            'Your progress could not be saved on this device. Try again.',
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  /// Membuka Explore melalui callback lead atau rute bernama bawaan.
  void _browseCategories() {
    final callback = widget.onBrowseCategories;
    if (callback != null) {
      callback();
      return;
    }
    openExplore(context);
  }

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    if (_loading) {
      return Scaffold(
        backgroundColor: tokens.background,
        body: const Center(child: CircularProgressIndicator()),
      );
    }
    final data = _data;
    if (data == null) {
      return Scaffold(
        backgroundColor: tokens.background,
        body: Center(
          child: AppErrorState(
            message: _failure?.message ?? 'Onboarding could not be loaded.',
            onRetry: _load,
          ),
        ),
      );
    }
    return Scaffold(
      backgroundColor: tokens.background,
      body: SafeArea(
        child: Column(
          children: <Widget>[
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 16, 20, 0),
              child: OnboardingStepIndicator(currentIndex: _stepIndex),
            ),
            Expanded(
              child: SingleChildScrollView(
                key: const ValueKey('onboarding-scroll'),
                padding: const EdgeInsets.only(top: 18, bottom: 24),
                child: _stepContent(data),
              ),
            ),
            OnboardingWizardFooter(
              stepIndex: _stepIndex,
              selectedCount: _selectedKeys.length,
              saving: _saving,
              failureMessage: _failure?.message,
              notice: _notice,
              onContinueTopics: _saveTopics,
              onBackToTopics: () => setState(() {
                _stepIndex = 0;
                _failure = null;
                _notice = null;
              }),
              onContinueFormat: _saveFormat,
              onFinish: _finish,
            ),
          ],
        ),
      ),
    );
  }

  /// Memilih widget langkah sesuai indeks wizard yang sedang aktif.
  Widget _stepContent(SettingsWorkflowData data) {
    return switch (_stepIndex) {
      0 => OnboardingTopicsStep(
        groups: data.categoryCatalog.groups,
        selectedKeys: _selectedKeys,
        onToggle: _toggleTopic,
        onBrowseCategories: _browseCategories,
      ),
      1 => OnboardingFormatStep(
        options: onboardingFormatOptions,
        selectedVersion: _selectedPipeline ?? htmlSinglePaperV2,
        onSelect: (version) => setState(() {
          _selectedPipeline = version;
          _failure = null;
          _notice = null;
        }),
      ),
      _ => OnboardingNotifyStep(
        snapshot: _notificationSnapshot,
        dailyTime: _dailyTime,
        timezone: data.settings.timezone,
        onPickTime: _pickDailyTime,
      ),
    };
  }
}
