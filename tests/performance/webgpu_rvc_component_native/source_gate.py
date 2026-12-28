"""Immutable prospective input, dependency and historical reversal proof."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASE = "18036cd70e56a5c0b586a77c688b2545c9f13d52"
BASE_TREE = "760c675d7627a2d9afd7e262aa62976c8dc516a4"
A5 = Path("tests/performance/webgpu_rva_rb_short")
A5_PIN = "edebacab22807d1e0db7417358afabbc1aa9c4cbca27bba99fc659ae401978cf"
WP = "WP-P13-WG-RVC05-F9-C-COMPONENT-NATIVE"
DIR = HERE.relative_to(ROOT)
EXTRA = {
    ".github/workflows/wg-rvc-component-native.yml",
    "docs/audits/FASE_13_WEBGPU_RVC_COMPONENT_PRE_REGISTRO.md",
    "docs/architecture/FASE_13_WEBGPU_RVC_CONTINUACAO.md",
    "control_lab/optimization/optimal_control/webgpu_rva_c_reference.py",
    "tests/unit/f6/test_webgpu_rva_c_reference.py",
    "control_lab/core/optimal_webgpu_rva_c_session.py",
    "tests/unit/f1/test_optimal_webgpu_rva_c_session.py",
    "web/worker/optimal_webgpu_actor_c_rollout.ts",
    "web/worker/optimal_webgpu_actor_c_term.ts",
    "tests/unit/f7/webgpu_actor_c_rollout.test.ts",
    "tests/unit/f7/webgpu_actor_c_term.test.ts",
    "docs/audits/handoffs/WP-P13-WG-RVC01-F6-C-ORACLE.md",
    "docs/audits/handoffs/WP-P13-WG-RVC02-F1-C-SESSION.md",
    "docs/audits/handoffs/WP-P13-WG-RVC03-F7-C-ROLLOUT.md",
    "docs/audits/handoffs/WP-P13-WG-RVC04-F7-C-TERM.md",
    *[
        str(DIR / f)
        for f in (
            "fixtures.py",
            "numeric.py",
            "source_gate.py",
            "browser_gate.py",
            "check_receipt.py",
            "test_gate.py",
            "worker.mjs",
            "derive.mjs",
            "PINS.json",
            "labels.py",
        )
    ],
    str(A5 / "SOURCE_SHA256.txt"),
}


def sha(b):
    return hashlib.sha256(b).hexdigest()


def need(p, label):
    if not p:
        raise ValueError(label)


def git(*args, root=ROOT):
    return subprocess.check_output(["git", *args], cwd=root).decode().strip()


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def verify(root=ROOT, *, environment=True):
    old = load(root / A5 / "source_gate.py", "_rvc05_parent")
    parser = old.load(root / old.SETUP / "source_gate.py", "_rvc05_parser")
    prior = parser.manifest(root / A5 / "SOURCE_SHA256.txt")
    need(
        sha((root / A5 / "SOURCE_SHA256.txt").read_bytes()) == A5_PIN and len(prior) == 273,
        "a5_pin",
    )
    mf = root / DIR / "SOURCE_SHA256.txt"
    pin = sha(mf.read_bytes())
    rows = parser.manifest(mf)
    need(
        set(rows) == set(prior) | EXTRA and all(rows[n] == d for n, d in prior.items()),
        "source_roster",
    )
    for n, d in rows.items():
        f = root / n
        need(f.is_file() and not f.is_symlink() and sha(f.read_bytes()) == d, "source_hash")
    nested, reverse = old.verify_prior(root)
    a4, rev4 = old.verify_a4(root, prior, parser)
    a3, rev3 = old.verify_a3(root, a4, parser)
    a2, rev2 = old.verify_a2(root, a3, parser)
    rev1 = old.verify_a1(root, a2, parser)
    need(
        len(nested) == 252
        and len(rev4) == 7
        and len(rev3) == 11
        and len(rev2) == 10
        and len(rev1) == 8,
        "history_reversal",
    )
    state = {
        w["wp_id"]: w
        for w in json.loads((root / "PROJECT_STATE.json").read_text())["work_packages"]
    }
    need(
        state[WP]["status"] == "PENDING"
        and all(state[d]["status"] == "ACCEPTED_BY_F9" for d in state[WP]["dependencies"]),
        "dependencies",
    )
    commit = git("rev-parse", "HEAD", root=root)
    tree = git("rev-parse", "HEAD^{tree}", root=root)
    if environment:
        need(
            bool(re.fullmatch("[0-9a-f]{40}", os.environ["CANDIDATE_SHA"]))
            and bool(re.fullmatch("[0-9a-f]{40}", os.environ["CANDIDATE_TREE"])),
            "source_format",
        )
        need(
            commit == os.environ["CANDIDATE_SHA"]
            and tree == os.environ["CANDIDATE_TREE"]
            and pin == os.environ["RVC_COMPONENT_SOURCE_MANIFEST"]
            and not git("status", "--porcelain", "--untracked-files=no", root=root),
            "source_identity",
        )
        need(git("rev-parse", BASE + "^{tree}", root=root) == BASE_TREE, "base_tree")
        subprocess.run(["git", "merge-base", "--is-ancestor", BASE, commit], cwd=root, check=True)
    return dict(
        commit=commit,
        tree=tree,
        manifest=pin,
        paths=len(rows),
        prior=A5_PIN,
        history=[len(reverse), len(rev1), len(rev2), len(rev3), len(rev4)],
    )
