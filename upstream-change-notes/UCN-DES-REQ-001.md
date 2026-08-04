# Upstream Change Note: UCN-DES-REQ-001

**Source Phase:** DES  
**Target Phase:** REQ  
**Affected Artifact IDs:** UC-001, FR-TRG-003, FR-TRG-005, BIZ-014  
**Severity:** Major  
**Status:** Resolved

## Problem

Normal daily search may move a topic slot backwards by month when no current paper is found, but no bounded stopping condition is specified. UC-001 says only “batas mundur yang wajar”. Without one, a worker can query Arxiv indefinitely, conflicting with free-tier/cost constraints.

## Required Change

Set a requirement-owned maximum historical lookback for normal per-slot fallback search, including whether it is fixed or configurable and what result counts as a successful empty completion.

## Downstream Impact

`PaperCatalog` and daily-fetch LLD cannot define termination, query count, or cost bound until this is resolved.

## Acceptance Criteria

- [x] UC-001/FR-TRG-003 define a finite stop condition for normal backward search.
- [x] The condition distinguishes normal fallback from BIZ-014 historical search.
- [x] Empty completion behavior is specified.

## Resolution Evidence

Telah memperbarui `UC-001` langkah 3 dan 10, serta `FR-TRG-003` dengan batas eksplisit maksimum 24 jendela bulan. Jika tidak ditemukan kandidat setelah 24 bulan, hasilnya adalah empty-success, dibedakan secara tegas dari BIZ-014, dan kuota sisa dialihkan sesuai FR-TRG-005. Changelog juga telah diperbarui.
