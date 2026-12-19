#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/env.sh"
exec bash scripts/run_api.sh offline
