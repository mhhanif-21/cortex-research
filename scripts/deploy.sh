#!/usr/bin/env bash
# Tujuan: meneruskan perintah release ke orkestrator Python dengan environment eksplisit.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

if [ "$#" -eq 0 ]; then
    exec python3 scripts/tools/release_cli.py --help
fi

COMMAND="$1"
shift
exec python3 scripts/tools/release_cli.py "$COMMAND" "$@"
