# Client Flutter

Aplikasi Flutter Cortex Research untuk Android yang dirilis sebagai signed APK.

## Tanggung jawab

- Presentasi layar Today, Explore, Library, Reader, Format Studio, notifikasi, dan Settings pada `lib/features/`.
- Adapter Core API dan transport HTTP pada `lib/core/api/` yang mengikuti kontrak `contracts/openapi/core-v1.yaml`.
- Sesi Supabase Auth serta cache laporan privat terenkripsi AES-256-GCM per akun.

## Perintah

- `make client-test` dan `make client-lint` untuk test, analyzer, dan format.
- `make client-web-transport-check` untuk memastikan transport tetap terkompilasi pada target web.
- `make client-apk-release` dan `make client-apk-verify` untuk build serta verifikasi APK rilis.

Klien tidak menulis ke database secara langsung; seluruh perubahan data melewati endpoint Core Service.
