#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
mkdir -p runtime private logs
action=${1:-check}
if [[ "$action" == services ]]; then
  docker compose version >/dev/null
  mkdir -p runtime/searxng
  if [[ ! -e runtime/searxng/settings.yml ]]; then
    # Bind-mount only the config file. The container reads it under a private parent.
    printf "use_default_settings: true\nserver:\n  secret_key: '%s'\n  limiter: false\nsearch:\n  formats: [html, json]\n" "$(python3 -c 'import secrets;print(secrets.token_hex(32))')" > runtime/searxng/settings.yml
    chmod 644 runtime/searxng/settings.yml
  fi
  docker compose -p g1b -f deployment/services.yml up -d
  docker compose -p g1b -f deployment/services.yml exec -T ollama ollama pull qwen2.5:1.5b
  docker compose -p g1b -f deployment/services.yml exec -T ollama ollama run qwen2.5:1.5b '只回答0' >/dev/null
  export TEST_LLM_BASE=http://127.0.0.1:11435/v1 LLM_MODEL=qwen2.5:1.5b TEST_SEARCH_URL=http://127.0.0.1:18888
elif [[ "$action" != install && "$action" != check ]]; then
  echo "usage: bash scripts/prearrival.sh install|check|services" >&2; exit 2
fi
failed=0
stage() {
  if "$@"; then echo "[OK] $1 ${2:-}"
  else echo "[FAIL] $1 ${2:-}" >&2; failed=1; fi
}
if [[ "$action" == install ]]; then
  stage sudo apt-get update
  stage sudo apt-get install -y python3-venv espeak-ng libportaudio2 ffmpeg unzip curl git
  stage bash scripts/setup.sh speech
  stage bash scripts/setup.sh face
  stage bash scripts/setup_models.sh asr-small
  stage bash scripts/setup_models.sh face
fi
source scripts/env.sh
# Explicit human consent, test phrases and devices are set by the operator.
if [[ -f private/prearrival.env ]]; then set -a; source private/prearrival.env; set +a; fi
if [[ -z ${ASR_TEST_WAV:-} && -s private/command.wav && -s private/reference.txt ]]; then
  export ASR_TEST_WAV="$PWD/private/command.wav" ASR_REFERENCE="$(cat private/reference.txt)"
fi
if [[ -z ${FACE_TEST_DIR:-} && -f private/faces/enroll.jpg && -f private/faces/known.jpg && -f private/faces/unknown.jpg ]]; then
  export FACE_TEST_DIR="$PWD/private/faces"
fi
out=$(mktemp -d "logs/prearrival-$(date +%Y%m%d-%H%M%S)-XXXX")
for mode in mock offline real; do
  stage bash scripts/preflight.sh "$mode" --out "$out/$mode.json"
done
stage .venv/bin/python -m scripts.model_probe "$out/models.json"
echo "Reports: $PWD/$out"
exit "$failed"
