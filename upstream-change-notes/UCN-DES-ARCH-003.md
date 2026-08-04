# Upstream Change Note: UCN-DES-ARCH-003

**Source Phase:** DES  
**Target Phase:** ARCH  
**Affected Artifact IDs:** COMP-008, IC-API-001, Supabase Auth boundary, UC-020, FR-ACC-001/002/006  
**Severity:** Major  
**Status:** Resolved

## Problem

UC-020 menyatakan mekanisme teknis undangan ditentukan pada fase architecture. Architecture menetapkan Supabase Auth dan `COMP-008`, tetapi tidak mendefinisikan contract/boundary invitation: kanal, token lifecycle, siapa yang membuat account, batas masa berlaku, dan perilaku resend/revoke. Class/API design tidak dapat menetapkan boundary ini tanpa menggantikan keputusan architecture.

## Evidence

- `docs/requirements/2_use_cases/UC-020_kelola-akses-pengguna.md`, langkah 3: mekanisme teknis undangan ditentukan pada fase architecture.
- `docs/architecture/03_component/component-diagram_core-service.md`: COMP-008 mencakup invites tetapi tanpa interface atau lifecycle contract.
- `docs/architecture/05_contracts/interface-contract_client-core-service.md`: tidak memuat invitation endpoint/contract.

## Required Change

Tambahkan invitation contract pada architecture yang mencakup kanal, single-use token atau alternatifnya, expiry, resend/revoke behavior, owner authorization, guest-limit enforcement, dan trace ke Supabase Auth/penyedia email bila dipakai.

## Downstream Impact

Class Diagram, LLD, API design, UI/UX spec, dan TDS untuk Access Administration tidak dapat dinyatakan implementation-ready hingga contract tersedia.

## Acceptance Criteria

- [x] Architecture memilih mekanisme invitation dan trust boundary-nya.
- [x] Contract mendefinisikan lifecycle invitation, authorization, error, dan idempotency.
- [x] Trace ke UC-020 dan FR-ACC-001/002/006 tersedia.

## Resolution Evidence

Telah memperbarui `docs/architecture/05_contracts/interface-contract_client-core-service.md` untuk memasukkan bagian *Invitation Contract (UC-020)* yang merinci endpoint, aturan rate limit, token lifecycle, role authorization, limit 4 guest, dan HTTP error handling (termasuk trace ke UC-020 dan FR-ACC-*). Kontrak telah secara eksplisit memutuskan bahwa Core Service memanggil Supabase Admin API untuk pengelolaan email, `/accept` membutuhkan Guest JWT (tidak anonymous), serta menambahkan skema minimal Request/Response API.
