"""Exact prospective A2 identity, historical D2 verification."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
BASE = "678be0793aa85a29e335646b114f87eb96c80313"
D2 = "00309d3668ff649e997965ecf8f3a50ef9c9bd71"
PIN = "fb89c9b9b944066e4836fbcc0c95d98f0101f00ade69e0d67eac4ba041c51ba4"
HANDOFF = "docs/audits/handoffs/WP-P13-WG-RVC05A-F7-C-TANH-SATURATION.md"
REPORT = "docs/audits/FASE_13_WEBGPU_RVC_COMPONENT_D2_CORRECAO.md"
WP = "WP-P13-WG-RVC05-F9-C-COMPONENT-NATIVE"
PARENT = HERE.parent / "correction/SOURCE_SHA256.txt"
MF = HERE / "SOURCE_SHA256.txt"
NEW = {
    ".github/workflows/wg-rvc-component-a2.yml",
    "docs/audits/FASE_13_WEBGPU_RVC_COMPONENT_A2_PRE_REGISTRO.md",
    *(
        str(HERE.relative_to(ROOT) / f)
        for f in ("PINS.json", "ROW.json", "source_gate_a2.py", "entry.py", "test_a2.py")
    ),
}


def sha(b):
    return hashlib.sha256(b).hexdigest()


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def need(ok):
    if not ok:
        raise ValueError("source_identity")


def parse(p):
    rows = {}
    for line in p.read_text().splitlines():
        h, n = line.split(maxsplit=1)
        need(len(h) == 64 and n not in rows)
        rows[n] = h
    return rows


def verify(*, environment=True):
    old, current = parse(PARENT), parse(MF)
    need(sha(PARENT.read_bytes()) == PIN and len(old) == 325)
    need(set(current) == set(old) | NEW | {REPORT, str(PARENT.relative_to(ROOT))})
    need(
        git("rev-parse", BASE + "^{tree}").decode().strip()
        == "1f9f1a80d5fbc2d3f83be2f3a2cd992a1363c85c"
    )
    for name, h in current.items():
        p = ROOT / name
        need(p.is_file() and not p.is_symlink() and sha(p.read_bytes()) == h)
        if name in (HANDOFF, REPORT):
            need(p.read_bytes() == git("show", BASE + ":" + name))
        elif name in old:
            need(h == old[name])
    with tempfile.TemporaryDirectory(prefix="rvc-a2-history-") as t:
        p = Path(t) / "old"
        git("worktree", "add", "--detach", str(p), D2)
        try:
            prior = json.loads(
                subprocess.check_output(
                    [
                        sys.executable,
                        "-B",
                        "-c",
                        "import json; from source_gate_d2 import verify; print(json.dumps(verify(environment=False)))",
                    ],
                    cwd=p / PARENT.parent.relative_to(ROOT),
                )
            )
        finally:
            git("worktree", "remove", "--force", str(p))
    need(
        prior["commit"] == D2
        and prior["tree"] == "d0343fc8fb7432ee067464726bc988ced3da2282"
        and prior["manifest"] == PIN
        and prior["history"] == [18, 8, 10, 11, 7]
    )
    before = json.loads(git("show", BASE + ":PROJECT_STATE.json"))
    row = json.loads((HERE / "ROW.json").read_text())
    rows = before["work_packages"]
    ix = next(i for i, r in enumerate(rows) if r["wp_id"] == WP)
    need(rows[ix]["status"] == row["status"] == "PENDING")
    need(
        {
            k: v
            for k, v in rows[ix].items()
            if k
            not in ("allowed_paths", "dependencies", "acceptance_cmd", "acceptance_requirements")
        }
        == {
            k: v
            for k, v in row.items()
            if k
            not in ("allowed_paths", "dependencies", "acceptance_cmd", "acceptance_requirements")
        }
    )
    rows[ix] = row
    need(before == json.loads((ROOT / "PROJECT_STATE.json").read_text()))
    statuses = {r["wp_id"]: r["status"] for r in rows}
    need(
        "WP-P13-WG-RVC05A-F7-C-TANH-SATURATION" in row["dependencies"]
        and all(statuses[d] == "ACCEPTED_BY_F9" for d in row["dependencies"])
    )
    need(
        set(git("diff", "--name-only", BASE).decode().splitlines())
        == NEW | {"PROJECT_STATE.json", str(MF.relative_to(ROOT))}
    )
    head = git("rev-parse", "HEAD").decode().strip()
    tree = git("rev-parse", "HEAD^{tree}").decode().strip()
    manifest = sha(MF.read_bytes())
    if environment:
        need(
            head == os.environ["CANDIDATE_SHA"]
            and tree == os.environ["CANDIDATE_TREE"]
            and manifest == os.environ["RVC_A2_SOURCE_MANIFEST"]
            and not git("status", "--porcelain", "--untracked-files=no").strip()
        )
        git("merge-base", "--is-ancestor", BASE, head)
    return dict(
        commit=head,
        tree=tree,
        manifest=manifest,
        paths=len(current),
        parent=PIN,
        original=prior["original"],
        history=prior["history"],
    )
