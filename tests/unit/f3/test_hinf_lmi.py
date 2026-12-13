"""Independent analytic and frequency oracles for full-order synthesis."""

from __future__ import annotations

import numpy as np

from control_lab.core.models import StateSpace
from control_lab.frequency.mimo.hinf_lmi import solve_hinf_target
from control_lab.frequency.mimo.synthesis import (
    design_hinf_mixed_sensitivity_lmi,
    expand_performance_weight,
)


def test_rectangular_mixed_sensitivity_singular_weights_and_d22() -> None:
    # One open-loop unstable but measurable mode, with nonzero feedthrough.
    # W_U strictly proper, W_T zero and W_S ignores output 2.
    plant = StateSpace(
        A=[[0.3, 0.2], [0, -1.0]],
        B=[[1, 0], [0.3, 1]],
        C=[[1, 0], [0, 1], [0.2, 1]],
        D=[[0, 0], [0.2, 0], [0, 0]],
    )
    ws = {"channels": [0.2, 0.0, 0.1]}
    wu = {"dc_gain": 0.02, "hf_gain": 0.0, "corner": 2.0}
    gamma = 1.0
    answer = design_hinf_mixed_sensitivity_lmi(plant, w_s=ws, w_u=wu, w_t=0.0, gamma_target=gamma)
    assert answer.data is not None
    assert answer.data["strict_brl_verified"]
    assert answer.data["hinf_norm_exact"] is None
    assert all(x is None for x in answer.data["inv_ws_bound"])
    k = StateSpace.from_dict(answer.data["controller"])
    assert (k.n_outputs, k.n_inputs, k.n_states) == (2, 3, 4)

    def transfer(sys: StateSpace, w: float) -> np.ndarray:
        return sys.C @ np.linalg.solve(1j * w * np.eye(sys.n_states) - sys.A, sys.B) + sys.D

    # Recompute the physical map from G and K, independently of the LFT/BRL assembler.
    ws_ss = expand_performance_weight(ws, 3, "ws")
    wu_ss = expand_performance_weight(wu, 2, "wu")
    for w in np.logspace(-4, 4, 131):
        gw, kw = transfer(plant, w), transfer(k, w)
        sy = np.linalg.solve(np.eye(3) + gw @ kw, np.eye(3))
        z = np.vstack((transfer(ws_ss, w) @ sy, transfer(wu_ss, w) @ kw @ sy))
        assert np.linalg.norm(z, 2) < gamma


def test_hidden_unstable_mode_cannot_receive_nominal_certificate() -> None:
    plant = StateSpace(A=[[1.0]], B=[[0.0]], C=[[0.0]], D=[[0.0]])
    ans = design_hinf_mixed_sensitivity_lmi(plant, w_s=0.0, w_u=0.0, w_t=0.0, raise_on_error=False)
    assert ans.status == "failure"
    assert ans.error is not None
    assert ans.error.code == "NUMERICAL_INCONCLUSIVE"


def test_zero_d12_d21_allowed_for_full_order() -> None:
    # wz=1/(s+2) regardless of the chosen stabilizing controller.
    p = dict(
        A=np.array([[-2.0]]),
        B1=np.array([[1.0]]),
        C1=np.array([[1.0]]),
        B2=np.array([[0.0]]),
        C2=np.array([[0.0]]),
        D11=np.array([[0.0]]),
        D12=np.array([[0.0]]),
        D21=np.array([[0.0]]),
        D22=np.array([[0.25]]),
        n_states=1,
        n_w=1,
        n_u=1,
        n_y=1,
        n_z=1,
    )
    assert solve_hinf_target(p, 0.55) is not None
    assert solve_hinf_target(p, 0.5) is None


def test_static_plant_and_zero_objective() -> None:
    ans = design_hinf_mixed_sensitivity_lmi([[1.0]], w_s=0.0, w_u=0.0, w_t=0.0)
    assert ans.data is not None and ans.data["controller_states"] == 0


def test_no_integrators_in_performance_filter() -> None:
    integrator = StateSpace(A=[[0.0]], B=[[1.0]], C=[[1.0]], D=[[0.0]])
    ans = design_hinf_mixed_sensitivity_lmi([[1.0]], w_s=integrator, raise_on_error=False)
    assert ans.error is not None and ans.error.code == "VALIDATION_ERROR"


def test_selected_dc_error_integrator_with_direct_feedthrough() -> None:
    plant = StateSpace(A=[[-1.0]], B=[[1.0]], C=[[1.0], [0.4]], D=[[0.1], [0.0]])
    ans = design_hinf_mixed_sensitivity_lmi(
        plant,
        w_s=0.2,
        w_u=0.2,
        w_t=0.0,
        integral_outputs=[0],
        gamma_target=1.0,
    )
    assert ans.data is not None and ans.data["integral_outputs"] == [0]
    k = StateSpace.from_dict(ans.data["controller"])
    # Steady-state equations for reference [1, 0]; solve without the closed
    # interconnection implementation. Variables: xG, xK, u.
    gg, kk = plant.n_states, k.n_states
    A = np.block(
        [
            [plant.A, np.zeros((gg, kk)), plant.B],
            [-k.B @ plant.C, k.A, -k.B @ plant.D],
            [-k.D @ plant.C, k.C, -np.eye(1) - k.D @ plant.D],
        ]
    )
    ref = np.array([1.0, 0.0])
    x = np.linalg.solve(A, np.r_[np.zeros(gg), -k.B @ ref, -k.D @ ref])
    e = ref - plant.C @ x[:gg] - plant.D @ x[-1:]
    assert abs(e[0]) < 1e-10
    assert abs(e[1]) > 0.1
    assert k.n_inputs == plant.n_outputs and k.n_outputs == plant.n_inputs


def test_impossible_dc_integral_selection_refused_before_sdp() -> None:
    plant = StateSpace(A=[[-1.0]], B=[[1.0]], C=[[1.0], [0.4]], D=[[0.0], [0.0]])
    ans = design_hinf_mixed_sensitivity_lmi(plant, integral_outputs=[0, 1], raise_on_error=False)
    assert ans.error is not None and ans.error.code == "VALIDATION_ERROR"


def test_nominal_tf_retains_tiny_nonzero_direct_feedthrough() -> None:
    from control_lab.core.models import TransferFunction
    from control_lab.frequency.mimo.mixed_hinf_lmi import _bounded_tf_realization

    v = 2.0**-50
    tf = TransferFunction(num=[v, 0.0], den=[1.0, 1.0])
    b = _bounded_tf_realization(tf)
    assert b["D"].x[0, 0] == v
    assert b["C"].x[0, 0] == -v
    assert b["A"].x[0, 0] == -1.0


def test_2x2_bench_default_filters_certify_fixed_target() -> None:
    plant = StateSpace(
        A=[[-1.0, 0.4], [0.2, -2.0]],
        B=[[1.0, 0.3], [0.2, 1.5]],
        C=np.eye(2),
        D=np.zeros((2, 2)),
    )
    ans = design_hinf_mixed_sensitivity_lmi(
        plant,
        w_s={"dc_gain": 100.0, "wb": 1.0, "m_s": 2.0},
        w_u={"gain": 0.05},
        w_t={"wt": 10.0, "m_t": 1.5, "at": 0.01},
        gamma_target=1.0,
    )
    assert ans.data is not None and ans.data["strict_brl_verified"]
    assert float(ans.data["hinf_norm_grid"]) < 1.0
