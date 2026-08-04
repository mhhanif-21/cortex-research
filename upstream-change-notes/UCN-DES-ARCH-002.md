# Upstream Change Note: UCN-DES-ARCH-002

**Source Phase:** DES  
**Target Phase:** ARCH  
**Affected Artifact IDs:** Client container/package; `FR-UI-001..013`; `IC-API-001`; `IC-DB-001`; `IC-NOTIF-001`; `AP-003`  
**Severity:** Major  
**Status:** Resolved

## Problem

Architecture memiliki Component Diagram untuk Core Service dan Compute Worker, tetapi tidak untuk Flutter Client. Package diagram hanya menunjukkan package `ui`, `application`, `sync/outbox`, dan `data/local`; ia tidak menetapkan komponen client, ownership, atau dependency module-level. HLD tidak boleh menginvent component boundary tanpa input architecture.

## Evidence

- `docs/architecture/03_component/` hanya berisi `component-diagram_core-service.md` dan `component-diagram_compute-worker.md` (`COMP-001..021`).
- `docs/architecture/04_package/package-diagram.md` menyebut package client tetapi tidak memberi `COMP` ID atau responsibility detail untuk client.
- `FR-UI-001..013`, `IC-API-001`, `IC-DB-001`, dan `IC-NOTIF-001` membutuhkan modul client yang dapat ditelusuri.

## Required Change

Tambahkan Component Diagram Flutter Client dengan `COMP` ID, responsibility, dependency terhadap Core/Supabase/notification platform, dan trace ke `FR-UI-*`, `NFR-USAB-*`, `NFR-REL-003/006`, serta `NFR-SEC-002`. Boundary harus konsisten dengan `AP-003` dan package diagram.

## Downstream Impact

HLD Core Service dan Compute Worker dapat berjalan. HLD, Class Diagram, LLD, UI/UX spec, dan TDS untuk Flutter Client tidak dapat dinyatakan lengkap/traceable sampai input ini tersedia.

## Acceptance Criteria

- [x] Client Component Diagram mendefinisikan semua component client dan owner responsibility.
- [x] Setiap component client memiliki trace requirement dan boundary contract yang relevan.
- [x] Package diagram, SAD, dan RTM Architecture Ref konsisten dengan component baru.

## Resolution Evidence

Telah membuat file `docs/architecture/03_component/component-diagram_client.md` dengan definisi COMP-022 hingga COMP-027. Artefak package diagram dan SAD telah diperbarui untuk mencakup komponen client yang baru.
