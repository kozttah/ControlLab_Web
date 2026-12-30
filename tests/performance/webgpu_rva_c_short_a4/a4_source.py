"""A4 provenance adapter; numerical gate and original A3 bytes are immutable."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
A3_DIR = ROOT / "tests/performance/webgpu_rva_c_short_shared"
sys.path.insert(0, str(A3_DIR))
import source_gate as a3  # noqa: E402

BASE = "10eff5ae36dcb4ff8affe595a51dba8ea45728dc"
BASE_TREE = "62e0c7076e813351d1e55817a5c1b9d4c9293467"
A3 = "a2d0473e1c96ae523661c4ee7af32c0d9eb8005f"
A3_TREE = "ec8b3a1f874b81379dda2a2a7605483bbea813be"
A3_MANIFEST = "e24b906802b0249ac971526f934c0544b905a2694a3219211ee4220a7071e0fb"
A3_BUNDLES = "c9c6b264afd16c0db680fe801dd113f136d9cdfedb03143f33a5c5656df9aa92"
MANIFEST = HERE / "SOURCE_SHA256.txt"
FORMATTED = {
    "tests/e2e/test_epi_grid_e2e.py",
    "tests/performance/epi_webgpu/verify_epi27_python_oracle.py",
    "tests/performance/webgpu_rvc_finite_guard/candidate_overlay.py",
    "tests/performance/webgpu_rvc_finite_guard/diagnostic.py",
    "tests/performance/webgpu_rvc_finite_guard/runner.py",
    "tests/performance/webgpu_rvc_finite_guard/test_diagnostic.py",
    "tests/performance/webgpu_rvc_full_component/diagnostic.py",
    "tests/performance/webgpu_rvc_full_component/runner.py",
    "tests/performance/webgpu_rvc_full_component/test_diagnostic.py",
    "tests/performance/webgpu_rvc_nan_guard/diagnostic.py",
    "tests/performance/webgpu_rvc_nan_guard/runner.py",
    "tests/performance/webgpu_rvc_nan_guard/test_diagnostic.py",
    "tests/performance/webgpu_rvc_shared_q01/diagnostic.py",
    "tests/performance/webgpu_rvc_shared_q01/runner.py",
    "tests/performance/webgpu_rvc_shared_q01/test_diagnostic.py",
}
NEW = {
    ".github/workflows/wg-rva-c-short-a4.yml",
    "docs/architecture/WEBGPU_RVC_SHORT_A4_PRE_REGISTRO.md",
    *(
        str((HERE / name).relative_to(ROOT))
        for name in (
            "a4_source.py",
            "entry.py",
            "node_gate.py",
            "test_a4_source.py",
            "SOURCE_SHA256.txt",
        )
    ),
}
need = a3.need
sha = a3.sha
git = a3.git


def historical_recipe():
    raw = git("show", a3.FINITE_COMMIT + ":" + a3.RECIPE)
    need(sha(raw) == a3.REF_PINS[a3.RECIPE], "historical_recipe_pin")
    scope = {"__name__": "_rvc07_historical_recipe"}
    exec(compile(raw, "rvc07-historical-recipe.py", "exec"), scope)
    return scope["build"]


def apply_finite():
    # Never execute the reformatted current recipe. The old approved source
    # and exact product input/output pins define both guards.
    build = historical_recipe()
    candidates = {
        path: build(role, (ROOT / path).read_bytes()) for path, role in a3.OVERLAYS.items()
    }
    for path, updated in candidates.items():
        (ROOT / path).write_bytes(updated)


def base_identity():
    need(git("rev-parse", BASE + "^{tree}").decode().strip() == BASE_TREE, "base_tree")
    need(git("rev-parse", A3 + "^{tree}").decode().strip() == A3_TREE, "a3_tree")
    git("merge-base", "--is-ancestor", A3, BASE)
    changed = git("diff", "--name-status", A3, BASE).decode().splitlines()
    need(set(changed) == {"M\t" + path for path in FORMATTED}, "format_roster")
    prior = str(a3.MANIFEST.relative_to(ROOT))
    manifest = a3.parse(a3.MANIFEST)
    need(
        len(manifest) == 376
        and sha(a3.MANIFEST.read_bytes()) == A3_MANIFEST
        and sha(git("show", A3 + ":" + prior)) == A3_MANIFEST
        and sha((A3_DIR / "BUNDLE_PINS.json").read_bytes()) == A3_BUNDLES,
        "a3_manifest",
    )
    need(
        set(manifest) & FORMATTED == {a3.RECIPE},
        "format_pin_intersection",
    )
    return manifest


def verify(*, environment=True, history=True):
    old = base_identity()
    prior = str(a3.MANIFEST.relative_to(ROOT))
    mf = str(MANIFEST.relative_to(ROOT))
    expected_paths = set(old) | {prior} | FORMATTED | (NEW - {mf})
    manifest = a3.parse(MANIFEST)
    need(set(manifest) == expected_paths, "manifest_roster")
    build = historical_recipe()
    need(
        sha(git("show", a3.FINITE_COMMIT + ":" + a3.BOUNDARY)) == a3.REF_PINS[a3.BOUNDARY],
        "historical_boundary",
    )
    old_head = git("rev-parse", "HEAD").decode().strip()
    tree = git("rev-parse", "HEAD^{tree}").decode().strip()
    pin = sha(MANIFEST.read_bytes())
    for path, h in manifest.items():
        p = ROOT / path
        need(p.is_file() and not p.is_symlink() and sha(p.read_bytes()) == h, "manifest_exact")
        if path not in NEW:
            expected = git("show", BASE + ":" + path)
            if path in a3.OVERLAYS:
                expected = build(a3.OVERLAYS[path], expected)
            need(sha(expected) == h, "base_or_overlay_exact")
        if path in old and path != a3.RECIPE:
            need(h == old[path], "historical_pin_unchanged")
        if environment and path in NEW:
            need(sha(git("show", old_head + ":" + path)) == h, "new_committed_pin")
    rows = {
        row["wp_id"]: row
        for row in json.loads((ROOT / "PROJECT_STATE.json").read_text())["work_packages"]
    }
    need(
        rows[a3.WP]["status"] == "PENDING"
        and all(rows[d]["status"] == "ACCEPTED_BY_F9" for d in rows[a3.WP]["dependencies"]),
        "dependencies",
    )
    changed = set(git("diff", "--name-status", BASE, "HEAD").decode().splitlines())
    overlay = set(git("diff", "--name-status", "HEAD").decode().splitlines())
    need(overlay == {"M\t" + p for p in a3.OVERLAYS}, "overlay_only")
    if environment:
        need(
            history
            and old_head == os.environ["CANDIDATE_SHA"]
            and tree == os.environ["CANDIDATE_TREE"]
            and pin == os.environ["RVC_SHORT_SOURCE_MANIFEST"],
            "identity",
        )
        need(changed == {"A\t" + path for path in NEW}, "additive_gate_only")
        need(sha(git("show", old_head + ":" + mf)) == pin, "committed_manifest")
        git("merge-base", "--is-ancestor", BASE, old_head)
    else:
        need(changed <= {"A\t" + path for path in NEW}, "ownership")
    result = a3.historical_approval() if history else {}
    previous = result.get("source")
    result.update(
        source=dict(commit=old_head, tree=tree, source_manifest=pin),
        paths=len(manifest),
        base=BASE,
        historical_short=previous,
        finite_component=a3.FINITE_COMPONENT,
    )
    return result
