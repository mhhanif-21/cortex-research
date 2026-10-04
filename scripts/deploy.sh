#!/usr/bin/env bash
# Purpose: build, push, and release Core and Worker images to Azure Container Apps.
# Registry authentication exchanges an ACR refresh token through Docker login and
# never prints secret values. The image tag is the immutable git commit short SHA.

set -euo pipefail

ACR_NAME="${ACR_NAME:-cortexresearchprodrgacrithrpgh}"
ACR_SERVER="${ACR_SERVER:-${ACR_NAME}.azurecr.io}"
RESOURCE_GROUP="${RESOURCE_GROUP:-cortex-research-prod-rg}"
CORE_APP="${CORE_APP:-cortex-core}"
WORKER_JOB="${WORKER_JOB:-cortex-worker}"
MIGRATE_JOB="${MIGRATE_JOB:-cortex-migrate}"
CORE_REPOSITORY="core-service"
WORKER_REPOSITORY="compute-worker"
HEALTH_PATH="${HEALTH_PATH:-/health}"

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

GIT_SHA="$(git rev-parse --short HEAD)"
TAG="${TAG:-commit-${GIT_SHA}}"

log() {
    printf '[deploy] %s\n' "$*"
}

fail() {
    printf '[deploy] %s\n' "$*" >&2
    exit 1
}

require_azure_login() {
    az account show --query id -o tsv >/dev/null 2>&1 \
        || fail "Belum login Azure. Jalankan 'az login' terlebih dahulu."
}

registry_login() {
    local token
    token="$(az acr login -n "$ACR_NAME" --expose-token --query accessToken -o tsv 2>/dev/null)"
    [ -n "$token" ] || fail "Gagal memperoleh token ACR untuk $ACR_NAME."
    printf '%s' "$token" | docker login "$ACR_SERVER" \
        -u 00000000-0000-0000-0000-000000000000 --password-stdin >/dev/null
    log "Terautentikasi ke $ACR_SERVER"
}

build_and_push() {
    local repository="$1" dockerfile="$2" target="$3"
    local image="${ACR_SERVER}/${repository}:${TAG}"
    local build_args=(--build-arg "VCS_REF=${GIT_SHA}" -t "$image" -f "$dockerfile")
    if [ -n "$target" ]; then
        build_args+=(--target "$target")
    fi
    log "Membangun ${repository} (${TAG})"
    docker build "${build_args[@]}" .
    log "Mendorong ${image}"
    docker push "$image" >/dev/null
}

build_core_image() {
    build_and_push "$CORE_REPOSITORY" "core-service/Dockerfile" "runtime"
}

build_worker_image() {
    build_and_push "$WORKER_REPOSITORY" "compute-worker/Dockerfile" "runtime"
}

release_core() {
    log "Memperbarui Container App ${CORE_APP}"
    az containerapp update -n "$CORE_APP" -g "$RESOURCE_GROUP" \
        --image "${ACR_SERVER}/${CORE_REPOSITORY}:${TAG}" -o none
}

release_worker() {
    log "Memperbarui Job ${WORKER_JOB}"
    az containerapp job update -n "$WORKER_JOB" -g "$RESOURCE_GROUP" \
        --image "${ACR_SERVER}/${WORKER_REPOSITORY}:${TAG}" -o none
}

run_migration() {
    local execution status attempt
    log "Menjalankan migrasi database pada ${MIGRATE_JOB}"
    az containerapp job update -n "$MIGRATE_JOB" -g "$RESOURCE_GROUP" \
        --image "${ACR_SERVER}/${CORE_REPOSITORY}:${TAG}" -o none
    execution="$(az containerapp job start -n "$MIGRATE_JOB" -g "$RESOURCE_GROUP" \
        --query name -o tsv)"
    for attempt in $(seq 1 60); do
        status="$(az containerapp job execution list -n "$MIGRATE_JOB" -g "$RESOURCE_GROUP" \
            --query 'sort_by(@,&properties.startTime)[-1].properties.status' -o tsv)"
        case "$status" in
            Succeeded) log "Migrasi sukses (${execution})"; return 0 ;;
            Failed|Canceled|Degraded) fail "Migrasi gagal (${execution}: ${status})" ;;
        esac
        sleep 10
    done
    fail "Migrasi melewati batas waktu (${execution})"
}

core_url() {
    az containerapp show -n "$CORE_APP" -g "$RESOURCE_GROUP" \
        --query 'properties.configuration.ingress.fqdn' -o tsv
}

smoke() {
    local url code
    url="https://$(core_url)${HEALTH_PATH}"
    local attempt
    for attempt in $(seq 1 18); do
        code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$url" || true)"
        if [ "$code" = "200" ]; then
            log "Smoke OK: $url"
            return 0
        fi
        sleep 10
    done
    fail "Smoke gagal pada $url"
}

rollback_core() {
    local previous
    previous="$(az containerapp revision list -n "$CORE_APP" -g "$RESOURCE_GROUP" \
        --query 'sort_by(@, &properties.createdTime)[-2].properties.template.containers[0].image' \
        -o tsv)"
    [ -n "$previous" ] || fail "Tidak ada revisi sebelumnya untuk rollback."
    log "Rollback ${CORE_APP} ke ${previous}"
    az containerapp update -n "$CORE_APP" -g "$RESOURCE_GROUP" --image "$previous" -o none
}

status() {
    printf 'core  : %s\n' "$(az containerapp show -n "$CORE_APP" -g "$RESOURCE_GROUP" \
        --query 'properties.template.containers[0].image' -o tsv)"
    printf 'worker: %s\n' "$(az containerapp job show -n "$WORKER_JOB" -g "$RESOURCE_GROUP" \
        --query 'properties.template.containers[0].image' -o tsv)"
}

usage() {
    cat <<'EOF'
Usage: scripts/deploy.sh <command>

Commands:
  core      Build the Core image, run migration, release Core, smoke check.
  worker    Build and release the Worker image.
  migrate   Build the Core image and run the database migration job.
  all       Release Core and Worker with a migration and smoke check.
  smoke     Poll the Core health endpoint until it returns HTTP 200.
  rollback  Re-apply the previous Core revision image and smoke check.
  status    Print the currently deployed Core and Worker images.
EOF
}

main() {
    require_azure_login
    case "${1:-}" in
        core) registry_login; build_core_image; run_migration; release_core; smoke ;;
        worker) registry_login; build_worker_image; release_worker ;;
        migrate) registry_login; build_core_image; run_migration ;;
        all)
            registry_login
            build_core_image
            build_worker_image
            run_migration
            release_core
            release_worker
            smoke
            ;;
        smoke) smoke ;;
        rollback) rollback_core; smoke ;;
        status) status ;;
        *) usage; exit 1 ;;
    esac
}

main "$@"
