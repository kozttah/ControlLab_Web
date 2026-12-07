"""Independent Phase 17 oracles: exact trajectories, transfer laws and contracts."""

from __future__ import annotations

import json
from copy import deepcopy
from math import exp
from pathlib import Path

import numpy as np
import pytest
from jsonschema import Draft202012Validator

from control_lab.core import StateSpace, TransferFunction, dispatch
from control_lab.core.controllers import DynamicController

ROOT = Path(__file__).resolve().parents[2]


def _ref(dto):
    return {key: dto[key] for key in ("kind", "id", "revision")}


def _plant(dt=None, *, pole=-1.0):
    return StateSpace([[pole]], [[1.0]], [[1.0]], [[0.0]], dt=dt, id="f9-plant", revision=7).to_dict()


def _static(k, dt=None):
    return DynamicController(
        Ac=np.empty((0, 0)), Bc=np.empty((0, 1)),
        Cc=np.empty((1, 0)), Dc=[[k]], dt=dt,
        id=f"f9-P-{k}", revision=3, feedback_sign="negative",
        interconnection_scheme="error_feedback",
    ).to_dict()


def _call(op, payload, store=None):
    return dispatch({
        "api_version": "1.0",
        "request_id": "f9-oracle-" + op,
        "project_id": "f9-ph17",
        "project_revision": 8,
        "operation": op,
        "payload": payload,
        "options": {},
        "timeout_policy": {"hard_timeout_ms": 10_000},
    }, store=store)


def _success(response):
    assert response["status"] in {"success", "warning"}, response
    return response["result"]


def _compare_config(plant, candidates):
    return {
        "kind": "ExperimentDefinition",
        "id": "continuous-f9",
        "revision": 5,
        "schema_version": "1.0.0",
        "metrics_version": "1.0.0",
        "time_domain": "continuous",
        "dt": 0.3,
        "n_steps": 5,
        "plant_ref": _ref(plant),
        "controller_refs": [_ref(c) for c in candidates],
        "units": {"input": "V", "output": "rad"},
        "scenarios": [{
            "id": "step-with-disturbance",
            "x0": [0.25],
            "reference": {"initial": 0.0, "final": 1.0, "index": 1},
            "disturbance": {"initial": 0.0, "final": -0.6, "index": 2},
        }],
    }


def test_additive_time_domain_schema_keeps_legacy_and_limits_continuous():
    plant = _plant()
    candidates = [_static(1), _static(2)]
    definition = _compare_config(plant, candidates)
    schema = json.loads((ROOT / "contracts/schemas/experiment_definition.schema.json").read_text())
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    validator.validate(definition)
    legacy = deepcopy(definition)
    del legacy["time_domain"]
    legacy["scenarios"][0]["saturation"] = {"lower": -2.0, "upper": 2.0}
    validator.validate(legacy)
    assert not validator.is_valid({**legacy, "time_domain": "continuous"})
    assert not validator.is_valid({**definition, "time_domain": "hybrid"})


def test_ab_continuous_grid_load_and_reference_follow_closed_form():
    # Solving xdot=-(1+K)x+Kr+d term by term is independent of expm and does
    # not use the project's interconnection or trajectory helper as its oracle.
    plant = _plant()
    gains = [1.25, 3.0]
    candidates = [_static(k) for k in gains]
    definition = _compare_config(plant, candidates)
    payload = {"experiment": definition, "plants": [plant], "controllers": candidates}
    before = deepcopy(payload)
    out = _success(_call("statespace.run_experiment", payload))
    assert out["experiment"] == definition
    assert payload == before
    for k, c, cell in zip(gains, candidates, out["result"]["cells"], strict=True):
        assert cell["status"] == "success", cell
        assert cell["controller_ref"] == _ref(c)
        assert cell["plant_ref"] == _ref(plant)
        series = cell["series"]
        times = [0.3 * j for j in range(6)]
        rho = 1 + k
        y = [
            0.25 * exp(-rho*t)
            + k / rho * (1 - exp(-rho*max(0, t - 0.3)))
            - 0.6 / rho * (1 - exp(-rho*max(0, t - 0.6)))
            for t in times
        ]
        r = [0.0] + [1.0] * 5
        u = [k*(reference-output) for reference, output in zip(r, y, strict=True)]
        assert series["t"] == pytest.approx(times, abs=1e-13, rel=0)
        assert series["y"] == pytest.approx(y, abs=2e-12, rel=0)
        assert series["u"] == pytest.approx(u, abs=2e-12, rel=0)
        assert series["d"] == [0.0, 0.0] + [-0.6] * 4
        assert cell["metrics"]["iae"] == pytest.approx(
            0.3 * sum(abs(r[j] - y[j]) for j in range(5)), abs=2e-12, rel=0,
        )


def test_inspection_and_simulation_use_exact_revisions_and_feedback_sign():
    plant = _plant()
    controller = _static(2)
    src = [plant, controller, {**plant, "revision": 8, "A": [[-9]]}]
    store = {("f9-ph17", x["id"], x["revision"]): x for x in src}
    refs = {"plant_ref": _ref(plant), "controller_ref": _ref(controller)}
    descriptor = _success(_call("statespace.inspect_closed_loop", refs, store))["descriptor"]
    assert descriptor["plant_ref"] == _ref(plant)
    assert descriptor["controller_ref"] == _ref(controller)
    assert descriptor["feedback_sign"] == "negative"
    assert descriptor["simulatable"] is True
    options = {"n_steps": 8, "horizon": 1.2, "reference": 1.0}
    out = _success(_call("statespace.simulate_closed_loop", {**refs, **options}, store))
    assert out["descriptor"] == descriptor
    y = [(2/3)*(1-exp(-3*t)) for t in out["time"]]
    assert np.asarray(out["signals"]["y"]).ravel() == pytest.approx(y, abs=2e-11, rel=0)
    assert np.asarray(out["signals"]["u"]).ravel() == pytest.approx([2*(1-v) for v in y], abs=2e-11, rel=0)
    no_revision = {**refs, "plant_ref": {**refs["plant_ref"], "revision": 99}}
    assert _call("statespace.inspect_closed_loop", no_revision, store)["status"] == "failure"


def _transfer(dto, domain_point):
    num = dto["num"][0][0]["data"]
    den = dto["den"][0][0]["data"]
    return np.polyval(num, domain_point) / np.polyval(den, domain_point)


def _tune(plant, method, parameters, structure="PI"):
    return _call("frequency.tune_siso", {
        "plant": plant, "method": method, "parameters": parameters, "structure": structure,
    })


@pytest.mark.parametrize("dt", [None, 0.2])
def test_explicit_pi_and_pid_have_the_published_realization(dt):
    plant = _plant(dt, pole=-1 if dt is None else 0.7)
    for structure, kd in (("PI", 0.0), ("PID", 0.08)):
        out = _success(_tune(plant, "manual", {"Kp": 0.7, "Ki": 0.4, "Kd": kd, "N": 8.0}, structure))
        assert out["structure"] == structure
        tf = out["controller_tf"]
        assert tf["dt"] == dt
        for omega in (0.1, 0.8, 2.4):
            z_or_s = complex(0, omega) if dt is None else np.exp(1j*dt*omega)
            q = z_or_s if dt is None else (1 - 1/z_or_s) / dt
            expected = 0.7 + 0.4/q + kd*8*q/(q + 8)
            assert _transfer(tf, z_or_s) == pytest.approx(expected, abs=2e-12, rel=0)


def test_discrete_crossover_hits_complex_target_and_rejects_nyquist():
    dt = 0.2
    plant = _plant(dt, pole=0.7)
    omega = 2.0
    pm = 75.0
    result = _success(_tune(plant, "crossover", {"omega_gc": omega, "target_phase_margin_deg": pm}))
    z = np.exp(1j*dt*omega)
    actual = _transfer(result["controller_tf"], z) / (z - 0.7)
    assert actual == pytest.approx(np.exp(1j*np.deg2rad(pm-180)), abs=2e-12, rel=0)
    assert _tune(plant, "crossover", {"omega_gc": np.pi/dt})["status"] == "failure"


def test_simc_series_gains_are_converted_to_parallel_before_filtering():
    # Skogestad's published interacting prescription; choose values with
    # Ti=4*(theta+tau_c) so this also exercises the reset-time cap.
    model = {"process_gain": 2.0, "tau1": 16.0, "delay": 0.25, "tau_c": 0.75, "tau2": 0.5, "N": 10}
    out = _success(_tune(_plant(), "simc", model, "PID"))
    k_c, tau_i, tau_d = 8.0, 4.0, 0.5
    kp, ki, kd = k_c*(1 + tau_d/tau_i), k_c/tau_i, k_c*tau_d
    assert out["parameters"] == pytest.approx({"Kp": kp, "Ki": ki, "Kd": kd, "N": 10})
    for p in (0.3j, 1j, 4j):
        assert _transfer(out["controller_tf"], p) == pytest.approx(
            kp+ki/p+kd*10*p/(p+10), abs=2e-12, rel=0,
        )
    assert out["evidence"]["reduced_model"]["tau2"] == 0.5


@pytest.mark.parametrize("dt", [None, 0.2])
def test_direct_target_uses_exact_domain_and_rejects_hidden_unstable_cancellation(dt):
    pole = -1.0 if dt is None else 0.7
    tau = 0.7
    args = {"target_time_constant": tau, "target_order": 2}
    out = _success(_tune(_plant(dt, pole=pole), "direct", args))
    assert out["parameters"]["target_dc_gain"] == pytest.approx(0.9)
    c = out["controller_tf"]
    controller_poles = np.roots(c["den"][0][0]["data"])
    assert np.all(controller_poles.real < 0) if dt is None else np.all(np.abs(controller_poles) < 1)
    for omega in (0.13, 0.85, 2.1):
        point = complex(0, omega) if dt is None else np.exp(1j*dt*omega)
        if dt is None:
            wanted = 0.9/(1+tau*point)**2
        else:
            a = exp(-dt/tau)
            wanted = 0.9*((1-a)/(point-a))**2
        open_loop = _transfer(c, point) / (point - pole)
        assert open_loop/(1 + open_loop) == pytest.approx(wanted, abs=2e-12, rel=0)
    assert _tune(_plant(dt, pole=1.3), "direct", args)["status"] == "failure"
    # At unity DC, 1-T_d vanishes at s=0 (or z=1). The nominal closed loop
    # can be stable while the standalone controller is not BIBO-stable.
    bad = _tune(_plant(dt, pole=pole), "direct", {**args, "target_dc_gain": 1.0})
    assert bad["status"] == "failure" and bad["error"]["code"] == "HYPOTHESIS_VIOLATED"
    assert "BIBO" in bad["error"]["message"]


@pytest.mark.parametrize("indice", ["IAE", "ISE", "ITAE"])
def test_seeded_optimization_score_and_actuation_by_hand_on_same_grid(indice):
    dt = 0.2
    pole = 0.7
    n_steps = 10

    def evaluate(kp, ki):
        plant_state = integral = value = peak = 0.0
        for k in range(n_steps + 1):
            e = 1 - plant_state
            integral += dt*e
            u = kp*e + ki*integral
            plant_state = pole*plant_state + u
            peak = max(peak, abs(u))
            if k < n_steps:
                w = k*dt if indice == "ITAE" else 1.0
                value += dt*w*(e*e if indice == "ISE" else abs(e))
        return value, peak

    seed = (0.6, 0.4)
    out = _success(_tune(_plant(dt, pole=pole), "optimize", {
        "Kp": seed[0], "Ki": seed[1], "index": indice, "horizon": 2.0, "control_limit": 1.7,
    }))
    v0, umax0 = evaluate(*seed)
    vf, umaxf = evaluate(out["parameters"]["Kp"], out["parameters"]["Ki"])
    evidence = out["evidence"]
    assert evidence["initial_value"] == pytest.approx(v0, abs=2e-12, rel=0)
    assert evidence["final_value"] == pytest.approx(vf, abs=2e-12, rel=0)
    assert evidence["initial_peak_u"] == pytest.approx(umax0, abs=2e-12, rel=0)
    assert evidence["final_peak_u"] == pytest.approx(umaxf, abs=2e-12, rel=0)
    assert vf < v0 and umaxf <= 1.7


def _scalar_pdc_rhs(state):
    # Fixed independently from the two scalar sector vertices:
    # membership on vertex 0 is state/2; the observer uses its own estimate.
    x, xhat = state
    y = (2-x/2)*x
    yhat = (2-xhat/2)*xhat
    u = -(4-xhat)*xhat
    return np.array([
        (-3+x)*x+(4-x)*u,
        (-3+xhat)*xhat+(4-xhat)*u+(y-yhat)/2,
    ])


def _scalar_pdc_reference(x0, xhat0, n):
    # Independent fixed-step RK4, ~500 sub-steps per output interval
    # (product uses adaptive DOP853 and its passively bound controller).
    h = 2e-5
    state = np.array([x0, xhat0])
    output = [state.copy()]
    for _ in range(n):
        for _ in range(500):
            k1 = _scalar_pdc_rhs(state)
            k2 = _scalar_pdc_rhs(state+h/2*k1)
            k3 = _scalar_pdc_rhs(state+h/2*k2)
            k4 = _scalar_pdc_rhs(state+h*k3)
            state += h/6*(k1+2*k2+2*k3+k4)
        output.append(state.copy())
    x, xhat = np.asarray(output).T
    return {"x": x, "x_hat": xhat, "y": (2-x/2)*x, "u": -(4-xhat)*xhat, "estimation_error": x-xhat}


def test_nonlinear_regulation_matches_independent_varying_sector_oracle():
    from tests.unit.f1.test_nonlinear_dynamic_controller import _fixture

    from control_lab.core import NonlinearDynamicController

    controller = NonlinearDynamicController(*_fixture(), id="f9-nonlinear-regulator", revision=4).to_dict()
    options = {"controller": controller, "x0": [0.8], "controller_x0": [0.3], "horizon": 0.08, "n_steps": 8}
    answer = _success(_call("statespace.simulate_closed_loop", options))
    assert answer["descriptor"]["reference_available"] is False
    assert answer["descriptor"]["controller_ref"] == _ref(controller)
    assert "r" not in answer["signals"]
    assert answer["time"] == pytest.approx(np.linspace(0, 0.08, 9), abs=1e-15, rel=0)
    for signal, oracle in _scalar_pdc_reference(0.8, 0.3, 8).items():
        assert np.asarray(answer["signals"][signal]).reshape(-1) == pytest.approx(oracle, abs=2e-9, rel=0)
    outside = _call("statespace.simulate_closed_loop", {**options, "x0": [3.0]})
    assert outside["status"] == "failure" and outside["error"]["code"] == "HYPOTHESIS_VIOLATED"
    assert "t=0" in outside["error"]["message"]


@pytest.mark.parametrize(("method", "structure", "expected"), [
    ("cohen_coon", "PI", (113/120, 2147/3780, 0)),
    ("cohen_coon", "PID", (35/24, 17/24, 35/72)),
    ("ziegler_nichols", "PI", (9/10, 27/100, 0)),
    ("ziegler_nichols", "PID", (6/5, 3/5, 3/5)),
    ("amigo", "PI", (73/360, 511/4626, 0)),
    ("amigo", "PID", (11/20, 33/100, 11/46)),
])
def test_classical_reaction_curve_reference_points_and_discrete_separation(method, structure, expected):
    # Published FOPDT recipes for K=2, tau=2, theta=1. Reusing the same
    # shape on a discrete plant must not silently reinterpret its domain.
    approx = {"process_gain": 2, "tau1": 2, "delay": 1}
    out = _success(_tune(_plant(), method, approx, structure))
    assert [out["parameters"][key] for key in ("Kp", "Ki", "Kd")] == pytest.approx(expected, rel=1e-13)
    assert _tune(_plant(0.2, pole=0.7), method, approx, structure)["status"] == "failure"


def test_positive_feedback_requires_signed_revision_and_reports_unstable_loop():
    plant = _plant()
    controller = {**_static(2), "feedback_sign": "positive"}
    payload = {"plant": plant, "controller": controller, "horizon": 1.2, "n_steps": 8, "reference": 1}
    false_override = _call("statespace.simulate_closed_loop", {**payload, "feedback_sign": "negative"})
    assert false_override["status"] == "failure"
    out = _success(_call("statespace.simulate_closed_loop", payload))
    assert out["descriptor"]["feedback_sign"] == "positive"
    assert any("e = r + y" in block["label"] for block in out["descriptor"]["blocks"])
    # xdot=(-1+K)x+Kr=x+2; x(0)=0.
    known = [2*(exp(t) - 1) for t in out["time"]]
    assert np.asarray(out["signals"]["y"]).ravel() == pytest.approx(known, abs=2e-11, rel=0)
    assert any("STABLE" in item["code"] for item in out["diagnostics"])



def test_direct_synthesis_and_inspection_do_not_erase_declared_transport_delays():
    plant = TransferFunction([1], [1, 1], provenance={"transport_delay": 0.4}).to_dict()
    target = TransferFunction([0.9], [1, 1], provenance={"transport_delay": 0.3}).to_dict()
    tests = [
        _tune(plant, "direct", {"target_time_constant": 1.0}),
        _tune(_plant(), "direct", {"target_tf": target}),
        _call("statespace.inspect_closed_loop", {"plant": plant, "controller": _static(2)}),
    ]
    for rejected in tests:
        assert rejected["status"] == "failure" and rejected["error"]["code"] == "UNSUPPORTED_MODEL"
        assert "atraso" in rejected["error"]["message"].lower()
