// Menyediakan aksi riset terpisah untuk jadwal dan editor subkategori.
import 'package:flutter/material.dart';
import 'settings_widgets.dart';
import 'settings_workflow_models.dart';

/// Merangkum jadwal dan pilihan tanpa daftar subkategori inline.
class SettingsResearchSection extends StatelessWidget {
  /// Mengikat waktu tersimpan dan pintasan editor kategori.
  const SettingsResearchSection({
    super.key,
    required this.data,
    required this.dailyTime,
    required this.saving,
    required this.selectedKeys,
    required this.onChooseTime,
    required this.onOpenCategories,
  });
  final SettingsWorkflowData data;
  final TimeOfDay? dailyTime;
  final bool saving;
  final Set<String> selectedKeys;
  final VoidCallback onChooseTime;
  final VoidCallback onOpenCategories;

  /// Menyusun pintasan jadwal dan kategori tanpa tombol Save inline.
  @override
  Widget build(BuildContext context) {
    final time = dailyTime;
    final label = time == null
        ? data.settings.fetchTime
        : '${time.hour.toString().padLeft(2, '0')}:${time.minute.toString().padLeft(2, '0')}';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SettingsSectionLabel(label: 'Daily research'),
        SettingsSurface(
          child: Column(
            children: [
              SettingsRow(
                key: const ValueKey('settings-daily-time-picker'),
                title: 'Daily time',
                icon: Icons.schedule_outlined,
                value: '$label · ${data.settings.timezone}',
                onTap: saving ? null : onChooseTime,
              ),
              SettingsRow(
                key: const ValueKey('settings-choose-subcategories'),
                title: 'Choose research subcategories',
                icon: Icons.grid_view_outlined,
                value: '${selectedKeys.length} active',
                onTap: saving ? null : onOpenCategories,
              ),
            ],
          ),
        ),
      ],
    );
  }
}
