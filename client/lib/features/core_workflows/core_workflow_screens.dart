// Purpose: merender alur Core khusus rilis tanpa state lokal palsu.
// Setiap state visual diturunkan dari hasil Core bertipe; kegagalan jaringan tidak pernah menjadi alur sukses yang direkayasa.

import 'dart:async';
import 'package:flutter/material.dart';
import '../../core/ui/research_design.dart';
import '../../core/ui/research_task_actions.dart';
import '../today/arxiv_daily_summary_panel.dart';

import '../../core/navigation/app_routes.dart';
import '../../core/navigation/primary_navigation.dart';
import '../../core/theme/app_theme.dart';
import '../../core/widgets/primary_navigation_shell.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_fields.dart';
import '../../core/ui/app_overlays.dart';
import '../../core/ui/app_rows.dart';
import '../../core/ui/app_state_views.dart';
import '../../core/utils/date_time.dart';
import '../../core/widgets/status_view.dart';
import '../today/daily_offers_summary_panel.dart';
import '../today/dashboard_models.dart';
import '../today/paper_status_labels.dart';
import '../today/today_dashboard_panel.dart';
import '../notifications/notification_deeplink.dart';
import '../notifications/notification_models.dart';
import '../report_pipeline/report_pipeline_models.dart';
import '../format_studio/studio_repository.dart';
import '../report_formats/report_format_reference.dart';
import '../report_formats/format_catalog_dialog.dart';
import '../settings/core_settings_workflow_repository.dart';
import 'core_workflow_repository.dart';

part 'core_workflow_screens_manual_arxiv.dart';
part 'manual_arxiv_format_selection.dart';
part 'core_workflow_screens_manual_arxiv_sheets.dart';
part 'add_paper_state.dart';
part 'add_paper_widgets.dart';
part 'add_paper_submitted.dart';
part 'core_workflow_screens_notifications.dart';
part 'core_workflow_screens_triage.dart';
part '../today/today_workflow_screen.dart';
part '../today/today_workflow_offers.dart';
