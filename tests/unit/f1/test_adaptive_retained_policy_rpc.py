"""RPC must not assign a rollout token to a rejected adaptive refinement."""

from copy import deepcopy

from tests.unit.f1.test_rust_cov_rpc import req
from control_lab.core.rpc import dispatch


def contour():
    return {
        "states": [dict(name=x, lower=-1, upper=1) for x in ("x", "v")],
        "actions": [dict(name="u", lower=-1, upper=1)],
        "dynamics": ["u", "0"],
        "target": {"lower": [0, -0.25], "upper": [0, 0.25]},
        "cost": "",
        "dt": 0.125,
        "grid": {
            "kind": "adaptive",
            "points": [17, 9],
            "action_points": [3],
            "profile": "mobile",
        },
        "options": {"adaptive_tolerance": 0.02, "max_refinements": None},
    }


def trajectory(p, token):
    r = dispatch(
        req(
            "rollout",
            problem=p,
            solution_token=token,
            initial_state=[0.5, 0],
            horizon=4,
        )
    )
    assert r["error"] is None, r["error"]
    result = r["result"]
    return result["stop_reason"], result["times"], result["states"], result["actions"]


def test_rollout_uses_retained_policy_but_outer_adaptive_result_is_partial():
    p = contour()
    full = dispatch(req("solve", problem=p, engine="python"))["result"]
    assert full["status"] == "partial"
    assert full["adaptive_status"] == "policy_partial"
    assert full["policy_status"] == "converged" and full["solution_token"]
    rejected = full["adaptive_rejected_level"]
    assert rejected["policy_stop_reason"] == "value_iteration_limit"
    assert rejected["level"] == full["adaptive_history"][-1]["level"] == 5
    assert rejected["nodes"] == 808
    assert full["adaptive_policy_level"] == 4 and full["nodes"] == 521
    assert full["adaptive_history"][-1]["sampled_defect"] is None
    assert full["adaptive_history"][-2]["sampled_defect"] > p["options"]["adaptive_tolerance"]
    assert full["history_total"] > full["iterations"]
    observed = trajectory(p, full["solution_token"])
    assert observed[0] == "target_reached" and observed[1][-1] == 0.5
    capped = deepcopy(p)
    capped["options"]["max_refinements"] = 4
    reference = dispatch(req("solve", problem=capped, engine="python"))["result"]
    assert reference["nodes"] == full["nodes"] and reference["residual"] == full["residual"]
    assert reference["iterations"] == full["iterations"]
    assert trajectory(capped, reference["solution_token"]) == observed


def test_no_lease_when_first_stationary_policy_fails():
    p = contour()
    p["options"]["max_value_iterations"] = 1
    result = dispatch(req("solve", problem=p, engine="python"))["result"]
    assert result["adaptive_status"] == "policy_partial"
    assert result["adaptive_history"][-1]["level"] == 0
    assert result["solution_token"] is None
    assert "adaptive_policy_level" not in result
