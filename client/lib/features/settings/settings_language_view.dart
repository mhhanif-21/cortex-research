// Menampilkan pemilih bahasa aplikasi dan preferensi terjemahan abstrak.
// Pilihan hanya tersimpan bila LanguagePreferencePort benar-benar tersedia.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_overlays.dart';
import '../../core/ui/app_state_views.dart';
import 'settings_ports.dart';

/// Menampilkan daftar bahasa dan toggle terjemahan abstrak akun.
class SettingsLanguageView extends StatefulWidget {
  /// Membuat tampilan bahasa dengan port preferensi dan aksi selesai.
  const SettingsLanguageView({
    super.key,
    required this.port,
    this.onDone,
    this.scrollable = true,
  });

  final LanguagePreferencePort port;
  final VoidCallback? onDone;

  /// Menentukan apakah tampilan menyediakan gulirnya sendiri.
  final bool scrollable;

  @override
  State<SettingsLanguageView> createState() => _SettingsLanguageViewState();
}

class _SettingsLanguageViewState extends State<SettingsLanguageView> {
  LanguagePreferenceSnapshot? _snapshot;
  bool _loading = true;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    final snapshot = await widget.port.load();
    if (!mounted) return;
    setState(() {
      _snapshot = snapshot;
      _loading = false;
    });
  }

  /// Menyimpan bahasa terpilih dan memperbarui snapshot dari port.
  Future<void> _select(String code) async {
    if (_busy || code == _snapshot?.currentCode) return;
    setState(() => _busy = true);
    final snapshot = await widget.port.setLanguage(code);
    if (!mounted) return;
    setState(() {
      _busy = false;
      _snapshot = snapshot;
    });
  }

  Future<void> _setTranslate(bool value) async {
    if (_busy) return;
    setState(() => _busy = true);
    final snapshot = await widget.port.setTranslateAbstracts(value);
    if (!mounted) return;
    setState(() {
      _busy = false;
      _snapshot = snapshot;
    });
  }

  @override
  Widget build(BuildContext context) {
    if (_loading) {
      return const Padding(
        padding: EdgeInsets.all(24),
        child: AppSkeletonList(rows: 3),
      );
    }
    final tokens = context.appThemeTokens;
    final snapshot = _snapshot;
    if (snapshot == null ||
        snapshot.state == LanguagePreferenceState.unavailable) {
      return _wrapContent(<Widget>[
        _introText(tokens),
        const SizedBox(height: 16),
        AppStatusBanner(
          key: const ValueKey('settings-language-unavailable'),
          message:
              snapshot?.message ?? 'Language settings are not available yet.',
        ),
      ]);
    }
    final options = snapshot.options;
    return _wrapContent(<Widget>[
      _introText(tokens),
      const SizedBox(height: 8),
      if (options.isEmpty)
        const AppEmptyState(
          icon: Icons.translate_outlined,
          title: 'No languages yet',
          message: 'Languages will appear here once the catalog is available.',
        )
      else
        RadioGroup<String>(
          groupValue: snapshot.currentCode,
          onChanged: (code) {
            if (code != null) _select(code);
          },
          child: Column(
            children: <Widget>[
              for (final option in options)
                RadioListTile<String>(
                  key: ValueKey('settings-language-option-${option.code}'),
                  value: option.code,
                  enabled: !_busy,
                  contentPadding: EdgeInsets.zero,
                  activeColor: tokens.copper,
                  title: Text(
                    option.label,
                    style: TextStyle(
                      fontWeight: FontWeight.w600,
                      color: tokens.ink,
                    ),
                  ),
                  subtitle: Text(
                    option.nativeLabel,
                    style: TextStyle(fontSize: 13, color: tokens.inkSoft),
                  ),
                ),
            ],
          ),
        ),
      const SizedBox(height: 8),
      SwitchListTile(
        key: const ValueKey('settings-language-translate'),
        value: snapshot.translateAbstracts,
        onChanged: _busy ? null : _setTranslate,
        contentPadding: EdgeInsets.zero,
        title: Text(
          'Translate abstracts',
          style: TextStyle(fontWeight: FontWeight.w600, color: tokens.ink),
        ),
        subtitle: Text(
          'Shows each abstract in your language. Tap View original to switch back.',
          style: TextStyle(fontSize: 13, color: tokens.inkSoft),
        ),
        activeThumbColor: tokens.onCopper,
        activeTrackColor: tokens.copper,
      ),
      const SizedBox(height: 12),
      AppPrimaryButton(
        key: const ValueKey('settings-language-done'),
        label: 'Done',
        expand: true,
        onPressed: widget.onDone ?? () => Navigator.of(context).maybePop(),
      ),
    ]);
  }

  /// Membungkus konten sesuai kebutuhan gulir dari tempat pemanggilnya.
  Widget _wrapContent(List<Widget> children) {
    if (!widget.scrollable) {
      return Padding(
        padding: const EdgeInsets.fromLTRB(20, 8, 20, 24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: children,
        ),
      );
    }
    return ListView(
      key: const ValueKey('settings-language-scroll'),
      padding: const EdgeInsets.fromLTRB(20, 8, 20, 24),
      children: children,
    );
  }

  /// Menampilkan pengantar singkat cakupan preferensi bahasa.
  Widget _introText(AppThemeTokens tokens) => Text(
    'Applies to the app and to translated abstracts.',
    style: TextStyle(fontSize: 13, color: tokens.inkSoft),
  );
}

/// Membuka pemilih bahasa dalam sheet dari layar Settings.
Future<void> showSettingsLanguageSheet(
  BuildContext context, {
  required LanguagePreferencePort port,
  VoidCallback? onDone,
}) {
  return showAppSheet<void>(
    context,
    title: 'Language',
    builder: (sheetContext) =>
        SettingsLanguageView(port: port, scrollable: false),
  );
}
