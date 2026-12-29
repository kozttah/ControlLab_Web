"""Preserve exact D1 history; authorize only the two reversible F7 seams."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
D1 = "a435f4a5b94a921fab5cfab58b7aff4e1e23519c"
D1_TREE = "cfffa082c220221eea3aa79a0c176ada6801cbae"
D1_PIN = "3ba4d6fe1e9b3bafa1a8d6de5dc2245e0a5d565196a12bdf6e0a33162aa2436c"
A1_PIN = "3a01c4f860a0c99827bf3bafc813503adbaee35f2de11438ba1bfaa97688e962"
BASE = "6552f65484cf1f666ade457c6c86ff98838bfd62"
BASE_TREE = "65269494fb64666500419be27bcc29764b84c69a"
PARENT = HERE.parent / "diagnostic" / "SOURCE_SHA256.txt"
MF = HERE / "SOURCE_SHA256.txt"
ROLL = "web/worker/optimal_webgpu_actor_c_rollout.ts"
TERM = "web/worker/optimal_webgpu_actor_c_term.ts"
SEAMS = {ROLL, TERM}
EXTRA = {
    ".github/workflows/wg-rvc-component-d2.yml",
    "docs/architecture/FASE_13_WEBGPU_RVC_TANH_ADENDO.md",
    "docs/audits/FASE_13_WEBGPU_RVC_COMPONENT_D1_DIAGNOSTICO.md",
    "docs/audits/handoffs/WP-P13-WG-RVC05A-F7-C-TANH-SATURATION.md",
    "web/worker/optimal_webgpu_actor_c_tanh.ts",
    "tests/unit/f7/webgpu_actor_c_tanh.test.ts",
    str(PARENT.relative_to(ROOT)),
    *[
        str(HERE.relative_to(ROOT) / f)
        for f in (
            "WP_ROW.json",
            "derive.py",
            "derive_shaders.mjs",
            "PINS.json",
            "source_gate_d2.py",
            "browser.py",
            "check.py",
            "test_d2.py",
        )
    ],
}
IMPORT = b'import {ACTOR_C_TANH_WGSL} from "./optimal_webgpu_actor_c_tanh.ts";\n'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def need(ok, label):
    if not ok:
        raise ValueError(label)


def parse(p):
    rows = {}
    for line in p.read_text().splitlines():
        h, n = line.split(maxsplit=1)
        need(bool(re.fullmatch("[a-f0-9]{64}", h)) and n not in rows, "manifest_row")
        rows[n] = h
    return rows


def git_bytes(*args, root=ROOT):
    return subprocess.check_output(["git", *args], cwd=root)


def git(*args, root=ROOT):
    return git_bytes(*args, root=root).decode().strip()


def once(s, a, b):
    need(s.count(a) == 1, "reverse_seam")
    return s.replace(a, b)


def reverse(name, raw):
    restored = once(raw, IMPORT, b"")
    if name == ROLL:
        restored = once(
            restored,
            b'const head=replaceOnce(between(original,"  var raw=net[336u+k];","let target_u=teacher"),"y[k]=tanh(raw);","y[k]=actor_c_tanh(raw);");',
            b'const head=between(original,"  var raw=net[336u+k];","let target_u=teacher");',
        )
        return once(
            restored,
            b"${types}${finite}${ACTOR_C_TANH_WGSL}${flow}",
            b"${types}${finite}${flow}",
        )
    need(name == TERM, "reverse_seam")
    restored = once(
        restored, b"raw_y[k]=raw;y[k]=actor_c_tanh(raw);", b"raw_y[k]=raw;y[k]=tanh(raw);"
    )
    return once(
        restored,
        b'${helpers}${ACTOR_C_TANH_WGSL}${audit?auditBase:""}',
        b'${helpers}${audit?auditBase:""}',
    )


def check_state():
    previous = json.loads(git_bytes("show", BASE + ":PROJECT_STATE.json"))
    current = json.loads((ROOT / "PROJECT_STATE.json").read_text())
    row = json.loads((HERE / "WP_ROW.json").read_text())
    previous["work_packages"].append(row)
    need(current == previous, "state_append_only")
    records = {w["wp_id"]: w for w in current["work_packages"]}
    need(
        records["WP-P13-WG-RVC05-F9-C-COMPONENT-NATIVE"]["status"] == "PENDING"
        and row["status"] == "PENDING"
        and all(records[d]["status"] == "ACCEPTED_BY_F9" for d in row["dependencies"]),
        "dependencies",
    )


def verify(*, environment=True):
    old = parse(PARENT)
    rows = parse(MF)
    need(sha(PARENT.read_bytes()) == D1_PIN and len(old) == 310, "old_manifest_pin")
    need(set(rows) == set(old) | EXTRA, "source_roster")
    for name, h in rows.items():
        p = ROOT / name
        need(p.is_file() and not p.is_symlink() and sha(p.read_bytes()) == h, "source_hash")
        if name in old:
            if name in SEAMS:
                recovered = reverse(name, p.read_bytes())
                need(
                    sha(recovered) == old[name] and recovered == git_bytes("show", D1 + ":" + name),
                    "reverse_exact",
                )
            else:
                need(h == old[name], "old_pin")
    need(git("rev-parse", BASE + "^{tree}") == BASE_TREE, "ancestor_identity")
    need(git("rev-parse", D1 + "^{tree}") == D1_TREE, "ancestor_identity")
    # Evaluate original source gate from an exact historical detached checkout.
    # It independently verifies A1, D1 and all nested A5/history reversals.
    with tempfile.TemporaryDirectory(prefix="rvc-d2-history-") as tmp:
        p = Path(tmp) / "old"
        subprocess.run(
            ["git", "worktree", "add", "--detach", str(p), D1],
            cwd=ROOT,
            check=True,
            capture_output=True,
        )
        try:
            result = subprocess.check_output(
                [
                    sys.executable,
                    "-B",
                    "-c",
                    "import json; from source_gate_diag import verify; print(json.dumps(verify(environment=False)))",
                ],
                cwd=p / HERE.parent.relative_to(ROOT) / "diagnostic",
            )
        finally:
            subprocess.run(
                ["git", "worktree", "remove", "--force", str(p)],
                cwd=ROOT,
                check=True,
                capture_output=True,
            )
    prior = json.loads(result)
    need(
        prior["commit"] == D1
        and prior["tree"] == D1_TREE
        and prior["manifest"] == D1_PIN
        and prior["parent"] == A1_PIN
        and prior["paths"] == 310
        and prior["history"] == [18, 8, 10, 11, 7],
        "history_reversal",
    )
    check_state()
    changed = set(git("diff", "--name-only", BASE).splitlines())
    expected = (set(rows) - set(old)) - {
        str(PARENT.relative_to(ROOT)),
        "docs/audits/FASE_13_WEBGPU_RVC_COMPONENT_D1_DIAGNOSTICO.md",
    }
    need(
        changed == expected | SEAMS | {"PROJECT_STATE.json", str(MF.relative_to(ROOT))},
        "delta_paths",
    )
    head, tree = git("rev-parse", "HEAD"), git("rev-parse", "HEAD^{tree}")
    manifest = sha(MF.read_bytes())
    if environment:
        need(
            bool(re.fullmatch("[0-9a-f]{40}", os.environ["CANDIDATE_SHA"]))
            and bool(re.fullmatch("[0-9a-f]{40}", os.environ["CANDIDATE_TREE"]))
            and head == os.environ["CANDIDATE_SHA"]
            and tree == os.environ["CANDIDATE_TREE"]
            and manifest == os.environ["RVC_D2_SOURCE_MANIFEST"]
            and not git("status", "--porcelain", "--untracked-files=no"),
            "source_identity",
        )
        subprocess.run(["git", "merge-base", "--is-ancestor", BASE, head], cwd=ROOT, check=True)
    return dict(
        commit=head,
        tree=tree,
        manifest=manifest,
        paths=len(rows),
        parent=D1_PIN,
        original=A1_PIN,
        history=prior["history"],
    )
