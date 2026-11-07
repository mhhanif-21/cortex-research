// Purpose: merender hub eksplorasi arXiv, formulir pencarian kategori, dan alur generasi.
// Pengambilan paper dan generasi laporan didelegasikan ke ExploreViewModel.

import 'package:flutter/material.dart';
import 'explore_catalog_screens.dart';
import 'explore_models.dart';
import 'explore_view_model.dart';
import '../format_studio/studio_repository.dart';
import '../report_formats/format_catalog_dialog.dart';
import '../report_pipeline/report_pipeline_models.dart';
import '../../core/navigation/app_routes.dart';
import '../../core/theme/app_theme.dart';
import '../../core/utils/date_time.dart';

part 'explore_screen_state.dart';
part 'explore_screen_builders_mixin.dart';
part 'explore_screen_widgets.dart';

/// Menyediakan warna semantik dari tema aktif untuk seluruh bagian Explore.
extension _ExploreThemePalette on BuildContext {
  ThemeData get _theme => Theme.of(this);
  Color get _primary => _theme.colorScheme.primary;
  Color get _onPrimary => _theme.colorScheme.onPrimary;
  Color get _primaryContainer => _theme.colorScheme.primaryContainer;
  Color get _surface => _theme.colorScheme.surface;
  Color get _surfaceContainer => _theme.colorScheme.surfaceContainer;
  Color get _outline => _theme.colorScheme.outline;
  Color get _onSurfaceVariant => _theme.colorScheme.onSurfaceVariant;
  Color get _onSurfaceFaint => _onSurfaceVariant.withValues(alpha: 0.72);
  Color get _success =>
      _theme.extension<AppThemeTokens>()?.sage ?? _theme.colorScheme.tertiary;
  Color get _danger => _theme.colorScheme.error;
}

class ExploreScreen extends StatefulWidget {
  const ExploreScreen({
    super.key,
    required this.viewModel,
    this.openCategoriesDirectly = false,
    this.onExamplesSelected,
    this.formatRepository,
    this.onCreateFormat,
    this.ownsViewModel = false,
  });
  final ValueChanged<List<ExploreCandidate>>? onExamplesSelected;
  final StudioRepository? formatRepository;
  final Future<void> Function()? onCreateFormat;
  final bool ownsViewModel;
  final bool openCategoriesDirectly;
  final ExploreViewModel viewModel;

  @override
  State<ExploreScreen> createState() => _ExploreScreenState();
}
