"""Adaptive level parity against COV01 Python fixture designs."""

import builtins

import numpy as np
import pytest

from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.diagnostics import NumericalInconclusiveError, ValidationError
from control_lab.optimization.optimal_control.adaptive import solve_adaptive
from control_lab.optimization.optimal_control.rust_bridge import (
    advance_transport_native,
    solve_howard_native,
)
from control_lab.optimization.optimal_control.transport import (
    build_transport,
    make_adaptive_advance,
)
from tests.performance.rust_cov_python_baseline import adaptive_case, uniform_case


@pytest.mark.parametrize(
    "d,counts",
    [
        (1, [(5, 4), (7, 6), (9, 8)]),
        (2, [(49, 72), (64, 102), (120, 209)]),
        (3, [(125, 64), (245, 144), (539, 360)]),
    ],
)
def test_adaptive_full_cycle_matches_cold_python_baseline(d, counts, monkeypatch):
    raw = adaptive_case() if d == 2 else uniform_case(d)
    raw["grid"]["kind"] = "adaptive"
    raw["options"] = {"max_refinements": 2, "adaptive_tolerance": 0.01 if d == 2 else 1e-6}
    p = OptimalControlProblem.from_dict(raw)
    py = solve_adaptive(p)
    report = {}
    imported = builtins.__import__

    def guard(name, *args, **kwargs):
        if name in ("ctypes", "rust_bridge") or name.endswith(".rust_bridge"):
            pytest.fail("Injected adaptive route tried to import the native bridge.")
        return imported(name, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(builtins, "__import__", guard)
        rust = solve_adaptive(
            p,
            engine="rust_wasm",
            advance_kernel=advance_transport_native,
            howard_kernel=solve_howard_native,
            rust_report=report,
        )
    assert rust.status == py.status == "refinement_limit"
    assert [(level.nodes, level.cells) for level in rust.history] == counts
    np.testing.assert_allclose(
        [level.sampled_defect for level in rust.history],
        [level.sampled_defect for level in py.history],
        atol=1e-8,
        rtol=0,
    )
    np.testing.assert_array_equal(rust.transport.mesh.nodes, py.transport.mesh.nodes)
    np.testing.assert_array_equal(rust.solution.policy, py.solution.policy)
    np.testing.assert_allclose(rust.solution.values, py.solution.values, atol=1e-8, rtol=0)
    assert report["hybrid_advance_transport_tables"] == report["rust_howard_solves"] == 3
    assert "rust_transport_tables" not in report
    for row in report["adaptive_levels"]:
        stages = row["stages"]
        assert stages["transport"]["rust_advance_calls"] > 0
        assert stages["indicators"]["rust_advance_calls"] > 0
        assert stages["howard"]["rust_solves"] == 1


def test_native_advance_distinguishes_eval_error_and_domain_exit():
    raw = uniform_case(1)
    raw["grid"]["kind"] = "adaptive"
    raw["dynamics"] = ["u+.001/(x0-.5)"]
    p = OptimalControlProblem.from_dict(raw)
    lo, hi = np.array([-1.0]), np.array([1.0])
    bridge = make_adaptive_advance(p, lo, hi, None, advance_transport_native, None, {})
    with pytest.raises(ValidationError):
        bridge(np.array([[0.5]]), np.array([[0.0, 0.0]]))
    raw["dynamics"] = ["u"]
    p = OptimalControlProblem.from_dict(raw)
    bridge = make_adaptive_advance(p, lo, hi, None, advance_transport_native, None, {})
    r = bridge(np.array([[1.0]]), np.array([[1.0, 0.0]]))
    assert r["picard_failures"] == 0 and not r["admissible"][0, 0]


def test_adaptive_advance_stiff_refuses_forced_and_recovers_auto():
    raw = uniform_case(1)
    raw["grid"]["kind"] = "adaptive"
    raw["dynamics"] = ["-20*x0+u"]
    p = OptimalControlProblem.from_dict(raw)
    ref = build_transport(p)
    report = {}
    bridge = make_adaptive_advance(
        p, ref.mesh.lower, ref.mesh.upper, None, advance_transport_native, None, report
    )
    with pytest.raises(NumericalInconclusiveError):
        build_transport(p, engine="rust_wasm", adaptive_advance=bridge, rust_report=report)
    assert "python_transport_tables" not in report
    t = build_transport(p, engine="auto", adaptive_advance=bridge, rust_report=report)
    np.testing.assert_array_equal(t.costs, ref.costs)
    assert report["python_transport_tables"] == 1


def test_advance_rejects_malformed_result_and_observes_cancellation():
    from control_lab.diagnostics import CancelledError

    p = OptimalControlProblem.from_dict(adaptive_case())
    lo, hi = -np.ones(2), np.ones(2)
    x, u = np.zeros((1, 2)), np.zeros((1, 1))

    malformed = make_adaptive_advance(
        p,
        lo,
        hi,
        None,
        lambda *a, **k: {"picard_failures": 0},
        None,
        {},
    )
    with pytest.raises(ValidationError, match="Forma"):
        malformed(x, u)

    def forbidden(*args, **kwargs):
        pytest.fail("cancelled request entered Rust")

    cancelled = make_adaptive_advance(p, lo, hi, None, forbidden, lambda: True, {})
    with pytest.raises(CancelledError):
        cancelled(x, u)


def test_indicator_batches_reach_pair_limit_and_keep_action_order():
    from control_lab.optimization.optimal_control.adaptive import _sampled_residuals
    from control_lab.optimization.optimal_control.adaptive_tensor import AdaptiveTensorMesh

    raw = uniform_case(1)
    raw["grid"]["kind"] = "adaptive"
    p = OptimalControlProblem.from_dict(raw)
    t = build_transport(p, AdaptiveTensorMesh.from_problem(p))
    probes = np.full((4096, 1), 0.5)
    commands = []
    sizes = []

    def advance(nodes, actions):
        shape = (len(nodes), len(actions))
        commands.extend(actions)
        sizes.append(int(np.prod(shape)))
        return dict(
            admissible=np.ones(shape, dtype=bool),
            costs=np.full(shape, p.dt),
            next_states=np.broadcast_to(nodes[:, None, :], (*shape, 1)),
        )

    _sampled_residuals(p, t, np.zeros(len(t.mesh.nodes)), probes, len(probes), None, advance)
    assert sizes == [8192, 8192, 8192, 8192, 4096]
    np.testing.assert_array_equal(commands, t.actions)
