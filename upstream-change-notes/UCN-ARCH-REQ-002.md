# Upstream Change Note: UCN-ARCH-REQ-002

**Source Phase:** ARCH  
**Target Phase:** REQ  
**Affected Artifact IDs:** BR-005, CON-001, CON-002, RTM rows for cost constraint  
**Severity:** Major  
**Status:** Resolved

## Problem

Requirement v5.5 menyatakan biaya operasional wajib Rp0 per bulan, sedangkan keputusan
klarifikasi arsitektur FQ11 menetapkan batas maksimum Rp70.000 per bulan dan tetap
mengutamakan free-tier. Dua kebijakan ini tidak ekuivalen.

## Evidence

- `docs/requirements/6_srs_and_traceability/rtm.md`: BR-005, CON-001, dan CON-002 menyatakan biaya nol rupiah.
- Jawaban klarifikasi arsitektur FQ11: batas biaya maksimum Rp70.000/bulan; free-tier dipakai semaksimal mungkin.
- Cost gate arsitektur memperhitungkan Cloud Run, Cloud Scheduler, storage backup, dan provider API yang dapat berubah tarif/kuotanya.

## Required Change

Pilih dan formalkan satu kebijakan: (A) tetap Rp0 sehingga semua layanan berbayar harus dimatikan,
atau (B) ubah menjadi hard cap Rp70.000/bulan dengan guardrail penghentian/pembatasan penggunaan.
Jika memilih B, revisi BR-005, CON-001, dan CON-002 secara konsisten.

## Downstream Impact

Tanpa resolusi, klaim biaya pada Architecture/Portfolio tidak boleh disebut memenuhi requirement
Rp0. Deployment dan observability hanya boleh menjamin guardrail, bukan biaya absolut.

## Acceptance Criteria

- [x] Satu batas biaya resmi Rp0 tercantum konsisten pada BR/CON terkait untuk baseline 12 bulan.
- [x] Requirement menetapkan free-tier only, fail-closed/degrade, dan larangan biaya otomatis.
- [x] RTM memperbarui Architecture Ref dan status requirement setelah resolusi.

## Resolution Evidence

Requirements baseline v5.6 mempertahankan BR-005/CON-001/CON-002 sebagai target Rp0 per bulan
selama 12 bulan pertama (2026-08-03 sampai sebelum 2027-08-03). Baseline hanya boleh memakai
free-tier: tidak boleh ada paid plan, backup berbayar, paid LLM tier, paid storage, atau Cloud
Scheduler job berbayar. Jika free-tier habis atau policy provider berubah, fitur harus berhenti
atau degrade dan tidak boleh menghasilkan biaya otomatis. Policy wajib ditinjau sebelum
2027-08-03. Lihat `tech-stack.md`, `deployment-diagram.md`, dan `ADR-013`.
