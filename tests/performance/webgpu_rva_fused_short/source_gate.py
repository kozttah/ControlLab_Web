"""Fail-closed pin of new source + exact reversible A2/ancestral source."""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
A2 = ROOT / "tests/performance/webgpu_rva_actor_quality"
A1_COMMIT = "658951b1a647393f6e5371a09d0962200a76ac57"
A1_PIN = "7c5ffa49fbfdbf1b3f641289755d7f51e52aa24851a08460065d2d975798b69c"
A2_PIN = "47bc722233866ba93b8025308a2f900b3357957f367cf5c0e2c743029785480b"


def sha(b):
    return hashlib.sha256(b).hexdigest()


def need(ok, label):
    if not ok:
        raise ValueError(label)


def load_a2():
    spec = importlib.util.spec_from_file_location("_fused_a2_source", A2 / "source_gate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def reverse(raw, row):
    need(sha(raw) == row["revisedSHA"], "exact_fused_revised")
    for e in reversed(row["edits"]):
        i, n = e["start"], e["newLength"]
        need(
            type(i) is int
            and type(n) is int
            and 0 <= i <= len(raw) - n
            and n >= 0
            and sha(raw[i : i + n]) == e["newSHA"],
            "fused_delta_span",
        )
        raw = raw[:i] + base64.b64decode(e["oldBase64"], validate=True) + raw[i + n :]
    need(sha(raw) == row["oldSHA"], "exact_fused_old")
    return raw


def verify(*, environment=True):
    old = load_a2()
    p = HERE / "SOURCE_SHA256.txt"
    rows = old.manifest(p)
    pin = sha(p.read_bytes())
    if environment:
        need(
            pin == os.environ["RVA_FUSED_SOURCE_MANIFEST"]
            and old.git(ROOT, "rev-parse", "HEAD") == os.environ["CANDIDATE_SHA"]
            and old.git(ROOT, "rev-parse", "HEAD^{tree}") == os.environ["CANDIDATE_TREE"]
            and old.git(ROOT, "status", "--porcelain", "--untracked-files=no") == "",
            "fused_source",
        )
    if environment:
        old_manifest = subprocess.check_output(
            ["git", "show", A1_COMMIT + ":" + str((HERE / "SOURCE_SHA256.txt").relative_to(ROOT))],
            cwd=ROOT,
        )
        need(sha(old_manifest) == A1_PIN, "rva09_a1_historical_pin")
    for name, digest in rows.items():
        q = ROOT / name
        need(q.is_file() and not q.is_symlink() and sha(q.read_bytes()) == digest, "fused_manifest")
    mf = A2 / "SOURCE_SHA256.txt"
    need(sha(mf.read_bytes()) == A2_PIN, "a2_manifest_pin")
    historical = old.manifest(mf)
    d = json.loads((HERE / "SEAM_DELTA.json").read_text())
    need(
        set(d) == {"schema", "files", "setup_files", "session_bundle_sha256"}
        and d["schema"] == "fused-reverse/2",
        "fused_sidecar",
    )
    changes = {r["path"]: r for r in d["files"]}
    need(
        set(changes)
        == {
            "web/worker/optimal_webgpu_actor_r.ts",
            "web/worker/optimal_webgpu_rva_r80_session.ts",
            "tests/unit/f7/webgpu_actor_r_session.test.ts",
            "tests/unit/f7/webgpu_actor_r80_session.test.ts",
        },
        "fused_reverse_roster",
    )
    setup = {r["path"]: r for r in d["setup_files"]}
    need(
        set(setup)
        == {
            "web/worker/optimal_webgpu_rvi_selective_train.ts",
            "web/worker/optimal_webgpu_rvi_selective_train_session.ts",
            "web/worker/optimal_webgpu_rvi_physical_session.ts",
            "tests/unit/f7/webgpu_rvi_physical_session.test.ts",
            "tests/unit/f7/webgpu_actor_r_session.test.ts",
            "tests/unit/f7/webgpu_actor_r80_session.test.ts",
            "tests/unit/f7/webgpu_actor_r_fused.test.ts",
        },
        "setup_reverse_roster",
    )
    setup_restored = {}
    for n, e in setup.items():
        raw = reverse((ROOT / n).read_bytes(), e)
        if environment:
            need(
                raw
                == subprocess.check_output(["git", "cat-file", "blob", old.blob(raw)], cwd=ROOT),
                "setup_ancestor_blob",
            )
        setup_restored[n] = raw
    restored = {}
    for n, e in changes.items():
        raw = reverse(setup_restored.get(n, (ROOT / n).read_bytes()), e)
        need(historical[n] == sha(raw), "fused_a2_row")
        if environment:
            need(
                raw
                == subprocess.check_output(["git", "cat-file", "blob", old.blob(raw)], cwd=ROOT),
                "fused_ancestor_blob",
            )
        restored[n] = raw
    with tempfile.TemporaryDirectory(prefix="fused-a2-proof-") as t:
        tmp = Path(t)
        q = tmp / A2.relative_to(ROOT) / "SOURCE_SHA256.txt"
        q.parent.mkdir(parents=True)
        q.write_bytes(mf.read_bytes())
        for name, digest in historical.items():
            need(name in rows, "fused_ancestor_omission")
            b = restored.get(name, setup_restored.get(name, (ROOT / name).read_bytes()))
            need(sha(b) == digest, "a2_exact")
            q = tmp / name
            q.parent.mkdir(parents=True, exist_ok=True)
            q.write_bytes(b)
        v = old.verify(tmp, environment=False)
    need(v["manifest"] == A2_PIN, "a2_nested_verified")
    # Prior ancestral source checks still refer to historical A3/R2 hashes.
    return {
        **v,
        "source": dict(
            commit=os.environ.get("CANDIDATE_SHA"),
            tree=os.environ.get("CANDIDATE_TREE"),
            source_manifest=pin,
        ),
        "manifest": pin,
        "paths": len(rows),
        "fused_reverse": {k: sha(v) for k, v in restored.items()},
        "setup_reverse": {k: sha(v) for k, v in setup_restored.items()},
        "reverse": {
            **{k: sha(v) for k, v in setup_restored.items()},
            **{k: sha(v) for k, v in restored.items()},
            **v["reverse"],
        },
        "bundle": d["session_bundle_sha256"],
    }
