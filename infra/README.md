# Infrastruktur

Folder ini memuat template Bicep untuk deployment Azure Container Apps beserta test komposisinya.

- `azure/main.bicep`: titik masuk deployment yang menyusun modul foundation, environment, workload, dan budget.
- `azure/modules/`: modul Container Apps Environment, Key Vault dan identitas, workload Core serta job Worker, dan budget biaya.
- `azure/*.example.*`: contoh parameter; salinan `*.local.*` berisi nilai nyata dan tidak di-commit.
- `azure/tests/`: test komposisi workload yang dijalankan melalui `make test-infra`.

Deployment rutin memakai `make deploy ENV=production`. Migrasi skema database berada pada `core-service/alembic/`, bukan pada folder ini.
