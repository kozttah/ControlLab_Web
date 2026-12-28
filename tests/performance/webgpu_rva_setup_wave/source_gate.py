"""Exact setup source pin, reverse seven setup paths, four fusion paths, then A2/A3/R2."""

from __future__ import annotations
import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
A2 = "tests/performance/webgpu_rva_actor_quality"
A2_PIN = "47bc722233866ba93b8025308a2f900b3357957f367cf5c0e2c743029785480b"
SETUP_REVERSE = "4dd90069f334d58bba3da5dff7b3783ad64a546683d20771d5e979e3e6a8ce7b"
FUSION_REVERSE = "1a439e92846aca0c303bcb630728d960de663ace84890fd404bfa09f6c2d6652"
SETUP_PATHS = {
    "web/worker/optimal_webgpu_rvi_selective_train.ts",
    "web/worker/optimal_webgpu_rvi_selective_train_session.ts",
    "web/worker/optimal_webgpu_rvi_physical_session.ts",
    "tests/unit/f7/webgpu_rvi_physical_session.test.ts",
    "tests/unit/f7/webgpu_actor_r_session.test.ts",
    "tests/unit/f7/webgpu_actor_r80_session.test.ts",
    "tests/unit/f7/webgpu_actor_r_fused.test.ts",
}
FUSION_PATHS = {
    "web/worker/optimal_webgpu_actor_r.ts",
    "web/worker/optimal_webgpu_rva_r80_session.ts",
    "tests/unit/f7/webgpu_actor_r_session.test.ts",
    "tests/unit/f7/webgpu_actor_r80_session.test.ts",
}


def need(ok, label):
    if not ok:
        raise ValueError(label)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def blob(b):
    return hashlib.sha1(f"blob {len(b)}\0".encode() + b).hexdigest()


def manifest(p):
    out = {}
    for line in p.read_text().splitlines():
        h, n = line.split("  ", 1)
        q = Path(n)
        need(
            re.fullmatch("[0-9a-f]{64}", h)
            and n not in out
            and q.as_posix() == n
            and not q.is_absolute()
            and ".." not in q.parts,
            "manifest_row",
        )
        out[n] = h
    return out


def reverse(raw, row):
    need(
        set(row) == {"path", "oldSHA", "revisedSHA", "edits"} and sha(raw) == row["revisedSHA"],
        "reverse_current",
    )
    end = len(raw)
    for e in reversed(row["edits"]):
        i, n = e["start"], e["newLength"]
        need(
            type(i) is type(n) is int
            and 0 <= i <= end - n
            and n >= 0
            and sha(raw[i : i + n]) == e["newSHA"],
            "reverse_span",
        )
        raw = raw[:i] + base64.b64decode(e["oldBase64"], validate=True) + raw[i + n :]
        end = i
    need(sha(raw) == row["oldSHA"], "reverse_old")
    return raw


def verify(root=ROOT, *, environment=True):
    h = root / HERE.relative_to(ROOT)
    m = h / "SOURCE_SHA256.txt"
    pin = sha(m.read_bytes())
    rows = manifest(m)

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root).strip().decode("ascii")

    if environment:
        need(
            pin == os.environ["RVA_SETUP_SOURCE_MANIFEST"]
            and git("rev-parse", "HEAD") == os.environ["CANDIDATE_SHA"]
            and git("rev-parse", "HEAD^{tree}") == os.environ["CANDIDATE_TREE"]
            and git("status", "--porcelain", "--untracked-files=no") == "",
            "source_pin",
        )
    for n, d in rows.items():
        p = root / n
        need(
            p.is_file() and not p.is_symlink() and sha(p.read_bytes()) == d,
            "manifest_exact",
        )
    a2 = root / A2 / "SOURCE_SHA256.txt"
    need(sha(a2.read_bytes()) == A2_PIN and str(a2.relative_to(root)) in rows, "a2_pin")
    historical = manifest(a2)
    specs = []
    for name, want, paths in [
        ("SETUP_REVERSE.json", SETUP_REVERSE, SETUP_PATHS),
        ("FUSION_REVERSE.json", FUSION_REVERSE, FUSION_PATHS),
    ]:
        p = h / name
        need(
            sha(p.read_bytes()) == want and str(p.relative_to(root)) in rows,
            "sidecar_pin",
        )
        d = json.loads(p.read_text())
        records = d if isinstance(d, list) else d["files"]
        need(
            len(records) == len(paths) and {x["path"] for x in records} == paths,
            "reverse_roster",
        )
        specs.append(records)
    restored = {}
    evidence = []
    for records in specs:
        group = {}
        for e in records:
            n = e["path"]
            need(n in rows, "reverse_manifest_path")
            b = reverse(restored.get(n, (root / n).read_bytes()), e)
            restored[n] = b
            group[n] = sha(b)
            if environment:
                need(
                    b == subprocess.check_output(["git", "cat-file", "blob", blob(b)], cwd=root),
                    "historical_git_blob",
                )
        evidence.append(group)
    # Nested A2 verifier executes only on exact reconstructed historical bytes.
    spec = importlib.util.spec_from_file_location("_setup_a2_gate", root / A2 / "source_gate.py")
    need(spec and spec.loader, "a2_loader")
    old = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)
    with tempfile.TemporaryDirectory(prefix="setup-a2-") as tmp:
        t = Path(tmp)
        for n, want in {**historical, str(a2.relative_to(root)): A2_PIN}.items():
            need(n in rows, "a2_manifest_omission")
            b = restored.get(n, (root / n).read_bytes())
            need(sha(b) == want, "a2_exact")
            p = t / n
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b)
        v = old.verify(t, environment=False)
    need(v["manifest"] == A2_PIN, "nested_a2_verified")
    if environment:
        # A2 old proof already reconstructed A3 and original ancestors; check historical object hashes separately.
        for n in v["reverse"]:
            need(n in historical, "ancestral_roster")
    return {
        "source": {
            "commit": os.environ.get("CANDIDATE_SHA"),
            "tree": os.environ.get("CANDIDATE_TREE"),
            "source_manifest": pin,
        },
        "paths": len(rows),
        "setup_reverse": evidence[0],
        "fusion_reverse": evidence[1],
        "nested": v["reverse"],
    }
