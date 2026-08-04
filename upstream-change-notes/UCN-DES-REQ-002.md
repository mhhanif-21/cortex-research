# Upstream Change Note: UCN-DES-REQ-002

**Source Phase:** DES  
**Target Phase:** REQ  
**Affected Artifact IDs:** BIZ-017, FR-TRN-003, SR-API-006  
**Severity:** Major  
**Status:** Resolved

## Problem

Jawaban QLLD-005 memilih mengulang batch LLM translation pada hari yang sama bila sebagian hasil invalid. Ini bertentangan dengan BIZ-017/FR-TRN-003 yang membatasi fallback menjadi satu batch per hari.

## Required Change

Pilih satu batch fallback/hari dengan aturan partial result, atau ubah requirement dengan batas retry dan cost guardrail baru.

## Downstream Impact

LLD Translation tidak dapat ditulis compliant sampai kebijakan ini jelas.

## Acceptance Criteria

- [ ] Policy retry konsisten dengan batas per hari.
- [ ] Partial/invalid output memiliki acceptance criterion.

## Resolution Evidence

Pemilik menerima rekomendasi QLLD-009 pada 2026-08-03: BIZ-017 tetap berlaku, satu batch fallback/hari; hasil valid dipersist per item dan item invalid diberi status `translation_unavailable`.
