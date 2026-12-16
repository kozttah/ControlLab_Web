"""Analytic F9 reference for WP-V2-P05-01; deliberately imports no solver.

Both fixtures use embedded one-coordinate systems, so the expected values
are independent of any MLP, RK4 implementation, or optimization backend.
Retain these references for integration parity, not as production routines.
"""

import hashlib
import json
from fractions import Fraction
from pathlib import Path

import pytest


FIXTURES = Path(__file__).resolve().parents[2] / "contracts" / "fixtures"
FIXTURE = FIXTURES / "meshless_reference.json"
F = Fraction
DIMS = (6, 12, 20)


def load_fixture():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def harmonic(raw):
    """Independent exact conversion, rather than the production transport."""
    return raw / (1 + raw)


def closed_form_greedy(n, h, u, start, target):
    """x1'=u, xi'=0, ell=1+u²; V(y)=(1+y1)² outside the target."""
    successor = (start[0] + h * u, *start[1:])
    assert len(successor) == n
    if any(abs(q) > 2 for q in successor):
        return None
    terminal = abs(successor[0] - target) <= F(1, 20)
    return harmonic(h * (1 + u**2) + (0 if terminal else (1 + successor[0]) ** 2))


def reference_rollout(n, scenario):
    """x1'=u with h=1; fixed deterministic actor on every decision."""
    box = F(1, 2)
    radius = F(1, 20)
    h = F(1)
    starts = {
        "hold": F(3, 10),
        "exit_return": F(3, 10),
        "violation": F(1, 4),
        "no_arrival": F(1, 4),
        "exit_without_return": F(3, 10),
    }
    state = (starts[scenario],) + (F(0),) * (n - 1)
    first = None
    exits = returns = outside = 0
    reason = "deadline"
    done = False
    for k in range(4):
        x = state[0]
        if scenario == "violation":
            u = F(1, 4)
        elif scenario == "no_arrival":
            u = F(0)
        elif x == F(3, 10):
            u = F(-29, 100)
        elif scenario == "hold":
            u = F(0)
        elif scenario == "exit_without_return":
            u = F(2, 25) if abs(x) <= radius else F(0)
        else:
            u = F(1, 10) - 2 * x
        prev_inside = abs(x) <= radius
        state = (x + h * u, *state[1:])
        if any(abs(q) > box for q in state):
            reason = "domain_exit"
            break
        inside = abs(state[0]) <= radius
        tick = (k + 1) * h
        if first is None and inside:
            first = tick
        elif first is not None:
            exits += prev_inside and not inside
            returns += not prev_inside and inside
            outside += not inside  # sampled count, not continuous duration
        if first is not None and tick - first == 3 * h:
            reason, done = "post_contact_window", True
            break
    return {
        "arrival": str(first) if first is not None else None,
        "cost_to_arrival": str(first) if first is not None else None,
        "exits": exits,
        "returns": returns,
        "outside_samples": outside,
        "inside_final": abs(state[0]) <= radius,
        "window_complete": done,
        "stop": reason,
    }


def test_fixture_digest():
    manifest = (FIXTURES / "meshless_reference.sha256").read_text(encoding="ascii")
    assert manifest.split() == [hashlib.sha256(FIXTURE.read_bytes()).hexdigest(), FIXTURE.name]
    assert tuple(load_fixture()["dimensions"]) == DIMS


@pytest.mark.parametrize("dimension", DIMS)
def test_greedy_modes_against_exact_minimum(dimension):
    golden = load_fixture()["greedy"]
    h = F(golden["h"])
    x1, target = F(golden["x1"]), F(golden["target"])
    start = (x1,) + (F(0),) * (dimension - 1)
    bounds = tuple(map(F, golden["box"]))
    candidates = tuple(map(F, golden["candidates"]))

    def objective(u):
        return closed_form_greedy(dimension, h, u, start, target)

    no_gn = min(candidates, key=objective)
    # d/du [h(1+u²)+(1+x1+hu)²] = 2h[(1+h)u+1+x1].
    root = -(1 + x1) / (1 + h)
    gn = max(bounds[0], min(bounds[1], root))
    assert bounds[0] < root < bounds[1]
    with_gn = min((*candidates, gn), key=objective)
    assert no_gn == F(golden["gn_off_u"])
    assert with_gn == F(golden["gn_on_u"])
    assert objective(no_gn) == F(golden["gn_off_q"])
    assert objective(with_gn) == F(golden["gn_on_q"])
    assert objective(with_gn) < objective(no_gn)

    # Dense rational search is a second check, not the expected-value source.
    grid = [bounds[0] + (bounds[1] - bounds[0]) * F(k, 1000) for k in range(1001)]
    assert min(map(objective, grid)) - objective(with_gn) <= F(1, 1_000_000)


@pytest.mark.parametrize("dimension", DIMS)
def test_harmonic_masks_and_admissibility(dimension):
    h = F(1, 2)
    start = (F(1, 4),) + (F(0),) * (dimension - 1)
    # y1=0 is terminal; integrated stage cost is not waived on entry.
    assert closed_form_greedy(dimension, h, F(-1, 2), start, F(0)) == F(5, 13)
    assert closed_form_greedy(dimension, h, F(4), start, F(0)) is None


@pytest.mark.parametrize("dimension", DIMS)
@pytest.mark.parametrize(
    "scenario", ("hold", "exit_return", "violation", "no_arrival", "exit_without_return")
)
def test_closed_loop_independent_diagnostics(dimension, scenario):
    assert reference_rollout(dimension, scenario) == load_fixture()["closed_loop"][scenario]


@pytest.mark.parametrize("dimension", DIMS)
def test_nonlinear_transition_and_trapezoidal_cost(dimension):
    golden = load_fixture()["nonlinear"]
    h, u = F(golden["h"]), F(golden["u"])
    x1, x2 = F(golden["x1"]), F(golden["x2"])

    # Integrate x1' = x2², x2' = u exactly (polynomial), other axes frozen.
    # Classical RK4 also gives the exact endpoint on this specific problem.
    y1 = x1 + h * x2**2 + h**2 * x2 * u + h**3 * u**2 / 3
    y2 = x2 + u * h
    successor = (y1, y2) + (F(0),) * (dimension - 2)
    assert successor == tuple(map(F, golden["y12"])) + (F(0),) * (dimension - 2)

    # The specification requires endpoint quadrature of ell=1+x1²+u²,
    # not the analytic integral of ell along the trajectory.
    g = h * (2 + x1**2 + y1**2 + 2 * u**2) / 2
    assert g == F(golden["g"])
