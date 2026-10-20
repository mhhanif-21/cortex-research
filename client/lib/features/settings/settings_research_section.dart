// Menampilkan bagian Daily research: waktu harian, timezone, dan subkategori aktif.
// Seluruh nilai berasal dari SettingsWorkflowData dan disimpan lewat repository.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import 'settings_widgets.dart';
import 'settings_workflow_models.dart';

/// Menampilkan kontrol jadwal harian dan pemilihan subkategori aktif.
class SettingsResearchSection extends StatelessWidget {
  /// Membuat bagian research dengan data nyata dan aksi simpan.
  const SettingsResearchSection({
    super.key,
    required this.data,
    required this.dailyTime,
    required this.saving,
    required this.selectedKeys,
    required this.onChooseTime,
    required this.onToggleSubcategory,
    required this.onSaveCategories,
  });

  final SettingsWorkflowData data;
  final TimeOfDay? dailyTime;
  final bool saving;
  final Set<String> selectedKeys;
  final VoidCallback onChooseTime;
  final void Function(String key, bool selected) onToggleSubcategory;
  final VoidCallback onSaveCategories;

  @override
  Widget build(BuildContext context) {
    final time = dailyTime ?? _parseTime(data.settings.fetchTime);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        const SettingsSectionLabel(label: 'Daily research'),
        SettingsRow(
          key: const ValueKey('settings-daily-time-picker'),
          title: 'Daily time',
          value: '${_timeLabel(time)} · ${data.settings.timezone}',
          onTap: saving ? null : onChooseTime,
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 16, 20, 4),
          child: Align(
            alignment: Alignment.centerLeft,
            child: Text(
              'Active subcategories',
              style: TextStyle(
                fontSize: 16,
                fontWeight: FontWeight.w700,
                color: context.appThemeTokens.ink,
              ),
            ),
          ),
        ),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 20),
          child: Text(
            '${selectedKeys.length}/10 active · Catalog: ${data.categoryCatalog.source}',
            key: const ValueKey('settings-catalog-count'),
            style: TextStyle(
              fontSize: 13,
              color: context.appThemeTokens.inkSoft,
            ),
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 4, 20, 0),
          child: Text(
            'Select up to 10 subcategories. Each active slot receives one paper offer per day.',
            style: TextStyle(
              fontSize: 12.5,
              height: 1.45,
              color: context.appThemeTokens.inkSoft,
            ),
          ),
        ),
        for (final group in data.categoryCatalog.groups)
          ExpansionTile(
            key: ValueKey('settings-catalog-group-${group.key}'),
            title: Text(
              group.name,
              style: TextStyle(
                fontSize: 14,
                fontWeight: FontWeight.w600,
                color: context.appThemeTokens.ink,
              ),
            ),
            children: <Widget>[
              for (final subcategory in group.subcategories)
                CheckboxListTile(
                  key: ValueKey('settings-catalog-${subcategory.key}'),
                  value: selectedKeys.contains(subcategory.key),
                  onChanged: saving
                      ? null
                      : (value) => onToggleSubcategory(
                          subcategory.key,
                          value ?? false,
                        ),
                  title: Text(subcategory.name),
                  subtitle: Text(subcategory.arxivCategory),
                  activeColor: context.appThemeTokens.copper,
                  checkColor: context.appThemeTokens.onCopper,
                  side: BorderSide(color: context.appThemeTokens.borderStrong),
                ),
            ],
          ),
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 8, 20, 8),
          child: Align(
            alignment: Alignment.centerLeft,
            child: FilledButton(
              key: const ValueKey('settings-save-selection'),
              onPressed: saving || selectedKeys.isEmpty
                  ? null
                  : onSaveCategories,
              child: const Text('Save active subcategories'),
            ),
          ),
        ),
      ],
    );
  }
}

/// Mengubah format waktu agar konsisten tanpa bergantung pada locale perangkat.
String _timeLabel(TimeOfDay time) =>
    '${time.hour.toString().padLeft(2, '0')}:${time.minute.toString().padLeft(2, '0')}';

/// Mengurai string waktu server menjadi TimeOfDay dengan fallback aman.
TimeOfDay _parseTime(String value) {
  final parts = value.split(':');
  final hour = parts.isNotEmpty ? int.tryParse(parts.first) : null;
  final minute = parts.length > 1 ? int.tryParse(parts[1]) : null;
  if (hour == null || minute == null || hour > 23 || minute > 59) {
    return const TimeOfDay(hour: 7, minute: 0);
  }
  return TimeOfDay(hour: hour, minute: minute);
}
