# Contracts

This directory contains versioned DTO and schema definitions shared across Client, Core Service, and Compute Worker.

## Rules

- Contains versioned schemas and error envelopes only.
- Does NOT contain any provider client code, database connection logic, or business policies.
- Must be importable by both Python (Core/Worker) and Dart (Client, via generation or mapping).
