// Purpose: render the Settings form with Slate & Copper dark design system.
// Sections: Research Preferences · Schedule & Quota · Model Assist · Reader.
// All times shown in Asia/Jakarta timezone. All copy is English.

import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

import '../../core/theme/app_theme.dart';
import '../reader/reader_models.dart';
import '../reader/reader_preferences.dart';
import 'settings_controller.dart';

class SettingsScreen extends StatefulWidget {
  const SettingsScreen({
    super.key,
    required this.controller,
    this.readerPreferences,
    this.onExploreRequested,
    this.onNotificationsRequested,
  });

  final SettingsController controller;
  final ReaderPreferencesStore? readerPreferences;
  final VoidCallback? onExploreRequested;
  final VoidCallback? onNotificationsRequested;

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

  // ─── Time stepper helpers ──────────────────────────────────────────────────

  /// Parses 'HH:MM' into total minutes from midnight. Returns null on bad input.
  int? _parseMinutes(String value) {
    final parts = value.trim().split(':');
    if (parts.length != 2) return null;
    final h = int.tryParse(parts[0]);
    final m = int.tryParse(parts[1]);
    if (h == null || m == null) return null;
    if (h < 0 || h > 23 || m < 0 || m > 59) return null;
    return h * 60 + m;
  }

  /// Formats total minutes into 'HH:MM'.
  String _formatMinutes(int totalMinutes) {
    final clamped = totalMinutes % (24 * 60);
    final h = clamped ~/ 60;
    final m = clamped % 60;
    return '${h.toString().padLeft(2, '0')}:${m.toString().padLeft(2, '0')}';
  }

  void _stepTime({
    required TextEditingController field,
    required int delta,
    required void Function(String) onUpdate,
  }) {
    final current = _parseMinutes(field.text) ?? 0;
    final next = _formatMinutes((current + delta + 24 * 60) % (24 * 60));
    field.text = next;
    onUpdate(next);
  }

  // ─── Build ─────────────────────────────────────────────────────────────────

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: AppColors.background,
      appBar: AppBar(
        title: const Text('Settings'),
        actions: <Widget>[
          if (widget.onExploreRequested != null)
            IconButton(
              key: const ValueKey('explore-entry'),
              tooltip: 'Explore',
              onPressed: widget.onExploreRequested,
              icon: const Icon(Icons.explore_outlined, size: 22),
            ),
          IconButton(
            key: const ValueKey('notification-bell'),
            tooltip: 'Notifications',
            onPressed: widget.onNotificationsRequested,
            icon: const Icon(Icons.notifications_outlined, size: 22),
          ),
          const SizedBox(width: 4),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 16),
        children: <Widget>[
          // ── RESEARCH PREFERENCES ──────────────────────────────────────────
          _sectionHeader('RESEARCH PREFERENCES'),
          _sectionDivider(),
          const SizedBox(height: 16),
          _styledTextField(_goal, 'Research goal', 'goal'),
          const SizedBox(height: 12),
          _styledTextField(_topic, 'Main topic', 'topic'),
          const SizedBox(height: 12),
          _categoryDropdown(),
          const SizedBox(height: 28),

          // ── SCHEDULE & QUOTA ──────────────────────────────────────────────
          _sectionHeader('SCHEDULE & QUOTA'),
          _sectionDivider(),
          _timezoneNote(),
          const SizedBox(height: 16),
          _timeStepper(
            fieldKey: const ValueKey('settings-fetchTime-field'),
            label: 'Paper fetch time',
            helperText: 'Format HH:MM · Asia/Jakarta',
            field: _fetchTime,
            errorText: controller.fieldErrors['fetchTime'],
            onUpdate: (v) => controller.update(fetch: v),
          ),
          const SizedBox(height: 12),
          _timeStepper(
            fieldKey: const ValueKey('settings-notificationTime-field'),
            label: 'Notification time',
            helperText: 'Format HH:MM · Asia/Jakarta',
            field: _notificationTime,
            errorText: controller.fieldErrors['notificationTime'],
            onUpdate: (v) => controller.update(notification: v),
          ),
          const SizedBox(height: 28),

          // ── MODEL ASSIST ──────────────────────────────────────────────────
          _sectionHeader('MODEL ASSIST'),
          _sectionDivider(),
          const SizedBox(height: 4),
          _trainingHelpTile(),
          const SizedBox(height: 28),

          // ── READER ────────────────────────────────────────────────────────
          if (widget.readerPreferences != null) ...[
            _sectionHeader('READER'),
            _sectionDivider(),
            const SizedBox(height: 16),
            _readerPreferenceControls(widget.readerPreferences!),
            const SizedBox(height: 28),
          ],

          // ── Save feedback & action ─────────────────────────────────────────
          if (controller.saved)
            Semantics(
              liveRegion: true,
              label: 'Settings saved',
              child: Padding(
                padding: const EdgeInsets.only(bottom: 12),
                child: Text(
                  'Settings saved.',
                  style: GoogleFonts.ibmPlexSans(
                    fontSize: 13,
                    color: AppColors.sage,
                  ),
                ),
              ),
            ),
          SizedBox(
            width: double.infinity,
            child: FilledButton(
              key: const ValueKey('save-settings'),
              onPressed: controller.isSaving ? null : controller.saveChanges,
              child: const Text('Save settings'),
            ),
          ),
          const SizedBox(height: 24),
        ],
      ),
    );
  }

  // ─── Section chrome ────────────────────────────────────────────────────────

  Widget _sectionHeader(String title) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 6),
      child: Text(
        title,
        style: GoogleFonts.ibmPlexMono(
          fontSize: 10.8,
          letterSpacing: 0.03,
          color: AppColors.inkFaint,
          fontWeight: FontWeight.w500,
        ),
      ),
    );
  }

  Widget _sectionDivider() {
    return const Divider(
      color: AppColors.borderSoft,
      thickness: 1,
      height: 1,
    );
  }

  Widget _timezoneNote() {
    return Padding(
      padding: const EdgeInsets.only(top: 10, bottom: 4),
      child: Text(
        'Times shown in Asia/Jakarta timezone.',
        style: GoogleFonts.ibmPlexSans(
          fontSize: 12,
          color: AppColors.inkFaint,
        ),
      ),
    );
  }

  // ─── Time stepper ──────────────────────────────────────────────────────────

  Widget _timeStepper({
    required Key fieldKey,
    required String label,
    required String helperText,
    required TextEditingController field,
    required String? errorText,
    required void Function(String) onUpdate,
  }) {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Expanded(
          child: TextField(
            key: fieldKey,
            controller: field,
            onChanged: onUpdate,
            style: GoogleFonts.ibmPlexMono(
              fontSize: 14,
              color: AppColors.ink,
            ),
            decoration: InputDecoration(
              labelText: label,
              helperText: helperText,
              errorText: errorText,
            ),
          ),
        ),
        const SizedBox(width: 8),
        // ─ stepper buttons column ─
        Padding(
          padding: const EdgeInsets.only(top: 4),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: <Widget>[
              _stepButton(
                icon: Icons.keyboard_arrow_up_rounded,
                tooltip: '+30 min',
                onPressed: () => _stepTime(
                  field: field,
                  delta: 30,
                  onUpdate: onUpdate,
                ),
              ),
              const SizedBox(height: 2),
              _stepButton(
                icon: Icons.keyboard_arrow_down_rounded,
                tooltip: '−30 min',
                onPressed: () => _stepTime(
                  field: field,
                  delta: -30,
                  onUpdate: onUpdate,
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _stepButton({
    required IconData icon,
    required String tooltip,
    required VoidCallback onPressed,
  }) {
    return SizedBox(
      width: 36,
      height: 36,
      child: Tooltip(
        message: tooltip,
        child: Material(
          color: AppColors.surface2,
          borderRadius: BorderRadius.circular(8),
          child: InkWell(
            borderRadius: BorderRadius.circular(8),
            onTap: onPressed,
            child: Icon(icon, color: AppColors.inkSoft, size: 20),
          ),
        ),
      ),
    );
  }

  // ─── Research preferences fields ───────────────────────────────────────────

  Widget _styledTextField(
    TextEditingController field,
    String label,
    String name,
  ) {
    return TextField(
      key: ValueKey('settings-$name-field'),
      controller: field,
      style: GoogleFonts.ibmPlexSans(fontSize: 14, color: AppColors.ink),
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

  Widget _categoryDropdown() {
    return DropdownButtonFormField<String>(
      key: const ValueKey('settings-category-field'),
      value: controller.category,
      dropdownColor: AppColors.surface2,
      style: GoogleFonts.ibmPlexSans(fontSize: 14, color: AppColors.ink),
      decoration: InputDecoration(
        labelText: 'Category',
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
    );
  }

  // ─── Model Assist ──────────────────────────────────────────────────────────

  Widget _trainingHelpTile() {
    return SwitchListTile(
      key: const ValueKey('settings-training-help-toggle'),
      contentPadding: EdgeInsets.zero,
      title: Text(
        'Model training assist',
        style: GoogleFonts.ibmPlexSans(
          fontSize: 14,
          fontWeight: FontWeight.w500,
          color: AppColors.ink,
        ),
      ),
      subtitle: Text(
        controller.trainingHelp ? 'Active label help' : 'Inactive',
        style: GoogleFonts.ibmPlexSans(
          fontSize: 12,
          color: AppColors.inkSoft,
        ),
      ),
      value: controller.trainingHelp,
      onChanged: controller.setTrainingHelp,
    );
  }

  // ─── Reader preferences ────────────────────────────────────────────────────

  Widget _readerPreferenceControls(ReaderPreferencesStore preferences) {
    final fontPercent = (preferences.preferences.fontScale * 100).round();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        DropdownButtonFormField<ReaderTheme>(
          key: const ValueKey('settings-reader-theme'),
          value: preferences.preferences.theme,
          dropdownColor: AppColors.surface2,
          style: GoogleFonts.ibmPlexSans(fontSize: 14, color: AppColors.ink),
          decoration: const InputDecoration(
            labelText: 'Reader theme',
            helperText: 'Light, dark, or sepia',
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
        const SizedBox(height: 20),
        Semantics(
          label: 'Reader text size $fontPercent%',
          value: '$fontPercent%',
          child: Slider(
            key: const ValueKey('settings-reader-font-scale'),
            min: 1.0,
            max: 2.0,
            divisions: 4,
            value: preferences.preferences.fontScale,
            label: 'Reader text size $fontPercent%',
            semanticFormatterCallback: (_) => '$fontPercent%',
            onChanged: preferences.setFontScale,
          ),
        ),
        Text(
          'Text size: $fontPercent%',
          key: const ValueKey('settings-reader-font-scale-label'),
          style: GoogleFonts.ibmPlexSans(
            fontSize: 12,
            color: AppColors.inkSoft,
          ),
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
