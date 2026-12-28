"""Immutable prospective source/bundle/ancestral locks for native RB short."""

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
A2 = ROOT / "tests/performance/webgpu_rva_actor_quality"
SCORE = Path("tests/performance/webgpu_rvb_score_native")
SETUP = Path("tests/performance/webgpu_rva_setup_wave")
SCORE_CANDIDATE = "324dfbf2337707401c4a591d8406bbcc9163d0d4"
SCORE_PIN = "7e88c424b42a2db34cb5234c04ea959b400c285000aa22e4ece7d929c49a0e0d"
WP = "WP-P13-WG-RVB06-F9-RB-SHORT"
NEW = {
    ".github/workflows/wg-rva-rb-short.yml",
    "docs/audits/FASE_13_WEBGPU_RVA_RB_PRE_REGISTRO.md",
    "docs/audits/handoffs/WP-P13-WG-RVB04-F9-SCORE-NATIVE.md",
    "docs/audits/handoffs/WP-P13-WG-RVB05-F7-RB-RESIDENT.md",
    "web/worker/optimal_webgpu_actor_vi_rb.ts",
    "web/worker/optimal_webgpu_rva_rb_session.ts",
    "tests/unit/f7/webgpu_actor_vi_rb.test.ts",
    "tests/unit/f7/webgpu_rva_rb_session.test.ts",
}
GATE_FILES = {
    str(HERE.relative_to(ROOT) / p)
    for p in (
        "BUNDLE_PINS.json",
        "rb_numeric.py",
        "canaries.py",
        "canary.mjs",
        "derive_rb.py",
        "rb_native_stream.mjs",
        "actor_boundary.mjs",
        "actor_finish.mjs",
        "browser_gate.py",
        "check_receipt.py",
        "source_gate.py",
        "test_gate.py",
    )
}


def need(ok, label):
    if not bool(ok):
        raise ValueError(label)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def load_a2():
    return load(A2 / "source_gate.py", "_rb_ancestor_a2")


def git(*args, root=ROOT):
    return subprocess.check_output(["git", *args], cwd=root)


def verify_prior(root=ROOT):
    prior = load(root / SCORE / "source_gate.py", "_rb_ancestor_score")
    setup = load(root / SETUP / "source_gate.py", "_rb_ancestor_setup")
    mf = root / SCORE / "SOURCE_SHA256.txt"
    need(sha(mf.read_bytes()) == SCORE_PIN, "score_manifest_pin")
    rows = setup.manifest(mf)
    # Prior RVB04 source gate was executed PENDING; reconstruct that exact
    # historical state from its Git object rather than edit current status.
    state = git("show", SCORE_CANDIDATE + ":PROJECT_STATE.json", root=root)
    with tempfile.TemporaryDirectory(prefix="rb-short-prior-") as t:
        t = Path(t)
        for n in (*rows, str(SCORE / "SOURCE_SHA256.txt")):
            p = t / n
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes((root / n).read_bytes())
        (t / "PROJECT_STATE.json").write_bytes(state)
        v = prior.verify(t, environment=False)
        need(v["manifest"] == SCORE_PIN and v["paths"] == 252, "score_nested_gate")
    # Restore RVB03 score delta to R80/RVA11-era bytes and prove nested prior
    # setup/fusion/A2 hashes needed by the historical legacy source prelude.
    restored = {}
    rs = json.loads((root / SCORE / "SCORE_REVERSE.json").read_text())
    for row in rs:
        n = row["path"]
        restored[n] = setup.reverse((root / n).read_bytes(), row)
    with tempfile.TemporaryDirectory(prefix="rb-short-reverse-") as t:
        t = Path(t)
        old = setup.manifest(root / SETUP / "SOURCE_SHA256.txt")
        for n in (*old, str(SETUP / "SOURCE_SHA256.txt")):
            p = t / n
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(restored.get(n, (root / n).read_bytes()))
        sv = setup.verify(t, environment=False)
    return rows, {
        **{n: sha(b) for n, b in restored.items()},
        **sv["setup_reverse"],
        **sv["fusion_reverse"],
        **sv["nested"],
    }


A1_COMMIT = "c3d288108d11695b3fdc5ee1a39457534c38a278"
A1_MANIFEST = "057e6cb5d727dd7f222419328cd47b8bcd7f0760e5596fb08add0611515dde86"
A2_CHANGED = {
    "docs/audits/FASE_13_WEBGPU_RVA_RB_PRE_REGISTRO.md",
    *(
        str(HERE.relative_to(ROOT) / n)
        for n in (
            "BUNDLE_PINS.json",
            "canary.mjs",
            "canaries.py",
            "browser_gate.py",
            "check_receipt.py",
            "source_gate.py",
            "test_gate.py",
        )
    ),
}


A2_COMMIT = "2056a6592f72d599dadb051d44a49d19a523a7cb"
A2_MANIFEST = "8e748d0afc10d182dd038287cd784057e4471dad8784d5f598085e43f38105ac"
A3_CHANGED = A2_CHANGED | {
    "web/worker/optimal_webgpu_actor_vi_rb.ts",
    "tests/unit/f7/webgpu_actor_vi_rb.test.ts",
}


A3_COMMIT = "cb211c5f64a1a9ffdbd9efd731eee11f64f8ec3f"
A3_MANIFEST = "467c7b095ecee1032f26980f1febfb5c6aea0bfd33952e95113d975c0118a9a9"
A4_PRODUCER = {
    "web/worker/optimal_webgpu_actor_vi_rb.ts": "f5e54921500012de3ce68adbfd6c5dc23d1c07ff4cd4e90e3fbf67f45912f642",
    "web/worker/optimal_webgpu_rva_rb_session.ts": "5ade7e683afe5729f9f1b318d1a3f216206230d33905c4b4745f6688cfbd43f6",
    "tests/unit/f7/webgpu_actor_vi_rb.test.ts": "a342c7cb1a3f94e82996fd37a07256657cef0a25e7890e0ad235b8ec98b29d39",
    "tests/unit/f7/webgpu_rva_rb_session.test.ts": "9be52aad1f73f7c3931c84d25fe0064356463e847907a02282e4f21bf7a9cf41",
}
A4_CHANGED = set(A4_PRODUCER) | {
    "docs/audits/FASE_13_WEBGPU_RVA_RB_PRE_REGISTRO.md",
    *(
        str(HERE.relative_to(ROOT) / n)
        for n in (
            "BUNDLE_PINS.json",
            "source_gate.py",
            "derive_rb.py",
            "browser_gate.py",
            "check_receipt.py",
            "test_gate.py",
        )
    ),
}


A4_COMMIT = "2cd883066ff36c8b6addf8dcb587c341d6737f12"
A4_MANIFEST = "b1056ccac74ed1d5f1a25d1256c259eec25f80f8d0dc3fdf5ea4aab59cadff2f"
A5_CHANGED = {
    "docs/audits/FASE_13_WEBGPU_RVA_RB_PRE_REGISTRO.md",
    *(
        str(HERE.relative_to(ROOT) / n)
        for n in (
            "source_gate.py",
            "derive_rb.py",
            "rb_numeric.py",
            "browser_gate.py",
            "check_receipt.py",
            "test_gate.py",
        )
    ),
}


def verify_a4(root, rows, parser):
    """Restore exact A4 manifest, retaining its historical scientific evidence."""
    name = str(HERE.relative_to(ROOT) / "SOURCE_SHA256.txt")
    raw = git("show", A4_COMMIT + ":" + name, root=root)
    need(sha(raw) == A4_MANIFEST, "a4_manifest")
    with tempfile.TemporaryDirectory(prefix="rb-a4-reverse-") as tmp:
        path = Path(tmp) / "manifest.txt"
        path.write_bytes(raw)
        original = parser.manifest(path)
    need(set(original) == set(rows), "a4_roster")
    need({n for n in rows if rows[n] != original[n]} == A5_CHANGED, "a5_delta")
    reverse = {}
    for n in sorted(A5_CHANGED):
        old = git("show", A4_COMMIT + ":" + n, root=root)
        need(sha(old) == original[n], "a4_reverse")
        reverse[n] = original[n]
    # Explicitly preserve every byte of the established A4 worker/fixture pins.
    bundles = str(HERE.relative_to(ROOT) / "BUNDLE_PINS.json")
    need(
        (root / bundles).read_bytes() == git("show", A4_COMMIT + ":" + bundles, root=root),
        "a5_bundle_exact",
    )
    return original, reverse


def verify_a3(root, rows, parser):
    name = str(HERE.relative_to(ROOT) / "SOURCE_SHA256.txt")
    raw = git("show", A3_COMMIT + ":" + name, root=root)
    need(sha(raw) == A3_MANIFEST, "a3_manifest")
    with tempfile.TemporaryDirectory(prefix="rb-a3-reverse-") as tmp:
        path = Path(tmp) / "manifest.txt"
        path.write_bytes(raw)
        original = parser.manifest(path)
    need(set(original) == set(rows), "a3_roster")
    need({n for n in rows if rows[n] != original[n]} == A4_CHANGED, "a4_delta")
    reverse = {}
    for n in sorted(A4_CHANGED):
        old = git("show", A3_COMMIT + ":" + n, root=root)
        need(sha(old) == original[n], "a3_reverse")
        reverse[n] = original[n]
    for n, expected in A4_PRODUCER.items():
        need(rows[n] == expected == sha((root / n).read_bytes()), "a4_producer_exact")
    # The timer separation and composition diagnostics must not change any
    # generated shader or preceding definitions. Re-read the historical A3
    # Git object, never an updated working-tree producer masquerading as A3.
    producer = "web/worker/optimal_webgpu_actor_vi_rb.ts"
    marker = b"export type RBInputs="
    historical = git("show", A3_COMMIT + ":" + producer, root=root)
    now = (root / producer).read_bytes()
    need(
        historical.count(marker) == now.count(marker) == 1
        and historical.split(marker)[0] == now.split(marker)[0]
        and sha(now.split(marker)[0])
        == "9f9590a34ede3d971824fcad65af9c473c9271d563f7ee1ef75e38f58f14e060",
        "a4_wgsl_exact",
    )
    return original, reverse


def verify_a2(root, rows, parser):
    name = str(HERE.relative_to(ROOT) / "SOURCE_SHA256.txt")
    raw = git("show", A2_COMMIT + ":" + name, root=root)
    need(sha(raw) == A2_MANIFEST, "a2_manifest")
    with tempfile.TemporaryDirectory(prefix="rb-a2-reverse-") as tmp:
        path = Path(tmp) / "manifest.txt"
        path.write_bytes(raw)
        original = parser.manifest(path)
    need(set(original) == set(rows), "a2_roster")
    need({n for n in rows if rows[n] != original[n]} == A3_CHANGED, "a3_delta")
    reverse = {}
    for n in sorted(A3_CHANGED):
        old = git("show", A2_COMMIT + ":" + n, root=root)
        need(sha(old) == original[n], "a2_reverse")
        reverse[n] = original[n]
    # The only producer change is the exact WGSL parenthesis addition; check
    # independent source bytes, not an equivalent-looking alternative.
    producer = "web/worker/optimal_webgpu_actor_vi_rb.ts"
    old = git("show", A2_COMMIT + ":" + producer, root=root)
    pre = b"(mode!=1u||rl==0.&&rn==0.)"
    post = b"(mode!=1u||(rl==0.&&rn==0.))"
    need(
        old.count(pre) == 1
        and git("show", A3_COMMIT + ":" + producer, root=root) == old.replace(pre, post),
        "a3_producer_exact",
    )
    return original, reverse


def verify_a1(root, rows, parser):
    name = str(HERE.relative_to(ROOT) / "SOURCE_SHA256.txt")
    raw = git("show", A1_COMMIT + ":" + name, root=root)
    need(sha(raw) == A1_MANIFEST, "a1_manifest")
    with tempfile.TemporaryDirectory(prefix="rb-a1-reverse-") as tmp:
        path = Path(tmp) / "manifest.txt"
        path.write_bytes(raw)
        original = parser.manifest(path)
    need(set(original) == set(rows), "a1_roster")
    need({n for n in rows if rows[n] != original[n]} == A2_CHANGED, "a2_delta")
    reverse = {}
    for n in sorted(A2_CHANGED):
        old = git("show", A1_COMMIT + ":" + n, root=root)
        need(sha(old) == original[n], "a1_reverse")
        reverse[n] = original[n]
    return reverse


def verify(root=ROOT, *, environment=True):
    p = root / HERE.relative_to(ROOT) / "SOURCE_SHA256.txt"
    pins = root / HERE.relative_to(ROOT) / "BUNDLE_PINS.json"
    m = load(root / SETUP / "source_gate.py", "_rb_manifest_parser")
    rows = m.manifest(p)
    pin = sha(p.read_bytes())
    if environment:
        need(
            re.fullmatch("[0-9a-f]{40}", os.environ["CANDIDATE_SHA"])
            and re.fullmatch("[0-9a-f]{40}", os.environ["CANDIDATE_TREE"]),
            "source_format",
        )
        need(
            os.environ["RVA_RB_SOURCE_MANIFEST"] == pin
            and git("rev-parse", "HEAD", root=root).decode().strip() == os.environ["CANDIDATE_SHA"]
            and git("rev-parse", "HEAD^{tree}", root=root).decode().strip()
            == os.environ["CANDIDATE_TREE"]
            and not git("status", "--porcelain", "--untracked-files=no", root=root).strip(),
            "source_identity",
        )
    previous, reverse = verify_prior(root)
    a4_rows, a4_reverse = verify_a4(root, rows, m)
    a3_rows, a3_reverse = verify_a3(root, a4_rows, m)
    a2_rows, a2_reverse = verify_a2(root, a3_rows, m)
    a1_reverse = verify_a1(root, a2_rows, m)
    need(
        set(rows) == set(previous) | NEW | GATE_FILES | {str(SCORE / "SOURCE_SHA256.txt")},
        "manifest_exact_roster",
    )
    need(all(rows[n] == h for n, h in previous.items()), "no_historical_edits")
    for n, d in rows.items():
        f = root / n
        need(f.is_file() and not f.is_symlink() and sha(f.read_bytes()) == d, "manifest_exact")
    state = json.loads((root / "PROJECT_STATE.json").read_text())
    ws = {w["wp_id"]: w for w in state["work_packages"]}
    need(
        ws[WP]["status"] == "PENDING"
        and all(ws[w]["status"] == "ACCEPTED_BY_F9" for w in ws[WP]["dependencies"]),
        "dependencies",
    )
    bundles = json.loads(pins.read_text())
    need(
        bundles["session_source"]
        == "fc38e9af7611c7165742be37e333d52e62f4c9b6501c33342b4297eeb0d5d48b",
        "legacy_bundle_pin",
    )
    return dict(
        source=dict(
            commit=os.environ.get("CANDIDATE_SHA"),
            tree=os.environ.get("CANDIDATE_TREE"),
            source_manifest=pin,
        ),
        prior_manifest=SCORE_PIN,
        reverse=reverse,
        a1_reverse=a1_reverse,
        a2_reverse=a2_reverse,
        a3_reverse=a3_reverse,
        a4_reverse=a4_reverse,
        paths=len(rows),
        bundle=bundles["session_source"],
    )
