// Purpose: merender pencarian laporan, kontrol filter, buka laporan, dan aksi penilaian di layar pustaka.
// Konten pembaca sendiri diimplementasikan S6-T07; layar ini membuka rute bernamanya.

import 'dart:async';

import 'package:flutter/material.dart';
import '../../core/ui/research_design.dart';

import '../../core/navigation/app_routes.dart';
import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_fields.dart';
import '../../core/ui/app_overlays.dart';
import '../../core/ui/app_rows.dart';
import '../../core/ui/app_state_views.dart';
import '../../core/utils/date_time.dart';
import '../../core/widgets/primary_navigation_shell.dart';
import '../report_pipeline/report_pipeline_api.dart';
import 'library_models.dart';
import 'library_view_model.dart';
import 'report_format_picker.dart';
import '../format_studio/studio_repository.dart';
import '../report_formats/report_format_reference.dart';
import '../report_formats/format_catalog_dialog.dart';

part 'library_screen_state.dart';
part 'library_screen_filter_mixin.dart';
part 'library_screen_widgets.dart';
part 'library_content_states.dart';

class LibraryScreen extends StatefulWidget {
  const LibraryScreen({
    super.key,
    required this.viewModel,
    this.onExploreRequested,
    this.onNotificationsRequested,
    this.reportFormatsApi,
    this.reportMetadataFactory,
    this.onGenerateFormatRequested,
    this.formatRepository,
    this.onGenerateReferenceRequested,
    this.onCreateFormat,
  });

  final LibraryViewModel viewModel;
  final StudioRepository? formatRepository;
  final Future<void> Function(String, ResolvedFormatReference)?
  onGenerateReferenceRequested;
  final Future<void> Function()? onCreateFormat;
  final VoidCallback? onExploreRequested;
  final VoidCallback? onNotificationsRequested;
  final ReportFormatsApi? reportFormatsApi;
  final ReportRequestMetadataFactory? reportMetadataFactory;
  final void Function(String paperId, String pipelineVersion)?
  onGenerateFormatRequested;

  @override
  State<LibraryScreen> createState() => _LibraryScreenState();
}
