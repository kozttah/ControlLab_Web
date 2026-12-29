"""Exact source for single-case diagnostic; A1 source retained byte-for-byte."""

from __future__ import annotations
import os
from pathlib import Path
import re
import subprocess
import sys
import hashlib

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(HERE.parent))
from source_gate import verify as a1_verify  # noqa: E402

A1 = "e740a93263c6777d6bcc93c10e3486ec3e2d8b15"
A1_TREE = "dfef7a4f71c2f87bafbee75ca4fd6ff5ca37af6c"
A1_MANIFEST = "3a01c4f860a0c99827bf3bafc813503adbaee35f2de11438ba1bfaa97688e962"
BASE = "f1d5e5ff3a8636522d2bdae1b9dd8356b3740920"
BASE_TREE = "42c568f108a72d72decf095fde29f38542396383"
EXTRAS = {
    ".github/workflows/wg-rvc-component-diagnostic.yml",
    "docs/audits/FASE_13_WEBGPU_RVC_COMPONENT_DIAGNOSTICO_PRE_REGISTRO.md",
    str(HERE.parent.relative_to(ROOT) / "SOURCE_SHA256.txt"),
    "docs/audits/FASE_13_WEBGPU_RVC_COMPONENT_A1_ND.md",
    *[
        str(HERE.relative_to(ROOT) / f)
        for f in (
            "derive.py",
            "classify.mjs",
            "browser.py",
            "check.py",
            "test_diag.py",
            "source_gate_diag.py",
            "PINS.json",
        )
    ],
}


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


def git(*a):
    return subprocess.check_output(["git", *a], cwd=ROOT).strip().decode()


def verify(*, environment=True):
    prior = a1_verify(environment=False)
    need(prior["manifest"] == A1_MANIFEST and prior["paths"] == 299, "a1_exact")
    old = parse(HERE.parent / "SOURCE_SHA256.txt")
    m = HERE / "SOURCE_SHA256.txt"
    rows = parse(m)
    manifest = sha(m.read_bytes())
    need(set(rows) == set(old) | EXTRAS and all(rows[n] == h for n, h in old.items()), "new_roster")
    for n, h in rows.items():
        p = ROOT / n
        need(p.is_file() and not p.is_symlink() and sha(p.read_bytes()) == h, "source_hash")
    head = git("rev-parse", "HEAD")
    tree = git("rev-parse", "HEAD^{tree}")
    if environment:
        need(
            bool(re.fullmatch("[a-f0-9]{40}", os.environ["CANDIDATE_SHA"]))
            and bool(re.fullmatch("[a-f0-9]{40}", os.environ["CANDIDATE_TREE"])),
            "source_format",
        )
        need(
            head == os.environ["CANDIDATE_SHA"]
            and tree == os.environ["CANDIDATE_TREE"]
            and manifest == os.environ["RVC_DIAG_SOURCE_MANIFEST"]
            and not git("status", "--porcelain", "--untracked-files=no"),
            "source_identity",
        )
        need(
            git("rev-parse", BASE + "^{tree}") == BASE_TREE
            and git("rev-parse", A1 + "^{tree}") == A1_TREE,
            "ancestor_identity",
        )
        subprocess.run(["git", "merge-base", "--is-ancestor", BASE, head], check=True, cwd=ROOT)
    return dict(
        commit=head,
        tree=tree,
        manifest=manifest,
        paths=len(rows),
        parent=A1_MANIFEST,
        history=prior["history"],
    )
