# Flutter Client

This directory contains the Flutter/Dart application for cortex_research, supporting Android/iOS/Windows/macOS/Linux.

## Responsibilities

- **Presentation / UI**: Render screens and navigation (COMP-022).
- **Application State**: Manage screen states and versioned DTOs (COMP-023).
- **Sync / Outbox**: Persist offline mutations and reconcile data (COMP-024).
- **Core API Adapter**: Communicate with Core Service using REST/JSON (COMP-025).
- **Local Database**: SQLite encrypted read replica and outbox (COMP-026).
- **Notification Handler**: Device registration and in-app events (COMP-027).

**Constraint:** The client must depend on API contracts from the `contracts` package, never bypassing command contracts to write to the database directly.
