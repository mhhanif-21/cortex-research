// Purpose: render the arXiv exploration hub, category search form, and generation flow.
// Boundary: paper retrieval and report generation are delegated to ExploreViewModel.

import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';
import 'explore_models.dart';
import 'explore_view_model.dart';
import '../report_pipeline/report_pipeline_models.dart';
import '../../core/navigation/app_routes.dart';
import '../../core/theme/app_theme.dart';

part 'explore_screen_state.dart';
part 'explore_screen_builders_mixin.dart';
part 'explore_screen_widgets.dart';

class ExploreScreen extends StatefulWidget {
  const ExploreScreen({super.key, required this.viewModel});
  final ExploreViewModel viewModel;

  @override
  State<ExploreScreen> createState() => _ExploreScreenState();
}
