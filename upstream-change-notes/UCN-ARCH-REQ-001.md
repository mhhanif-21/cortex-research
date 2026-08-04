# Upstream Change Note: UCN-ARCH-REQ-001

**Source Phase:** ARCH  
**Target Phase:** REQ  
**Affected Artifact IDs:** NFR-REL, SR-DATA-003, SR-ENV-001, RTM rows for backup/recovery  
**Severity:** Major  
**Status:** Rejected

## Problem

Arsitektur menetapkan backup terenkripsi mingguan untuk database inti, restore test kuartalan,
dan retensi/penghapusan backup yang terukur. Requirement v5.5 belum menetapkan kebutuhan backup,
RPO, retensi backup, atau acceptance criteria pemulihan.

## Evidence

- `docs/requirements/4_non_functional/nfr_reliability.md`: NFR-REL-001 sampai NFR-REL-007 tidak mendefinisikan backup atau recovery.
- `docs/requirements/5_system_and_domain/sr_data-storage.md`: SR-DATA-003 hanya menetapkan database cloud free-tier dan RLS.
- Jawaban klarifikasi arsitektur FQ4: backup core data mingguan wajib; FQ5: tidak ada SLA/RTO formal.

## Required Change

Tambahkan requirement yang menetapkan minimal backup mingguan terenkripsi untuk data inti,
target RPO yang diterima, prosedur restore, retensi backup, dan acceptance test restore.
Jangan menambahkan availability SLA atau RTO formal bila memang tidak diperlukan untuk portofolio.

## Downstream Impact

Tanpa keputusan upstream, backup menjadi asumsi arsitektur dan tidak dapat diverifikasi sebagai
kebutuhan. SAD tetap berstatus Proposed/Conditional dan tidak boleh dipromosikan menjadi Final.

## Acceptance Criteria

- [x] Keputusan eksplisit tidak menambahkan requirement backup; accepted risk `RISK-001` dicatat.
- [x] Status Rejected dan resolution evidence mencatat keputusan pemilik.
- [x] RTM/notes tidak memetakan requirement backup baru.

## Resolution Evidence

Pemilik menolak penambahan requirement backup eksternal. Keputusan ini diterima sebagai
`RISK-001` pada requirements baseline: kehilangan data akibat tidak adanya backup eksternal
merupakan accepted risk untuk target biaya Rp0 selama 12 bulan pertama. Tidak ada requirement
backup, RPO, retensi backup, atau restore test yang ditambahkan. Risiko dan keputusan dicatat di
`docs/requirements/notes_for_next_phase.md` dan `docs/requirements/0_meta/constraints-assumptions.md`.
Arsitektur accepted risk pada `06_data/data-architecture.md` dan `ADR-013` tetap menjadi evidence.
