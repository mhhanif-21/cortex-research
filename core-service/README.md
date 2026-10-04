# Core Service

This directory contains the core business logic backend, built with Python 3.12 and FastAPI.

## Responsibilities

- **API Boundary**: Validates JWT and coordinates requests (COMP-001).
- **Authorization**: Enforces tenant scoping and permissions (COMP-002).
- **Domain Capabilities**:
  - Catalog and Discovery (COMP-003)
  - Triage and Ranking Orchestration (COMP-004)
  - Translation (COMP-005)
  - Job Command & Queue Management (COMP-006)
  - Quota and Provider Policy (COMP-007)
  - Configuration & Access Administration (COMP-008)
  - Sync Resolution (COMP-009)
  - Audit and Notification Evidence (COMP-010, COMP-011)

**Constraint:** Depends on `contracts` for schemas. Translates database models to versioned contracts for the client.
