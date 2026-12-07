"""Closed-form oracles for the nominal continuous comparison."""

from __future__ import annotations

import copy
import math

import numpy as np
import pytest

from control_lab.core.controllers import DynamicController
from control_lab.core.models import StateSpace
from control_lab.diagnostics import (
    CancelledError,
    HypothesisViolatedError,
    UnsupportedModelError,
    ValidationError,
)
from control_lab.statespace.experiment import (
    build_experiment_pi,
    run_experiment,
    validate_experiment_bindings,
)

TOL = 2e-12


def _ref(obj):
    return {"kind": obj.kind, "id": obj.id, "revision": obj.revision}


def _p(id="proportional", gain=2.0, sign="negative"):
    return DynamicController(
        np.empty((0, 0)), np.empty((0, 1)), np.empty((1, 0)), [[gain]],
        dt=None, id=id, feedback_sign=sign, interconnection_scheme="error_feedback",
    )


def _pi():
    return DynamicController(
        [[0.0]], [[1.0]], [[2.0]], [[2.0]], dt=None, id="pi",
        feedback_sign="negative", interconnection_scheme="error_feedback",
    )


def _setup(*, dt=0.1, n_steps=10, controllers=None, plant_a=-1.0, plant_d=0.0):
    plant = StateSpace([[plant_a]], [[1.0]], [[1.0]], [[plant_d]], dt=None, id="plant", revision=2)
    ctrls = controllers if controllers is not None else (_p(), _pi())
    definition = {
        "dt": dt, "time_domain": "continuous", "n_steps": n_steps,
        "plant_ref": _ref(plant), "controller_refs": [_ref(c) for c in ctrls],
        "units": {"input": "", "output": ""},
        "scenarios": [{
            "id": "nominal", "x0": [0.0], "reference": {"initial": 0.0, "final": 1.0, "index": 0},
        }],
    }
    return definition, {(plant.id, plant.revision): plant}, {(c.id, c.revision): c for c in ctrls}


def test_continuous_p_and_pi_match_distinct_closed_form_trajectories():
    definition, plants, controllers = _setup()
    saved = copy.deepcopy(definition)
    progress = []
    cells = run_experiment(
        definition, plants, controllers, progress=lambda d, t: progress.append((d, t)),
    )["cells"]
    assert progress == [(0, 2), (1, 2), (2, 2)]
    assert definition == saved
    times = [k / 10 for k in range(11)]
    p_y = [(2.0 / 3.0) * (1.0 - math.exp(-3 * t)) for t in times]
    p_u = [2.0 * (1.0 - y) for y in p_y]
    # For G(s)=1/(s+1) and C(s)=2(s+1)/s the reference response
    # is 2/(s+2), so y(t)=1-e^-2t and u(t)=y'(t)+y(t).
    pi_y = [1.0 - math.exp(-2 * t) for t in times]
    pi_u = [1.0 + math.exp(-2 * t) for t in times]
    for cell, y, u in zip(cells, (p_y, pi_y), (p_u, pi_u), strict=True):
        assert cell["status"] == "success", cell["diagnostics"]
        series = cell["series"]
        assert series["t"] == pytest.approx(times, rel=0, abs=TOL)
        assert series["y"] == pytest.approx(y, rel=0, abs=TOL)
        assert series["u"] == pytest.approx(u, rel=0, abs=TOL)
        assert series["u"] == series["v"]
        assert cell["metrics"]["peak_v"] is None
        # This is the declared grid quadrature, distinct from an exact IAE integral.
        iae = sum(1.0 - sample for sample in y[:-1]) / 10
        assert cell["metrics"]["iae"] == pytest.approx(iae, rel=0, abs=TOL)


def test_continuous_disturbance_and_reference_switch_at_grid_events():
    definition, plants, controllers = _setup(dt=0.25, n_steps=7)
    definition["scenarios"][0].update({
        "x0": [0.4],
        "reference": {"initial": 0.0, "final": 1.0, "index": 1},
        "disturbance": {"initial": 0.0, "final": 0.6, "index": 3},
    })
    cell = run_experiment(definition, plants, controllers)["cells"][0]
    assert cell["status"] == "success"
    series = cell["series"]
    times = [k / 4 for k in range(8)]
    y_exact = [
        0.4 * math.exp(-3 * t)
        + (2.0 / 3.0) * (1.0 - math.exp(-3 * max(t - 0.25, 0.0)))
        + 0.2 * (1.0 - math.exp(-3 * max(t - 0.75, 0.0)))
        for t in times
    ]
    assert series["r"] == [0.0] + [1.0] * 7
    assert series["d"] == [0.0] * 3 + [0.6] * 5
    assert series["y"] == pytest.approx(y_exact, rel=0, abs=TOL)
    assert series["u"] == pytest.approx(
        [2 * (r - y) for r, y in zip(series["r"], y_exact, strict=True)], rel=0, abs=TOL,
    )


def test_continuous_abscissa_neutral_and_unstable_modes_are_not_silently_reduced():
    definition, plants, controllers = _setup(controllers=(_p("neutral", -1.0), _p("unstable", -2.0)))
    cells = run_experiment(definition, plants, controllers)["cells"]
    assert all(cell["status"] == "success" for cell in cells)
    messages = [
        next(d["message"] for d in c["diagnostics"]
             if d["code"] == "UNSATURATED_LOOP_NOT_ASYMPTOTICALLY_STABLE")
        for c in cells
    ]
    assert "maior parte real 0 s⁻¹" in messages[0]
    assert "instável (maior parte real 1 s⁻¹)" in messages[1]
    assert cells[0]["series"]["y"] == pytest.approx(
        [-k / 10 for k in range(11)], rel=0, abs=TOL,
    )


def test_continuous_rejects_discrete_candidates_and_unsupported_profile():
    definition, plants, controllers = _setup(controllers=(
        build_experiment_pi(2.0, 0.0, 0.1, id="discrete"), _pi(),
    ))
    with pytest.raises(HypothesisViolatedError, match="precisam ser contínuos"):
        validate_experiment_bindings(definition, plants, controllers)
    cells = run_experiment(definition, plants, controllers)["cells"]
    assert [c["status"] for c in cells] == ["failure", "success"]
    assert cells[0]["series"] is None
    assert cells[0]["diagnostics"][0]["code"] == "HYPOTHESIS_VIOLATED"
    definition["scenarios"][0]["saturation"] = {"lower": -0.2, "upper": 0.2}
    with pytest.raises(UnsupportedModelError, match="não inclui saturação"):
        run_experiment(definition, plants, controllers, progress=lambda *_: pytest.fail("no batch"))
    with pytest.raises(UnsupportedModelError, match="não inclui saturação"):
        validate_experiment_bindings(definition, plants, controllers)


def test_continuous_binding_does_not_simulate_and_checks_time_domain(monkeypatch):
    from control_lab.statespace import experiment

    monkeypatch.setattr(experiment, "expm", lambda *_: pytest.fail("no trajectory"))
    args = _setup()
    assert validate_experiment_bindings(*args) is None
    args[0]["time_domain"] = "auto"
    with pytest.raises(ValidationError, match="time_domain"):
        validate_experiment_bindings(*args)


def test_continuous_cooperative_cancellation_aborts_before_any_finished_cell():
    args = _setup(n_steps=300)
    checks, progress = [], []

    def cancelled():
        checks.append(True)
        return len(checks) >= 6

    with pytest.raises(CancelledError):
        run_experiment(*args, cancelled=cancelled, progress=lambda d, t: progress.append((d, t)))
    assert progress == [(0, 2)]


def test_continuous_large_unstable_flow_can_fail_independently():
    args = _setup(controllers=(_p("overflow", -3780.0), _p()), dt=1.0)
    cells = run_experiment(*args)["cells"]
    assert cells[0]["status"] == "failure"
    assert cells[0]["diagnostics"][0]["code"] == "NUMERICAL_INCONCLUSIVE"
    assert cells[1]["status"] == "success"
