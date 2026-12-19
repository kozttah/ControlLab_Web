"""Fetch and verify wheels for the local test server, not for the published site."""

import hashlib
import json
import os
import urllib.request
from pathlib import Path

root = Path(os.getenv("PYODIDE", "node_modules/pyodide"))
lock = json.loads((root / "pyodide-lock.json").read_text())
if lock["info"]["version"] != "0.27.5":
    raise RuntimeError("Use pyodide@0.27.5")
for name in ("openblas", "numpy", "scipy"):
    info = lock["packages"][name]
    filename = info["file_name"]
    if Path(filename).name != filename:
        raise ValueError(filename)
    target = root / filename
    if not target.exists():
        url = "https://cdn.jsdelivr.net/pyodide/v0.27.5/full/" + filename
        with urllib.request.urlopen(url, timeout=120) as response:
            data = response.read()
    else:
        data = target.read_bytes()
    if hashlib.sha256(data).hexdigest() != info["sha256"]:
        raise ValueError(f"Checksum mismatch for {filename}")
    if not target.exists():
        target.write_bytes(data)
    print(name, "verified")
