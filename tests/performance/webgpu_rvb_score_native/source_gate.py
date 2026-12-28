"""Exact source pins and reverse-only prior accepted source proof."""

from __future__ import annotations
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
BASE = "79af6f7124d4e11bd5c686c9b791371c9252c49d"
OLD = Path("tests/performance/webgpu_rva_setup_wave")
OLD_PIN = "217ba29d00c3c5fa84ab72e325600072133fb1c8de6a3326b342113b40fc1166"
WP = "WP-P13-WG-RVB04-F9-SCORE-NATIVE"
ALLOWED_OLD = {
    "web/worker/optimal_webgpu_rvi_selective_train.ts",
    "web/worker/optimal_webgpu_rvi_selective_train_session.ts",
    "tests/unit/f7/webgpu_actor_r_session.test.ts",
    "tests/unit/f7/webgpu_actor_r80_session.test.ts",
    "tests/unit/f7/webgpu_actor_r_fused.test.ts",
    "tests/unit/f7/webgpu_rvi_setup_wave.test.ts",
    "tests/unit/f7/webgpu_rvi_physical_session.test.ts",
}


EXTRAS = {
    ".github/workflows/wg-rvb-score-native.yml",
    "docs/audits/FASE_13_WEBGPU_RVB_SCORE_PRE_REGISTRO.md",
    "docs/architecture/FASE_13_WEBGPU_RVA_RB_C_ADENDO.md",
    "docs/audits/handoffs/WP-P13-WG-RVB01-F6-RB-ORACLE.md",
    "docs/audits/handoffs/WP-P13-WG-RVB02-F1-TERMS-SESSION.md",
    "docs/audits/handoffs/WP-P13-WG-RVB03-F7-SCORE.md",
    "control_lab/optimization/optimal_control/webgpu_rva_rb_reference.py",
    "tests/unit/f6/test_webgpu_rva_rb_reference.py",
    "control_lab/core/optimal_webgpu_rva_actor_terms_session.py",
    "tests/unit/f1/test_optimal_webgpu_rva_actor_terms_session.py",
    "web/worker/optimal_webgpu_actor_vi_score.ts",
    "tests/unit/f7/webgpu_actor_vi_score.test.ts",
}
GATE_FILES = {
    str(HERE.relative_to(ROOT) / f)
    for f in (
        "SCORE_REVERSE.json",
        "browser_gate.py",
        "check_receipt.py",
        "rvb_score_fixtures.py",
        "rvb_score_numeric.py",
        "source_gate.py",
        "test_gate.py",
        "worker.mjs",
    )
}


def need(ok, label):
    if not ok:
        raise ValueError(label)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def git(*args, root=ROOT):
    return subprocess.check_output(["git", *args], cwd=root)


def load_old(root):
    s = importlib.util.spec_from_file_location("_rvb_old_gate", root / OLD / "source_gate.py")
    need(s is not None and s.loader is not None, "old_loader")
    mod = importlib.util.module_from_spec(s)
    s.loader.exec_module(mod)
    return mod


def verify(root=ROOT, *, environment=True):
    here = root / HERE.relative_to(ROOT)
    mf = here / "SOURCE_SHA256.txt"
    pin = sha(mf.read_bytes())
    old = load_old(root)
    rows = old.manifest(mf)
    if environment:
        need(
            re.fullmatch("[0-9a-f]{40}", os.environ["CANDIDATE_SHA"])
            and re.fullmatch("[0-9a-f]{40}", os.environ["CANDIDATE_TREE"]),
            "source_format",
        )
        need(
            pin == os.environ["RVB_SCORE_SOURCE_MANIFEST"]
            and git("rev-parse", "HEAD", root=root).decode().strip() == os.environ["CANDIDATE_SHA"]
            and git("rev-parse", "HEAD^{tree}", root=root).decode().strip()
            == os.environ["CANDIDATE_TREE"]
            and git("status", "--porcelain", "--untracked-files=no", root=root).decode().strip()
            == "",
            "source_identity",
        )
    for n, d in rows.items():
        p = root / n
        need(
            p.is_file() and not p.is_symlink() and sha(p.read_bytes()) == d,
            "manifest_exact",
        )
    oldmf = root / OLD / "SOURCE_SHA256.txt"
    need(
        sha(oldmf.read_bytes()) == OLD_PIN and str(OLD / "SOURCE_SHA256.txt") in rows,
        "old_manifest_pin",
    )
    historical = old.manifest(oldmf)
    need(
        set(rows) == set(historical) | EXTRAS | GATE_FILES | {str(OLD / "SOURCE_SHA256.txt")},
        "manifest_exact_roster",
    )
    reverse_path = here / "SCORE_REVERSE.json"
    need(str(reverse_path.relative_to(root)) in rows, "reverse_pin")
    rs = json.loads(reverse_path.read_text())
    need(type(rs) is list and len(rs) == len({r["path"] for r in rs}), "reverse_format")
    changed = {n for n, d in historical.items() if rows[n] != d}
    need(changed == {r["path"] for r in rs} == ALLOWED_OLD, "reverse_roster")
    restored = {}
    for r in rs:
        n = r["path"]
        b = old.reverse((root / n).read_bytes(), r)
        need(sha(b) == historical[n], "reverse_old_pin")
        if environment:
            need(
                b == git("show", BASE + ":" + n, root=root),
                "reverse_historical_git_object",
            )
        restored[n] = b
    with tempfile.TemporaryDirectory(prefix="rvb04-old-") as temp:
        t = Path(temp)
        for n in (*historical, str(OLD / "SOURCE_SHA256.txt")):
            b = restored.get(n, (root / n).read_bytes())
            p = t / n
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b)
        nested = old.verify(t, environment=False)
    need(nested["source"]["source_manifest"] == OLD_PIN, "nested_prior_gate")
    state = json.loads((root / "PROJECT_STATE.json").read_text())
    wps = {r["wp_id"]: r for r in state["work_packages"]}
    need(
        wps[WP]["status"] == "PENDING"
        and all(wps[w]["status"] == "ACCEPTED_BY_F9" for w in wps[WP]["dependencies"]),
        "prospective_dependencies",
    )
    return dict(
        commit=os.environ.get("CANDIDATE_SHA"),
        tree=os.environ.get("CANDIDATE_TREE"),
        manifest=pin,
        paths=len(rows),
        prior_manifest=OLD_PIN,
        reversed=sorted(changed),
    )
