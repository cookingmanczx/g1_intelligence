#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
python_bin=${G1_PYTHON:-python3}
"$python_bin" -c 'import sys; assert sys.version_info >= (3,10), "Python 3.10+ required"'
mkdir -p runtime
exec 8>runtime/setup.lock
flock 8
[[ -x .venv/bin/python ]] || "$python_bin" -m venv .venv
args=(--retries 4 --timeout 30)
if [[ -n ${WHEELHOUSE:-} ]]; then args+=(--no-index --find-links "$WHEELHOUSE"); fi
.venv/bin/python -m pip install "${args[@]}" -r requirements.txt
case "${1:-base}" in
  base) ;;
  speech|face) .venv/bin/python -m pip install "${args[@]}" -r "requirements-$1.txt";;
  *) echo 'usage: setup.sh [base|speech|face]' >&2; exit 2;;
esac
if [[ ! -e runtime/tokens.env ]]; then
  .venv/bin/python - <<'PY'
import secrets,os,tempfile
with tempfile.NamedTemporaryFile(mode="w",dir="runtime",delete=False) as f:
    for role in ("ADMIN","OPERATOR","VIEWER"):
        print("export G1_"+role+"_TOKEN="+secrets.token_hex(32),file=f)
os.replace(f.name,"runtime/tokens.env")
PY
fi
echo "Ready. bash scripts/run_mock.sh"
