// Purpose: render local-first report search, filter controls, open-report, and rating actions.
// Boundary: the reader content itself is implemented by S6-T07; this screen opens its named route.

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:google_fonts/google_fonts.dart';

import '../../core/navigation/app_routes.dart';
import '../../core/theme/app_theme.dart';
import 'library_models.dart';
import 'library_view_model.dart';

part 'library_screen_state.dart';
part 'library_screen_filter_mixin.dart';
part 'library_screen_widgets.dart';

class LibraryScreen extends StatefulWidget {
  const LibraryScreen({
    super.key,
    required this.viewModel,
    this.onExploreRequested,
    this.onNotificationsRequested,
  });

  final LibraryViewModel viewModel;
  final VoidCallback? onExploreRequested;
  final VoidCallback? onNotificationsRequested;

  @override
  State<LibraryScreen> createState() => _LibraryScreenState();
}
