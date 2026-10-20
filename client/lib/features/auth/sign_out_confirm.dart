// Menyediakan dialog konfirmasi keluar sesuai board SignOutConfirm.
// Dialog memakai showAppConfirmDialog bersama dan tetap terhubung sign-out nyata.

import 'package:flutter/material.dart';

import '../../core/ui/app_overlays.dart';

/// Menampilkan konfirmasi keluar dan benar bila pengguna memilih keluar.
Future<bool> showSignOutConfirmDialog(BuildContext context) {
  return showAppConfirmDialog(
    context,
    title: 'Sign out?',
    message:
        'You will need to sign in again on this device. Reports in progress keep running and your papers stay in your workspace.',
    confirmLabel: 'Sign out',
    cancelLabel: 'Cancel',
  );
}
