"""Independent analytical and scalar/native parity for the COV11 physical traces."""

from dataclasses import fields, replace

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import InternalError
from control_lab.optimization.optimal_control import build_transport, solve_policy
from control_lab.optimization.optimal_control.meshless_gpi import (
    Network,
    diagnose_meshless_actor,
    diagnose_meshless_policy,
)
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.rollout import rollout_policy
from control_lab.optimization.optimal_control.rust_bridge import eval_sim_rk4_batch_native
from control_lab.optimization.optimal_control.sim_batch import SimulationBatch
from control_lab.optimization.optimal_control.terminal_lqr import build_terminal_lqr
from tests.unit.f6.test_optimal_control_transport import problem
from tests.unit.f6.test_rust_cov_gpi import compare


def kernels(fn=eval_sim_rk4_batch_native):
    return {"sim_fn": fn, "counters": {}}


def assert_grid_parity(a, b):
    for f in fields(a):
        x, y = getattr(a, f.name), getattr(b, f.name)
        if isinstance(x, np.ndarray):
            np.testing.assert_allclose(x, y, atol=3e-14, rtol=0.0)
        else:
            assert x == y


def test_grid_keeps_picard_selection_and_rk4_quadrature():
    p = problem(cost="1+x1^2")
    tr = build_transport(p, engine="python")
    sol = solve_policy(p, tr, engine="python")
    cfg = kernels()
    # x(t)=.25-t and the grid observes t=.25, stopping at the target.
    kwargs = {"step": 0.0625}
    baseline = rollout_policy(p, tr, sol, [0.25], 1, **kwargs)
    rs = rollout_policy(p, tr, sol, [0.25], 1, sim_kernels=cfg, **kwargs)
    assert_grid_parity(baseline, rs)
    assert rs.arrival_time == 0.25 and rs.stop_reason == "target_reached"
    assert rs.accumulated_cost == pytest.approx(0.25 + 0.25**3 / 3)
    assert rs.actions.tolist() == [[-1.0]] * 4
    assert cfg["counters"] == {
        "rust_sim_batches": 4,
        "rust_sim_rows": 4,
        "rust_sim_ok_rows": 4,
    }


def test_grid_stiff_stage_exit_replays_detail_without_admitting_row():
    p = problem(dynamics=("-20*x1",), dt=0.25)
    tr = build_transport(p, engine="python")
    sol = solve_policy(p, tr, engine="python")
    cfg = kernels()
    pure = rollout_policy(p, tr, sol, [0.8], 0.5, step=0.25)
    rs = rollout_policy(p, tr, sol, [0.8], 0.5, step=0.25, sim_kernels=cfg)
    assert_grid_parity(pure, rs)
    assert rs.stop_reason == "domain_exit"
    assert rs.times.tolist() == [0.0] and len(rs.actions) == 0
    assert cfg["counters"]["python_sim_replays"] == 1
    assert cfg["counters"]["rust_sim_ok_rows"] == 0


def meshless(*, window=0.5, selection="actor", lqr=False, dim=6):
    point = [0.0] * dim
    return MeshlessProblem.from_dict(
        {
            "mode": "meshless",
            "states": [{"name": f"x{i}", "lower": -2.0, "upper": 2.0} for i in range(dim)],
            "actions": [{"name": "u", "lower": -1.0, "upper": 1.0}],
            "dynamics": ["u", *[f"-x{i}" for i in range(1, dim)]],
            "target": (
                {
                    "kind": "point_lqr",
                    "point": point,
                    "use_local_lqr": True,
                    "terminal_value": "quadratic",
                }
                if lqr
                else {"lower": [-0.01] * dim, "upper": [0.01] * dim}
            ),
            "cost": (
                {
                    "constant": 1.0,
                    "q": np.eye(dim).tolist(),
                    "r": [[1.0]],
                    "state_reference": point,
                    "action_reference": [0.0],
                }
                if lqr
                else "1+x0^2"
            ),
            "dt": 0.25,
            "substeps": 2,
            "test_battery": {
                "initial_states": [
                    [0.001 if lqr else -0.25, *point[1:]],
                    [-0.001 if lqr else -0.5, *point[1:]],
                ],
                "action_selection": selection,
                "arrival_timeout": 0.5,
                "post_contact_window": window,
                "substeps": 2,
            },
        }
    )


@pytest.mark.parametrize("window", [0.5, 1e-13])
def test_meshless_arrival_trapezoid_and_actual_postcontact_window(window):
    p = meshless(window=window)
    cfg = kernels()

    def actor(_):
        return np.array([1.0])

    pure = diagnose_meshless_actor(p, actor)
    rs = diagnose_meshless_actor(p, actor, sim_kernels=cfg)
    compare(pure, rs)
    row = rs["runs"][0]
    assert row["arrival_time"] == 0.25
    assert row["arrival_cost"] == pytest.approx(0.25 * (1 + 0.25**2 / 2))
    assert row["window_completed"] and len(row["times"]) >= 3
    assert row["times"][-1] > 0.25
    assert row["exits"] == int(window == 0.5)
    assert row["stayed"] == (window != 0.5)


def test_lqr_diagnostic_keeps_local_switch_and_quadratic_terminal():
    p = meshless(lqr=True)
    cfg = kernels()

    def actor(_):
        pytest.fail("Ator não deve substituir o LQR no terminal.")

    pure = diagnose_meshless_actor(p, actor)
    rs = diagnose_meshless_actor(p, actor, sim_kernels=cfg)
    compare(pure, rs)
    row = rs["runs"][0]
    assert row["arrival_time"] == 0 and row["stayed"]
    assert row["control_modes"] == ["lqr"] * len(row["actions"])
    assert row["terminal_cost"] > 0.0


@pytest.mark.parametrize("dim", [6, 12, 20])
def test_catalog_batched_in_original_order(dim):
    p = meshless(selection="enumeration", dim=dim)
    model = MeshlessModel.from_problem(p)
    critic = Network(
        dim, 1, np.random.default_rng(9), False, hidden_layers=p.critic_hidden_layers
    ).export()
    cfg = kernels()
    pure = diagnose_meshless_policy(p, None, critic)
    rs = diagnose_meshless_policy(p, None, critic, sim_kernels=cfg)
    compare(pure, rs)
    assert cfg["counters"]["rust_sim_rows"] == 3 * cfg["counters"]["rust_sim_batches"]
    assert len(model.state_lower) == dim


def test_status_lane_mask_and_other_rows_preserved():
    p = meshless()
    batch = SimulationBatch.bind(p, kernels(), None)
    x = np.zeros(6)
    x[0] = 1.9
    model = MeshlessModel.from_problem(p)
    rows = batch.meshless(model, x, [[1.0], [2.0], [-1.0]], 0.25, 2, True)
    assert [r.status for r in rows] == ["domain_exit", "invalid_action", "ok"]
    assert rows[2].x_next[0] == pytest.approx(1.65)


def test_cancel_during_native_result_no_accepted_step_or_credit():
    p = meshless()
    interrupted = False

    def native_then_cancel(*args, **kwargs):
        nonlocal interrupted
        result = eval_sim_rk4_batch_native(*args, **kwargs)
        interrupted = True
        return result

    cfg = kernels(native_then_cancel)
    r = diagnose_meshless_actor(
        p, lambda x: np.array([1.0]), cancelled=lambda: interrupted, sim_kernels=cfg
    )
    assert r["status"] == "incomplete"
    assert r["runs"][0]["stop_reason"] == "cancelled"
    assert r["runs"][0]["times"] == [0.0] and cfg["counters"] == {}


def test_forged_admissibility_does_not_silently_become_a_trace():
    p = meshless()

    def forged(*args, **kwargs):
        y, stages, status = eval_sim_rk4_batch_native(*args, **kwargs)
        y[:] = np.nan
        return y, stages, status

    with pytest.raises(InternalError, match="Saída inválida"):
        diagnose_meshless_actor(p, lambda x: np.array([1.0]), sim_kernels=kernels(forged))


def test_zero_cost_outside_target_fails_without_fabricating_arrival():
    p = replace(meshless(), cost=None)
    model = MeshlessModel.from_problem(p)
    model.problem.cost_at = lambda x, u: 0.0
    x = np.array([-0.25, 0, 0, 0, 0, 0])
    scalar = model.transition(x, np.array([1.0]), substeps=2)
    batch = SimulationBatch.bind(p, kernels(), None)
    native = batch.meshless(model, x, [[1.0]], 0.25, 2, True)[0]
    assert native.terminal and scalar.terminal
    assert native.status == scalar.status == "invalid_cost"
    assert native.cost is scalar.cost is None


def test_meshless_postcontact_exit_and_return_are_both_preserved():
    p = meshless()
    # The feedback changes sign after leaving on the positive side.
    p = replace(p, test_battery=replace(p.test_battery, post_contact_window=0.75))

    def actor(x):
        return np.array([-1.0 if x[0] > 0.1 else 1.0])

    pure = diagnose_meshless_actor(p, actor)
    rs = diagnose_meshless_actor(p, actor, sim_kernels=kernels())
    compare(pure, rs)
    row = rs["runs"][0]
    assert row["exits"] == 2 and row["returns"] == 1
    assert row["outside_time"] == 0.5 and not row["stayed"]


def test_grid_lqr_switch_holds_indices_and_terminal_cost():
    p = problem(
        dynamics=("-x1+u",),
        cost={"constant": 1.0, "state_weights": [1.0], "action_matrix": [[1.0]]},
        target={
            "kind": "point_lqr",
            "point": [0.0],
            "terminal_value": "quadratic",
            "use_local_lqr": True,
        },
    )
    tr = build_transport(p, terminal=build_terminal_lqr(p), engine="python")
    sol = solve_policy(p, tr, engine="python")
    cfg = kernels()
    a = rollout_policy(p, tr, sol, [0.001], 0.3)
    b = rollout_policy(p, tr, sol, [0.001], 0.3, sim_kernels=cfg)
    assert_grid_parity(a, b)
    assert b.arrival_time == 0.0 and b.terminal_cost > 0.0
    assert b.accumulated_cost == 0.0 and b.times[-1] == 0.3
    assert b.switches == ((0.0, "local"),) and set(b.action_indices) == {-1}
    assert cfg["counters"]["rust_sim_ok_rows"] == len(b.actions)
