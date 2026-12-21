"""Adaptive RPC ownership seam, no native library required."""

from dataclasses import asdict

import numpy as np
import pytest

from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.core.rpc import dispatch
from control_lab.diagnostics import CancelledError, ResourceLimitError, ValidationError
from control_lab.optimization.optimal_control.policy import solve_policy
from tests.unit.f1.test_optimal_control_contract import problem as make_problem
from tests.unit.f1.test_rust_cov_rpc import req


def case():
    p = make_problem(
        grid={"kind": "adaptive", "points": [5], "action_points": [3], "profile": "desktop"},
        target={"lower": [-0.12], "upper": [0.12]},
        options={"max_refinements": 2, "adaptive_tolerance": 1e-6},
    )
    return p


@pytest.fixture
def bridge():
    p = OptimalControlProblem.from_dict(case())
    copies = dict.fromkeys(
        (
            "advance_input_bytes",
            "advance_output_bytes",
            "howard_input_bytes",
            "howard_output_bytes",
            "howard_warm_starts",
        ),
        0,
    )

    def advance(*args, x_lo, x_hi, nodes, actions, dt):
        y = nodes[:, None, :] + dt * actions[None, :, :]
        adm = np.all((y >= x_lo) & (y <= x_hi), axis=-1)
        g = np.full(adm.shape, dt)
        copies["advance_input_bytes"] += nodes.nbytes + actions.nbytes
        copies["advance_output_bytes"] += y.nbytes + adm.nbytes + g.nbytes
        return dict(picard_failures=0, admissible=adm, next_states=y, costs=g)

    def howard(table, *, initial_values=None, **kwargs):
        s = solve_policy(p, table, initial_values=initial_values)
        copies["howard_input_bytes"] += table.indices.nbytes
        copies["howard_output_bytes"] += s.values.nbytes
        copies["howard_warm_starts"] += int(initial_values is not None)
        return dict(
            values=s.values,
            policy=s.policy,
            status=s.status,
            history=[asdict(row) for row in s.history],
            cycle_period=s.cycle_period,
        )

    return {"advance": advance, "howard": howard, "copy_counts": lambda: dict(copies)}, copies


def test_adaptive_route_completes_two_refinements_and_counts_host_and_rust(bridge):
    kernels, copies = bridge
    raw = case()
    baseline = dispatch(req("solve", problem=raw))["result"]
    preparation = dispatch(
        req("prepare", problem=raw, engine="rust_wasm"), grid_rust_kernels=kernels
    )["result"]
    assert preparation["engine_capabilities"]["supported_stages"] == ["advance", "howard"]
    assert not any(copies.values())
    solved = dispatch(req("solve", problem=raw, engine="rust_wasm"), grid_rust_kernels=kernels)
    assert solved["error"] is None, solved["error"]
    result = solved["result"]
    history = result["adaptive_history"]
    assert len(history) == 3
    assert [(r["nodes"], r["sampled_defect"]) for r in history] == [
        (r["nodes"], r["sampled_defect"]) for r in baseline["adaptive_history"]
    ]
    assert [r["level"] for r in result["adaptive_engine_levels"]] == [0, 1, 2]
    prov = result["engine_provenance"]
    assert prov["engine_effective"] == "hybrid"
    for r in history:
        assert r["operation_counts"]["rust_howard_solves"] == 1
        assert r["operation_counts"]["rust_advance_calls"] > 0
        assert r["operation_counts"]["python_stencil_transport_tables"] == 1
    assert sum(r["wasm_copies"]["howard_warm_starts"] for r in history) == 2
    assert (
        sum(r["wasm_copies"]["advance_input_bytes"] for r in history)
        == copies["advance_input_bytes"]
    )


def test_adaptive_missing_bridge_refuses_forced_and_auto_runs_python():
    raw = case()
    marker = {"adaptive_attempted": True}
    forced = dispatch(req("solve", engine="rust_wasm", problem=raw), grid_rust_kernels=marker)
    assert forced["error"]["code"] == "UNSUPPORTED_MODEL"
    auto = dispatch(req("solve", engine="auto", problem=raw), grid_rust_kernels=marker)["result"]
    prov = auto["engine_provenance"]
    assert not prov["executed_in_rust"] and prov["fallback_reason"] == "wasm_unavailable"
    assert prov["operation_counts"]["python_howard_solves"] == len(auto["adaptive_history"])


@pytest.mark.parametrize(
    "exception,code",
    [
        (ValidationError, "VALIDATION_ERROR"),
        (CancelledError, "CANCELLED"),
        (ResourceLimitError, "RESOURCE_LIMIT"),
    ],
)
def test_hard_adaptive_errors_do_not_repeat_or_reach_howard(bridge, exception, code):
    kernels, copies = bridge
    calls = []

    def stop(*args, **kwargs):
        calls.append(1)
        raise exception("adapter stopped")

    kernels["advance"] = stop
    result = dispatch(req("solve", engine="auto", problem=case()), grid_rust_kernels=kernels)
    assert result["error"]["code"] == code
    assert calls == [1] and not any(copies.values())


def test_adaptive_picard_recovers_only_in_auto(bridge):
    kernels, _ = bridge
    base_advance = kernels["advance"]
    attempts = 0

    def picard_once(*args, **kwargs):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return {"picard_failures": 1}
        return base_advance(*args, **kwargs)

    kernels["advance"] = picard_once
    auto = dispatch(req("solve", engine="auto", problem=case()), grid_rust_kernels=kernels)
    assert auto["error"] is None, auto["error"]
    r = auto["result"]
    assert r["engine_provenance"]["fallback_reason"] == "picard_failures_1_recovered_python"
    assert r["adaptive_history"][0]["operation_counts"]["python_transport_tables"] == 1
    assert r["adaptive_history"][0]["operation_counts"]["rust_advance_calls"] > 1
    attempts = 0
    forced = dispatch(req("solve", engine="rust_wasm", problem=case()), grid_rust_kernels=kernels)
    assert forced["error"]["code"] == "NUMERICAL_INCONCLUSIVE"
    assert attempts == 1
