"""RVC07 prospective source identity, historical gates independently reconstructed."""

from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASE = "378772df1d353f0e74a0af7573d279fe187c241e"
BASE_TREE = "5a32960446942a276af23230a8523cbfeccb28f3"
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
    ".github/workflows/wg-rva-c-short-shared.yml",
    "docs/architecture/WEBGPU_RVC_SHORT_SHARED_PRE_REGISTRO.md",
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


HIST_SHORT = "83ca85309aa7f088e4e985a1f8e30fb4878303d7"
HIST_TREE = "5bd94041122f3113ffad7c1a16bc81c4351544be"
HIST_DIR = Path("tests/performance/webgpu_rva_c_short")
HIST_PIN = "69831a835e9c34c6630f157d6694c200811efec019d270cc678e5c0754b3258b"
FINITE_COMMIT = "c5c8ef612675ebf36d61ac2dc58b4cbd7eddb614"
FINITE_COMPONENT = {
    "commit": "378772df1d353f0e74a0af7573d279fe187c241e",
    "run": 52780228065,
    "artifact": 18252239877,
    "zip_sha256": "2f2b17cf6a5d86eb87bdd4dc18c5c3fd265c26cf0c88b7b65663920504f8bbc4",
}
OVERLAYS = {
    "web/worker/optimal_webgpu_actor_c_term.ts": "c",
    "web/worker/optimal_webgpu_actor_c_term_shared.ts": "shared",
}
RECIPE = "tests/performance/webgpu_rvc_finite_guard/candidate_overlay.py"
BOUNDARY = "tests/performance/webgpu_rvc_finite_guard/boundary_contract.mjs"
REF_PINS = {
    RECIPE: "7e6c64b859395ef0e4d49411819d6adb4a92d7ed3c969a8e102eda83b38d00f4",
    BOUNDARY: "900e65580b77f42cac5b2453df2f0aab4dc00b9432600b727e61c19a5312e3da",
}


# No claim of production publication: the checkout is deliberately patched
# only with the two byte-exact accepted guards while running this gate.
def base_paths():
    hist = ROOT / HIST_DIR / "SOURCE_SHA256.txt"
    need(sha(hist.read_bytes()) == HIST_PIN and len(parse(hist)) == 357, "old_short_manifest")
    return set(parse(hist)) | {str(HIST_DIR / "SOURCE_SHA256.txt")} | set(REF_PINS) | set(OVERLAYS)


def candidate_paths():
    root = HERE
    paths = {
        str(f.relative_to(ROOT))
        for f in root.iterdir()
        if f.is_file() and not f.name.startswith(".")
    }
    return paths | NEW_FIXED


def historical_approval():
    need(git("rev-parse", HIST_SHORT + "^{tree}").decode().strip() == HIST_TREE, "historical_short")
    old = historic(HIST_SHORT, HIST_DIR, "verify", "source_gate")
    need(
        old["source"] == {"commit": HIST_SHORT, "tree": HIST_TREE, "source_manifest": HIST_PIN}
        and old["paths"] == 357
        and old["a2_component"]["paths"] == 334
        and old["a2_component"]["history"] == [18, 8, 10, 11, 7],
        "historical_short",
    )
    return old


def verify(*, environment=True, history=True):
    need(git("rev-parse", BASE + "^{tree}").decode().strip() == BASE_TREE, "base_identity")
    base = base_paths()
    new = candidate_paths()
    manifest = parse(MANIFEST)
    need(set(manifest) == base | (new - {str(MANIFEST.relative_to(ROOT))}), "manifest_roster")
    for path, pin in REF_PINS.items():
        need(
            sha((ROOT / path).read_bytes()) == pin == sha(git("show", FINITE_COMMIT + ":" + path)),
            "accepted_overlay_recipe",
        )
    recipe = runpy.run_path(str(ROOT / RECIPE))
    for path, h in manifest.items():
        actual = ROOT / path
        need(
            actual.is_file() and not actual.is_symlink() and sha(actual.read_bytes()) == h,
            "manifest_exact",
        )
        if path in base:
            expected = git("show", BASE + ":" + path)
            if path in OVERLAYS:
                expected = recipe["build"](OVERLAYS[path], expected)
            need(sha(expected) == h, "base_or_overlay_exact")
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
    changed = set(git("diff", "--name-only", BASE, "HEAD").decode().splitlines())
    overlay = set(git("diff", "--name-only", "HEAD").decode().splitlines())
    need(overlay == set(OVERLAYS), "overlay_only")
    if environment:
        need(
            history
            and head == os.environ["CANDIDATE_SHA"]
            and tree == os.environ["CANDIDATE_TREE"]
            and pin == os.environ["RVC_SHORT_SOURCE_MANIFEST"],
            "identity",
        )
        need(changed == new, "additive_gate_only")
        git("merge-base", "--is-ancestor", BASE, head)
    else:
        need(changed <= new, "ownership")
    result = historical_approval() if history else {}
    previous = result.get("source")
    result.update(
        source=dict(commit=head, tree=tree, source_manifest=pin),
        paths=len(manifest),
        base=BASE,
        historical_short=previous,
        finite_component=FINITE_COMPONENT,
    )
    return result
