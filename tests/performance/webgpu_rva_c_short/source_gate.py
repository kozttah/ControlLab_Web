"""RVC07 prospective source identity, historical gates independently reconstructed."""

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
ROOT = HERE.parents[2]
BASE = "0ab03424b8842c138c41dccc7f5cfe2ac6d6a2fc"
BASE_TREE = "43cbfa649329558ec7ad31c435e5c9d6d8c9bf70"
A2 = "3d94d6770dfc8965c85f7026d80302c7022a94a5"
RB = "b1bce0b3ac4fa98dffd7793758d0ab75d6e9dd96"
A2_PATH = Path("tests/performance/webgpu_rvc_component_native/full_a2")
RB_PATH = Path("tests/performance/webgpu_rva_rb_short")
WP = "WP-P13-WG-RVC07-F9-C-SHORT"
MANIFEST = HERE / "SOURCE_SHA256.txt"
PIN_A2 = "0a469f619bd348370466812a7582d56fe326e52ea531f83e70dbd9e9460d79b8"
PIN_RB = "edebacab22807d1e0db7417358afabbc1aa9c4cbca27bba99fc659ae401978cf"
NEW_ROOT = HERE.relative_to(ROOT)
NEW_FIXED = {
    ".github/workflows/wg-rva-c-short.yml",
    "docs/audits/FASE_13_WEBGPU_RVC_SHORT_PRE_REGISTRO.md",
}


def need(ok, label):
    if not bool(ok):
        raise ValueError(label)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def git(*args, root=ROOT):
    return subprocess.check_output(["git", *args], cwd=root)


def parse(p):
    rows = {}
    for line in p.read_text().splitlines():
        h, name = line.split(maxsplit=1)
        need(re.fullmatch("[0-9a-f]{64}", h) and name not in rows, "manifest_format")
        name_p = Path(name)
        need(not name_p.is_absolute() and ".." not in name_p.parts, "manifest_path")
        rows[name] = h
    return rows


def historic(commit, path, entry, module):
    with tempfile.TemporaryDirectory(prefix="rvc07-history-") as tmp:
        old = Path(tmp) / "old"
        git("worktree", "add", "--detach", str(old), commit)
        try:
            result = subprocess.check_output(
                [
                    sys.executable,
                    "-B",
                    "-c",
                    f"import json; import {module}; print(json.dumps({module}.{entry}(environment=False)))",
                ],
                cwd=old / path,
            )
            return json.loads(result)
        finally:
            git("worktree", "remove", "--force", str(old))


def base_paths():
    # A2 already pins C, RB and all earlier ancestors. RB's manifest adds
    # independent observer/source-prelude code that this gate reuses. Verify
    # both manifests as objects rather than resetting accepted status rows.
    a = ROOT / A2_PATH / "SOURCE_SHA256.txt"
    b = ROOT / RB_PATH / "SOURCE_SHA256.txt"
    need(sha(a.read_bytes()) == PIN_A2 and len(parse(a)) == 334, "a2_manifest")
    need(sha(b.read_bytes()) == PIN_RB and len(parse(b)) == 273, "rb_manifest")
    return (
        set(parse(a))
        | set(parse(b))
        | {
            str(A2_PATH / "SOURCE_SHA256.txt"),
            str(RB_PATH / "SOURCE_SHA256.txt"),
            "docs/audits/FASE_13_WEBGPU_RVC_COMPONENT_A2_ACEITE.md",
            "docs/audits/handoffs/WP-P13-WG-RVC05-F9-C-COMPONENT-NATIVE.md",
            "docs/audits/handoffs/WP-P13-WG-RVC06-F7-C-RESIDENT.md",
            "web/worker/optimal_webgpu_actor_vi_rbc.ts",
            "web/worker/optimal_webgpu_rva_c_session.ts",
            "tests/unit/f7/webgpu_actor_vi_rbc.test.ts",
            "tests/unit/f7/webgpu_rva_c_session.test.ts",
            "PROJECT_STATE.json",
        }
    )


def candidate_paths():
    changed = set(git("diff", "--name-only", BASE).decode().splitlines())
    need(changed >= NEW_FIXED | {str(MANIFEST.relative_to(ROOT))}, "missing_new_files")
    need(all(n in NEW_FIXED or Path(n).is_relative_to(NEW_ROOT) for n in changed), "ownership")
    return changed


def verify(*, environment=True, history=True):
    base = base_paths()
    changed = candidate_paths()
    manifest = parse(MANIFEST)
    need(set(manifest) == base | (changed - {str(MANIFEST.relative_to(ROOT))}), "manifest_roster")
    need(git("rev-parse", BASE + "^{tree}").decode().strip() == BASE_TREE, "base_identity")
    for path, h in manifest.items():
        p = ROOT / path
        need(p.is_file() and not p.is_symlink() and sha(p.read_bytes()) == h, "manifest_exact")
        if path in base:
            need(sha(git("show", BASE + ":" + path)) == h, "historical_bytes")
    rows = {
        w["wp_id"]: w
        for w in json.loads((ROOT / "PROJECT_STATE.json").read_text())["work_packages"]
    }
    need(
        rows[WP]["status"] == "PENDING"
        and all(rows[d]["status"] == "ACCEPTED_BY_F9" for d in rows[WP]["dependencies"]),
        "dependencies",
    )
    head = git("rev-parse", "HEAD").decode().strip()
    tree = git("rev-parse", "HEAD^{tree}").decode().strip()
    pin = sha(MANIFEST.read_bytes())
    if environment:
        need(
            history
            and head == os.environ["CANDIDATE_SHA"]
            and tree == os.environ["CANDIDATE_TREE"]
            and pin == os.environ["RVC_SHORT_SOURCE_MANIFEST"],
            "identity",
        )
        need(not git("status", "--porcelain", "--untracked-files=no").strip(), "dirty_source")
        git("merge-base", "--is-ancestor", BASE, head)
    result = {}
    if history:
        a2 = historic(A2, A2_PATH, "verify", "source_gate_a2")
        need(a2["manifest"] == PIN_A2 and a2["history"] == [18, 8, 10, 11, 7], "a2_history")
        rb = historic(RB, RB_PATH, "verify", "source_gate")
        need(rb["paths"] == 273 and rb["source"]["source_manifest"] == PIN_RB, "rb_history")
        result = rb
        result["a2_component"] = a2
    result.update(
        source=dict(commit=head, tree=tree, source_manifest=pin), paths=len(manifest), base=BASE
    )
    return result
