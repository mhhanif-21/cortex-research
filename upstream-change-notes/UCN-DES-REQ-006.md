# Upstream Change Note: UCN-DES-REQ-006

**Source Phase:** DES  
**Target Phase:** REQ  
**Affected Artifact IDs:** UC-004, BIZ-006, FR-GEN-001/003/014/019, NFR-REL-001/002/004  
**Severity:** Major  
**Status:** Resolved

## Problem

Blueprint `blueprint-generate-laporan-paper-v2.md` menetapkan workflow agentic multi-tahap:
ekstraksi/rencana, pencarian pembanding, penulisan Markdown, checklist/revisi, lalu generasi
signal JSON. Ini berarti laporan Markdown dan signal JSON dihasilkan oleh panggilan LLM yang
terpisah. Sementara itu, UC-004 langkah 4 dan BIZ-006 saat ini menyatakan laporan Markdown dan
signal JSON disusun dalam satu permintaan.

## Required Change

Requirement owner harus memilih dan memformalkan salah satu kontrak berikut:

1. Mengubah UC-004/BIZ-006 agar satu *workflow request* boleh terdiri dari beberapa LLM call
   yang tetap menghasilkan satu outcome atomik (Markdown + signal JSON), atau
2. Menolak pemisahan blueprint dan mempertahankan satu LLM call yang menghasilkan keduanya.

Desain AID-001 menggunakan opsi (1) sebagai target karena itulah blueprint yang diberikan user.

## Downstream Impact

Berpengaruh pada AID-001 agent graph, AID-002 state/checkpoint, AID-003 tool/model-call contract,
AID-004 structured schemas, AID-007 quality gate, AID-011 lineage, AID-016 AI test design,
IC-LLM-001, UC-004 sequence, retry/quota accounting, dan NFR-FUNC-011.

## Acceptance Criteria

- [x] UC-004 dan BIZ-006 menyatakan batas unit satu permintaan secara tidak ambigu.
- [x] Jika multi-call diterima, seluruh call tetap berada dalam satu `report_run_id`, memiliki
      budget/retry/lineage, dan hasil Markdown + signal dipersist secara atomik.
- [x] Jumlah call per tahap, failure semantics, dan biaya maksimum dapat diuji.
- [x] IC-LLM-001, RTM, sequence diagram, dan TDS konsisten dengan keputusan tersebut.

## User-provided Design Evidence

`blueprint-generate-laporan-paper-v2.md` revisi 2, diberikan pada 2026-08-04, ditetapkan sebagai
source of truth desain selama tidak bertentangan dengan requirement/architecture.

## Design-owner direction

Pada 2026-08-04 user menerima opsi (1): workflow multi-call diperlakukan sebagai satu
`report_run` dengan outcome Markdown + signal JSON yang dipersist secara atomik.

## Resolution Evidence - 2026-08-06

IC-LLM-001 v1.1 sekarang membedakan logical `report_run` multi-call dari provider call per node.
RTM memiliki resolution overlay. Sequence diagram memodelkan Markdown dan signal sebagai tahap
terpisah dengan atomic persist. TDS-001 memiliki skenario budget, retry, invalid-output, dan
atomicity untuk kontrak tersebut. AID-004 dan AID-005 menjadi construction-ready.
