// Bagian dari settings_screen.dart: pembangun widget untuk formulir pengaturan.

part of 'settings_screen.dart';

extension _SettingsScreenBuilders on _SettingsScreenState {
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
      ReaderTheme.malam => const Color(0xFF0F1115),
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
      case ReaderTheme.malam:
        return 'Malam';
    }
  }
}
