"""MAX03 private Worker witness; the public capability remains inactive until F1."""

import json

import pytest

from tests.unit.f6.test_rust_cov_gpi import large_box
from tests.unit.f6.test_ellipsoid_gpi_native import problem
from tests.unit.f7.rust_cov_bridge_browser import private_worker


@pytest.mark.parametrize("name", ["box", "point"])
def test_private_gn_rk4_bridge_uses_real_box_and_point_science(name):
    # The bridge configures exactly one dynamics graph per Worker task. Do not
    # reuse a session across distinct plants, even when their dimensions match.
    p = (
        large_box(6, 2, None)
        if name == "box"
        else problem("quadratic", gn=True, selector="enumeration")[0]
    )
    fixtures = json.dumps({name: p.to_dict()})
    python = """
import json
import numpy as np
from control_lab.core.meshless import MeshlessProblem
from control_lab.optimization.optimal_control.meshless_gpi import train_meshless_gpi
"""
    python += f"fixtures = json.loads({fixtures!r})\n"
    python += """
g = _cl_stage_kernels
evidence = {}
for name, raw in fixtures.items():
    problem = MeshlessProblem.from_dict(raw)
    base = dict(g["rust_gpi_kernels"])
    if name == "point":
        base.update(ellipsoid_gpi=True, terminal_fn=g["terminal_kernel"])
    # Same private transport, unchanged request, only the internal feature gate changes.
    old = train_meshless_gpi(problem, rust_gpi_kernels=base)
    new = train_meshless_gpi(problem, rust_gpi_kernels={**base, "conventional_gn_batches": True})
    a, b = old["gpi_kernel_counts"], new["gpi_kernel_counts"]
    assert a.get("gn_batched_rk4_rows", 0) == 0
    assert 0 < b["gn_batched_rk4_rows"] <= b["rust_rk4_rows"]
    assert 0 < b["gn_batched_rk4_batches"] < b["gn_batched_rk4_rows"]
    assert b["gn_stencil_requests"] + b["gn_trial_requests"] == a["python_gn_rk4_rows"], (name, a, b)
    assert b["gn_accepted_rows"] > 0
    for net in ("critic", "actor"):
        for key in ("weights", "biases"):
            for x, y in zip(old[net][key], new[net][key], strict=True):
                np.testing.assert_allclose(x, y, atol=1e-8, rtol=1e-8)
    for x, y in zip(old["diagnostic"]["runs"], new["diagnostic"]["runs"], strict=True):
        for key in ("times", "states", "actions"):
            np.testing.assert_allclose(x[key], y[key], atol=1e-8, rtol=1e-8)
        assert x["stop_reason"] == y["stop_reason"]
    raw["use_gauss_newton"] = False
    off = train_meshless_gpi(
        MeshlessProblem.from_dict(raw), rust_gpi_kernels={**base, "conventional_gn_batches": True}
    )
    assert "gn_batched_rk4_rows" not in off["gpi_kernel_counts"]
    evidence[name] = {"baseline": a, "batched": b, "gn_off": off["gpi_kernel_counts"]}
json.dumps(evidence, allow_nan=False)
"""
    data = private_worker(python)
    assert data["result"].keys() == {name}
    assert bool(data["scientific"]["terminal"]["calls"]) == (name == "point")
    assert data["scientific"]["sim"]["calls"] == 0
    op = "rk4" if name == "box" else "retained_rk4"
    rows = sum(data[stage].get(f"bridge_{op}_rows", 0) for stage in ("actor", "critic"))
    assert rows >= data["result"][name]["batched"]["gn_batched_rk4_rows"] > 0
