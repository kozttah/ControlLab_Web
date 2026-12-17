"""Real point-LQR preparation, snapshots and runtime-only switch comparison."""

from tests.unit.f1.test_meshless_rpc import PREFIX, request
from tests.unit.f1.test_meshless_rpc import problem as meshless
from tests.unit.f1.test_optimal_control_contract import problem as grid


def test_grid_real_solution_supports_a_paired_rollout_without_resolve():
    p = grid(target={"kind": "point_lqr", "point": [0.11]})
    prepare = request("optimal_control.prepare", {"problem": p})["result"]
    solved = request("optimal_control.solve", {"problem": p})["result"]
    evidence = prepare["target_lqr"]
    assert evidence["x"] == [0.11]
    assert evidence["u"] == [0.0]
    assert evidence["verification"]["method"] == "sampled_numerical"
    assert solved["workspace_snapshot"]["target_lqr"] == evidence
    args = {
        "problem": p,
        "solution_token": solved["solution_token"],
        "initial_state": [0.11],
        "horizon": 0.5,
    }
    enabled = request("optimal_control.rollout", args)["result"]
    p["target"]["use_local_lqr"] = False
    disabled = request("optimal_control.rollout", args)["result"]
    assert enabled["arrival_time"] == disabled["arrival_time"] == 0.0
    assert enabled["switches"] == [[0.0, "local"]]
    assert disabled["switches"] == []
    assert min(len(enabled["times"]), len(disabled["times"])) > 1


def test_meshless_real_diagnosis_reuses_weights_and_rebinds_evidence():
    p = meshless()
    p.update(
        dynamics=["-x0+u", *[f"-x{i}" for i in range(1, 6)]],
        target={"kind": "point_lqr", "point": [0] * 6},
        actor_hidden_layers=[4],
        critic_hidden_layers=[4],
        training={"points": 128, "updates": 1, "warmup": 1, "validation_points": 8},
    )
    train = request(PREFIX + "train", {"problem": p})["result"]
    assert train["target_lqr"]["rho"] > 0
    assert train["target_lqr"] == train["workspace_snapshot"]["target_lqr"]
    p["target"]["use_local_lqr"] = False
    other = request(PREFIX + "diagnose", {"problem": p, "weights": train["weights"]})["result"]
    assert other["weights_hash"] == train["weights_hash"]
    assert other["config_hash"] == train["config_hash"]
    assert other["diagnostic_hash"] != train["diagnostic_hash"]
    assert other["target_lqr"] == train["target_lqr"]


def test_prepare_refuses_instead_of_replacing_infeasible_requested_point():
    p = grid(target={"kind": "point_lqr", "point": [0.11]}, dynamics=["2+u"])
    response = request("optimal_control.prepare", {"problem": p})
    assert response["error"]["code"] == "VALIDATION_ERROR"
    assert response["result"] is None
