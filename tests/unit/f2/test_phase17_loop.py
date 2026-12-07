"""Independent closed-loop references for the Phase 17 nominal profiles."""

import json

import numpy as np
import pytest
from scipy.integrate import solve_ivp

from control_lab.core import DynamicController, NonlinearDynamicController, PDCController, StateFeedbackController, StateSpace, TSStateSpace
from control_lab.diagnostics import CancelledError, DimensionMismatchError, HypothesisViolatedError, ValidationError
from control_lab.statespace.phase17_loop import inspect_closed_loop, simulate_closed_loop


def _p(gain, *, sign="negative", dt=None):
    return DynamicController(
        np.zeros((0, 0)), np.zeros((0, 1)), np.zeros((1, 0)), [[gain]],
        feedback_sign=sign, interconnection_scheme="error_feedback", dt=dt, id=f"ctrl-{sign}", revision=4,
    )


@pytest.mark.parametrize(("sign", "a"), [("negative", -3), ("positive", 1)])
def test_continuous_loop_matches_analytic_y_and_u(sign, a):
    plant = StateSpace([[-1]], [[1]], [[1]], [[0]], id="plant", revision=3)
    ctrl = _p(2, sign=sign)
    diagram = inspect_closed_loop(plant, ctrl)
    got = simulate_closed_loop(plant, ctrl, n_steps=40, horizon=0.8)
    assert got["descriptor"] == diagram
    assert diagram["plant_ref"] == {"kind": "StateSpace", "id": "plant", "revision": 3}
    assert diagram["controller_ref"]["revision"] == 4
    assert diagram["scheme"] == "error_feedback" and diagram["reference_available"]
    assert next(b["label"] for b in diagram["blocks"] if b["id"] == "error_sum").endswith(
        "r − y" if sign == "negative" else "r + y"
    )
    t = np.array(got["time"])
    expected_y = 2 * np.expm1(a*t) / a
    expected_e = 1 + (-1 if sign == "negative" else 1) * expected_y
    np.testing.assert_allclose(np.ravel(got["signals"]["y"]), expected_y, atol=2e-13, rtol=0)
    np.testing.assert_allclose(np.ravel(got["signals"]["u"]), 2*expected_e, atol=2e-13, rtol=0)
    if sign == "positive":
        assert any(d["code"] == "NOMINAL_LOOP_NOT_ASYMPTOTICALLY_STABLE" for d in got["diagnostics"])
    json.dumps(got, allow_nan=False)


def test_discrete_pi_recurrence_preserves_time_ctl_state_and_initial_conditions():
    plant = StateSpace([[0.8]], [[0.1]], [[1]], [[0]], dt=0.1)
    ctrl = DynamicController(
        [[1]], [[0.1]], [[0.5]], [[2]], feedback_sign="negative",
        interconnection_scheme="error_feedback", dt=0.1, initial_state=[0.2],
    )
    got = simulate_closed_loop(plant, ctrl, x0=[0.25], reference=0.75, n_steps=20)
    assert got["descriptor"]["dt"] == plant.dt
    np.testing.assert_allclose(got["time"], np.arange(21) / 10, rtol=0, atol=4e-16)
    x, z = 0.25, 0.2
    for k in range(21):
        e, u = 0.75 - x, 2*(0.75 - x) + 0.5*z
        assert got["signals"]["y"][k][0] == pytest.approx(x)
        assert got["signals"]["u"][k][0] == pytest.approx(u)
        assert got["signals"]["controller_state"][k][0] == pytest.approx(z)
        x, z = 0.8*x + 0.1*u, z + 0.1*e
    with pytest.raises(HypothesisViolatedError, match="horizonte"):
        simulate_closed_loop(plant, ctrl, n_steps=20, horizon=3)


def test_feedthrough_wellposed_and_singular_diagnostics_and_flags():
    plant = StateSpace([[-1]], [[1]], [[1]], [[0.25]])
    got = simulate_closed_loop(plant, _p(2), n_steps=4)
    assert got["signals"]["y"][0] == pytest.approx([1/3])
    assert got["signals"]["u"][0] == pytest.approx([4/3])
    with pytest.raises(HypothesisViolatedError, match="singular"):
        inspect_closed_loop(plant, _p(4, sign="positive"))
    with pytest.raises(HypothesisViolatedError, match="períodos"):
        inspect_closed_loop(plant, _p(2, dt=0.1))
    with pytest.raises(ValidationError, match="Sinal"):
        inspect_closed_loop(plant, _p(2), feedback_sign="positive")
    with pytest.raises(ValidationError, match="n_steps"):
        simulate_closed_loop(plant, _p(2), n_steps=True)
    with pytest.raises(DimensionMismatchError, match="shape"):
        simulate_closed_loop(plant, _p(2), x0=[1.0, 0.0])
    with pytest.raises(CancelledError):
        simulate_closed_loop(plant, _p(2), cancelled=lambda: True)


def test_state_feedback_regulation_and_prefilter_are_distinct_recipes():
    plant = StateSpace([[-1]], [[1]], [[1]], [[0]])
    reg = StateFeedbackController([[2]], feedback_sign="negative")
    got = simulate_closed_loop(plant, reg, x0=[1], n_steps=10, horizon=1)
    assert got["descriptor"]["scheme"] == "state_feedback" and "r" not in got["signals"]
    np.testing.assert_allclose(np.ravel(got["signals"]["u"]), -2*np.exp(-3*np.array(got["time"])), atol=1e-13)
    assert any(e["from"] == "plant.x" for e in got["descriptor"]["connections"])
    with pytest.raises(HypothesisViolatedError, match="não declara"):
        simulate_closed_loop(plant, reg, reference=1)
    with pytest.raises(HypothesisViolatedError, match="ordem"):
        inspect_closed_loop(plant, reg.with_revision(state_coordinates=["unrelated"]))
    track = StateFeedbackController([[2]], feedback_sign="negative", reference_map=[[3]])
    tracked = simulate_closed_loop(plant, track, reference=1, n_steps=10, horizon=1)
    assert tracked["descriptor"]["reference_available"]
    assert "prefilter" in {block["id"] for block in tracked["descriptor"]["blocks"]}
    np.testing.assert_allclose(np.ravel(tracked["signals"]["y"]), 1-np.exp(-3*np.array(tracked["time"])), atol=1e-13)


def test_declared_two_dof_uses_direct_reference_and_signed_measurement():
    plant = StateSpace([[-1]], [[1]], [[1]], [[0]])
    ctrl = DynamicController(
        np.zeros((0, 0)), np.zeros((0, 2)), np.zeros((1, 0)), [[3, 2]],
        feedback_sign="negative", interconnection_scheme="two_dof",
        ports={
            "inputs": [{"name": "target", "role": "r", "size": 1}, {"name": "sensor", "role": "y", "size": 1}],
            "outputs": [{"name": "act", "role": "u", "size": 1}],
        },
    )
    got = simulate_closed_loop(plant, ctrl, reference=1)
    assert got["descriptor"]["controller_internal_structure"] == "not_declared"
    assert "e" not in got["signals"]
    np.testing.assert_allclose(np.ravel(got["signals"]["y"]), 1-np.exp(-3*np.array(got["time"])), atol=1e-13)
    np.testing.assert_allclose(np.ravel(got["signals"]["u"]), 3-2*np.ravel(got["signals"]["y"]), atol=1e-13)



def test_split_mimo_ports_keep_channel_offsets_and_actuation_sign():
    eye = np.eye(2)
    plant = StateSpace(-eye, eye, eye, np.zeros((2, 2)))
    ctrl = DynamicController(
        np.zeros((0, 0)), np.zeros((0, 2)), np.zeros((2, 0)), np.diag([2, 3]),
        feedback_sign="negative", interconnection_scheme="output_feedback",
        ports={
            "inputs": [{"name": "first_sensor", "role": "y", "size": 1},
                       {"name": "second_sensor", "role": "y", "size": 1}],
            "outputs": [{"name": "first_drive", "role": "u", "size": 1},
                        {"name": "second_drive", "role": "u", "size": 1}],
        },
    )
    got = simulate_closed_loop(plant, ctrl, x0=[1, 2], n_steps=10, horizon=1)
    assert "r" not in got["signals"]
    t = np.array(got["time"])
    expected_y = np.column_stack((np.exp(-3*t), 2*np.exp(-4*t)))
    np.testing.assert_allclose(got["signals"]["y"], expected_y, atol=2e-13, rtol=0)
    np.testing.assert_allclose(got["signals"]["u"], expected_y * [-2, -3], atol=2e-13, rtol=0)
    edges = got["descriptor"]["connections"]
    assert next(d["from_offset"] for d in edges if d["to"] == "controller.second_sensor") == 1
    assert next(d["to_offset"] for d in edges if d["from"] == "controller.second_drive") == 1


def _sector(dt):
    # Premise label deliberately aliases state x; the declared expression is x².
    # The independent reference below never asks the model or executor for weights.
    kind = "ts_partially_observed"
    ms = {
        "version": "1.0.0", "sum_to_one_domain": True, "representation_kind": "sector_nonlinearity",
        "premise_variables": ["x"],
        "sector_premises": [{"name": "x", "min": 0, "max": 4, "measured": False, "expression": "x^2"}],
        "functions": [{"bits": [0]}, {"bits": [1]}],
    }
    alpha, scale = (0, 1) if dt is None else (1, dt)
    vertices = [
        {"vertex_id": f"v{i}", "A": [[alpha+scale*a]], "B": [[scale*b]], "C": [[c]], "D": [[0]]}
        for i, (a, b, c) in enumerate([(-1, 2, 1), (-3, 4, 2)])
    ]
    p = TSStateSpace(
        vertices, id="sector17", revision=2, state_names=["x"], kind=kind, dt=dt,
        membership_spec=ms, domain={"bounds": {"x": [0, 2]}},
        premise_availability={"mode": "partially_observed", "measured_premises": [], "unmeasured_premises": ["x"]},
    )
    pdc = PDCController(
        [[[2]], [[4]]], dt=dt, feedback_sign="negative",
        membership_ref={"model_id": p.id, "model_revision": p.revision, "membership_version": "1.0.0"},
        measurement_requirements={"required_premise_variables": ["x"], "requires_full_state": True,
                                  "allowed_ts_kinds": [kind]},
    )
    obs = DynamicController(
        [[alpha-scale*2.75]], [[scale*0.5, scale*3]], [[1]], [[0, 0]], dt=dt,
        feedback_sign="negative", interconnection_scheme="observer_based",
        ports={"inputs": [{"name": "y", "role": "y", "size": 1}, {"name": "u", "role": "u_ff", "size": 1}],
               "outputs": [{"name": "x_hat", "role": "aux", "size": 1}]},
        provenance={"ts_observer": {
            "plant_ref": {"id": p.id, "revision": p.revision},
            "L_i": [[[0.5*scale]]],
            "measured_A_vertices": [[[alpha-2*scale]]], "measured_B_vertices": [[[3*scale]]],
            "measured_C_vertices": [[[1.5]]], "unmeasured_premises": ["x"], "measured_premises": [],
        }},
        initial_state=[0.2],
    )
    return p, NonlinearDynamicController(p, pdc, obs)


def _rhs_and_signals(state):
    x, z = state
    wx, wz = x*x/4, z*z/4
    y = (2-wx)*x
    y_hat = (2-wz)*z
    u = -(4-2*wz)*z
    derivative = np.array([
        (-3+2*wx)*x + (4-2*wx)*u,
        (-3+2*wz)*z + (4-2*wz)*u + 0.5*(y-y_hat),
    ])
    return derivative, y, u, y_hat


@pytest.mark.parametrize("dt", [None, 0.01])
def test_nonlinear_regulation_uses_true_plant_weights_but_only_y_reaches_control(dt):
    p, ctrl = _sector(dt)
    got = simulate_closed_loop(None, ctrl, x0=[0.8], controller_x0=[0.15], n_steps=8, horizon=0.08)
    time = np.array(got["time"])
    start = np.array([0.8, 0.15])
    if dt is None:
        expected = solve_ivp(
            lambda _t, state: _rhs_and_signals(state)[0], (0, 0.08), start,
            method="RK45", t_eval=time, rtol=1e-12, atol=1e-14,
        ).y.T
    else:
        exact = [start]
        for _ in range(8):
            exact.append(exact[-1] + dt*_rhs_and_signals(exact[-1])[0])
        expected = np.asarray(exact)
    expected_signals = np.asarray([_rhs_and_signals(val)[1:] for val in expected])
    signals = got["signals"]
    assert got["descriptor"]["plant_ref"] == {"kind": p.kind, "id": p.id, "revision": p.revision}
    assert not got["descriptor"]["reference_available"] and "r" not in signals
    edges = got["descriptor"]["connections"]
    assert {d["to"] for d in edges if d["from"] == "pdc_law.u"} == {"plant.u", "observer.u"}
    assert all(d["from"] == "plant.y" for d in edges if d["from"].startswith("plant."))
    for i, signal in enumerate(("y", "u", "y_hat")):
        np.testing.assert_allclose(np.ravel(signals[signal]), expected_signals[:, i], atol=2e-10, rtol=0)
    np.testing.assert_allclose(np.ravel(signals["estimation_error"]), expected[:, 0]-expected[:, 1], atol=2e-10, rtol=0)
    with pytest.raises(HypothesisViolatedError, match="intervalo|fora") as exc:
        simulate_closed_loop(p, ctrl, x0=[2.1], n_steps=8, horizon=0.08)
    assert exc.value.parameters["time"] == 0
    with pytest.raises(HypothesisViolatedError, match="não possui porta"):
        simulate_closed_loop(p, ctrl, reference=1)
