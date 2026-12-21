"""Pre-port reference: independent exact grid, stencil and terminal witnesses."""

import numpy as np
import pytest

from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.optimization.optimal_control.policy import solve_policy
from control_lab.optimization.optimal_control.transport import build_transport

GRID_TOL = 1e-8
WEIGHTS_TOL = 1e-12


@pytest.mark.parametrize("n", [5, 9])
def test_aligned_minimum_time_oracle(n):
    dt = 2 / (n - 1)
    problem = OptimalControlProblem.from_dict(
        {
            "states": [{"name": "x", "lower": -1, "upper": 1}],
            "actions": [{"name": "u", "lower": -1, "upper": 1}],
            "dynamics": ["u"],
            "target": {"lower": [-dt / 2], "upper": [dt / 2]},
            "grid": {"points": [n], "action_points": [3]},
            "dt": dt,
            "cost": "1",
        }
    )
    transport = build_transport(problem, engine="python")
    result = solve_policy(problem, transport, engine="python")
    x = np.linspace(-1, 1, n)
    # The fastest admissible action moves exactly one node each hold;
    # ±dt/2 are inside the cell so only the central node absorbs.
    exact = abs(x) / (1 + abs(x))
    assert result.converged
    np.testing.assert_allclose(result.values, exact, rtol=0, atol=GRID_TOL)
    active = x != 0
    np.testing.assert_array_equal(transport.actions[result.policy[active], 0], -np.sign(x[active]))
    assert result.history[-1].bellman_residual <= GRID_TOL


def test_off_node_stencil_reproduces_affine_field():
    problem = OptimalControlProblem.from_dict(
        {
            "states": [{"name": x, "lower": -1, "upper": 1} for x in ("x", "y")],
            "actions": [{"name": u, "lower": -1, "upper": 1} for u in ("u", "v")],
            "dynamics": ["u", "v"],
            "target": {"lower": [-0.24, -0.24], "upper": [0.24, 0.24]},
            "grid": {"points": [5, 5], "action_points": [3, 3]},
            "dt": 0.1,
            "cost": "1",
        }
    )
    table = build_transport(problem, engine="python")
    probes = np.array([[-0.37, 0.14], [0.26, 0.71]])
    ids, weights, admissible = table.mesh.stencils(probes)
    nodes = table.mesh.nodes
    affine = lambda x: 2 * x[..., 0] - 3 * x[..., 1] + 7  # noqa: E731
    assert all(admissible)
    assert np.all(weights >= -WEIGHTS_TOL)
    np.testing.assert_allclose(weights.sum(axis=1), 1, rtol=0, atol=WEIGHTS_TOL)
    np.testing.assert_allclose(
        (weights * affine(nodes[ids])).sum(axis=1), affine(probes), rtol=0, atol=WEIGHTS_TOL
    )
