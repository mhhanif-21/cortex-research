// Menampilkan preferensi notifikasi akun dan state belum tersedia.
// Toggle hanya aktif bila port notifikasi memang tersedia.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_state_views.dart';
import '../notifications/notification_preference_port.dart';
import 'settings_widgets.dart';

/// Menampilkan empat preferensi notifikasi beserta banner state ketersediaan.
class SettingsNotificationsView extends StatelessWidget {
  /// Membuat tampilan notifikasi dengan snapshot dan aksi perubahan.
  const SettingsNotificationsView({
    super.key,
    required this.snapshot,
    this.busy = false,
    this.onChanged,
    this.onOpenPhoneSettings,
  });

  final NotificationPreferenceSnapshot? snapshot;
  final bool busy;
  final void Function(NotificationKind kind, bool enabled)? onChanged;
  final VoidCallback? onOpenPhoneSettings;

  bool get _ready => snapshot?.state == NotificationPreferenceState.ready;

  bool get _enabled => _ready && !busy && onChanged != null;

  @override
  Widget build(BuildContext context) {
    final notice = snapshot?.message ?? '';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        const SettingsSectionLabel(label: 'Notifications'),
        if (!_ready)
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 4, 20, 8),
            child:
                snapshot?.state == NotificationPreferenceState.disabledOnDevice
                ? _DeviceNotice(onOpenPhoneSettings: onOpenPhoneSettings)
                : AppStatusBanner(
                    key: const ValueKey('settings-notifications-notice'),
                    message: notice.isEmpty
                        ? 'Notification settings are not available yet.'
                        : notice,
                  ),
          ),
        for (final kind in NotificationKind.values)
          SwitchListTile(
            key: ValueKey('settings-notification-toggle-${kind.keyName}'),
            value: snapshot?.preferences?.isEnabled(kind) ?? false,
            onChanged: _enabled ? (value) => onChanged!(kind, value) : null,
            contentPadding: const EdgeInsets.symmetric(horizontal: 20),
            title: Text(
              kind.label,
              style: TextStyle(
                fontSize: 14,
                fontWeight: FontWeight.w600,
                color: context.appThemeTokens.ink,
              ),
            ),
            activeThumbColor: context.appThemeTokens.onCopper,
            activeTrackColor: context.appThemeTokens.copper,
          ),
      ],
    );
  }
}

class _DeviceNotice extends StatelessWidget {
  const _DeviceNotice({this.onOpenPhoneSettings});

  final VoidCallback? onOpenPhoneSettings;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
      decoration: BoxDecoration(
        color: tokens.surface2,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: tokens.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(
            'Notifications are off on this phone',
            style: TextStyle(
              fontSize: 14,
              fontWeight: FontWeight.w600,
              color: tokens.ink,
            ),
          ),
          const SizedBox(height: 4),
          Text(
            'You will not get daily lists or report alerts. The switches below work once you allow notifications.',
            style: TextStyle(
              fontSize: 12.5,
              height: 1.45,
              color: tokens.inkSoft,
            ),
          ),
          if (onOpenPhoneSettings != null) ...<Widget>[
            const SizedBox(height: 8),
            AppTextLink(
              label: 'Open phone settings',
              onPressed: onOpenPhoneSettings,
            ),
          ],
        ],
      ),
    );
  }
}
