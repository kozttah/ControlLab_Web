"""Apply the two previously accepted byte-exact guards in a temporary gate checkout."""

from pathlib import Path
import runpy

ROOT = Path(__file__).resolve().parents[3]
recipe = runpy.run_path(
    str(ROOT / "tests/performance/webgpu_rvc_finite_guard/candidate_overlay.py")
)
for path, role in (
    ("web/worker/optimal_webgpu_actor_c_term.ts", "c"),
    ("web/worker/optimal_webgpu_actor_c_term_shared.ts", "shared"),
):
    p = ROOT / path
    p.write_bytes(recipe["build"](role, p.read_bytes()))
