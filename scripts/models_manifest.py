"""Record installed local model hashes; keep with deployment inventory."""
import hashlib
import json
from pathlib import Path
root=Path(__file__).resolve().parents[1]/"models"
def digest(path):
    h=hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda:source.read(1024*1024),b""):
            h.update(block)
    return h.hexdigest()
print(json.dumps({str(p.relative_to(root)):digest(p) for p in sorted(root.rglob("*")) if p.is_file() and not p.name.startswith(".")},indent=2))
