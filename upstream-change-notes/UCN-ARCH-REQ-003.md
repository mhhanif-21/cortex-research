# Upstream Change Note: UCN-ARCH-REQ-003

**Source Phase:** ARCH  
**Target Phase:** REQ  
**Affected Artifact IDs:** NFR-REL-005, SR-API-003, ASM-004, RTM rows for LLM fallback  
**Severity:** Major  
**Status:** Resolved

## Problem

NFR-REL-005 dan SR-API-003 mewajibkan fallback LLM otomatis untuk kegagalan atau kuota provider
utama. Jawaban klarifikasi menetapkan Gemini sebagai provider laporan tanpa fallback, dengan
bounded retry; fallback tetap dipakai untuk ranking Groq/Cerebras dan translation.

## Evidence

- `docs/requirements/4_non_functional/nfr_reliability.md`: NFR-REL-005 mewajibkan fallback LLM umum.
- `docs/requirements/5_system_and_domain/sr_api-integration.md`: SR-API-003 mewajibkan provider LLM cadangan.
- Jawaban klarifikasi arsitektur Q40/Q113–Q139 dan keputusan follow-up: Gemini report tidak memiliki fallback; retry dibatasi.

## Required Change

Persempit NFR-REL-005/SR-API-003 agar menyatakan scope fallback per capability:
ranking memiliki Groq→Cerebras, translation memiliki Google→batch LLM, sedangkan report
Gemini hanya bounded retry dan gagal terkontrol tanpa provider pengganti. Atau sediakan fallback
report yang memenuhi kontrak output yang sama.

## Downstream Impact

Jika tidak diselesaikan, arsitektur report sengaja tidak memenuhi requirement fallback umum.
SAD harus menyatakan partial compliance dan risiko kehilangan kemampuan generate saat Gemini gagal.

## Acceptance Criteria

- [x] Requirement membedakan provider policy untuk report, ranking, dan translation.
- [x] Setiap capability memiliki acceptance criteria untuk retry/fallback/fail-closed.
- [x] RTM dan Interface Contracts mengacu pada requirement yang sudah disepakati.

## Resolution Evidence

Requirements baseline v5.6 telah mengikuti capability-specific policy: Gemini untuk report
generation dengan bounded retry tanpa fallback provider; Groq→Cerebras→rule-based untuk ranking;
Google Cloud Translation→satu batch LLM fallback per hari untuk translation. NFR-REL-005,
SR-API-002/003/006, FR-TRN-002/003, dan ASM-004 telah diperbarui. `ADR-008` dan interface
contracts architecture menjadi evidence; tidak ada fallback generik lintas capability.
