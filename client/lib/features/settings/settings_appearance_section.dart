// Menampilkan bagian Appearance: mode tema, warna, font, dan ukuran teks.
// Perubahan diteruskan ke AppAppearanceStore agar berlaku lintas sesi.

import 'package:flutter/material.dart';

import '../../core/theme/app_appearance.dart';
import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import 'settings_pickers.dart';
import 'settings_widgets.dart';

/// Menampilkan kontrol tampilan aplikasi beserta pemilih font.
class SettingsAppearanceSection extends StatelessWidget {
  /// Membuat bagian appearance dengan preferensi nyata dan aksi simpan.
  const SettingsAppearanceSection({
    super.key,
    required this.preferences,
    required this.onThemeModeChanged,
    required this.onColorThemeChanged,
    required this.onFontFamilyChanged,
    required this.onFontSizeChanged,
    this.enabled = true,
  });

  final AppAppearancePreferences preferences;
  final ValueChanged<AppThemeMode> onThemeModeChanged;
  final ValueChanged<AppColorTheme> onColorThemeChanged;
  final ValueChanged<AppFontFamily> onFontFamilyChanged;
  final ValueChanged<AppFontSize> onFontSizeChanged;
  final bool enabled;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        const SettingsSectionLabel(label: 'Appearance'),
        SettingsSurface(
          child: Column(
            children: [
              _AppearanceControlRow(
                title: 'Theme',
                child: _ThemeModeControl(
                  key: const ValueKey('settings-app-theme'),
                  value: preferences.themeMode,
                  onChanged: enabled ? onThemeModeChanged : null,
                ),
              ),
              _AppearanceControlRow(
                title: 'Color theme',
                stacked: true,
                child: _ColorThemeControl(
                  key: const ValueKey('settings-app-color-theme'),
                  value: preferences.colorTheme,
                  onChanged: enabled ? onColorThemeChanged : null,
                ),
              ),
              SettingsRow(
                key: const ValueKey('settings-app-font-family'),
                title: 'Font',
                icon: Icons.text_fields,
                value: preferences.fontFamily.label,
                onTap: enabled ? () => _pickFont(context) : null,
              ),
              _AppearanceControlRow(
                title: 'Text size',
                child: _FontSizeControl(
                  key: const ValueKey('settings-app-font-size'),
                  value: preferences.fontSize,
                  onChanged: enabled ? onFontSizeChanged : null,
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }

  /// Membuka sheet pemilih font lalu menyimpan pilihan yang dikonfirmasi.
  Future<void> _pickFont(BuildContext context) async {
    final selected = await showFontPickerSheet(context, preferences.fontFamily);
    if (selected != null) onFontFamilyChanged(selected);
  }
}

/// Menempatkan kontrol ringkas sejajar dan swatch dalam baris penuh.
class _AppearanceControlRow extends StatelessWidget {
  const _AppearanceControlRow({
    required this.title,
    required this.child,
    this.stacked = false,
  });
  final String title;
  final Widget child;
  final bool stacked;

  /// Menghindari overflow kontrol pada layar sempit atau skala teks besar.
  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final label = Text(
      title,
      style: TextStyle(
        fontSize: 14,
        fontWeight: FontWeight.w600,
        color: tokens.ink,
      ),
    );
    return Container(
      constraints: const BoxConstraints(minHeight: 60),
      padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 14),
      decoration: BoxDecoration(
        border: Border(top: BorderSide(color: tokens.borderSoft)),
      ),
      child: LayoutBuilder(
        builder: (context, constraints) {
          if (stacked ||
              constraints.maxWidth < 300 ||
              MediaQuery.textScalerOf(context).scale(14) > 20) {
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [label, const SizedBox(height: 12), child],
            );
          }
          return Row(
            children: [
              Expanded(child: label),
              const SizedBox(width: 12),
              ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 220),
                child: child,
              ),
            ],
          );
        },
      ),
    );
  }
}

class _ThemeModeControl extends StatelessWidget {
  const _ThemeModeControl({super.key, required this.value, this.onChanged});

  final AppThemeMode value;
  final ValueChanged<AppThemeMode>? onChanged;

  @override
  Widget build(BuildContext context) {
    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      child: AppSegmentedControl<AppThemeMode>(
        segments: const <ButtonSegment<AppThemeMode>>[
          ButtonSegment<AppThemeMode>(
            value: AppThemeMode.light,
            label: Text('Light'),
          ),
          ButtonSegment<AppThemeMode>(
            value: AppThemeMode.dark,
            label: Text('Dark'),
          ),
        ],
        selected: <AppThemeMode>{value},
        onSelectionChanged: onChanged == null
            ? null
            : (selection) => onChanged!(selection.single),
      ),
    );
  }
}

class _ColorThemeControl extends StatelessWidget {
  const _ColorThemeControl({super.key, required this.value, this.onChanged});

  final AppColorTheme value;
  final ValueChanged<AppColorTheme>? onChanged;

  /// Menampilkan tiga swatch dari palet nyata dengan pilihan aktif yang eksplisit.
  @override
  Widget build(BuildContext context) {
    final current = context.appThemeTokens;
    final mode = Theme.of(context).brightness == Brightness.dark
        ? AppThemeMode.dark
        : AppThemeMode.light;
    return Row(
      children: [
        for (final theme in AppColorTheme.values) ...[
          if (theme != AppColorTheme.values.first) const SizedBox(width: 8),
          Expanded(
            child: Semantics(
              button: true,
              selected: theme == value,
              label: '${theme.label} color theme',
              child: InkWell(
                key: ValueKey('palette-${theme.name}'),
                onTap: onChanged == null ? null : () => onChanged!(theme),
                borderRadius: BorderRadius.circular(14),
                child: Container(
                  padding: const EdgeInsets.symmetric(
                    vertical: 12,
                    horizontal: 4,
                  ),
                  decoration: BoxDecoration(
                    color: theme == value
                        ? current.copperTint
                        : current.surface,
                    borderRadius: BorderRadius.circular(14),
                    border: Border.all(
                      color: theme == value ? current.copper : current.border,
                      width: theme == value ? 2 : 1,
                    ),
                  ),
                  child: Column(
                    children: [
                      Container(
                        width: 24,
                        height: 24,
                        decoration: BoxDecoration(
                          shape: BoxShape.circle,
                          color: AppThemeTokens.forTheme(theme, mode).copper,
                        ),
                      ),
                      const SizedBox(height: 8),
                      Text(
                        theme.label,
                        textAlign: TextAlign.center,
                        style: TextStyle(fontSize: 11, color: current.ink),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ],
      ],
    );
  }
}

class _FontSizeControl extends StatelessWidget {
  const _FontSizeControl({super.key, required this.value, this.onChanged});

  final AppFontSize value;
  final ValueChanged<AppFontSize>? onChanged;

  @override
  Widget build(BuildContext context) {
    return AppSegmentedControl<AppFontSize>(
      segments: const <ButtonSegment<AppFontSize>>[
        ButtonSegment<AppFontSize>(value: AppFontSize.small, label: Text('S')),
        ButtonSegment<AppFontSize>(value: AppFontSize.medium, label: Text('M')),
        ButtonSegment<AppFontSize>(value: AppFontSize.large, label: Text('L')),
      ],
      selected: <AppFontSize>{value},
      onSelectionChanged: onChanged == null
          ? null
          : (selection) => onChanged!(selection.single),
    );
  }
}
