"""Runtime-only cooperative deadline does not become user cancellation."""

from control_lab.core.rpc import dispatch
from tests.unit.f1.test_rust_cov_rpc import grid, req
from tests.unit.f1.test_adaptive_retained_rpc import _problem, _rollout


def test_deadline_before_first_policy_is_typed_resource_failure():
    raw = _problem(None)
    response = dispatch(req("solve", problem=raw), grid_deadline_check=lambda: True)
    assert response["result"] is None
    assert response["error"]["code"] == "RESOURCE_LIMIT"
    assert response["error"]["parameters"]["resource_reason"] == "adaptive_deadline"


def test_late_deadline_returns_usable_stationary_policy():
    raw = _problem(None)
    completed = False

    def progress(row):
        nonlocal completed
        if row["kind"] == "adaptive":
            completed = True

    response = dispatch(
        req("solve", problem=raw),
        progress=progress,
        grid_deadline_check=lambda: completed,
        cancel_check=lambda: False,
    )
    assert response["error"] is None, response["error"]
    assert response["status"] == "inconclusive"
    out = response["result"]
    assert out["status"] == "partial"
    assert out["adaptive_policy_level"] == 0 and len(out["adaptive_history"]) == 1
    assert out["adaptive_status"] == "resource_limit"
    assert out["adaptive_resource_reason"] == "adaptive_deadline"
    assert "adaptive_deadline" in response["warnings"]
    assert out["policy_status"] == "converged"
    assert out["solution_token"]
    assert _rollout(raw, out["solution_token"])["error"] is None


def test_user_cancel_wins_if_soft_deadline_also_expired():
    raw = _problem(None)
    completed = False

    def progress(row):
        nonlocal completed
        if row["kind"] == "adaptive":
            completed = True

    response = dispatch(
        req("solve", problem=raw),
        progress=progress,
        grid_deadline_check=lambda: completed,
        cancel_check=lambda: completed,
    )
    assert response["error"]["code"] == "CANCELLED"
    assert response["result"] is None


def test_deadline_seam_is_not_serialized_and_not_used_on_other_operations():
    def forbidden():
        raise AssertionError("deadline called on other operation")

    # Scope only adaptive solve; prepare and uniform solve retain historical contract.
    assert (
        dispatch(req("prepare", problem=_problem(None)), grid_deadline_check=forbidden)["error"]
        is None
    )
    assert dispatch(req("solve", problem=grid()), grid_deadline_check=forbidden)["error"] is None
    for request in (
        req("solve", problem=_problem(None), grid_deadline_check=True),
        {**req("solve", problem=_problem(None)), "grid_deadline_check": True},
    ):
        assert dispatch(request)["error"]["code"] == "VALIDATION_ERROR"
