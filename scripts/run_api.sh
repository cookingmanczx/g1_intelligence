#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/env.sh"
export G1_MODE="${1:-$G1_MODE}"
case "$G1_MODE" in mock|offline) ;; *) echo REAL_LOCKED >&2; exit 2;; esac
exec 9>runtime/api.lock
flock -n 9 || { echo "API already running" >&2; exit 1; }
echo $$ > runtime/api.pid
exec .venv/bin/python -m uvicorn src.api.main:app --host 127.0.0.1 --port "$G1_PORT" --workers 1 --no-access-log
