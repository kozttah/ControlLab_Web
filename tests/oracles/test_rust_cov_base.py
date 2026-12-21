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


@pytest.mark.parametrize(
    ("u0", "optimum", "expected", "backtracks"),
    [(0.0, 1.1, 1.5, 0), (0.0, 0.4, 0.75, 1), (-2.0, -1.1, -0.5, 0)],
)
def test_rust_max_gpi_gn_oracle_asymmetric_stencil_trust_and_line(
    u0, optimum, expected, backtracks
):
    from control_lab.optimization.optimal_control.meshless_greedy import greedy_action

    visits = []

    def step(u):
        x = float(u[0])
        visits.append(x)
        return u, 1 + (x - optimum) ** 2, True

    # g=1+(u-u*)²; terminal tail exactly zero, Q=g/(1+g).
    # Normalization u=1+3v, so dr/dv=3(u-u*)/sqrt(g). The
    # unconstrained scalar step exceeds the normalized trust radius 0.5.
    g0 = 1 + (u0 - optimum) ** 2
    d = -g0 / (3 * (u0 - optimum) * (1 + 1e-6))
    assert d > 0.5
    result = greedy_action(
        np.array([-2.0]),
        np.array([4.0]),
        np.array([u0]),
        [],
        step,
        lambda _: 0,
        use_gauss_newton=True,
    )
    assert result.gn_reason == "accepted"
    assert result.action == pytest.approx([expected], abs=1e-12)
    g1 = 1 + (expected - optimum) ** 2
    expected_score = g1 / (1 + g1)
    assert result.score == pytest.approx(expected_score, abs=1e-12)
    assert result.gn_gain == pytest.approx(g0 / (1 + g0) - expected_score, abs=1e-12)
    stencil = [u0 + 6e-5] if u0 == -2 else [u0 - 6e-5, u0 + 6e-5]
    np.testing.assert_allclose(visits[1 : 1 + len(stencil)], stencil, atol=1e-12, rtol=0)
    assert visits[1 + len(stencil) :] == pytest.approx(
        [u0 + 1.5 * 0.5**k for k in range(backtracks + 1)], abs=1e-12
    )
    assert result.rejections.get("no_q_improvement", 0) == backtracks


def test_rust_max_gpi_gn_oracle_tie_and_inadmissible_stencil():
    from control_lab.optimization.optimal_control.meshless_greedy import greedy_action

    lo, hi = np.array([-1.0]), np.array([1.0])

    def tied(u):
        return u, 1.0, True

    same = greedy_action(lo, hi, hi, [lo], tied, lambda _: 0, use_gauss_newton=True)
    np.testing.assert_array_equal(same.action, hi)
    assert same.gn_reason == "flat_derivative"

    def single(u):
        return (u, 1.0, True) if u[0] == 0 else None

    result = greedy_action(lo, hi, np.zeros(1), [], single, lambda _: 0, use_gauss_newton=True)
    np.testing.assert_array_equal(result.action, [0])
    assert result.gn_reason == "stencil_inadmissible"
    assert result.evaluations == 3 and result.rejections["inadmissible_transition"] == 2
