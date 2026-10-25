#!/usr/bin/env bash
# Meneruskan argumen ke runner database bersama tanpa evaluasi shell.
set -euo pipefail

exec bash "$(dirname "${BASH_SOURCE[0]}")/run_database_tests.sh" worker "$@"
