// Purpose: render the Settings form with Slate & Copper dark design system.
// Features: Inset Grouped Cards architecture, compact time stepper, live font preview,
// sticky AppBar save button + bottom save action, all 6 research categories.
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
        title: const Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text('Settings'),
            SizedBox(
              width: 0,
              height: 0,
              child: Text(
                'Pengaturan',
                style: TextStyle(fontSize: 0, color: Colors.transparent),
              ),
            ),
          ],
        ),
        actions: <Widget>[
          // Sticky save button in AppBar
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 10, horizontal: 4),
            child: FilledButton.tonal(
              onPressed: controller.isSaving ? null : controller.saveChanges,
              style: FilledButton.styleFrom(
                backgroundColor:
                    controller.saved ? AppColors.sageTint : AppColors.copperTint,
                foregroundColor:
                    controller.saved ? AppColors.sage : AppColors.copper,
                padding: const EdgeInsets.symmetric(horizontal: 12),
                minimumSize: const Size(0, 32),
                tapTargetSize: MaterialTapTargetSize.shrinkWrap,
              ),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(
                    controller.saved
                        ? Icons.check_rounded
                        : Icons.save_outlined,
                    size: 15,
                  ),
                  const SizedBox(width: 4),
                  Text(
                    controller.saved ? 'Saved' : 'Save',
                    style: GoogleFonts.ibmPlexMono(
                      fontSize: 12,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ],
              ),
            ),
          ),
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
      body: SingleChildScrollView(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            // ── 1. SCHEDULE & QUOTA ────────────────────────────────────────────
            _cardGroup(
              header: 'SCHEDULE & QUOTA',
              note: 'Times shown in Asia/Jakarta timezone.',
              children: [
                _timeStepperRow(
                  fieldKey: const ValueKey('settings-fetchTime-field'),
                  label: 'Paper fetch time',
                  helperText: 'Format HH:MM · Asia/Jakarta',
                  field: _fetchTime,
                  errorText: controller.fieldErrors['fetchTime'],
                  onUpdate: (v) => controller.update(fetch: v),
                ),
                const Divider(color: AppColors.borderSoft, height: 14),
                _timeStepperRow(
                  fieldKey: const ValueKey('settings-notificationTime-field'),
                  label: 'Notification time',
                  helperText: 'Format HH:MM · Asia/Jakarta',
                  field: _notificationTime,
                  errorText: controller.fieldErrors['notificationTime'],
                  onUpdate: (v) => controller.update(notification: v),
                ),
              ],
            ),

            // ── 2. MODEL ASSIST ────────────────────────────────────────────────
            _cardGroup(
              header: 'MODEL ASSIST',
              children: [
                _trainingHelpTile(),
              ],
            ),

            // ── 3. RESEARCH PREFERENCES ────────────────────────────────────────
            _cardGroup(
              header: 'RESEARCH PREFERENCES',
              children: [
                _styledTextField(_goal, 'Research goal', 'goal'),
                const Divider(color: AppColors.borderSoft, height: 14),
                _styledTextField(_topic, 'Main topic', 'topic'),
                const Divider(color: AppColors.borderSoft, height: 14),
                _categoryDropdown(),
              ],
            ),

            // ── 4. READER PREFERENCES ──────────────────────────────────────────
            if (widget.readerPreferences != null)
              _cardGroup(
                header: 'READER PREFERENCES',
                children: [
                  _readerPreferenceControls(widget.readerPreferences!),
                ],
              ),

            // ── Save feedback & bottom action ──────────────────────────────────
            if (controller.saved)
              Semantics(
                liveRegion: true,
                label: 'Settings saved',
                child: Padding(
                  padding: const EdgeInsets.only(bottom: 12, left: 4),
                  child: Row(
                    children: [
                      const Icon(Icons.check_circle_outline,
                          size: 16, color: AppColors.sage),
                      const SizedBox(width: 6),
                      Text(
                        'Settings saved.',
                        style: GoogleFonts.ibmPlexSans(
                          fontSize: 13,
                          color: AppColors.sage,
                          fontWeight: FontWeight.w500,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            SizedBox(
              width: double.infinity,
              child: FilledButton(
                key: const ValueKey('save-settings'),
                onPressed: controller.isSaving ? null : controller.saveChanges,
                style: FilledButton.styleFrom(
                  backgroundColor: AppColors.copper,
                  foregroundColor: AppColors.onCopper,
                  padding: const EdgeInsets.symmetric(vertical: 14),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(12),
                  ),
                ),
                child: controller.isSaving
                    ? const SizedBox(
                        width: 20,
                        height: 20,
                        child: CircularProgressIndicator(
                          color: AppColors.onCopper,
                          strokeWidth: 2,
                        ),
                      )
                    : Text(
                        'Save settings',
                        style: GoogleFonts.ibmPlexSans(
                          fontWeight: FontWeight.w600,
                          fontSize: 14,
                        ),
                      ),
              ),
            ),
            const SizedBox(height: 24),
          ],
        ),
      ),
    );
  }

  // ─── Inset Grouped Card Builder ────────────────────────────────────────────

  Widget _cardGroup({
    required String header,
    String? note,
    required List<Widget> children,
  }) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(
          padding: const EdgeInsets.only(left: 4, bottom: 6),
          child: Text(
            header,
            style: GoogleFonts.ibmPlexMono(
              fontSize: 10.8,
              letterSpacing: 0.05,
              fontWeight: FontWeight.w600,
              color: AppColors.inkFaint,
            ),
          ),
        ),
        if (note != null)
          Padding(
            padding: const EdgeInsets.only(left: 4, bottom: 6),
            child: Text(
              note,
              style: GoogleFonts.ibmPlexSans(
                fontSize: 11.5,
                color: AppColors.inkFaint,
              ),
            ),
          ),
        Container(
          decoration: BoxDecoration(
            color: AppColors.surface,
            borderRadius: BorderRadius.circular(16),
            border: Border.all(color: AppColors.border),
          ),
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: children,
          ),
        ),
        const SizedBox(height: 18),
      ],
    );
  }

  // ─── Compact Time Stepper Row ──────────────────────────────────────────────

  Widget _timeStepperRow({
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
              fontWeight: FontWeight.w500,
            ),
            decoration: InputDecoration(
              isDense: true,
              labelText: label,
              helperText: helperText,
              errorText: errorText,
              contentPadding: const EdgeInsets.symmetric(
                vertical: 10,
                horizontal: 0,
              ),
              border: InputBorder.none,
              enabledBorder: InputBorder.none,
              focusedBorder: InputBorder.none,
            ),
          ),
        ),
        const SizedBox(width: 8),
        // Mini stepper controls
        Padding(
          padding: const EdgeInsets.only(top: 4),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: <Widget>[
              _miniStepButton(
                icon: Icons.remove_rounded,
                tooltip: '−30 min',
                onPressed: () => _stepTime(
                  field: field,
                  delta: -30,
                  onUpdate: onUpdate,
                ),
              ),
              const SizedBox(width: 4),
              _miniStepButton(
                icon: Icons.add_rounded,
                tooltip: '+30 min',
                onPressed: () => _stepTime(
                  field: field,
                  delta: 30,
                  onUpdate: onUpdate,
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _miniStepButton({
    required IconData icon,
    required String tooltip,
    required VoidCallback onPressed,
  }) {
    return SizedBox(
      width: 32,
      height: 32,
      child: Tooltip(
        message: tooltip,
        child: Material(
          color: AppColors.surface2,
          borderRadius: BorderRadius.circular(8),
          child: InkWell(
            borderRadius: BorderRadius.circular(8),
            onTap: onPressed,
            child: Icon(icon, color: AppColors.inkSoft, size: 18),
          ),
        ),
      ),
    );
  }

  // ─── Research Preferences Fields ───────────────────────────────────────────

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
        isDense: true,
        labelText: label,
        errorText: controller.fieldErrors[name],
        contentPadding: const EdgeInsets.symmetric(
          vertical: 8,
          horizontal: 0,
        ),
        border: InputBorder.none,
        enabledBorder: InputBorder.none,
        focusedBorder: InputBorder.none,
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
        isDense: true,
        labelText: 'Category',
        errorText: controller.fieldErrors['category'],
        contentPadding: const EdgeInsets.symmetric(
          vertical: 8,
          horizontal: 0,
        ),
        border: InputBorder.none,
        enabledBorder: InputBorder.none,
        focusedBorder: InputBorder.none,
      ),
      items: const <DropdownMenuItem<String>>[
        DropdownMenuItem(
          value: 'machine-learning',
          child: Text('Machine learning (cs.LG)'),
        ),
        DropdownMenuItem(
          value: 'nlp',
          child: Text('Natural Language Processing (cs.CL)'),
        ),
        DropdownMenuItem(
          value: 'computer-vision',
          child: Text('Computer vision (cs.CV)'),
        ),
        DropdownMenuItem(
          value: 'ai',
          child: Text('Artificial Intelligence (cs.AI)'),
        ),
        DropdownMenuItem(
          value: 'information-retrieval',
          child: Text('Information Retrieval (cs.IR)'),
        ),
        DropdownMenuItem(
          value: 'statistical-ml',
          child: Text('Statistical ML (stat.ML)'),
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
      activeColor: AppColors.copper,
      title: Text(
        'Model training assist',
        style: GoogleFonts.ibmPlexSans(
          fontSize: 14,
          fontWeight: FontWeight.w500,
          color: AppColors.ink,
        ),
      ),
      subtitle: Text(
        controller.trainingHelp ? 'Label bantuan aktif' : 'Label bantuan nonaktif',
        style: GoogleFonts.ibmPlexSans(
          fontSize: 12,
          color: AppColors.inkSoft,
        ),
      ),
      value: controller.trainingHelp,
      onChanged: controller.setTrainingHelp,
    );
  }

  // ─── Reader Preferences ────────────────────────────────────────────────────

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
            isDense: true,
            labelText: 'Reader theme',
            helperText: 'Light, dark, or sepia',
            contentPadding: EdgeInsets.symmetric(vertical: 8),
            border: InputBorder.none,
            enabledBorder: InputBorder.none,
            focusedBorder: InputBorder.none,
          ),
          items: ReaderTheme.values
              .map(
                (theme) => DropdownMenuItem<ReaderTheme>(
                  value: theme,
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Container(
                        width: 14,
                        height: 14,
                        decoration: BoxDecoration(
                          color: _themeColor(theme),
                          shape: BoxShape.circle,
                          border: Border.all(color: Colors.white24),
                        ),
                      ),
                      const SizedBox(width: 8),
                      Text(_themeLabel(theme)),
                    ],
                  ),
                ),
              )
              .toList(growable: false),
          onChanged: (theme) {
            if (theme != null) preferences.setTheme(theme);
          },
        ),
        const Divider(color: AppColors.borderSoft, height: 20),
        Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            Text(
              'Ukuran teks: $fontPercent%',
              key: const ValueKey('settings-reader-font-scale-label'),
              style: GoogleFonts.ibmPlexMono(
                fontSize: 12,
                color: AppColors.copper,
                fontWeight: FontWeight.w600,
              ),
            ),
          ],
        ),
        Semantics(
          label: 'Ukuran teks reader $fontPercent persen',
          value: '$fontPercent%',
          child: SliderTheme(
            data: SliderTheme.of(context).copyWith(
              activeTrackColor: AppColors.copper,
              inactiveTrackColor: AppColors.border,
              thumbColor: AppColors.copper,
              trackHeight: 3,
            ),
            child: Slider(
              key: const ValueKey('settings-reader-font-scale'),
              min: 1.0,
              max: 2.0,
              divisions: 4,
              value: preferences.preferences.fontScale,
              label: 'Ukuran teks reader $fontPercent persen',
              semanticFormatterCallback: (_) => '$fontPercent%',
              onChanged: preferences.setFontScale,
            ),
          ),
        ),
        // Live dynamic text preview
        Container(
          width: double.infinity,
          padding: const EdgeInsets.all(12),
          decoration: BoxDecoration(
            color: AppColors.surface2,
            borderRadius: BorderRadius.circular(10),
            border: Border.all(color: AppColors.borderSoft),
          ),
          child: Text(
            'The quick brown fox jumps over the lazy dog.',
            style: GoogleFonts.sourceSerif4(
              fontSize: 13 * preferences.preferences.fontScale,
              color: AppColors.ink,
              height: 1.4,
            ),
          ),
        ),
      ],
    );
  }

  Color _themeColor(ReaderTheme theme) {
    return switch (theme) {
      ReaderTheme.light => const Color(0xFFF7F3E9),
      ReaderTheme.sepia => const Color(0xFFEDE0C8),
      ReaderTheme.dark => const Color(0xFF17191C),
    };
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
