"""Point-grid RPC seam; actual Wasm verification belongs to the Worker fixture."""

from dataclasses import asdict

import numpy as np
import pytest

from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.core.rpc import dispatch
from control_lab.diagnostics import CancelledError, ResourceLimitError, ValidationError
from control_lab.optimization.optimal_control.policy import solve_policy
from tests.unit.f1.test_optimal_control_contract import problem
from tests.unit.f1.test_rust_cov_rpc import forbidden, req


@pytest.fixture(params=["uniform", "adaptive"])
def point_bundle(request):
    raw = problem(
        target={"kind": "point_lqr", "point": [0.0], "terminal_value": "quadratic"},
        cost={"constant": 1.0, "state_weights": [1.0], "action_matrix": [[1.0]]},
        grid={"kind": request.param, "points": [17], "action_points": [3]},
        options={"max_refinements": 1},
    )
    calls = []
    classifications = set()
    config = OptimalControlProblem.from_dict(raw)

    def advance(*_args, x_lo, x_hi, nodes, actions, dt):
        calls.append("advance")
        end = nodes[:, None, :] + dt * actions[None, :, :]
        admissible = ((x_lo <= end) & (end <= x_hi)).all(-1)
        return dict(
            next_states=end,
            costs=dt
            * (1 + (nodes[:, None, 0] ** 2 + end[..., 0] ** 2) / 2 + actions[None, :, 0] ** 2),
            admissible=admissible,
            picard_failures=0,
        )

    def terminal(x, center, trim, active, p, k, lower, upper, rho, quadratic):
        assert quadratic
        calls.append("terminal")
        e = x[:, active] - center[active]
        v = np.einsum("ni,ij,nj->n", e, p, e)
        h = v / (1 + v)
        u = trim - e @ k.T
        mask = v <= rho
        classifications.update(mask.tolist())
        g = np.zeros_like(x)
        g[:, active] = 2 * (e @ p) / (1 + v[:, None]) ** 2
        return np.column_stack([v, h, mask, ((lower <= u) & (u <= upper)).all(1)]), u, g

    def howard(table, *, initial_values, **_kwargs):
        calls.append("howard")
        assert np.isfinite(table.terminal_successors).any()
        assert np.isnan(table.terminal_successors).any()
        assert np.any(table.terminal_nodes > 0)
        s = solve_policy(config, table, initial_values=initial_values)
        return dict(
            values=s.values,
            policy=s.policy,
            status=s.status,
            history=[asdict(row) for row in s.history],
            cycle_period=s.cycle_period,
        )

    return (
        raw,
        {
            "stages_attempted": True,
            "advance": advance,
            "howard": howard,
            "terminal_kernel": terminal,
            "transport": forbidden,
        },
        calls,
        classifications,
    )


def test_point_grid_dispatch_requires_and_executes_all_components(point_bundle):
    raw, bridge, calls, classifications = point_bundle
    auto = dispatch(req("solve", problem=raw, engine="auto"), grid_rust_kernels=bridge)["result"]
    provenance = auto["engine_provenance"]
    assert provenance["fallback_reason"] == "auto_profile_not_promoted"
    assert not provenance["executed_in_rust"]
    assert calls == []
    forced = dispatch(req("solve", problem=raw, engine="rust_wasm"), grid_rust_kernels=bridge)
    assert forced["error"] is None, forced["error"]
    actual = forced["result"]
    assert classifications == {True, False}
    counts = actual["engine_provenance"]["operation_counts"]
    assert counts["rust_advance_calls"] == calls.count("advance") > 0
    assert counts["rust_howard_solves"] == calls.count("howard") > 0
    assert counts["rust_terminal_batches"] == calls.count("terminal") > 0
    assert counts["python_stencil_transport_tables"] == counts["rust_howard_solves"]
    assert actual["engine_provenance"]["engine_effective"] == "hybrid"
    assert "rust_transport_tables" not in counts
    for key in ("status", "stop_reason", "nodes", "config_hash", "target_lqr"):
        assert actual[key] == auto[key]
    assert actual["residual"] == pytest.approx(auto["residual"], abs=1e-12)
    for level in actual["adaptive_history"]:
        assert level["operation_counts"]["rust_advance_calls"] > 0
        assert level["operation_counts"]["rust_howard_solves"] > 0
        assert level["operation_counts"]["rust_terminal_rows"] > 0


@pytest.mark.parametrize("missing", ["advance", "howard", "terminal_kernel"])
def test_no_terminal_only_claim_when_missing_main_or_terminal(point_bundle, missing):
    raw, bridge, calls, _ = point_bundle
    bridge.pop(missing)
    result = dispatch(req("solve", problem=raw, engine="rust_wasm"), grid_rust_kernels=bridge)
    assert result["error"]["code"] == "UNSUPPORTED_MODEL"
    assert result["error"]["parameters"]["reason"] == "wasm_unavailable"
    assert calls == []


@pytest.mark.parametrize(
    "error,code",
    [
        (None, "NUMERICAL_INCONCLUSIVE"),
        (ValidationError, "VALIDATION_ERROR"),
        (ResourceLimitError, "RESOURCE_LIMIT"),
        (CancelledError, "CANCELLED"),
    ],
)
def test_failed_point_grid_advance_never_runs_howard_or_retries(point_bundle, error, code):
    raw, bridge, calls, _ = point_bundle

    def fail(*_args, **_kwargs):
        calls.append("advance")
        if error is not None:
            raise error("fixture failure")
        return {"picard_failures": 1}

    bridge["advance"] = fail
    result = dispatch(req("solve", problem=raw, engine="rust_wasm"), grid_rust_kernels=bridge)
    assert result["error"]["code"] == code
    assert calls.count("advance") == 1
    assert "howard" not in calls
    assert result["result"] is None
