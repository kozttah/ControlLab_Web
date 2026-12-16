"""Production-model checks against independent phase-five fixtures."""

import json
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from control_lab.diagnostics import CancelledError, ValidationError
from control_lab.optimization.optimal_control.meshless_model import (
    MeshlessModel,
    harmonic_transport,
)

GOLDEN = json.loads(
    (Path(__file__).parents[2] / "oracles/fixtures/meshless_reference.json").read_text()
)


def fixture(n=6, dt=0.5, dynamics=None, cost=None):
    return SimpleNamespace(
        states=tuple(SimpleNamespace(lower=-2.0, upper=3.0) for _ in range(n)),
        actions=(SimpleNamespace(lower=-1.25, upper=0.5),),
        target_lower=[-1.1] + [-1.0] * (n - 1),
        target_upper=[-1.0] + [1.0] * (n - 1),
        dt=dt,
        substeps=1,
        dynamics_at=dynamics or (lambda x, u: np.r_[u[0], np.zeros(n - 1)]),
        cost_at=cost or (lambda x, u: 1.0),
    )


@pytest.mark.parametrize("n", GOLDEN["dimensions"])
def test_nonlinear_rk4_and_cost(n):
    g = GOLDEN["nonlinear"]

    def v(k):
        return float(Fraction(g[k]))

    plant = fixture(
        n,
        v("h"),
        lambda x, u: np.r_[x[1] ** 2, u[0], np.zeros(n - 2)],
        lambda x, u: 1 + x[0] ** 2 + u[0] ** 2,
    )
    model = MeshlessModel.from_problem(plant)
    x = np.r_[v("x1"), v("x2"), np.zeros(n - 2)]
    for substeps in (1, 4):
        got = model.transition(x, np.array([v("u")]), substeps=substeps)
        assert got.status == "ok"
        np.testing.assert_allclose(
            got.x_next[:2],
            [float(Fraction(t)) for t in g["y12"]],
            atol=GOLDEN["tolerances"]["polynomial_rk4_endpoint_abs"],
            rtol=0,
        )
        assert got.cost == pytest.approx(
            v("g"), abs=GOLDEN["tolerances"]["polynomial_cost_abs"], rel=0
        )


def test_terminal_held_cost_and_after_contact():
    model = MeshlessModel.from_problem(fixture())
    x, u = np.r_[-0.75, np.zeros(5)], np.array([-0.5])
    hit = model.transition(x, u)
    assert hit.terminal and hit.cost == 0.5
    assert model.transition(hit.x_next, u).cost == 0.0
    hit_and_leave = model.transition(hit.x_next, u, stop_at_target=False, accumulate_cost=False)
    assert not hit_and_leave.terminal and hit_and_leave.cost == 0


def test_failed_stage_cost_and_cancel_are_distinct():
    p = fixture(dt=1.0, dynamics=lambda x, u: np.r_[16.0, np.zeros(5)])
    x = np.zeros(6)
    assert MeshlessModel.from_problem(p).transition(x, np.array([0.0])).status == "domain_exit"
    bad = MeshlessModel.from_problem(fixture(cost=lambda x, u: 0.0))
    assert bad.transition(x, np.array([0.0])).status == "invalid_cost"
    assert bad.transition(x, np.array([1.0])).status == "invalid_action"
    broken = MeshlessModel.from_problem(fixture(dynamics=lambda x, u: np.full(6, np.inf)))
    assert broken.transition(x, np.array([0.0])).status == "numerical_failure"
    with pytest.raises(CancelledError):
        bad.transition(x, np.array([0.0]), cancel_check=lambda: True)


def test_normalization_seeding_and_dimension_cap():
    model = MeshlessModel.from_problem(fixture())
    np.testing.assert_array_equal(
        model.normalize_action(np.array([[-1.25], [0.5]])), [[-1.0], [1.0]]
    )
    np.testing.assert_array_equal(
        model.denormalize_action(np.array([[-1.0], [1.0]])), [[-1.25], [0.5]]
    )
    a, b = model.sample_splits(20, 9, 8, 17), model.sample_splits(20, 9, 8, 17)
    for k in a:
        np.testing.assert_array_equal(a[k], b[k])
    rows = np.vstack(tuple(a.values()))
    assert len({tuple(x) for x in rows}) == 37
    assert all(not model.contains_target(x) for x in rows)
    assert np.any(rows == model.state_lower) or np.any(rows == model.state_upper)
    for n in (5, 21):
        with pytest.raises(ValidationError):
            MeshlessModel.from_problem(fixture(n))


def test_harmonic_transport_including_extremes():
    assert harmonic_transport(0.2, 0.3) == pytest.approx(float(Fraction(11, 31)), abs=1e-12)
    assert harmonic_transport(1.0, 1.7e308) == 1.0
    assert harmonic_transport(0.0, 0.0) == 0.0
    assert harmonic_transport(0.0, 1e-30) == 1e-30
