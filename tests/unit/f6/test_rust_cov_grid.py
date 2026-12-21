"""Numeric transport/Howard seam: frozen Python oracle and trusted kernel adapter."""

from __future__ import annotations

import numpy as np
import pytest

from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.diagnostics import NumericalInconclusiveError, ValidationError
from control_lab.optimization.optimal_control.policy import solve_policy
from control_lab.optimization.optimal_control.rust_bridge import (
    build_transport_uniform_native,
    solve_howard_native,
)
from control_lab.optimization.optimal_control.transport import build_transport


def problem():
    return OptimalControlProblem.from_dict(
        {
            "states": [dict(name="x", lower=-1, upper=1), dict(name="v", lower=-1, upper=1)],
            "actions": [dict(name="u", lower=-1, upper=1), dict(name="z", lower=-1, upper=1)],
            "dynamics": ["-.3*x+u", "-.4*v+.2*x+z"],
            "target": {"lower": [-0.2, -0.2], "upper": [0.2, 0.2]},
            "dt": 0.125,
            "cost": "1+.5*x^2+.1*u^2",
            "grid": {"kind": "uniform", "points": [7, 7], "action_points": [3, 3]},
        }
    )


def test_numeric_injection_matches_python_oracle_and_skips_absorbing_nodes(monkeypatch):
    p = problem()
    py = build_transport(p)
    sol = solve_policy(p, py)

    def forbidden():
        pytest.fail("Injected kernel must not probe/load the native backend.")

    monkeypatch.setattr(
        "control_lab.optimization.optimal_control.rust_bridge.native_lib_available", forbidden
    )
    report = {}

    def uniform(*args, **kwargs):
        np.testing.assert_array_equal(kwargs["nodes"], py.mesh.nodes[~py.mesh.target_mask])
        np.testing.assert_array_equal(kwargs["actions"], py.actions)
        return build_transport_uniform_native(*args, **kwargs)

    table = build_transport(p, engine="rust_wasm", transport_kernel=uniform, rust_report=report)
    final = solve_policy(
        p, table, engine="rust_wasm", howard_kernel=solve_howard_native, rust_report=report
    )
    assert report == {"rust_transport_tables": 1, "rust_howard_solves": 1}
    np.testing.assert_array_equal(table.admissible, py.admissible)
    np.testing.assert_allclose(table.costs, py.costs, atol=1e-11)
    np.testing.assert_allclose(final.values, sol.values, atol=1e-9)
    np.testing.assert_array_equal(final.policy, sol.policy)
    assert final.status == sol.status
    assert abs(final.history[-1].bellman_residual - sol.history[-1].bellman_residual) < 1e-9


def test_injection_refuses_or_falls_back_on_picard_failure():
    p = problem()

    def failed(*args, **kwargs):
        return {"picard_failures": 1}

    report = {}
    py = build_transport(p)
    auto = build_transport(p, engine="auto", transport_kernel=failed, rust_report=report)
    np.testing.assert_array_equal(auto.costs, py.costs)
    assert report["python_transport_tables"] == 1
    assert "picard" in report["fallback_reason"]
    with pytest.raises(NumericalInconclusiveError):
        build_transport(p, engine="rust_wasm", transport_kernel=failed)

    with pytest.raises(ValidationError):
        build_transport(
            p, engine="rust_wasm", transport_kernel=lambda *a, **k: {"picard_failures": 0}
        )
    with pytest.raises(ValidationError):
        solve_policy(p, py, engine="rust_wasm", howard_kernel=lambda *a, **k: {})


def test_fake_browser_adapters_never_import_ctypes_bridge(monkeypatch):
    import builtins
    from dataclasses import asdict

    p = problem()
    table = build_transport(p)
    solution = solve_policy(p, table)
    rows = ~table.mesh.target_mask
    original = builtins.__import__

    def guard(name, *args, **kwargs):
        if name in ("ctypes", "rust_bridge") or name.endswith(".rust_bridge"):
            pytest.fail(f"Browser-route contract imported {name}.")
        return original(name, *args, **kwargs)

    def uniform(*_args, **_kwargs):
        return {
            "picard_failures": 0,
            "indices": table.indices[rows],
            "weights": table.weights[rows],
            "costs": table.costs[rows],
            "admissible": table.admissible[rows],
            "terminal_successors": None,
        }

    def howard(t, **_kw):
        np.testing.assert_array_equal(t.costs, table.costs)
        return {
            "values": solution.values,
            "policy": solution.policy,
            "status": solution.status,
            "history": [asdict(h) for h in solution.history],
            "cycle_period": solution.cycle_period,
        }

    monkeypatch.setattr(builtins, "__import__", guard)
    injected = build_transport(p, engine="rust_wasm", transport_kernel=uniform)
    final = solve_policy(p, injected, engine="rust_wasm", howard_kernel=howard)
    np.testing.assert_array_equal(final.values, solution.values)


@pytest.mark.parametrize("singular", ["cost", "dynamics"])
@pytest.mark.parametrize("engine", ["auto", "rust_wasm"])
def test_active_singularity_is_not_an_inadmissible_transition(singular, engine):
    raw = {
        "states": [dict(name="x", lower=-1, upper=1)],
        "actions": [dict(name="u", lower=-1, upper=1)],
        "dynamics": ["u" if singular == "cost" else "u+.001/(x-.25)"],
        "target": {"lower": [-0.12], "upper": [0.12]},
        "dt": 0.125,
        "cost": "1+.001/(x-.25)^2" if singular == "cost" else "1",
        "grid": {"kind": "uniform", "points": [9], "action_points": [3]},
    }
    p = OptimalControlProblem.from_dict(raw)
    with pytest.raises(ValidationError):
        build_transport(p)
    with pytest.raises(ValidationError):
        build_transport(p, engine=engine, transport_kernel=build_transport_uniform_native)
    raw["target"] = {"lower": [0.24], "upper": [0.26]}
    p = OptimalControlProblem.from_dict(raw)
    pure = build_transport(p)
    rust = build_transport(p, engine=engine, transport_kernel=build_transport_uniform_native)
    np.testing.assert_array_equal(pure.admissible, rust.admissible)
    np.testing.assert_allclose(pure.costs, rust.costs)


def test_howard_cannot_claim_convergence_without_a_real_policy():
    p = problem()
    t = build_transport(p)
    n = len(t.mesh.nodes)
    bogus = dict(
        values=np.zeros(n),
        policy=np.full(n, -1, dtype=np.int32),
        status="converged",
        history=[],
        cycle_period=None,
    )
    with pytest.raises(ValidationError):
        solve_policy(p, t, engine="rust_wasm", howard_kernel=lambda *a, **k: bogus)
    valid = solve_howard_native(
        t, tol=p.tolerance, max_pi=p.max_policy_iterations, max_vi=p.max_value_iterations
    )
    valid["values"][~t.mesh.target_mask] = 0.0
    valid["history"][-1]["mean_value"] = valid["values"].mean().item()
    valid["history"][-1]["saturated_fraction"] = float(np.mean(valid["values"] == 1))
    with pytest.raises(ValidationError, match="resíduo"):
        solve_policy(p, t, engine="rust_wasm", howard_kernel=lambda *a, **k: valid)


def test_real_picard_provenance_only_records_completed_recovery():
    raw = {
        "states": [dict(name="x", lower=-1, upper=1)],
        "actions": [dict(name="u", lower=-1, upper=1)],
        "dynamics": ["-20*x+u"],
        "target": {"lower": [-0.12], "upper": [0.12]},
        "dt": 0.125,
        "grid": {"kind": "uniform", "points": [5], "action_points": [3]},
    }
    p = OptimalControlProblem.from_dict(raw)
    forced = {}
    with pytest.raises(NumericalInconclusiveError):
        build_transport(
            p,
            engine="rust_wasm",
            transport_kernel=build_transport_uniform_native,
            rust_report=forced,
        )
    assert "python_transport_tables" not in forced
    assert "python_transport_fallback_attempts" not in forced
    assert "recovered" not in forced["fallback_reason"]
    auto = {}
    recovered = build_transport(
        p, engine="auto", transport_kernel=build_transport_uniform_native, rust_report=auto
    )
    np.testing.assert_array_equal(recovered.costs, build_transport(p).costs)
    assert auto["python_transport_tables"] == auto["python_transport_fallback_attempts"] == 1
    assert auto["fallback_reason"].endswith("_recovered_python")

    raw.update(dynamics=["u+0/(x-.25)"], dt=0.25)
    p = OptimalControlProblem.from_dict(raw)
    failed = {}
    with pytest.raises((ValidationError, NumericalInconclusiveError)):
        build_transport(
            p, engine="auto", transport_kernel=build_transport_uniform_native, rust_report=failed
        )
    assert failed["python_transport_fallback_attempts"] == 1
    assert "python_transport_tables" not in failed
    assert "recovered" not in failed["fallback_reason"]


def test_howard_accepts_valid_saturated_zero_sweep_and_rejects_false_history():
    p = OptimalControlProblem.from_dict(
        {
            "states": [dict(name="x", lower=-1, upper=1)],
            "actions": [dict(name="u", lower=-1, upper=1)],
            "dynamics": ["0"],
            "target": {"lower": [0], "upper": [0]},
            "dt": 0.125,
            "grid": {"kind": "uniform", "points": [17], "action_points": [3]},
        }
    )
    py = solve_policy(p, build_transport(p))
    t = build_transport(p, engine="rust_wasm", transport_kernel=build_transport_uniform_native)
    result = solve_policy(p, t, engine="rust_wasm", howard_kernel=solve_howard_native)
    assert result.status == py.status == "converged"
    assert result.history[0].value_iterations == py.history[0].value_iterations == 0
    assert result.history[0].saturated_fraction == pytest.approx(16 / 17)
    np.testing.assert_array_equal(result.values, py.values)
    np.testing.assert_array_equal(result.policy, py.policy)

    def false_residual(*args, **kwargs):
        report = solve_howard_native(*args, **kwargs)
        report["history"][0]["fixed_residual"] = p.tolerance / 2
        return report

    with pytest.raises(ValidationError, match="zero iterações"):
        solve_policy(p, t, engine="rust_wasm", howard_kernel=false_residual)


def test_howard_zero_sweeps_requires_no_supported_nonterminal_nodes():
    p = problem()
    t = build_transport(p)

    def forged(*args, **kwargs):
        report = solve_howard_native(*args, **kwargs)
        report["history"][-1].update(value_iterations=0, fixed_residual=0.0, value_span=0.0)
        return report

    with pytest.raises(ValidationError, match="suporte"):
        solve_policy(p, t, engine="rust_wasm", howard_kernel=forged)
