"""Exact R80 source/ancestor verification, retaining accepted manifests."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
COMPOSE = ROOT / "tests/performance/webgpu_rva_actor_compose"
A3_MANIFEST = "8c72d456de9950df02b7652278ae19140349d05b65b5f075c309d6b9041de198"
A3_SIDE = "c8aca47c7299fbf11269da3184081e587e6a79254ca3f789008ca53df3a43627"


def need(ok, label):
    if not ok:
        raise ValueError(label)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def blob(b):
    return hashlib.sha1(f"blob {len(b)}\0".encode() + b).hexdigest()


def git(root, *args):
    return subprocess.check_output(["git", *args], cwd=root).strip().decode("ascii")


def manifest(path):
    result = {}
    for line in path.read_text().splitlines():
        digest, n = line.split("  ", 1)
        p = Path(n)
        need(
            re.fullmatch("[0-9a-f]{64}", digest)
            and n not in result
            and p.as_posix() == n
            and not p.is_absolute()
            and ".." not in p.parts,
            "manifest_row",
        )
        result[n] = digest
    return result


def reverse_exact(current, entry):
    need(
        set(entry) == {"old_sha256", "old_blob", "new_sha256", "new_blob", "blocks"}, "delta_schema"
    )
    need((sha(current), blob(current)) == (entry["new_sha256"], entry["new_blob"]), "new_pin")
    out = bytearray()
    pos = 0
    for part in entry["blocks"]:
        need(set(part) == {"offset", "new", "old"}, "block_schema")
        i = part["offset"]
        a = base64.b64decode(part["new"], validate=True)
        b = base64.b64decode(part["old"], validate=True)
        need(
            type(i) is int
            and pos <= i <= len(current)
            and current[i : i + len(a)] == a
            and i + len(a) <= len(current)
            and a != b,
            "exact_delta_span",
        )
        out.extend(current[pos:i])
        out.extend(b)
        pos = i + len(a)
    out.extend(current[pos:])
    out = bytes(out)
    need((sha(out), blob(out)) == (entry["old_sha256"], entry["old_blob"]), "old_pin")
    return out


def verify(root=ROOT, *, environment=True):
    h = root / "tests/performance/webgpu_rva_actor_quality"
    mf = h / "SOURCE_SHA256.txt"
    rows = manifest(mf)
    pin = sha(mf.read_bytes())
    if environment:
        need(
            pin == os.environ["RVA_R80_SOURCE_MANIFEST"]
            and git(root, "rev-parse", "HEAD") == os.environ["CANDIDATE_SHA"]
            and git(root, "rev-parse", "HEAD^{tree}") == os.environ["CANDIDATE_TREE"]
            and git(root, "status", "--porcelain", "--untracked-files=no") == "",
            "exact_source",
        )
    for path, d in rows.items():
        p = root / path
        need(p.is_file() and not p.is_symlink() and sha(p.read_bytes()) == d, "manifest_path")
    comp = root / "tests/performance/webgpu_rva_actor_compose"
    oldm = comp / "SOURCE_SHA256.txt"
    olds = comp / "SEAM_DELTA.json"
    need(
        sha(oldm.read_bytes()) == A3_MANIFEST and sha(olds.read_bytes()) == A3_SIDE,
        "historic_a3_pins",
    )
    new = json.loads((h / "SEAM_DELTA.json").read_bytes())
    need(
        set(new) == {"schema", "files", "session_bundle_sha256"}
        and new["schema"] == "r80-reverse/1",
        "reverse_schema",
    )
    need(
        set(new["files"])
        == {
            "web/worker/optimal_webgpu_rva_actor_handoff.ts",
            "web/worker/optimal_webgpu_rvi_selective_train.ts",
            "tests/unit/f7/webgpu_rvi_physical_session.test.ts",
            "web/worker/optimal_webgpu_actor_r.ts",
            "web/worker/optimal_webgpu_rvi_selective_train_session.ts",
            "control_lab/core/optimal_webgpu_rva_compose_session.py",
            "control_lab/core/optimal_webgpu_rva_session.py",
            "tests/unit/f7/webgpu_actor_r_session.test.ts",
        },
        "exact_reverse_roster",
    )
    oldrows = manifest(oldm)
    reverse = {}
    for n, entry in new["files"].items():
        need(n in oldrows and n in rows and entry["old_sha256"] == oldrows[n], "a3_old_path")
        old = reverse_exact((root / n).read_bytes(), entry)
        if environment:
            need(
                old
                == subprocess.check_output(
                    ["git", "cat-file", "blob", entry["old_blob"]], cwd=root
                ),
                "historic_git_object",
            )
        reverse[n] = old
    for path, d in oldrows.items():
        need(
            path in rows and sha(reverse.get(path, (root / path).read_bytes())) == d,
            "a3_manifest_path",
        )
    a3 = json.loads(olds.read_bytes())
    ancestral = {}
    for n, entry in a3["files"].items():
        raw = reverse.get(n, (root / n).read_bytes())
        old = reverse_exact(raw, entry)
        if environment:
            need(
                old
                == subprocess.check_output(
                    ["git", "cat-file", "blob", entry["old_blob"]], cwd=root
                ),
                "ancestral_git_object",
            )
        ancestral[n] = sha(old)
    # Merge nested historical reverses with new paths only for prior historical
    # source checker; for B/F7 paths restored to A3, A3's reverse wins.
    ancestor = {**{k: sha(v) for k, v in reverse.items()}, **ancestral}
    return dict(
        source=dict(
            commit=os.environ.get("CANDIDATE_SHA"),
            tree=os.environ.get("CANDIDATE_TREE"),
            source_manifest=pin,
        ),
        paths=len(rows),
        a3_reverse={k: sha(v) for k, v in reverse.items()},
        reverse=ancestor,
        bundle=new["session_bundle_sha256"],
        manifest=pin,
    )
