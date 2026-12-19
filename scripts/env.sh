#!/usr/bin/env bash
G1_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$G1_ROOT" || return 1
[[ -x .venv/bin/python && -f runtime/tokens.env ]] || { echo "Run bash scripts/setup.sh first" >&2; return 1; }
source runtime/tokens.env
if [[ -f .env ]]; then set -a; source .env; set +a; fi
export G1_ROOT G1_PORT="${G1_PORT:-8765}"
export G1_MODE="${G1_MODE:-mock}"
export PYTHONNOUSERSITE=1
unset PYTHONPATH PYTHONHOME
# Keep project-local requests on loopback; preserve outbound proxy configuration.
for g1_proxy_host in 127.0.0.1 localhost ::1; do
  case ",${no_proxy:-},${NO_PROXY:-}," in
    *",$g1_proxy_host,"*) ;;
    *) no_proxy="${no_proxy:+$no_proxy,}$g1_proxy_host";;
  esac
done
if [[ -n ${NO_PROXY:-} && ${NO_PROXY:-} != "${no_proxy:-}" ]]; then
  no_proxy="${no_proxy:+$no_proxy,}$NO_PROXY"
fi
export no_proxy="${no_proxy:-${NO_PROXY:-}}"
export NO_PROXY="$no_proxy"
unset g1_proxy_host
