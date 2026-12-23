"""Late typed adaptive failure is partial, with a usable previous policy."""

import pytest

from control_lab.core.rpc import dispatch
from control_lab.diagnostics import CancelledError, NumericalInconclusiveError, ValidationError
from control_lab.optimization.optimal_control import adaptive
from tests.unit.f1.test_rust_cov_rpc import req


def _problem(limit):
    return {
        "states": [
            {"name": "x", "lower": -1, "upper": 1, "unit": "m"},
            {"name": "v", "lower": -1, "upper": 1, "unit": "m/s"},
        ],
        "actions": [{"name": "u", "lower": -1, "upper": 1, "unit": "m/s²"}],
        "dynamics": ["v", "-x - 0.5*v + u"],
        "target": {"lower": [-0.25, -0.25], "upper": [0.25, 0.25]},
        "cost": {"constant": 1, "state_weights": [1, 0], "action_matrix": [[0.1]]},
        "dt": 0.125,
        "grid": {"kind": "adaptive", "points": [9, 9], "action_points": [3]},
        "options": {"max_refinements": limit},
    }


def _rollout(raw, token):
    return dispatch(
        req("rollout", problem=raw, solution_token=token, initial_state=[0.5, 0.5], horizon=0.125)
    )


def test_late_numeric_failure_retains_stationary_session_and_counts(monkeypatch):
    coarse = dispatch(req("solve", problem=_problem(0)))["result"]
    assert coarse["policy_status"] == "converged"
    raw = _problem(None)
    original = adaptive.sampled_bellman_defects
    calls = 0

    def indicators(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise NumericalInconclusiveError("late test failure")
        return original(*args, **kwargs)

    monkeypatch.setattr(adaptive, "sampled_bellman_defects", indicators)
    response = dispatch(req("solve", problem=raw), cancel_check=lambda: False)
    assert response["error"] is None, response["error"]
    assert response["status"] == "inconclusive"
    out = response["result"]
    assert out["status"] == "partial"
    assert out["stop_reason"] == out["adaptive_status"] == "numerical_inconclusive"
    assert out["policy_status"] == "converged"
    assert out["adaptive_policy_level"] == 0
    assert out["adaptive_failed_level"] == 1
    assert out["adaptive_failed_stage"] == "indicators"
    assert "late test failure" in out["adaptive_numerical_reason"]
    assert out["nodes"] == coarse["nodes"]
    assert out["iterations"] == coarse["iterations"]
    assert out["history_total"] > out["iterations"]
    assert out["plot"] == coarse["plot"]
    assert out["workspace_snapshot"]["result"]["iterations"] == coarse["iterations"]
    assert out["workspace_snapshot"]["result"]["stop_reason"] == "numerical_inconclusive"
    assert len(out["adaptive_history"]) == 1
    assert "adaptive_indicator_not_met" in response["warnings"]
    assert out["solution_token"]
    rollout = _rollout(raw, out["solution_token"])
    assert rollout["error"] is None, rollout["error"]
    assert rollout["result"]["states"]


@pytest.mark.parametrize(
    "error,code,late",
    [
        (NumericalInconclusiveError, "NUMERICAL_INCONCLUSIVE", False),
        (CancelledError, "CANCELLED", False),
        (CancelledError, "CANCELLED", True),
        (ValidationError, "VALIDATION_ERROR", False),
        (ValidationError, "VALIDATION_ERROR", True),
    ],
)
def test_adaptive_error_not_masked_without_valid_retention(monkeypatch, error, code, late):
    raw = _problem(None)
    original = adaptive.sampled_bellman_defects
    calls = 0

    def indicators(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == (2 if late else 1):
            raise error("error not retainable")
        return original(*args, **kwargs)

    monkeypatch.setattr(adaptive, "sampled_bellman_defects", indicators)
    response = dispatch(req("solve", problem=raw))
    assert response["error"]["code"] == code
    assert response["result"] is None


def test_gallery_unbounded_natural_failure_keeps_level12_policy():
    """Exact coupled 2D gallery DTO: no synthetic injected error, no cancellation."""
    capped, raw = _problem(12), _problem(None)
    baseline = dispatch(req("solve", problem=capped), cancel_check=lambda: False)
    assert baseline["error"] is None, baseline["error"]
    reference = baseline["result"]
    assert reference["adaptive_status"] == "refinement_limit"
    assert reference["policy_status"] == "converged"
    reference_rollout = _rollout(capped, reference["solution_token"])
    assert reference_rollout["error"] is None
    response = dispatch(req("solve", problem=raw), cancel_check=lambda: False)
    assert response["error"] is None, response["error"]
    out = response["result"]
    assert response["status"] == "inconclusive" and out["status"] == "partial"
    assert out["adaptive_status"] == "numerical_inconclusive"
    assert out["policy_status"] == "converged"
    assert out["adaptive_policy_level"] == 12
    assert out["adaptive_failed_level"] == 13
    assert out["adaptive_failed_stage"] == "indicators"
    assert reference["nodes"] == out["nodes"] == 57_355
    assert out["iterations"] == reference["iterations"]
    assert out["history_total"] > out["iterations"]
    assert out["plot"] == reference["plot"]
    assert out["solution_token"]
    simulation = _rollout(raw, out["solution_token"])
    assert simulation["error"] is None, simulation["error"]
    for key in ("states", "actions"):
        assert simulation["result"][key] == reference_rollout["result"][key]
