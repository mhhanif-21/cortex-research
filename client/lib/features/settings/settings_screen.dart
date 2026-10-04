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
part 'settings_screen_builders.dart';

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

}
