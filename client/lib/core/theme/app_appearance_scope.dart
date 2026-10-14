// Membuka controller tampilan akun kepada layar tanpa mencampur preferensi Reader.

import 'package:flutter/widgets.dart';

import 'app_appearance.dart';

/// Menyediakan controller tampilan yang dapat kosong sebelum pengguna masuk.
class AppAppearanceScope extends InheritedNotifier<AppAppearanceStore> {
  /// Mengikat controller akun aktif ke subtree aplikasi.
  const AppAppearanceScope({
    super.key,
    required super.child,
    AppAppearanceStore? store,
  }) : super(notifier: store);

  /// Membaca controller akun tanpa membuat penyimpanan pengganti.
  static AppAppearanceStore? maybeOf(BuildContext context) => context
      .dependOnInheritedWidgetOfExactType<AppAppearanceScope>()
      ?.notifier;
}
