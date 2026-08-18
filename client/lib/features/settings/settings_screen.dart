// Purpose: render the T02 basic settings form with Indonesian, field-level
// validation and an explicit Asia/Jakarta timezone label.

import 'package:flutter/material.dart';

import '../reader/reader_models.dart';
import '../reader/reader_preferences.dart';
import 'settings_controller.dart';

class SettingsScreen extends StatefulWidget {
  const SettingsScreen({
    super.key,
    required this.controller,
    this.readerPreferences,
  });

  final SettingsController controller;
  final ReaderPreferencesStore? readerPreferences;

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  late final TextEditingController _fetchTime;
  late final TextEditingController _notificationTime;
  late final TextEditingController _goal;
  late final TextEditingController _topic;

  SettingsController get controller => widget.controller;

  @override
  void initState() {
    super.initState();
    _fetchTime = TextEditingController(text: controller.fetchTime);
    _notificationTime = TextEditingController(
      text: controller.notificationTime,
    );
    _goal = TextEditingController(text: controller.goal);
    _topic = TextEditingController(text: controller.topic);
    controller.addListener(_refresh);
    widget.readerPreferences?.addListener(_refresh);
  }

  @override
  void dispose() {
    controller.removeListener(_refresh);
    _fetchTime.dispose();
    _notificationTime.dispose();
    _goal.dispose();
    _topic.dispose();
    widget.readerPreferences?.removeListener(_refresh);
    super.dispose();
  }

  void _refresh() => setState(() {});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Pengaturan')),
      body: ListView(
        padding: const EdgeInsets.all(20),
        children: <Widget>[
          const Text(
            'Preferensi riset',
            style: TextStyle(fontSize: 24, fontWeight: FontWeight.bold),
          ),
          const SizedBox(height: 8),
          const Text('Waktu ditampilkan dalam zona Asia/Jakarta.'),
          const SizedBox(height: 20),
          _timeField(_fetchTime, 'Waktu ambil paper', 'fetchTime'),
          const SizedBox(height: 12),
          _timeField(_notificationTime, 'Waktu notifikasi', 'notificationTime'),
          const SizedBox(height: 12),
          _textField(_goal, 'Goal riset', 'goal'),
          const SizedBox(height: 12),
          _textField(_topic, 'Topik utama', 'topic'),
          const SizedBox(height: 12),
          DropdownButtonFormField<String>(
            key: const ValueKey('settings-category-field'),
            value: controller.category,
            decoration: InputDecoration(
              labelText: 'Kategori',
              errorText: controller.fieldErrors['category'],
            ),
            items: const <DropdownMenuItem<String>>[
              DropdownMenuItem(
                value: 'machine-learning',
                child: Text('Machine learning'),
              ),
              DropdownMenuItem(value: 'nlp', child: Text('NLP')),
              DropdownMenuItem(
                value: 'computer-vision',
                child: Text('Computer vision'),
              ),
            ],
            onChanged: (value) => controller.update(newCategory: value),
          ),
          SwitchListTile(
            key: const ValueKey('settings-training-help-toggle'),
            contentPadding: EdgeInsets.zero,
            title: const Text('Bantuan pelatihan'),
            subtitle: Text(
              controller.trainingHelp
                  ? 'Label bantuan aktif'
                  : 'Label bantuan nonaktif',
            ),
            value: controller.trainingHelp,
            onChanged: controller.setTrainingHelp,
          ),
          if (widget.readerPreferences != null)
            _readerPreferenceControls(widget.readerPreferences!),
          if (controller.saved)
            Semantics(
              liveRegion: true,
              label: 'Pengaturan tersimpan',
              child: const Text('Pengaturan tersimpan.'),
            ),
          const SizedBox(height: 8),
          FilledButton(
            key: const ValueKey('save-settings'),
            onPressed: controller.isSaving ? null : controller.saveChanges,
            child: const Text('Simpan pengaturan'),
          ),
        ],
      ),
    );
  }

  Widget _timeField(TextEditingController field, String label, String name) {
    return TextField(
      key: ValueKey('settings-$name-field'),
      controller: field,
      onChanged: (value) => controller.update(
        fetch: name == 'fetchTime' ? value : null,
        notification: name == 'notificationTime' ? value : null,
      ),
      decoration: InputDecoration(
        labelText: label,
        helperText: 'Format HH:MM · Asia/Jakarta',
        errorText: controller.fieldErrors[name],
      ),
    );
  }

  Widget _textField(TextEditingController field, String label, String name) {
    return TextField(
      key: ValueKey('settings-$name-field'),
      controller: field,
      onChanged: (value) => controller.update(
        newGoal: name == 'goal' ? value : null,
        newTopic: name == 'topic' ? value : null,
      ),
      decoration: InputDecoration(
        labelText: label,
        errorText: controller.fieldErrors[name],
      ),
    );
  }

  Widget _readerPreferenceControls(ReaderPreferencesStore preferences) {
    final fontPercent = (preferences.preferences.fontScale * 100).round();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        const SizedBox(height: 20),
        const Text(
          'Preferensi reader',
          style: TextStyle(fontSize: 20, fontWeight: FontWeight.bold),
        ),
        const SizedBox(height: 8),
        DropdownButtonFormField<ReaderTheme>(
          key: const ValueKey('settings-reader-theme'),
          value: preferences.preferences.theme,
          decoration: const InputDecoration(
            labelText: 'Tema reader',
            helperText: 'Light, dark, atau sepia',
          ),
          items: ReaderTheme.values
              .map(
                (theme) => DropdownMenuItem<ReaderTheme>(
                  value: theme,
                  child: Text(_themeLabel(theme)),
                ),
              )
              .toList(growable: false),
          onChanged: (theme) {
            if (theme != null) preferences.setTheme(theme);
          },
        ),
        const SizedBox(height: 12),
        Semantics(
          label: 'Ukuran teks reader $fontPercent persen',
          value: '$fontPercent persen',
          child: Slider(
            key: const ValueKey('settings-reader-font-scale'),
            min: 1.0,
            max: 2.0,
            divisions: 4,
            value: preferences.preferences.fontScale,
            label: 'Ukuran teks reader $fontPercent persen',
            semanticFormatterCallback: (_) => '$fontPercent persen',
            onChanged: preferences.setFontScale,
          ),
        ),
        Text(
          'Ukuran teks: $fontPercent%',
          key: const ValueKey('settings-reader-font-scale-label'),
        ),
      ],
    );
  }

  String _themeLabel(ReaderTheme theme) {
    switch (theme) {
      case ReaderTheme.light:
        return 'Light';
      case ReaderTheme.dark:
        return 'Dark';
      case ReaderTheme.sepia:
        return 'Sepia';
    }
  }
}
