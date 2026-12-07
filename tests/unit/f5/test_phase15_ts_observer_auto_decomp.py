"""Testes unitários da Fase 15 (WP-PH15-05B) para decomposição automática de observadores TS (F5).

Valida:
1. Extração exata da base medida (A_bar_i, C_bar_i) com r_m = 2^{|P_m|} regras (sem dupla contagem
   das premissas não medidas) para modelos simbólicos qLPV (Setor, TPMT, FEMT) e modelos apenas por vértices.
2. Cálculo automático dos vértices de perturbação (dA_k, dC_k):
   - `dmvt_nonlinearity` (Zemouche & Boutayeb, 2013; Nguyen et al., 2021): cantos setoriais entrada a entrada;
   - `gradient_factorization` (Quintana, Estrada-Manzo & Bernal, FSS 2020): matriz incremental telescópica
     com extração de acoplamento direcional via SVD centrada (2^{d_eff} vértices acoplados);
   - `user_defined`: vértices manuais aplicados sobre a base medida extraída automaticamente.
3. Rejeição estrita de `polytopic_uncertain` (`HypothesisViolatedError`) e modelos discretos (`UnsupportedModelError`).
4. Convergência em malha fechada/observador via `ts_unmeasured_observer_lmi` + `simulate_ts_unmeasured_observer`
   e isolamento estrito de sinais medidos em `build_ts_observer_simulation_callbacks`.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from control_lab.core.models import TSStateSpace
from control_lab.core.tensors import tensor_to_array
from control_lab.diagnostics import (
    HypothesisViolatedError,
    UnsupportedModelError,
    ValidationError,
)
from control_lab.fuzzy import (
    TSUnmeasuredObserverSpec,
    build_ts_observer_simulation_callbacks,
    derive_ts_femt,
    derive_ts_sector,
    derive_ts_tpmt,
    derive_ts_unmeasured_observer_spec,
    differentiate_expression,
    evaluate_scalar,
    simulate_ts_unmeasured_observer,
)
from control_lab.optimization import (
    recover_ts_observer_gains,
    solve,
    ts_unmeasured_observer_lmi,
)


def _build_symbolic_1meas_1unmeas_coupled_ts() -> TSStateSpace:
    """Planta simbólica qLPV com 1 premissa medida (z1=x1) e 1 não medida acoplada (z2=sin(x2)/x2).

    Dinâmica real:
      dx1 = (-2.0 + 0.4*x1)*x1 + 2.0*x2 + sin(x2)
      dx2 = -1.0*x1 - 3.5*x2 - 2.0*sin(x2) + u
      y   = x1
    Logo:
      phi_1(x) = sin(x2),  phi_2(x) = -2*sin(x2)  (acoplamento direcional exato phi_2 = -2*phi_1!)
    Em x2 in [-pi/3, pi/3]: cos(x2) in [0.5, 1.0].
    """
    res = derive_ts_sector(
        premises=[
            {"name": "z1", "expression": "x1", "measured": True},
            {"name": "z2", "expression": "sin(x2)/(x2)", "measured": False},
        ],
        state_bounds={
            "x1": [-1.0, 1.0],
            "x2": [-math.pi / 3.0, math.pi / 3.0],
        },
        A_expr=[
            ["-2.0 + 0.4 * z1", "2.0 + z2"],
            ["-1.0", "-3.5 - 2.0 * z2"],
        ],
        B_expr=[["0.0"], ["1.0"]],
        C_expr=[["1.0", "0.0"]],
        model_id="ts-sym-1m-1u-coupled",
    )
    assert res.status in ("success", "warning"), res.error
    assert res.data is not None
    return TSStateSpace.from_dict(res.data["ts_state_space"])


def test_symbolic_1meas_1unmeas_coupled_dmvt_vs_gradient_factorization() -> None:
    ts_model = _build_symbolic_1meas_1unmeas_coupled_ts()
    assert ts_model.n_vertices == 4  # 2^2 regras na planta completa

    # 1. DMVT automático: r_m = 2 regras medidas, 2^2 = 4 vértices de perturbação desacoplados
    spec_dmvt = derive_ts_unmeasured_observer_spec(ts_model, method="dmvt_nonlinearity")
    assert isinstance(spec_dmvt, TSUnmeasuredObserverSpec)
    assert spec_dmvt.method == "dmvt_nonlinearity"
    assert len(spec_dmvt.A_vertices) == 2
    assert len(spec_dmvt.C_vertices) == 2
    assert spec_dmvt.plant_A_vertices is not None and len(spec_dmvt.plant_A_vertices) == 4
    assert spec_dmvt.measured_indices == (0,)
    assert spec_dmvt.unmeasured_indices == (1,)
    assert spec_dmvt.measured_premises == ("z1",)
    assert spec_dmvt.unmeasured_premises == ("z2",)

    # Base medida contém EXCLUSIVAMENTE os termos constantes + medidos (z1 in {+1, -1})
    expected_A_bar_0 = np.array([[-1.6, 2.0], [-1.0, -3.5]])
    expected_A_bar_1 = np.array([[-2.4, 2.0], [-1.0, -3.5]])
    assert np.allclose(spec_dmvt.A_vertices[0], expected_A_bar_0, atol=1e-12)
    assert np.allclose(spec_dmvt.A_vertices[1], expected_A_bar_1, atol=1e-12)

    assert len(spec_dmvt.delta_A_vertices) == 4
    assert len(spec_dmvt.delta_C_vertices) == 4
    for dA, dC in zip(spec_dmvt.delta_A_vertices, spec_dmvt.delta_C_vertices):
        # Coluna medida j=0 identicamente nula
        assert np.allclose(dA[:, 0], 0.0, atol=1e-14)
        assert np.allclose(dC, 0.0, atol=1e-14)

    dmvt_pairs = sorted(
        (round(float(dA[0, 1]), 6), round(float(dA[1, 1]), 6)) for dA in spec_dmvt.delta_A_vertices
    )
    assert dmvt_pairs == [(0.5, -2.0), (0.5, -1.0), (1.0, -2.0), (1.0, -1.0)]

    # 2. Fatoração Exata do Gradiente (Quintana et al., FSS 2020): APENAS 2^1 = 2 vértices acoplados!
    spec_gf = derive_ts_unmeasured_observer_spec(ts_model, method="gradient_factorization")
    assert spec_gf.method == "gradient_factorization"
    assert len(spec_gf.A_vertices) == 2
    assert np.allclose(spec_gf.A_vertices[0], expected_A_bar_0, atol=1e-12)
    assert np.allclose(spec_gf.A_vertices[1], expected_A_bar_1, atol=1e-12)

    assert len(spec_gf.delta_A_vertices) == 2
    assert len(spec_gf.delta_C_vertices) == 2
    for dA in spec_gf.delta_A_vertices:
        assert np.allclose(dA[:, 0], 0.0, atol=1e-14)
        # Acoplamento direcional exato: dA[k][1, 1] == -2 * dA[k][0, 1]
        assert float(dA[1, 1]) == pytest.approx(-2.0 * float(dA[0, 1]), abs=1e-11)

    gf_col01 = sorted(float(dA[0, 1]) for dA in spec_gf.delta_A_vertices)
    assert gf_col01[0] == pytest.approx(0.5, abs=1e-6)
    assert gf_col01[1] == pytest.approx(1.0, abs=1e-6)


def test_symbolic_0meas_1unmeas_produces_single_constant_observer_base() -> None:
    """Quando nenhuma premissa é medida (|P_m| = 0), A_vertices deve ter r_m = 1 matriz constante."""
    res = derive_ts_sector(
        premises=[
            {"name": "z1", "expression": "cos(x2)", "measured": False},
        ],
        state_bounds={"x1": [-1.5, 1.5], "x2": [-1.0, 1.0]},
        A_expr=[
            ["-1.5", "1.0 + 0.3 * z1"],
            ["-2.0", "-3.0 - 0.4 * z1"],
        ],
        B_expr=[["0.0"], ["1.0"]],
        C_expr=[["1.0", "0.0"]],
    )
    assert res.status in ("success", "warning")
    assert res.data is not None
    ts_model = TSStateSpace.from_dict(res.data["ts_state_space"])
    assert ts_model.n_vertices == 2

    spec = derive_ts_unmeasured_observer_spec(ts_model, method="gradient_factorization")
    assert len(spec.A_vertices) == 1
    assert len(spec.C_vertices) == 1
    assert spec.plant_A_vertices is not None and len(spec.plant_A_vertices) == 2
    assert np.allclose(spec.A_vertices[0], np.array([[-1.5, 1.0], [-2.0, -3.0]]), atol=1e-12)
    assert np.allclose(spec.C_vertices[0], np.array([[1.0, 0.0]]), atol=1e-12)
    assert len(spec.delta_A_vertices) == 2
    for dA in spec.delta_A_vertices:
        assert np.allclose(dA[:, 0], 0.0, atol=1e-14)
        assert float(dA[1, 1]) == pytest.approx((-0.4 / 0.3) * float(dA[0, 1]), abs=1e-10)

    # Síntese LMI + convergência do observador com r_m = 1 ganho L_1
    prob = ts_unmeasured_observer_lmi(
        spec.A_vertices,
        spec.C_vertices,
        delta_A_vertices=spec.delta_A_vertices,
        delta_C_vertices=spec.delta_C_vertices,
        alpha=0.4,
        method=spec.method,
    )
    sol = solve(prob, backend="native_primal_dual")
    assert sol.status != "failure", sol.error
    assert sol.data is not None
    gains_L = recover_ts_observer_gains(prob, tensor_to_array(sol.data["x"]))
    assert len(gains_L) == 1

    sim = simulate_ts_unmeasured_observer(
        spec,
        gains_L,
        x0=[1.0, -0.8],
        x_hat0=[-0.2, 0.6],
        t_span=(0.0, 6.0),
        dt=0.01,
        u_fn=lambda t: np.array([0.4 * math.sin(1.5 * t)]),
    )
    assert sim["converged"] is True
    assert sim["max_final_error"] < 1e-3


def test_vertex_only_4rule_1meas_1unmeas_and_2rule_demo_all_modes() -> None:
    """Testa TSStateSpace puramente por vértices (sem A_expr simbólica em provenance)."""
    # 1. Planta de 4 regras (z1 medido, z2 não medido -> r_m = 2 regras medidas)
    # A(z1, z2) com z1 variando (0,0) em {-1.5, -2.5} e z2 acoplando (0,1)=±0.25 e (1,1)=-3.0 ∓ 0.5
    A_00 = np.array([[-1.5, 1.25], [-1.0, -3.5]])
    A_01 = np.array([[-1.5, 0.75], [-1.0, -2.5]])
    A_10 = np.array([[-2.5, 1.25], [-1.0, -3.5]])
    A_11 = np.array([[-2.5, 0.75], [-1.0, -2.5]])
    B_c = np.array([[0.0], [1.0]])
    C_c = np.array([[1.0, 0.0]])
    D_c = np.array([[0.0]])

    ts_4r = TSStateSpace(
        vertices=[
            {"vertex_id": f"r{idx + 1}", "A": A_mat, "B": B_c, "C": C_c, "D": D_c}
            for idx, A_mat in enumerate((A_00, A_01, A_10, A_11))
        ],
        kind="ts_partially_observed",
        dt=None,
        membership_spec={
            "version": "1.0.0",
            "premise_variables": ["z1", "z2"],
            "sum_to_one_domain": True,
            "functions": [
                {"id": "h1", "vertex_id": "r1"},
                {"id": "h2", "vertex_id": "r2"},
                {"id": "h3", "vertex_id": "r3"},
                {"id": "h4", "vertex_id": "r4"},
            ],
        },
        premise_availability={
            "mode": "partially_observed",
            "measured_premises": ["z1"],
            "unmeasured_premises": ["z2"],
            "estimator_required_for_pdc": True,
        },
        domain={"bounds": {"z1": [-1.0, 1.0], "z2": [-1.0, 1.0]}},
        state_names=["x1", "x2"],
        input_names=["u1"],
        output_names=["y1"],
        provenance={"source": "unit_test_vertex_only"},
    )

    spec_dmvt = derive_ts_unmeasured_observer_spec(ts_4r, method="dmvt_nonlinearity")
    assert len(spec_dmvt.A_vertices) == 2
    assert np.allclose(spec_dmvt.A_vertices[0], np.array([[-1.5, 1.0], [-1.0, -3.0]]))
    assert np.allclose(spec_dmvt.A_vertices[1], np.array([[-2.5, 1.0], [-1.0, -3.0]]))
    assert len(spec_dmvt.delta_A_vertices) == 4  # 2 entradas variantes desacopladas

    spec_gf = derive_ts_unmeasured_observer_spec(ts_4r, method="gradient_factorization")
    assert len(spec_gf.A_vertices) == 2
    assert np.allclose(spec_gf.A_vertices[0], spec_dmvt.A_vertices[0])
    assert np.allclose(spec_gf.A_vertices[1], spec_dmvt.A_vertices[1])
    assert len(spec_gf.delta_A_vertices) == 2  # acoplamento direcional exato (d_eff = 1)!
    for dA in spec_gf.delta_A_vertices:
        assert float(dA[1, 1]) == pytest.approx(-2.0 * float(dA[0, 1]), abs=1e-12)

    # Modo manual user_defined sobre a base medida extraída automaticamente
    custom_dA = [
        np.array([[0.0, -0.3], [0.0, 0.6]]),
        np.array([[0.0, 0.3], [0.0, -0.6]]),
    ]
    spec_ud = derive_ts_unmeasured_observer_spec(
        ts_4r,
        method="user_defined",
        delta_A_vertices=custom_dA,
    )
    assert spec_ud.method == "user_defined"
    assert len(spec_ud.A_vertices) == 2
    assert np.allclose(spec_ud.A_vertices[0], spec_dmvt.A_vertices[0])
    assert len(spec_ud.delta_A_vertices) == 2
    assert len(spec_ud.delta_C_vertices) == 2
    assert np.allclose(spec_ud.delta_A_vertices[0], custom_dA[0])

    # Síntese LMI + convergência na planta de 4 regras usando o spec de 2 regras medidas
    prob_4r = ts_unmeasured_observer_lmi(
        spec_gf.A_vertices,
        spec_gf.C_vertices,
        delta_A_vertices=spec_gf.delta_A_vertices,
        delta_C_vertices=spec_gf.delta_C_vertices,
        alpha=0.4,
        method=spec_gf.method,
    )
    sol_4r = solve(prob_4r, backend="native_primal_dual")
    assert sol_4r.status != "failure", sol_4r.error
    assert sol_4r.data is not None
    gains_4r = recover_ts_observer_gains(prob_4r, tensor_to_array(sol_4r.data["x"]))
    assert len(gains_4r) == 2

    sim_4r = simulate_ts_unmeasured_observer(
        spec_gf,
        gains_4r,
        x0=[0.8, -0.7],
        x_hat0=[-0.3, 0.5],
        t_span=(0.0, 6.0),
        dt=0.01,
        u_fn=lambda t: np.array([0.3 * math.cos(t)]),
        ts_model=ts_4r,
    )
    assert sim_4r["converged"] is True
    assert sim_4r["max_final_error"] < 1e-3

    # 2. Modelo demo de 2 regras sem premissas medidas (`ts-unmeasured-2r-demo`)
    ts_demo = TSStateSpace(
        vertices=[
            {
                "vertex_id": "r1",
                "A": np.array([[0.0, 1.0], [-1.8, -0.9]]),
                "B": B_c,
                "C": C_c,
                "D": D_c,
            },
            {
                "vertex_id": "r2",
                "A": np.array([[0.0, 1.0], [-2.2, -1.1]]),
                "B": B_c,
                "C": C_c,
                "D": D_c,
            },
        ],
        kind="ts_partially_observed",
        dt=None,
        membership_spec={
            "version": "1.0.0",
            "premise_variables": ["z1"],
            "sum_to_one_domain": True,
            "functions": [
                {"id": "mf-1", "expression": "(1 + sin(z1)) / 2"},
                {"id": "mf-2", "expression": "(1 - sin(z1)) / 2"},
            ],
        },
        premise_availability={
            "mode": "partially_observed",
            "measured_premises": [],
            "unmeasured_premises": ["z1"],
            "estimator_required_for_pdc": True,
        },
        domain={"bounds": {"z1": [-1.0, 1.0]}},
        state_names=["x1", "x2"],
        input_names=["u1"],
        output_names=["y1"],
        provenance={"source": "dock_example_loader"},
    )
    spec_demo = derive_ts_unmeasured_observer_spec(ts_demo, method="gradient_factorization")
    assert len(spec_demo.A_vertices) == 1
    assert np.allclose(spec_demo.A_vertices[0], np.array([[0.0, 1.0], [-2.0, -1.0]]))
    assert len(spec_demo.delta_A_vertices) == 2


def test_end_to_end_lmi_and_faithful_simulation_for_symbolic_coupled_plant() -> None:
    """Testa convergência e isolamento de sinais medidos nos modos DMVT e Gradient Factorization."""
    ts_model = _build_symbolic_1meas_1unmeas_coupled_ts()

    for method in ("dmvt_nonlinearity", "gradient_factorization"):
        spec = derive_ts_unmeasured_observer_spec(ts_model, method=method)
        prob = ts_unmeasured_observer_lmi(
            spec.A_vertices,
            spec.C_vertices,
            delta_A_vertices=spec.delta_A_vertices,
            delta_C_vertices=spec.delta_C_vertices,
            alpha=0.5,
            method=spec.method,
        )
        sol = solve(prob, backend="native_primal_dual")
        assert sol.status != "failure", sol.error
        assert sol.data is not None
        assert sol.data["certificate_status"] == "validated_dual"
        gains_L = recover_ts_observer_gains(prob, tensor_to_array(sol.data["x"]))
        assert len(gains_L) == 2  # agendado apenas pelas 2 regras medidas!

        # Verifica isolamento de sinais medidos nos callbacks
        cbs = build_ts_observer_simulation_callbacks(ts_model, spec)
        y_meas = np.array([0.42])
        # Alterar o estado não medido x_hat[1] NÃO pode afetar os pesos medidos h^meas(z_m)!
        w_a = cbs["measured_premise_fn"](y_meas, np.array([-0.9, -0.8]), None)
        w_b = cbs["measured_premise_fn"](y_meas, np.array([0.9, 0.7]), None)
        assert np.allclose(w_a, w_b, atol=1e-14)
        # E x_tilde[0] usa exatamente x_1 recuperado de y_meas, enquanto x_tilde[1] usa x_hat[1]
        xt = cbs["reconstruct_tilde_x_fn"](y_meas, np.array([-0.5, 0.33]))
        assert xt[0] == pytest.approx(0.42, abs=1e-14)
        assert xt[1] == pytest.approx(0.33, abs=1e-14)

        sim = simulate_ts_unmeasured_observer(
            spec,
            gains_L,
            x0=[0.7, -0.9],
            x_hat0=[-0.4, 0.8],
            t_span=(0.0, 6.0),
            dt=0.01,
            u_fn=lambda t: np.array([0.5 * math.sin(t)]),
            ts_model=ts_model,
        )
        assert sim["converged"] is True
        assert sim["max_final_error"] < 1e-3
        assert sim["y"].shape == (sim["t"].shape[0], 1)
        assert sim["y_hat"].shape == (sim["t"].shape[0], 1)


def test_femt_derived_model_and_nonlinear_output_and_error_guards() -> None:
    """Valida modelos FEMT, saídas com termo não medido psi(x) e guardas de erro."""
    femt_res = derive_ts_femt(
        state_bounds={"x1": [-1.0, 1.0], "x2": [-0.8, 0.8]},
        A_expr=[
            ["-2.0 + 0.3 * sin(x1)", "1.0 + 0.2 * cos(x2)"],
            ["-1.0", "-3.0 - 0.4 * cos(x2)"],
        ],
        B_expr=[["0.0"], ["1.0"]],
        C_expr=[["1.0", "0.1 * sin(x2)/(x2)"]],
        measured_states={"x1": True, "x2": False},
        grid_points=15,
    )
    assert femt_res.status in ("success", "warning"), femt_res.error
    assert femt_res.data is not None
    ts_femt = TSStateSpace.from_dict(femt_res.data["ts_state_space"])

    spec_femt = derive_ts_unmeasured_observer_spec(ts_femt, method="gradient_factorization")
    # y also depends on x2: marking x1 as measured does not make it recoverable
    # from the existing sensor, so sin(x1) belongs to the residual.
    assert len(spec_femt.A_vertices) == 1
    callbacks = build_ts_observer_simulation_callbacks(ts_femt, spec_femt)
    np.testing.assert_array_equal(callbacks["measured_premise_fn"](np.array([0.2]), np.array([0.6, -0.2])), [1.0])
    np.testing.assert_array_equal(callbacks["measured_premise_fn"](np.array([0.2]), np.array([-0.6, 0.2])), [1.0])
    assert len(spec_femt.delta_C_vertices) == len(spec_femt.delta_A_vertices)
    # Como C tem termo não linear em x2 na única linha de saída, nenhum estado é isolado limpo
    assert spec_femt.measured_indices == ()
    assert spec_femt.unmeasured_indices == (0, 1)
    assert any(not np.allclose(dC, 0.0) for dC in spec_femt.delta_C_vertices)

    # Guardas: polytopic_uncertain -> HypothesisViolatedError; dt != None -> UnsupportedModelError
    v_base = [
        {
            "vertex_id": "v1",
            "A": np.array([[-1.0, 0.0], [0.0, -2.0]]),
            "B": np.array([[0.0], [1.0]]),
            "C": np.array([[1.0, 0.0]]),
            "D": np.array([[0.0]]),
        }
    ]
    poly_ts = TSStateSpace(
        vertices=v_base,
        kind="polytopic_uncertain",
        dt=None,
        membership_spec={
            "version": "1.0.0",
            "premise_variables": ["p1"],
            "sum_to_one_domain": True,
            "functions": [{"id": "f1", "weight": 1.0}],
        },
        premise_availability={
            "mode": "unknown_uncertain",
            "measured_premises": [],
            "unmeasured_premises": ["p1"],
        },
        domain={"bounds": {"p1": [0.0, 1.0]}},
    )
    with pytest.raises(HypothesisViolatedError):
        derive_ts_unmeasured_observer_spec(poly_ts)

    disc_ts = TSStateSpace(
        vertices=v_base,
        kind="ts_measured",
        dt=0.05,
        membership_spec={
            "version": "1.0.0",
            "premise_variables": ["p1"],
            "sum_to_one_domain": True,
            "functions": [{"id": "f1", "weight": 1.0}],
        },
        premise_availability={
            "mode": "all_measured",
            "measured_premises": ["p1"],
            "unmeasured_premises": [],
            "estimator_required_for_pdc": False,
        },
        domain={"bounds": {"p1": [0.0, 1.0]}},
    )
    with pytest.raises(UnsupportedModelError):
        derive_ts_unmeasured_observer_spec(disc_ts)

    with pytest.raises(ValidationError):
        derive_ts_unmeasured_observer_spec(ts_femt, method="user_defined")

    with pytest.raises(ValidationError):
        derive_ts_unmeasured_observer_spec(ts_femt, method="unknown_method")


def test_symbolic_differentiation_smooth_at_origin_for_sinc_and_cos1m() -> None:
    """Garante diferenciabilidade C^infty na origem para primitivas sinc_rad e cos1m_div_u."""
    d_sinc = differentiate_expression("sinc_rad(x2) * x1", "x2")
    assert evaluate_scalar(d_sinc, {"x1": 2.0, "x2": 0.0}) == pytest.approx(0.0, abs=1e-15)
    # Em x2 = 0.3, d/dx2 [sin(x2)/x2 * x1] = x1 * (x2*cos(x2) - sin(x2)) / x2^2
    u = 0.3
    expected = 2.0 * (u * math.cos(u) - math.sin(u)) / (u * u)
    assert evaluate_scalar(d_sinc, {"x1": 2.0, "x2": u}) == pytest.approx(expected, rel=1e-13)

    d_cos1m = differentiate_expression("cos1m_div_u(x2) * x1", "x2")
    assert evaluate_scalar(d_cos1m, {"x1": 3.0, "x2": 0.0}) == pytest.approx(1.5, abs=1e-15)


def test_tpmt_3state_multicolumn_unmeasured_telescoping_observer() -> None:
    """Testa planta de 3 estados (TPMT) com 2 estados não medidos U=(1, 2) e acoplamento telescópico."""
    tpmt_res = derive_ts_tpmt(
        state_bounds={"x1": [-1.0, 1.0], "x2": [-0.6, 0.6], "x3": [-0.6, 0.6]},
        A_expr=[
            ["-2.0 + 0.3 * x1", "1.0", "0.0"],
            ["-0.5", "-3.0", "1.0 + 0.15 * cos(x2)"],
            ["0.0", "-1.0", "-4.0 - 0.15 * sin(x3)"],
        ],
        B_expr=[["0.0"], ["0.0"], ["1.0"]],
        C_expr=[["1.0", "0.0", "0.0"]],
        measured_states={"x1": True, "x2": False, "x3": False},
        grid_points=11,
    )
    assert tpmt_res.status in ("success", "warning"), tpmt_res.error
    assert tpmt_res.data is not None
    ts_tpmt = TSStateSpace.from_dict(tpmt_res.data["ts_state_space"])

    spec = derive_ts_unmeasured_observer_spec(ts_tpmt, method="gradient_factorization")
    assert len(spec.A_vertices) == 2  # apenas x1 é medido -> r_m = 2
    assert spec.measured_indices == (0,)
    assert spec.unmeasured_indices == (1, 2)
    for dA in spec.delta_A_vertices:
        assert np.allclose(dA[:, 0], 0.0, atol=1e-14)

    prob = ts_unmeasured_observer_lmi(
        spec.A_vertices,
        spec.C_vertices,
        delta_A_vertices=spec.delta_A_vertices,
        delta_C_vertices=spec.delta_C_vertices,
        alpha=0.3,
        method=spec.method,
    )
    sol = solve(prob, backend="native_primal_dual")
    assert sol.status != "failure", sol.error
    assert sol.data is not None
    gains_L = recover_ts_observer_gains(prob, tensor_to_array(sol.data["x"]))

    sim = simulate_ts_unmeasured_observer(
        spec,
        gains_L,
        x0=[0.6, -0.4, 0.5],
        x_hat0=[0.0, 0.3, -0.3],
        t_span=(0.0, 6.0),
        dt=0.01,
    )
    assert sim["converged"] is True
    assert sim["max_final_error"] < 1e-3



@pytest.mark.parametrize("method", ["dmvt_nonlinearity", "gradient_factorization"])
def test_sector_counts_only_axes_in_base_and_refuses_unknown_input_gain(method: str) -> None:
    def build(b: str) -> TSStateSpace:
        result = derive_ts_sector(
            premises=[{"name": "z1", "expression": "x1", "measured": True},
                      {"name": "z2", "expression": "x2", "measured": False}],
            state_bounds={"x1": [-1.0, 1.0], "x2": [-1.0, 1.0]},
            A_expr=[["-2", "1 + 0.2*z1*z2"], ["-1", "-3"]],
            B_expr=[["0"], [b]], C_expr=[["1", "0"]],
        )
        assert result.data is not None, result.error
        return TSStateSpace.from_dict(result.data["ts_state_space"])
    plant = build("1")
    spec = derive_ts_unmeasured_observer_spec(plant, method=method)
    assert plant.n_vertices == 4
    assert len(spec.A_vertices) == 1
    np.testing.assert_allclose(spec.A_vertices[0], [[-2, 1], [-1, -3]])
    # Even though z1 is absent from the base, it remains in the Jacobian of phi.
    assert max(v[0, 1] for v in spec.delta_A_vertices) >= 0.4 - 1e-9
    assert min(v[0, 1] for v in spec.delta_A_vertices) <= -0.4 + 1e-9
    with pytest.raises(UnsupportedModelError, match=r"B\(x\)u"):
        derive_ts_unmeasured_observer_spec(build("1 + 0.5*z2"), method=method)


@pytest.mark.parametrize("derive", [derive_ts_femt, derive_ts_tpmt])
def test_nonsector_symbolic_measured_base_reconstructs_off_grid(derive) -> None:
    result = derive(
        state_bounds={"x1": [-1.0, 1.0], "x2": [-1.0, 1.0]},
        A_expr=[["-2 + 0.2*sin(x1)", "1 + 0.3*cos(x2)"],
                ["-1 + 0.4*sin(x1)", "-3"]],
        B_expr=[["0"], ["1"]], C_expr=[["1", "0"]],
        measured_states={"x1": True, "x2": False}, grid_points=9,
    )
    assert result.data is not None, result.error
    model = TSStateSpace.from_dict(result.data["ts_state_space"])
    spec = derive_ts_unmeasured_observer_spec(model, method="dmvt_nonlinearity")
    assert len(spec.A_vertices) == 2 < model.n_vertices
    assert spec.ts_model_ref["decomposition_target"] == "symbolic_original"
    assert spec.ts_model_ref["perturbation_coverage"] == "analytic_interval"
    cb = build_ts_observer_simulation_callbacks(model, spec)
    for y in (-0.91, -0.27, 0.37, 0.83):
        w = cb["measured_premise_fn"](np.array([y]), np.array([-0.8, 0.6]))
        np.testing.assert_array_equal(w, cb["measured_premise_fn"](np.array([y]), np.array([0.8, -0.6])))
        expected = [[-2 + 0.2*math.sin(y), 1], [-1 + 0.4*math.sin(y), -3]]
        np.testing.assert_allclose(np.tensordot(w, spec.A_vertices, axes=1), expected, atol=1e-14)


def test_vertex_only_tpmt_uses_explicit_basis_order_not_binary_position() -> None:
    recipe = derive_ts_tpmt(
        state_bounds={"x1": [-1.0, 1.0], "x2": [-1.0, 1.0]},
        A_expr=[["-2 + 0.5*x1", "1 + 0.25*x2"], ["-1", "-3 - 0.5*x2"]],
        B_expr=[["0"], ["1"]], C_expr=[["1", "0"]],
        measured_states={"x1": True, "x2": False}, grid_points=9,
    )
    assert recipe.data is not None, recipe.error
    dto = recipe.data["ts_state_space"]
    assert len(dto["vertices"]) == 4
    perm = [0, 3, 2, 1]
    before = dto["vertices"]
    dto["vertices"] = [before[k] for k in perm]
    functions = dto["membership_spec"]["functions"]
    dto["membership_spec"]["functions"] = [functions[k] for k in perm]
    # Imported rule-only data has no symbolic equation provenance. Set the
    # analytically known constant input gain rather than use SVD roundoff.
    dto["provenance"].pop("ts_derivation", None)
    for v in dto["vertices"]:
        v["B"]["data"] = [0.0, 1.0]
    plant = TSStateSpace.from_dict(dto)
    spec = derive_ts_unmeasured_observer_spec(plant, method="dmvt_nonlinearity")
    assert spec.ts_model_ref["perturbation_coverage"] == "numerical_experimental"
    assert len(spec.A_vertices) == 2
    cb = build_ts_observer_simulation_callbacks(plant, spec)
    for y in (-0.63, 0.31):
        weights = cb["measured_premise_fn"](np.array([y]), np.array([0.45, -0.71]))
        actual = np.tensordot(weights, spec.A_vertices, axes=1)
        np.testing.assert_allclose(actual, [[-2 + 0.5*y, 1], [-1, -3]], atol=1e-12)
