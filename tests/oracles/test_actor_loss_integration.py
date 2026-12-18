"""Independent bindings for Phase-10 pathwise and detached score production kernels."""

from itertools import product
from types import SimpleNamespace

import numpy as np
import pytest
from numpy.polynomial.hermite import hermgauss

from control_lab.core.meshless import MeshlessProblem
from control_lab.optimization.optimal_control.actor_loss_bptt import pathwise_term
from control_lab.optimization.optimal_control.harmonic_score import score_terms
from control_lab.optimization.optimal_control.meshless_gpi import Network
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.reverse_objective import adjoint_problem_score
from control_lab.optimization.optimal_control.terminal_lqr import TerminalLQR
from control_lab.optimization.optimal_control.terminal_meshless import MeshlessTerminalProblem
from tests.oracles.test_actor_loss_oracles import reinforce_expectations, transport


@pytest.mark.parametrize("branch", ["truncate", "quadratic_contact", "zero_contact", "violation"])
def test_production_d16_active_branches(branch):
    x0, h, logit = 0.65, 0.2, np.arctanh(-0.2)
    p = MeshlessProblem.from_dict(
        {
            "mode": "meshless",
            "states": [{"name": f"x{i}", "lower": -2, "upper": 2} for i in range(6)],
            "actions": [{"name": "u", "lower": -1, "upper": 1}],
            "dynamics": ["u", *(["0"] * 5)],
            "target": {"lower": [-0.01] * 6, "upper": [0.01] * 6},
            "dt": h,
            "cost": "0.25 + x0^2 + 0.7*u^2",
            "test_battery": {
                "initial_states": [[0.65, 0, 0, 0, 0, 0], [-0.7, 0, 0, 0, 0, 0]],
                "arrival_timeout": 2,
                "post_contact_window": 0.5,
            },
        }
    )
    contact = branch.endswith("_contact")
    if branch == "truncate":
        x0 = 0.67
    if contact:
        object.__setattr__(p, "terminal_lqr", SimpleNamespace(terminal_value=branch.split("_")[0]))
        local = TerminalLQR(
            SimpleNamespace(x=np.zeros(6), active=(0, 1, 2, 3, 4, 5)),
            2 * np.eye(6),
            None,
            2 * 0.08**2,
            0,
            0,
            {},
        )
        p = MeshlessTerminalProblem(p, local)
    if branch == "violation":
        x0, logit = -1.9, np.arctanh(-0.8)
    model = MeshlessModel.from_problem(p)
    rng = np.random.default_rng(130)
    actor = Network(6, 1, rng, True, hidden_layers=(3,))
    critic = Network(6, 1, rng, hidden_layers=(3,))
    for net in (actor, critic):
        for a in net.params:
            a.fill(0)
    actor.params[-1][0] = logit
    objective = adjoint_problem_score(p, model, critic)
    answer = pathwise_term(p, model, actor, critic, objective, np.array([[x0, 0, 0, 0, 0, 0]]), 16)

    def analytic(z):
        if branch == "violation":
            return 1.0
        u = np.tanh(z)
        xs = x0 + h * u * np.arange(17)
        count = int(np.flatnonzero(np.abs(xs) <= 0.08)[0]) if contact else 16
        cost = h * np.sum(0.25 + (xs[:count] ** 2 + xs[1 : count + 1] ** 2) / 2 + 0.7 * u**2)
        w0 = 2 * xs[count] ** 2
        w = w0 / (1 + w0) if branch == "quadratic_contact" else 0 if contact else 0.5
        return transport(cost, w)

    hfd = 1e-6
    expected = (analytic(logit + hfd) - analytic(logit - hfd)) / (2 * hfd)
    assert answer.invalid == int(branch == "violation")
    assert answer.value == pytest.approx(analytic(logit), abs=2e-13)
    assert answer.gradients[-1][0] == pytest.approx(expected, abs=2e-8, rel=2e-6)


def test_production_detached_score_has_reference_expectation():
    nodes, weights = hermgauss(24)
    theta, sigma = 0.24, 0.17
    total = 0.0
    for i, j in product(range(24), repeat=2):
        x, s, tape = 0.35, 0.0, []
        for k in (i, j):
            noise = np.sqrt(2) * nodes[k]
            mu = theta * (1 + x)
            u = np.tanh(mu + sigma * noise)
            tape.append((noise, 1 + x, transport(s, x * x / (1 + x * x))))
            y = 0.81 * x + 0.29 * u
            s += 0.2 * (0.05 + (x * x + y * y) / 2 + 0.3 * u * u)
            x = y
        final = transport(s, x * x / (1 + x * x))
        for noise, d_mu, baseline in tape:
            _, gradient = score_terms(np.array([noise]), 0.0, sigma, final, baseline)
            total += weights[i] * weights[j] / np.pi * gradient[0] * d_mu
    eps = 3e-6
    target = (reinforce_expectations(theta + eps)[0] - reinforce_expectations(theta - eps)[0]) / (
        2 * eps
    )
    assert total == pytest.approx(target, abs=1e-9)
