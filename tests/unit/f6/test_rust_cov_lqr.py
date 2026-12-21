"""Independent analytic terminal parity plus grid and meshless contact witnesses."""

from types import SimpleNamespace as N

import numpy as np
import pytest

from control_lab.optimization.optimal_control import build_transport, solve_policy
from control_lab.optimization.optimal_control.meshless_gpi import (
    Network,
    diagnose_meshless_actor,
    diagnose_meshless_policy,
)
from control_lab.optimization.optimal_control.rollout import rollout_policy
from control_lab.optimization.optimal_control.rust_bridge import terminal_lqr_native
from control_lab.optimization.optimal_control.terminal_lqr import TerminalLQR
from control_lab.optimization.optimal_control.terminal_meshless import resolve_meshless_terminal
from control_lab.optimization.optimal_control.terminal_runtime import RuntimeTerminalLQR
from control_lab.optimization.optimal_control.terminal_trim import TerminalTrim
from tests.unit.f6.test_optimal_control_transport import problem


def terminal(center, active, P, K, rho, u):
    ref = TerminalTrim(
        np.asarray(center),
        np.asarray(u),
        active,
        np.eye(len(active)),
        np.zeros((len(active), len(u))),
        0.0,
        0.0,
    )
    return TerminalLQR(ref, np.asarray(P), np.asarray(K), rho, 0.5, 0.0, {})


def test_native_cross_term_frozen_gradient_and_asymmetric_action_bounds():
    ref = terminal(
        [0.2, 0.7, -0.1], (2, 0), [[2.0, 0.375], [0.375, 3.0]], [[0.6, -0.3]], 0.11, [0.3]
    )
    report = {}
    adapter = RuntimeTerminalLQR(ref, terminal_lqr_native, [-0.3], [0.8], report)
    state = np.array([0.3, 0.7, 0.1])
    # Coordinates deliberately nonmonotone: e=(.2,.1).
    w = 2 * 0.2**2 + 2 * 0.375 * 0.2 * 0.1 + 3 * 0.1**2
    value, grad = adapter.harmonic_value_and_gradient(state, "quadratic")
    assert value == pytest.approx(w / (1 + w))
    np.testing.assert_allclose(
        grad,
        [2 * (0.375 * 0.2 + 3 * 0.1) / (1 + w) ** 2, 0, 2 * (2 * 0.2 + 0.375 * 0.1) / (1 + w) ** 2],
    )
    assert adapter.harmonic_value(state, "zero") == 0
    assert not adapter.contains(state)  # fully computed cross term puts it outside
    frozen = ref.trim.x.copy()
    frozen[1] = np.nextafter(frozen[1], np.inf)
    assert not adapter.contains(frozen)
    assert adapter.action(state)[0] == pytest.approx(0.21)
    assert adapter.action(np.array([0.3, 0.7, -1.1]))[0] > 0.8  # never clamp
    meta, _, _ = terminal_lqr_native(
        np.array([[0.3, 0.7, -1.1]]),
        ref.trim.x,
        ref.trim.u,
        ref.trim.active,
        ref.P,
        ref.K,
        [-0.3],
        [0.8],
        ref.rho,
        True,
    )
    assert meta[0, 3] == 0


def test_within_ulps_of_ellipsoid_boundary_reference_classifies_exactly():
    ref = terminal([0.0], (0,), [[1.0]], [[2.0]], 0.25, [0.0])
    report = {}
    adapter = RuntimeTerminalLQR(ref, terminal_lqr_native, [-1.0], [1.0], report)
    rows = np.array([[np.nextafter(0.5, -np.inf)], [0.5], [np.nextafter(0.5, np.inf)]])
    np.testing.assert_array_equal(adapter.contains_many(rows), [True, True, False])
    np.testing.assert_array_equal(adapter.action(rows[1]), [-1.0])
    assert report["terminal_reference_rechecks"] >= 4


def test_grid_contact_cost_and_sampled_switch_match_reference():
    p = problem(dt=0.125)
    object.__setattr__(p, "terminal_lqr", N(terminal_value="quadratic", use_local_lqr=True))
    ref = terminal([0.0], (0,), [[2.0]], [[2.0]], 2 * 0.13**2, [0.0])
    adapter = RuntimeTerminalLQR(ref, terminal_lqr_native, [-1.0], [1.0], {})
    observed = []
    for t in (ref, adapter):
        tr = build_transport(p, terminal=t)
        sol = solve_policy(p, tr)
        observed.append(rollout_policy(p, tr, sol, [0.25], 0.5, step=0.0625))
    expected, got = observed
    np.testing.assert_array_equal(expected.states, got.states)
    np.testing.assert_array_equal(expected.actions, got.actions)
    assert got.arrival_time == got.accumulated_cost == 0.125
    assert got.switches == ((0.125, "local"),)
    assert got.terminal_cost == pytest.approx(2 * 0.125**2)


def test_meshless_contact_and_permanence_match_reference():
    bounded = N(lower=-1.0, upper=1.0)
    case = N(
        states=[bounded] * 6,
        actions=[bounded],
        substeps=1,
        target_lower=[0.0] * 6,
        target_upper=[0.0] * 6,
        dt=0.125,
        nominal_action=[0.0],
        terminal_lqr=N(
            point=[0.0] * 6,
            constant_indices=(1, 2, 3, 4, 5),
            terminal_value="quadratic",
            use_local_lqr=True,
        ),
        training=True,
        cost=None,
        test_battery=N(
            initial_states=[[0.25, 0, 0, 0, 0, 0]],
            arrival_timeout=0.5,
            post_contact_window=0.375,
            substeps=2,
            seed=0,
        ),
        dynamics_at=lambda x, u: np.r_[u[0], 0, 0, 0, 0, 0],
        cost_at=lambda x, u: 1.0,
    )
    ref = terminal([0.0] * 6, (0,), [[2.0]], [[2.0]], 2 * 0.13**2, [0.0])
    calls = {}
    pure = resolve_meshless_terminal(case, controller=ref)
    rust = resolve_meshless_terminal(
        case, controller=ref, terminal_kernel=terminal_lqr_native, rust_report=calls
    )
    rows = [diagnose_meshless_actor(p, lambda x: np.array([-1.0]))["runs"][0] for p in (pure, rust)]
    assert rows[0] == rows[1]
    assert rows[1]["arrival_cost"] == 0.125 and rows[1]["stayed"]
    assert rows[1]["control_modes"] == ["external", "lqr", "lqr", "lqr"]
    case.test_battery.action_selection = "enumeration"
    case.test_battery.action_points = 3
    case.critic_hidden_layers = (1,)
    critic = Network(6, 1, np.random.default_rng(9), hidden_layers=(1,))
    for w in critic.params:
        w.fill(0.0)
    policy_rows = [
        diagnose_meshless_policy(p, None, critic.export())["runs"][0] for p in (pure, rust)
    ]
    assert policy_rows[0] == policy_rows[1]
    assert policy_rows[1]["arrival_cost"] == 0.125 and policy_rows[1]["stayed"]
    assert calls["rust_terminal_rows"] > 0


def test_injected_terminal_pure_python_reference_boundary_never_imports_ctypes(monkeypatch):
    import builtins

    from control_lab.diagnostics import ValidationError

    ref = terminal([0.0], (0,), [[1.0]], [[2.0]], 0.25, [0.0])
    original = builtins.__import__

    def guard(name, *args, **kwargs):
        if name == "ctypes" or name.endswith("rust_bridge"):
            pytest.fail(f"Browser terminal dispatch imported {name}.")
        return original(name, *args, **kwargs)

    def fake(states, *_args):
        x = states[:, 0]
        w = x * x
        return (
            np.column_stack((w, w / (1 + w), w <= 0.25, np.abs(x) <= 0.5)),
            -2 * states,
            2 * states / (1 + w[:, None]) ** 2,
        )

    monkeypatch.setattr(builtins, "__import__", guard)
    adapter = RuntimeTerminalLQR(ref, fake, [-1], [1])
    assert adapter.contains([0.2])
    assert not adapter.contains([0.6])
    np.testing.assert_array_equal(adapter.action([0.2]), [-0.4])
    broken = RuntimeTerminalLQR(
        ref, lambda *a: (np.ones((1, 4)), np.ones((1,)), np.ones((1, 1))), [-1], [1]
    )
    with pytest.raises(ValidationError):
        broken.contains([0.2])
