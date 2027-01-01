"""Independent affine and logistic oracles for the post-training view."""

from types import SimpleNamespace

import numpy as np
import pytest

from control_lab.core.meshless import TestBattery as Battery
from control_lab.diagnostics import CancelledError, ValidationError
from control_lab.optimization.optimal_control.meshless_gpi import rollout_meshless_policy
from control_lab.optimization.optimal_control.transport import CartesianMesh
from control_lab.optimization.optimal_control.value_view import mesh_value_view, meshless_value_view


def _case(n):
    return SimpleNamespace(
        states=[SimpleNamespace(lower=-1.0, upper=1.0, name=f"x{i}") for i in range(n)],
        actions=[SimpleNamespace(lower=-1.0, upper=1.0, name="u")],
        substeps=1,
        target_lower=[-0.1] * n,
        target_upper=[0.1] * n,
        terminal_lqr=None,
        nominal_action=[0.0],
        dt=0.25,
        cost=None,
        critic_hidden_layers=(1,),
        test_battery=Battery(((-0.5,) * n, (0.5,) * n), 1.0, 0.5, 1, 10),
        dynamics_at=lambda x, u: np.zeros(n),
        cost_at=lambda x, u: 1.0,
    )


def _mesh(n):
    axes = tuple(np.array([-1.0, 0.0, 1.0]) for _ in range(n))
    nodes = np.array(np.meshgrid(*axes, indexing="ij")).reshape(n, -1).T
    mesh = CartesianMesh(axes, nodes, np.zeros(len(nodes), dtype=bool), nodes[0], nodes[-1])
    values = 0.5 + nodes @ np.arange(1, n + 1) * 0.05
    return SimpleNamespace(mesh=mesh), SimpleNamespace(values=values)


def test_section_and_projection_affine_oracle_reversed_axes():
    p = _case(3)
    t, s = _mesh(3)
    section = mesh_value_view(p, t, s, [2, 0], "section", [0.0, 0.6, 0.0])
    projection = mesh_value_view(p, t, s, [2, 0], "projection", [0.0, 0.6, 0.0])
    for graph, hidden in ((section, 0.6), (projection, -1.0)):
        x, y = np.meshgrid(graph["x"], graph["y"])
        np.testing.assert_allclose(graph["values"], 0.5 + 0.15 * x + 0.05 * y + 0.1 * hidden)
    assert not section["approximate"] and projection["approximate"]
    assert section["hidden_samples"] == 1 < projection["hidden_samples"] <= 36
    assert projection == mesh_value_view(p, t, s, [2, 0], "projection", [0.0, 0.6, 0.0])


def test_2d_section_projection_identical():
    p = _case(2)
    t, s = _mesh(2)
    a = mesh_value_view(p, t, s, [1, 0], "section", [0.0, 0.0])
    b = mesh_value_view(p, t, s, [1, 0], "projection", [0.0, 0.0])
    assert a["values"] == b["values"] and a["x"] == b["x"] and a["y"] == b["y"]
    assert b["hidden_samples"] == 1 and not b["approximate"]


def test_meshless_logistic_oracle_and_target():
    p = _case(6)
    weights = {"weights": [[[0.1]] * 6, [[1.0]]], "biases": [[1.0], [0.0]]}
    section = meshless_value_view(p, weights, [4, 5], "section", [0.2] * 6)
    projection = meshless_value_view(p, weights, [4, 5], "projection", [0.2] * 6)
    for g, hidden_sum in ((section, 0.8), (projection, -4.0)):
        x, y = np.meshgrid(g["x"], g["y"])
        oracle = 1 / (1 + np.exp(-(1.0 + 0.1 * (x + y + hidden_sum))))
        if g["mode"] == "projection":
            # Target-center anchor provides a witness of value zero when the
            # displayed states lie in the target; the fixed section cannot.
            oracle[(np.abs(x) <= 0.1) & (np.abs(y) <= 0.1)] = 0
        np.testing.assert_allclose(g["values"], oracle)


def test_cancel_invalid_axes_fixed_coordinate_and_single_rollout():
    p = _case(6)
    t, s = _mesh(3)
    with pytest.raises(ValidationError):
        mesh_value_view(_case(3), t, s, [1, 1], "section", [0.0] * 3)
    with pytest.raises(ValidationError):
        mesh_value_view(_case(3), t, s, [1, 2], "section", [2.0] * 3)
    with pytest.raises(CancelledError):
        mesh_value_view(_case(3), t, s, [1, 2], "projection", [0.0] * 3, cancelled=lambda: True)
    original = p.test_battery
    row = rollout_meshless_policy(p, lambda x: np.array([0.0]), None, [0.0] * 6)
    assert row["reached"] and row["arrival_time"] == 0 and row["stayed"]
    assert p.test_battery == original
    row2 = rollout_meshless_policy(p, lambda x: np.array([0.0]), None, [0.3] * 6)
    assert not row2["reached"] and row2["stop_reason"] == "arrival_timeout"
    with pytest.raises(ValidationError):
        rollout_meshless_policy(p, lambda x: np.array([0.0]), None, [2.0] * 6)


def test_single_rollout_enumeration_never_calls_actor():
    p = _case(6)
    p.test_battery = Battery(((-0.5,) * 6, (0.5,) * 6), 1.0, 0.5, 1, 10, "enumeration")
    weights = {"weights": [[[0.1]] * 6, [[1.0]]], "biases": [[1.0], [0.0]]}

    def actor(_):
        raise AssertionError("Enumeration must not use the actor")

    row = rollout_meshless_policy(p, actor, weights, [0.3] * 6)
    assert row["stop_reason"] == "arrival_timeout"
    assert row["actions"] == [[0.0]] * 4


def test_explicit_single_rollout_horizon_preserves_battery_and_contact_metrics():
    p = _case(6)
    original = p.test_battery
    # Constant zero dynamics with arbitrary initial state, including target.
    row = rollout_meshless_policy(p, lambda x: np.array([0.0]), None, [0.3] * 6, horizon=1.3)
    assert row["reason"] == "simulation_horizon"
    assert row["times"] == [0.0, 0.25, 0.5, 0.75, 1.0, 1.25, 1.3]
    assert not row["reached"] and not row["stayed"]
    short = rollout_meshless_policy(p, lambda x: np.array([0.0]), None, [0.0] * 6, horizon=0.3)
    assert short["arrival_time"] == 0 and short["times"][-1] == 0.3
    assert not short["window_completed"] and not short["stayed"]
    long = rollout_meshless_policy(p, lambda x: np.array([0.0]), None, [0.0] * 6, horizon=0.8)
    assert long["window_completed"] and long["stayed"] and long["times"][-1] == 0.8
    assert p.test_battery == original


def test_partial_observation_hold_preserves_nominal_enumeration_command():
    p = _case(6)
    p.test_battery = Battery(((-0.5,) * 6, (0.5,) * 6), 1.0, 0.5, 1, 10, "enumeration")
    p.dynamics_at = lambda x, u: np.array([u[0], 0.0, 0.0, 0.0, 0.0, 0.0])
    p.cost_at = lambda x, u: 1.0 + 10.0 * u[0] ** 2
    weights = {
        "weights": [[[0.0]] * 6, [[0.0]]],
        "biases": [[0.0], [3.0]],
    }
    # Full hold reaches the target with u=-1, winning despite the higher
    # effort cost. Scoring only a short interval would pick u=0.
    initial = [0.3] + [0.0] * 5
    full = rollout_meshless_policy(p, None, weights, initial, horizon=0.25)
    short = rollout_meshless_policy(p, None, weights, initial, horizon=0.05)
    assert full["actions"] == short["actions"] == [[-1.0]]
    np.testing.assert_allclose(short["states"][-1], [0.25] + [0.0] * 5)
    assert short["times"][-1] == 0.05 and short["reason"] == "simulation_horizon"
