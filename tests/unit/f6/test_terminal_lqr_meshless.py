from types import SimpleNamespace

import numpy as np

from control_lab.optimization.optimal_control.meshless_gpi import diagnose_meshless_actor
from control_lab.optimization.optimal_control.terminal_lqr import build_terminal_lqr
from control_lab.optimization.optimal_control.terminal_meshless import resolve_meshless_terminal


def test_meshless_initial_contact_and_rule_switch():
    var = SimpleNamespace(lower=-2, upper=2)
    point = [0] * 6
    case = SimpleNamespace(
        states=[var] * 6,
        actions=[var],
        substeps=1,
        target_lower=point,
        target_upper=point,
        dt=0.1,
        nominal_action=[0],
        terminal_lqr=SimpleNamespace(
            point=point, constant_indices=(5,), terminal_value="zero", use_local_lqr=True
        ),
        training=True,
        cost=None,
        test_battery=SimpleNamespace(
            initial_states=[[0.001, 0, 0, 0, 0, 0]],
            arrival_timeout=0.5,
            post_contact_window=0.3,
            substeps=2,
            seed=0,
        ),
        dynamics_at=lambda x, u: np.r_[u[0], -x[1:5], 0],
        cost_at=lambda x, u: 1.0,
    )
    local = build_terminal_lqr(case)
    resolved = resolve_meshless_terminal(case, controller=local)
    calls = []

    def actor(x):
        calls.append(x.copy())
        return np.array([1.0])

    row = diagnose_meshless_actor(resolved, actor)["runs"][0]
    assert row["reached"] and row["arrival_cost"] == 0
    assert row["stayed"] and row["control_modes"] == ["lqr"] * len(row["actions"])
    assert not calls and row["final_target_value"] < local.value(
        case.test_battery.initial_states[0]
    )
    case.terminal_lqr.use_local_lqr = False
    row2 = diagnose_meshless_actor(resolved, actor)["runs"][0]
    assert row2["arrival_time"] == row["arrival_time"] == 0 and calls
