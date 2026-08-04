# Upstream Change Note: UCN-ARCH-REQ-004

**Source Phase:** ARCH  
**Target Phase:** REQ  
**Affected Artifact IDs:** UC-009, FR-ACC-007, NFR-USAB-002, missing SR-API/SR-INT notification row  
**Severity:** Minor  
**Status:** Resolved

## Problem

Notification push is an external integration, but the requirements only describe the use case and
do not define provider boundary, delivery guarantee, retry behavior, payload constraints, or
whether in-app persistence is sufficient when push delivery fails.

## Evidence

- `docs/requirements/2_use_cases/UC-009_kirim-notifikasi.md` and `FR-ACC-007` define notification behavior but no provider contract.
- `docs/architecture/05_contracts/interface-contract_notification.md` introduces platform adapters,
  persisted in-app fallback, and three retries.

## Required Change

Add an SR-API/SR-INT requirement for notification integration, or explicitly classify push as
best-effort presentation while making persisted in-app notification the guaranteed behavior.

## Downstream Impact

Without this note, notification provider selection remains an architecture assumption and cannot
be verified independently from the use case.

## Acceptance Criteria

- [x] Requirement states push provider scope and whether delivery is best-effort or guaranteed.
- [x] Requirement states payload, retry, and fallback acceptance criteria.
- [x] RTM maps the requirement to IC-NOTIF-001, observability, and UC-009.

## Resolution Evidence

Requirements baseline v5.6 menambahkan SR-API-007 sebagai notification integration contract.
Requirement tersebut menetapkan push best-effort, persisted in-app notification sebagai fallback
yang dijamin, bounded delivery retry maksimal 3 kali, event payload lengkap, dan kegagalan push
tidak menggagalkan domain job. SR-API-007 ditelusurkan ke UC-009, FR-ACC-007 sebagai related
provider/account boundary reference, NFR-USAB-002, dan IC-NOTIF-001. Architecture proposal pada
`interface-contract_notification.md` menjadi resolution evidence.
