"""Grid integration oracles for point targets independent of the LQR synthesis."""

from types import SimpleNamespace

import numpy as np
import pytest

from control_lab.optimization.optimal_control import build_transport, solve_policy
from control_lab.optimization.optimal_control.rollout import rollout_policy
from control_lab.optimization.optimal_control.rollout import _value_at
from tests.unit.f6.test_optimal_control_transport import problem


class SyntheticTerminal:
    def contains(self, x):
        return abs(x[0]) <= 0.13 and (len(x) == 1 or x[1] == 0.5)

    def harmonic_value(self, x, mode):
        q = 2 * x[0] ** 2
        return q / (1 + q) if mode == "quadratic" else 0.0

    def action(self, x):
        return np.array([-2 * x[0]])


def configure(p):
    # The F1 declaration is intentionally not a dependency of this F6 unit fixture.
    object.__setattr__(
        p, "terminal_lqr", SimpleNamespace(terminal_value="quadratic", use_local_lqr=True)
    )
    return p


def test_exact_terminal_successor_and_nodal_boundary():
    p = configure(problem(dt=0.15))
    terminal = SyntheticTerminal()
    tr = build_transport(p, terminal=terminal)
    sol = solve_policy(p, tr)
    assert sol.values[7] == pytest.approx(terminal.harmonic_value(np.array([-0.125]), "quadratic"))
    assert tr.terminal_successors[10, 0] == pytest.approx(0.02 / 1.02)
    assert (tr.weights[10, 0] == 0).all()
    assert sol.values[10] == pytest.approx(0.17 / 1.17)
    assert _value_at(np.array([0.1]), tr, sol.values) == pytest.approx(0.02 / 1.02)


def test_only_unchanged_frozen_parameter_is_in_terminal_set():
    p = configure(problem(dynamics=("u", "0"), points=(17, 9)))
    tr = build_transport(p, terminal=SyntheticTerminal())
    assert np.all(tr.mesh.nodes[tr.mesh.target_mask, 1] == 0.5)


def test_sampled_contact_switches_and_pair_shares_pre_contact_prefix():
    p = configure(problem(dt=0.125))
    tr = build_transport(p, terminal=SyntheticTerminal())
    sol = solve_policy(p, tr)
    sw = rollout_policy(p, tr, sol, [0.25], 0.5, step=0.0625)
    no = rollout_policy(
        p, tr, sol, [0.25], 0.5, step=0.0625, continue_after_contact=True, use_local_lqr=False
    )
    assert sw.arrival_time == no.arrival_time == 0.125
    assert sw.accumulated_cost == no.accumulated_cost == 0.125
    at = sw.times.tolist().index(sw.arrival_time)
    np.testing.assert_array_equal(sw.states[: at + 1], no.states[: at + 1])
    assert sw.terminal_cost == pytest.approx(2 * 0.125**2)
    assert sw.switches == ((0.125, "local"),)
    assert sw.action_indices[at] == -1 and sw.actions[at, 0] == -0.25
    inside = rollout_policy(p, tr, sol, [0.1], 0.125, step=0.0625)
    assert inside.arrival_time == 0.0 and inside.accumulated_cost == 0.0
    assert inside.switches == ((0.0, "local"),)
