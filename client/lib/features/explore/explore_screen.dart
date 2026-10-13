// Purpose: merender hub eksplorasi arXiv, formulir pencarian kategori, dan alur generasi.
// Pengambilan paper dan generasi laporan didelegasikan ke ExploreViewModel.

import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';
import 'explore_models.dart';
import 'explore_view_model.dart';
import '../report_pipeline/report_pipeline_models.dart';
import '../../core/navigation/app_routes.dart';
import '../../core/theme/app_theme.dart';
import '../../core/utils/date_time.dart';

part 'explore_screen_state.dart';
part 'explore_screen_builders_mixin.dart';
part 'explore_screen_widgets.dart';

class ExploreScreen extends StatefulWidget {
  const ExploreScreen({super.key, required this.viewModel});
  final ExploreViewModel viewModel;

  @override
  State<ExploreScreen> createState() => _ExploreScreenState();
}
