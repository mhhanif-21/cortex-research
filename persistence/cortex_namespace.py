"""Inventaris objek milik Cortex untuk migrasi dan verifikasi isolasi database."""

SCHEMA = "cortex"
HEAD = "c13studiosamples01"
TABLES = (
    "profiles", "memberships", "invitations", "user_settings", "categories",
    "research_goals", "topic_slots", "topic_plans", "topic_plan_items",
    "historical_pointers", "papers", "daily_lists", "daily_list_items",
    "triage_decisions", "exclusions", "reports", "report_signals",
    "report_contribution_tags", "ratings", "compressed_signals", "weekly_digests",
    "monthly_insights", "job_queue", "job_attempts", "job_events", "notifications",
    "notification_deliveries", "device_registrations", "audit_log", "quota_usage_log",
    "llm_call_log", "training_examples", "embeddings", "model_registry",
    "model_metrics", "model_assignments", "score_explanations", "model_routes",
    "daily_discovery_runs", "daily_discovery_candidates", "inactivity_generation_runs",
    "inactivity_generation_items", "report_private_assets", "custom_search_sessions",
    "custom_search_candidates", "report_pipeline_artifacts", "arxiv_daily_counts",
)
ENUMS = (
    "membership_role", "membership_status", "invitation_status", "paper_status",
    "job_status", "model_lifecycle",
)
FUNCTIONS = (
    "is_current_user(uuid)", "is_tenant_member(uuid)", "is_tenant_owner(uuid)",
    "set_daily_list_publication_window()", "preserve_successful_report_timestamp()",
)
ROLES = ("cortex_api", "cortex_worker")
PRE_ADMISSION_TABLES = TABLES
TABLES = TABLES + ("report_admissions", "format_studio_rooms", "format_studio_commands", "report_formats", "report_format_revisions")
