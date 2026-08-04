---
type: upstream-change-note
id: UCN-DES-ARCH-004
source: AID-013
target: architecture/tech-stack.md
status: Resolved
priority: P1
created: 2026-08-04
---

# UCN-DES-ARCH-004 — Personalization Runtime Artifact Format

## Conflict

AID-013 follows the owner-approved design choice of ONNX for runtime inference plus a versioned JSON
manifest. The accepted architecture tech-stack currently describes the Personalization artifact as
“joblib-compatible manifest/hash”. These statements are not equivalent for runtime deserialization
and security.

## Proposed design decision

Use ONNX as the only runtime-loadable model artifact. A JSON manifest records model identity, hash,
feature schema, embedding model version, runtime/opset compatibility, metrics, tenant/user scope,
and provenance. Offline Python experiments may use joblib/sklearn internally, but the runtime intake
must convert and validate them into ONNX before activation. The runtime must never load untrusted
pickle/joblib bytes.

## Rationale

ONNX reduces runtime deserialization risk and keeps the inference boundary portable. The choice is
consistent with the user-approved recommendation, AID-020 safety baseline, and the cost constraint:
conversion is an offline pipeline step and does not add a paid service.

## Required upstream action

Architecture owner should reconcile the Personalization row in `docs/architecture/tech-stack.md`
and any dependent deployment/compatibility references. Requirements are not changed by this UCN.

## Acceptance evidence after resolution

- Architecture states the final runtime-loadable format unambiguously.
- AID-013/AID-020 manifest and compatibility rules reference the same format.
- No production path deserializes untrusted pickle/joblib.

## Resolution Evidence

Architecture updated on 2026-08-04:

- `docs/architecture/tech-stack.md` now specifies ONNX as the only production runtime artifact.
- `docs/architecture/06_data/data-architecture.md` defines the JSON manifest and trust fields.
- `docs/architecture/03_component/component-diagram_compute-worker.md` traces ONNX validation and
  export responsibilities to COMP-016/017.
- `docs/architecture/01_adr/adr_014-onnx-personalization-runtime-artifact.md` records the decision,
  alternatives, and consequences.

Offline joblib/sklearn remains allowed only before conversion; production runtime does not load it.
