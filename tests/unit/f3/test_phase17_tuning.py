"""Independent analytic and recurrence checks for Phase 17 tuning profiles."""

import math

import numpy as np
import pytest

from control_lab.core.controllers import DynamicController
from control_lab.core.models import StateSpace, TransferFunction
from control_lab.frequency.siso.phase17_tuning import tune_siso


def _tf_value(tf: dict, point: complex) -> complex:
    num, den = TransferFunction.from_dict(tf)._channel_descending_z_or_s(0, 0)
    return complex(np.polyval(num, point) / np.polyval(den, point))


def test_manual_continuous_filtered_pid_at_complex_point():
    g = TransferFunction(num=[1], den=[1, 1])
    r = tune_siso(g, method="manual", structure="PID", parameters={"Kp": 2, "Ki": 3, "Kd": 4, "N": 5})
    assert r.data is not None
    s = 0.75 + 0.5j
    assert _tf_value(r.data["controller_tf"], s) == pytest.approx(2 + 3/s + 20*s/(s+5))
    assert r.data["structure"] == "PID"


def test_manual_discrete_pi_exact_recurrence_is_native_backward_euler():
    g = TransferFunction(num=[0.1], den=[1, -0.9], dt=0.2)
    r = tune_siso(g, method="manual", parameters={"Kp": 2, "Ki": 3})
    assert r.data is not None
    ctrl = DynamicController.from_dict(r.data["controller"])
    assert ctrl.dt == pytest.approx(0.2)
    assert r.data["evidence"]["integrator"] == "backward_euler"
    x = np.zeros((ctrl.n_states, 1))
    result = []
    for e in (1.0, 0.25, -0.5, 0):
        result.append((ctrl.Cc @ x + ctrl.Dc * e).item())
        x = ctrl.Ac @ x + ctrl.Bc * e
    # I[k]=I[k−1]+Ts e[k] with I[-1]=0; u[k]=Kp e[k]+Ki I[k].
    assert result == pytest.approx([2.6, 1.25, -0.55, 0.45])


@pytest.mark.parametrize("dt", [None, 0.15])
@pytest.mark.parametrize("sign", ["negative", "positive"])
@pytest.mark.parametrize("structure", ["PI", "PID"])
def test_exact_target_point_respects_filter_and_feedback_sign(dt, sign, structure):
    plant = (
        TransferFunction(num=[1], den=[1, 1]) if dt is None
        else TransferFunction(num=[0.1], den=[1, -0.9], dt=dt)
    )
    wc, pm = 0.4, 95.0
    r = tune_siso(
        plant, method="crossover", structure=structure, feedback_sign=sign,
        parameters={"omega_gc": wc, "target_phase_margin_deg": pm, "N": 4.0},
    )
    assert r.data is not None
    p = 1j*wc if dt is None else np.exp(1j*wc*dt)
    loop_gain = _tf_value(plant.to_dict(), p) * _tf_value(r.data["controller_tf"], p)
    if sign == "positive":
        loop_gain *= -1
    assert loop_gain == pytest.approx(np.exp(1j * np.deg2rad(pm - 180)))
    if structure == "PID":
        gains = r.data["parameters"]
        assert gains["Ki"] == pytest.approx(0.1 * wc * gains["Kp"])


def test_discrete_design_rejects_nyquist_and_analog_formulas():
    p = TransferFunction(num=[0.1], den=[1, -0.9], dt=0.1)
    assert tune_siso(p, method="crossover", parameters={"omega_gc": math.pi/0.1}).status == "failure"
    assert tune_siso(p, method="simc", parameters={"process_gain": 1, "tau1": 2, "delay": 0.5}).status == "failure"


@pytest.mark.parametrize(
    ("method", "kp", "ki", "kd"),
    [
        ("simc", 1.25, 0.25, 1.0),
        ("cohen_coon", 67/24, 1.25, (67/24)*(4/11.5)),
        ("ziegler_nichols", 2.4, 1.2, 1.2),
        ("amigo", 1.0, 1.0/(3.6/1.4), 2.0/4.3),
    ],
)
def test_empirical_pid_gains_report_reduced_model_and_recipe(method, kp, ki, kd):
    # τ1=4, θ=1, K=2. τc=1 and τ2=1 for SIMC; Kc=1, Ti=4, Td=1,
    # hence its parallel ideal Kp is 1.25.
    g = TransferFunction(num=[2], den=[4, 1])
    p = {"process_gain": 2, "tau1": 4, "delay": 1}
    if method == "simc":
        p |= {"tau_c": 1, "tau2": 1}
    r = tune_siso(g, method=method, structure="PID", parameters=p)
    assert r.data is not None
    gains = r.data["parameters"]
    assert [gains[key] for key in ("Kp", "Ki", "Kd")] == pytest.approx([kp, ki, kd])
    assert r.data["evidence"]["classification"] == "heuristic"
    assert r.data["evidence"]["reduced_model"]["delay"] == 1


@pytest.mark.parametrize("dt", [None, 0.1])
def test_direct_synthesis_realizes_nominal_target(dt):
    p = (
        TransferFunction(num=[1], den=[1, 1]) if dt is None
        else TransferFunction(num=[0.1], den=[1, -0.9], dt=dt)
    )
    r = tune_siso(p, method="direct", parameters={"target_time_constant": 0.5, "target_order": 2})
    assert r.data is not None and r.diagnostics["closed_loop_stable"]
    closed_tf = TransferFunction.from_state_space(StateSpace.from_dict(r.data["closed_loop"]))
    for point in (1 + 0.1j, 2 + 0.2j):
        target = (
            1.0 / (0.5*point+1.0)**2 if dt is None
            else ((1.0-np.exp(-dt/0.5))/(point-np.exp(-dt/0.5)))**2
        )
        assert _tf_value(closed_tf.to_dict(), point) == pytest.approx(0.9 * target)
    assert r.data["structure"] == "dynamic"


@pytest.mark.parametrize(
    "plant",
    [
        TransferFunction(num=[1, -1], den=[1, 3, 2]),
        TransferFunction(num=[1], den=[1, -1]),
        TransferFunction(num=[1], den=[1, 3, 2]),
        StateSpace(A=[[-1, 0], [0, 1]], B=[[1], [0]], C=[[1, 0]], D=[[0]]),
    ],
)
def test_direct_refuses_unstable_inversion_improper_target_and_hidden_unstable_mode(plant):
    assert tune_siso(plant, method="direct", parameters={"target_time_constant": 1.0}).status == "failure"


@pytest.mark.parametrize(("dt", "index"), [(None, "ITAE"), (0.1, "IAE"), (None, "ISE")])
def test_seeded_optimization_only_returns_improvement_from_feasible_baseline(dt, index):
    plant = (
        TransferFunction(num=[1], den=[1, 1]) if dt is None
        else TransferFunction(num=[0.1], den=[1, -0.9], dt=dt)
    )
    r = tune_siso(
        plant, method="optimize", parameters={"Kp": 0.7, "Ki": 0.4, "index": index, "horizon": 5, "control_limit": 2.0},
    )
    assert r.data is not None and r.diagnostics["closed_loop_stable"]
    evidence = r.data["evidence"]
    assert evidence["final_value"] < evidence["initial_value"]
    assert evidence["final_peak_u"] <= 2.0


def test_seeded_optimization_rejects_unstable_baseline_and_preserves_cancellation():
    plant = TransferFunction(num=[1], den=[1, 1])
    assert tune_siso(plant, method="optimize", parameters={"Kp": -1.0, "Ki": -0.5}).status == "failure"
    r = tune_siso(plant, method="optimize", parameters={"Kp": 1.0, "Ki": 0.5}, cancelled=lambda: True)
    assert r.status == "failure" and r.error is not None and r.error.code == "CANCELLED"


def test_legacy_crossover_never_silently_swaps_selected_structure():
    plant = TransferFunction(num=[1], den=[1, 1])
    settings = {"omega_gc": 2.0, "target_phase_margin_deg": 55}
    assert tune_siso(plant, method="legacy_crossover", structure="PID", parameters=settings).status == "failure"
    r = tune_siso(plant, method="legacy_crossover", structure="PI", parameters=settings)
    assert r.data is not None
    assert r.data["evidence"]["classification"] == "heuristic"


def test_validation_and_no_silent_method_override():
    plant = TransferFunction(num=[1], den=[1, 1])
    assert tune_siso(plant, method="manual", parameters={"Ki": 1, "Kd": 1}).status == "failure"
    assert tune_siso(plant, method="manual", parameters={"Ki": 1, "delay": 1}).status == "failure"
    assert tune_siso(plant, method="simc", parameters={"process_gain": -1, "tau1": 2, "delay": 0.5}).status == "failure"


@pytest.mark.parametrize("dt", [None, 0.2])
def test_direct_synthesis_keeps_nonminimum_zero_in_target_not_controller(dt):
    if dt is None:
        plant = TransferFunction(num=[-1, 1], den=[1, 2, 1])
        target = TransferFunction(num=[-0.5, 0.5], den=[1, 2, 1])
    else:
        plant = TransferFunction(num=[1, -2], den=[1, -1, 0.25], dt=dt)
        target = TransferFunction(num=[0.1, -0.2], den=[1, -1, 0.25], dt=dt)
    r = tune_siso(plant, method="direct", parameters={"target_tf": target.to_dict()})
    assert r.data is not None, r.error
    assert r.data["evidence"]["shared_numerator_factor_degree"] == 1
    assert r.data["evidence"]["controller_bibo_stable"]
    for matrix in (DynamicController.from_dict(r.data["controller"]).Ac,
                   StateSpace.from_dict(r.data["closed_loop"]).A):
        poles = np.linalg.eigvals(matrix)
        assert np.all(poles.real < 0) if dt is None else np.all(np.abs(poles) < 1)
    for point in (0.2+0.3j, 1j, 2.5):
        expected = ((point+1)**2/(2*point**2+5*point+1) if dt is None else
                    0.1*(point-0.5)**2/(point**2-1.1*point+0.45))
        assert _tf_value(r.data["controller_tf"], point) == pytest.approx(expected, abs=1e-12)


@pytest.mark.parametrize(("target_num", "passes"), [([0.1, -0.2, 0.1], True), ([0.1, -0.1], False),
                                                  ([0.1, -0.2, 0.100000001], False)])
def test_direct_synthesis_checks_multiplicity_and_rejects_nearby_zero(target_num, passes):
    plant = TransferFunction(num=[1, -2, 1], den=[1, 3, 3, 1])
    target = TransferFunction(num=target_num, den=[1, 3, 3, 1])
    r = tune_siso(plant, method="direct", parameters={"target_tf": target.to_dict()})
    if passes:
        assert r.data is not None, r.error
        assert r.data["evidence"]["shared_numerator_factor_degree"] == 2
    else:
        assert r.error is not None and "BIBO" in r.error.message


@pytest.mark.parametrize("dt", [None, 0.2])
def test_direct_synthesis_explicit_dc_gain_and_marginal_controller_gate(dt):
    dc = 0 if dt is None else 1
    plant = TransferFunction(num=[1], den=[1, 1] if dt is None else [1, -0.5], dt=dt)
    parameters = {"target_time_constant": 1.0, "target_order": 1}
    r = tune_siso(plant, method="direct", parameters={**parameters, "target_dc_gain": 0.6})
    assert r.data is not None, r.error
    closed_tf = TransferFunction.from_state_space(StateSpace.from_dict(r.data["closed_loop"]))
    assert _tf_value(closed_tf.to_dict(), dc) == pytest.approx(0.6)
    r = tune_siso(plant, method="direct", parameters={**parameters, "target_dc_gain": 1.0})
    assert r.error is not None and "BIBO" in r.error.message


def _real_lag_plant(taus, gain=2):
    denominator = [1.0]
    for tau in taus:
        denominator = np.polymul(denominator, [tau, 1])
    return TransferFunction(num=[gain], den=denominator)


def test_empirical_automatic_real_lags_choose_simplest_qualified_model():
    plant = _real_lag_plant([4, 0.2, 0.02], gain=-2)
    r = tune_siso(plant, method="simc", parameters={"reduction_mode": "automatic"})
    assert r.data is not None, r.error
    evidence = r.data["evidence"]
    assert evidence["model_source"] == "automatic"
    assert evidence["reduced_model"] == pytest.approx({
        "process_gain": -2, "tau1": 4.1, "delay": 0.12, "tau2": None,
    })
    assert evidence["reduction"]["recommended_order"] == 1
    assert evidence["reduction"]["candidates"][0]["step_error"] == pytest.approx(0.0183, abs=0.002)
    assert evidence["reduction"]["candidates"][0]["frequency_error"] == pytest.approx(0.042, abs=0.004)


def test_empirical_automatic_recommends_second_order_but_does_not_switch_pi_to_pid():
    plant = _real_lag_plant([4, 1, 0.2])
    settings = {"reduction_mode": "automatic", "tau_c": 1.0}
    r = tune_siso(plant, method="simc", parameters=settings)
    assert r.error is not None and "recomenda ordem 2" in r.error.message
    r = tune_siso(plant, method="simc", structure="PID", parameters=settings)
    assert r.data is not None, r.error
    evidence = r.data["evidence"]
    assert evidence["reduced_model"] == pytest.approx({
        "process_gain": 2, "tau1": 4, "tau2": 1.1, "delay": 0.1,
    })
    assert evidence["reduction"]["selected_order"] == evidence["reduction"]["recommended_order"] == 2
    assert [row["accepted"] for row in evidence["reduction"]["candidates"]] == [False, True]


@pytest.mark.parametrize("method", ["simc", "amigo", "cohen_coon", "ziegler_nichols"])
def test_empirical_no_synthetic_delay_or_mixed_inputs(method):
    plant = _real_lag_plant([4])
    r = tune_siso(plant, method=method, parameters={"reduction_mode": "automatic"})
    if method == "simc":
        assert r.data is not None, r.error
        assert r.data["evidence"]["reduced_model"]["delay"] == 0.0
    else:
        assert r.error is not None and "atraso efetivo nulo" in r.error.message
    r = tune_siso(plant, method=method, parameters={"reduction_mode": "automatic", "delay": 0.1})
    assert r.error is not None and "Não combine" in r.error.message


def test_empirical_rejects_oscillatory_model_and_unsuitable_real_model_fit():
    plant = TransferFunction(num=[2], den=[1, 1, 3])
    r = tune_siso(plant, method="simc", parameters={"reduction_mode": "automatic"})
    assert r.error is not None and "oscilatórios" in r.error.message
    plant = _real_lag_plant([4, 3.8, 3.5, 3, 2.8, 2, 1.8, 1.5])
    r = tune_siso(plant, method="simc", structure="PID", parameters={"reduction_mode": "automatic"})
    assert r.error is not None and "não passou" in r.error.message


def test_empirical_reorders_half_rule_lags_and_accepts_original_ss_realization():
    plant = _real_lag_plant([4, 4, 0.2]).to_state_space()
    r = tune_siso(plant, method="simc", structure="PID", parameters={"reduction_mode": "automatic"})
    assert r.data is not None, r.error
    assert r.data["evidence"]["reduced_model"] == pytest.approx({
        "process_gain": 2, "tau1": 4.1, "tau2": 4, "delay": 0.1,
    })


@pytest.mark.parametrize("delay_in_target", [False, True])
def test_direct_synthesis_does_not_discard_declared_external_transfer_delay(delay_in_target):
    plant = TransferFunction(
        num=[1], den=[1, 1], provenance={} if delay_in_target else {"transport_delay": 0.4},
    )
    target = TransferFunction(
        num=[0.8], den=[1, 2], provenance={"transport_delay": 0.4} if delay_in_target else {},
    )
    out = tune_siso(plant, method="direct", parameters={"target_tf": target.to_dict()})
    assert out.error is not None
    assert "atraso externo" in out.error.message
