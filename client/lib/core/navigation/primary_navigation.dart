// Helper navigasi utama klien agar push Explore dan Notifikasi tidak disalin per layar.

import 'package:flutter/widgets.dart';

import 'app_routes.dart';

/// Membuka layar Explore melalui rute bernama yang sudah dijaga RouteGuard.
void openExplore(BuildContext context) {
  Navigator.of(context).pushNamed(AppRoutes.explore);
}

/// Membuka kotak Notifikasi melalui rute bernama yang sudah dijaga RouteGuard.
void openNotifications(BuildContext context) {
  Navigator.of(context).pushNamed(AppRoutes.notifications);
}
