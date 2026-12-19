#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/env.sh"
[[ -f runtime/api.pid ]] || exit 0
pid=$(cat runtime/api.pid)
[[ "$pid" =~ ^[1-9][0-9]*$ && -r /proc/$pid/cmdline ]] || exit 0
[[ "$(readlink /proc/$pid/cwd)" == "$G1_ROOT" ]] || exit 1
tr '\0' ' ' < "/proc/$pid/cmdline" | grep -Fq 'uvicorn src.api.main:app' || exit 1
kill -TERM "$pid"
