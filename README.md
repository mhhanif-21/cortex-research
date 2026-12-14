# Cortex Research

Cortex Research adalah aplikasi riset pribadi untuk menemukan paper arXiv, memilih paper yang layak diteliti, menghasilkan laporan terstruktur berbasis LLM, lalu membaca dan menilai laporan tersebut melalui klien Android.

## Status

Proyek ini diarsipkan pada 2026-12-13 sebagai proyek pribadi yang telah selesai. Tidak ada pengembangan lanjutan yang direncanakan.

- Workload Azure Container Apps dimatikan: ingress `cortex-core` dilepas, seluruh revision dinonaktifkan, dan job `cortex-worker` dibatasi nol eksekusi.
- Azure Container Registry telah dihapus sehingga image harus dibangun ulang bila proyek dihidupkan kembali.
- Project Supabase (database PostgreSQL, Auth, dan Storage) dijeda setelah database dicadangkan.
- Rilis Android terakhir adalah build 17 (`0.1.0`) pada 2026-11-08.

## Arsitektur

| Komponen | Lokasi | Peran |
|---|---|---|
| Core Service | `core-service/` | API FastAPI v1, autentikasi Supabase, admission laporan, dan migrasi Alembic. |
| Compute Worker | `compute-worker/` | Job runner asinkron untuk discovery arXiv, ranking, ekstraksi HTML/PDF, dan generasi laporan. |
| Contracts | `contracts/` | Skema Pydantic bersama dan kontrak OpenAPI `contracts/openapi/core-v1.yaml`. |
| Persistence | `persistence/` | Logika antrean job dan penyimpanan bersama yang dipakai Core dan Worker. |
| Client | `client/` | Aplikasi Flutter untuk Android dengan cache laporan terenkripsi. |
| Infrastruktur | `infra/azure/` | Template Bicep untuk Container Apps, Key Vault, Log Analytics, dan budget. |
| Tooling | `scripts/` | Skrip CI, deployment, rilis APK, diagnostik, dan audit. |
| Test lintas modul | `tests/` | Test kontrak, E2E, evaluasi worker, dan tooling. |

Alur utama: klien memanggil Core Service, Core menyimpan perintah dan job ke PostgreSQL, lalu Worker mengklaim job melalui lease, memanggil Gemini API serta Azure Translator, dan menerbitkan laporan yang kemudian dibaca klien.

## Menjalankan secara lokal

Seluruh alur kerja memakai Docker dan Makefile.

1. Salin `.env.example` menjadi `.env` lalu isi kredensial Supabase dan provider LLM.
2. Jalankan `make up` untuk Supabase lokal beserta Core dan Worker, atau `make down` untuk menghentikannya.
3. Jalankan `make test` untuk seluruh suite, `make lint` untuk pemeriksaan kebersihan, dan `make check-line-limits` untuk batas ukuran file.
4. Jalankan `make client-test` dan `make client-lint` untuk klien Flutter.

## Menghidupkan kembali deployment

1. Provisioning ulang infrastruktur dari `infra/azure/main.bicep`, termasuk Container Registry baru.
2. Lanjutkan project Supabase dari dashboard Supabase atau pulihkan dari cadangan database.
3. Jalankan `make deploy ENV=production` untuk membangun image, menjalankan migrasi, dan men-deploy Core serta Worker.
4. Bangun APK dengan `make client-apk-release ENV=production RELEASE=<id> ANDROID_BUILD_NUMBER=<nomor berikutnya>` memakai keystore rilis yang sama.

## Keterbatasan yang diketahui

- Satu skenario pilot Custom Format Studio (format menengah untuk paper LoRA) masih ditolak gate mutu karena pengulangan, dan tinjauan efek tuning terakhir belum ditutup.
- Sumber paper hanya arXiv.
- Riwayat git awal memuat berkas `.env` lama; jangan publikasikan repositori ini tanpa membersihkan riwayat atau mencabut kunci tersebut.
