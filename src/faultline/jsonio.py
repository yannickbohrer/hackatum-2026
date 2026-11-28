"""Canonical JSON: sorted keys, fixed separators, trailing newline. Same data → same bytes."""

import hashlib
import json
from pathlib import Path


def dumps(obj) -> str:
    return json.dumps(obj, sort_keys=True, indent=1, ensure_ascii=False) + "\n"


def write(path: Path, obj) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = dumps(obj).encode()
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
