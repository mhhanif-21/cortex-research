# Compute Worker

This directory contains the background processing worker, built with Python 3.12 and FastAPI.

## Responsibilities

- **Lease Execution**: Claims and executes jobs from the PostgreSQL job queue (COMP-012, COMP-013).
- **Job Routing**: Routes tasks to appropriate ML or processing handlers (COMP-014).
- **ML & Processing Capabilities**:
  - Embedding Generation (COMP-015)
  - Personalization Model Runtime (COMP-016)
  - Training and Evaluation (COMP-017)
  - Document Extraction (PDFFigures fallback) (COMP-018)
  - Report Orchestration (LLM Pipelines) (COMP-019)
- **Validation & Persistence**:
  - Schema & Policy Validation (COMP-020)
  - Artifact & Outcome Persistence (COMP-021)

**Constraint:** Depends on job definitions from `contracts`. Evaluates LLM/ML data securely with strict schemas.
