import os
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[1]
STATE = Path(os.getenv("G1_STATE", ROOT / "runtime")).resolve()
MODE = os.getenv("G1_MODE", "mock")
if MODE not in {"mock", "offline"}:
    raise RuntimeError("REAL_LOCKED: 待核实设备权限和调度协议")
os.umask(0o077)
STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
CATALOG = json.loads((ROOT / "config/catalog.json").read_text())
