"""Coverage closure at the real Worker boundary, without stubs or default-mode credit."""

import subprocess
import sys

import numpy as np
import pytest

from tests.performance.rust_cov_python_baseline import adaptive_case, uniform_case
from tests.unit.f7 import rust_cov_route_browser as live


def grid_cases():
    for n in range(1, 6):
        yield f"uniform-{n}d", uniform_case(n)
    yield "adaptive-local-2d", adaptive_case()
    for n in (1, 3):
        problem = uniform_case(n)
        problem["grid"]["kind"] = "adaptive"
        problem["options"] = dict(max_refinements=2, adaptive_tolerance=1e-6)
        yield f"adaptive-tensor-{n}d", problem


def grid_compare(reference, candidate, adaptive):
    for key in ("nodes", "actions", "policy_status", "adaptive_status"):
        assert candidate[key] == reference[key], key
    assert candidate["residual"] == pytest.approx(reference["residual"], abs=1e-8, rel=0)
    for expected, observed in zip(
        reference["adaptive_history"], candidate["adaptive_history"], strict=True
    ):
        for key in ("level", "nodes", "cells"):
            assert observed[key] == expected[key], key
        assert observed["sampled_defect"] == pytest.approx(
            expected["sampled_defect"], abs=1e-8, rel=0
        )
    assert len(candidate["adaptive_history"]) == (3 if adaptive else 0)
    plot = reference["plot"]
    other = candidate["plot"]
    if plot is not None:
        assert plot.keys() == other.keys()
        for key in ("x", "y", "interpolation"):
            assert plot[key] == other[key]
        np.testing.assert_allclose(plot["values"], other["values"], atol=1e-8, rtol=0)
        if plot["mesh"] is not None:
            for key in ("nodes", "triangles"):
                assert plot["mesh"][key] == other["mesh"][key]
            np.testing.assert_allclose(
                plot["mesh"]["values"], other["mesh"]["values"], atol=1e-8, rtol=0
            )
    else:
        assert other is None


@pytest.mark.parametrize(
    "profile,problem",
    [pytest.param(profile, case, id=profile) for profile, case in grid_cases()],
)
def test_actual_grid_profile(browser_harness, profile, problem):
    h = browser_harness
    modes = ("python", "rust_wasm", "auto")
    off_nodes = [
        [sign * (0.34 + 0.02 * i) for i in range(len(problem["states"]))] for sign in (-1, 1)
    ]
    solves, rollout = {}, {}
    for engine in modes:
        s = live.result(live.send(h, "solve", problem, engine))
        assert s["solution_token"] and s["policy_status"] == "converged", s["stop_reason"]
        p = s["engine_provenance"]
        expected = (
            "python"
            if engine == "python"
            else "hybrid"
            if profile.startswith("adaptive")
            else "rust_wasm"
        )
        assert p["engine_requested"] == engine and p["engine_effective"] == expected, p
        assert p["executed_in_rust"] == (engine != "python"), p
        if engine != "python":
            counter = (
                "rust_howard_solves" if profile.startswith("adaptive") else "rust_transport_tables"
            )
            assert p["operation_counts"][counter] > 0
        solves[engine] = s
        rollout[engine] = []
        for x in off_nodes:
            out = live.result(
                live.send(
                    h,
                    "rollout",
                    problem,
                    engine,
                    solution_token=s["solution_token"],
                    initial_state=x,
                    horizon=0.75,
                    step=0.0625,
                )
            )
            r = out["engine_provenance"]
            assert out["actions"], (profile, x, out)
            assert r["engine_requested"] == engine
            assert r["engine_effective"] == ("hybrid" if engine == "rust_wasm" else "python"), r
            assert r["executed_in_rust"] == (engine == "rust_wasm"), r
            if engine == "rust_wasm":
                assert r["operation_counts"]["rust_sim_ok_rows"] > 0, r
            rollout[engine].append(out)
    reference = solves["python"]
    for engine in modes[1:]:
        grid_compare(reference, solves[engine], profile.startswith("adaptive"))
        for py, candidate in zip(rollout["python"], rollout[engine], strict=True):
            for key in ("actions", "stop_reason"):
                assert candidate[key] == py[key], (profile, key, py, candidate)
            for key in ("times", "states", "initial_value", "accumulated_cost"):
                np.testing.assert_allclose(candidate[key], py[key], atol=1e-8, rtol=1e-7)
    h.record(
        f"cov15-off-node-{profile}",
        {
            "input": problem,
            "initial_states": off_nodes,
            "solve": {
                name: {
                    key: result[key]
                    for key in (
                        "policy_status",
                        "adaptive_status",
                        "stop_reason",
                        "residual",
                        "plot",
                        "engine_provenance",
                    )
                }
                for name, result in solves.items()
            },
            "rollout": rollout,
        },
    )


@pytest.mark.parametrize(
    "journey",
    [
        live.test_grid_rollout_explicit_only,
        live.test_both_gpi_and_explicit_diagnose,
        live.test_point_terminal_and_refusal,
        live.test_harmonic_vi_frozen_actor_e,
        live.test_explicit_cancel_and_new_rollout_lease,
        live.test_point_meshless_terminal_train_and_diagnose,
    ],
    ids=lambda f: f.__name__.removeprefix("test_"),
)
def test_production_worker_routes(browser_harness, journey):
    journey(browser_harness)


def test_missing_binary_fails_closed_and_auto_is_honest():
    # The negative fixture serves a genuinely separate origin; Playwright's
    # synchronous launcher cannot nest it inside the positive module fixture.
    test = "tests/unit/f7/rust_cov_route_absent_browser.py"
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", test], capture_output=True, text=True
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


@pytest.mark.parametrize("engine", ["python", "auto", "rust_wasm"])
def test_grid_budget_rejects_before_policy_or_fallback(browser_harness, engine):
    case = uniform_case(5)
    case["grid"].update(points=[101] * 5, profile="mobile")
    response = live.send(browser_harness, "prepare", case, engine)
    assert response["error"]["code"] == "RESOURCE_LIMIT", response
    assert response["error"]["parameters"]["nodes"] == 101**5
    assert response["result"] is None
