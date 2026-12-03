"""Testes unitários da Fase 14 (WP-PH14-02-F4-IDENTIFICATION-HARDENING).

Cobre:
1. Critérios de ordem (AIC, AICc, BIC/MDL, FPE, RSS, n_params, n_eff) e seleção determinística (`select_model_order`)
   para ARX, OE e Subespaços (MOESP/N4SID);
2. Diagnóstico de Persistência de Excitação (`check_persistence_of_excitation`): PRBS/multisseno vs constante/senoide
   única, `max_order_satisfied`, autovalores da covariância e integração nos estimadores;
3. Brancura dos resíduos e independência entrada-resíduo (`analyze_residuals`): Ljung-Box Q e p-valor,
   bandas de confiança de 95% e 99%, fração/índices de excedência e bandeiras `whiteness_passed`/`independence_passed`;
4. Particionamento cronológico reproduzível (`split_train_validation` / `split_dataset`) com zero vazamento de
   estatísticas de pré-processamento (média/escala/tendência ajustadas exclusivamente no treino);
5. Padronização de métricas (`fit_percent`, `r2`, `rmse`, `nrmse`) e `diagnostics_summary` serializável em JSON
   sem NaN/Inf em todos os estimadores e em `validate_model`.
"""

from __future__ import annotations

import json
import math
from typing import Any

import numpy as np
import scipy.stats

from control_lab.core import Dataset
from control_lab.identification import (
    analyze_residuals,
    check_persistence_of_excitation,
    compute_information_criteria,
    fit_arx,
    fit_oe,
    fit_subspace,
    generate_prbs,
    select_model_order,
    split_dataset,
    split_train_validation,
    validate_model,
)


def _simulate_arx_plant(
    a_coeffs: list[float],
    b_coeffs: list[float],
    nk: int,
    u: np.ndarray,
    noise: np.ndarray | None = None,
) -> np.ndarray:
    n = u.shape[0]
    y = np.zeros(n, dtype=np.float64)
    na = len(a_coeffs)
    nb = len(b_coeffs)
    for k in range(n):
        acc = float(noise[k]) if noise is not None else 0.0
        for r in range(1, na + 1):
            if k - r >= 0:
                acc -= a_coeffs[r - 1] * y[k - r]
        for s in range(nb):
            lag = nk + s
            if k - lag >= 0:
                acc += b_coeffs[s] * float(u[k - lag])
        y[k] = acc
    return y


def _assert_json_finite(obj: Any) -> None:
    """Garante que a estrutura é estritamente serializável em JSON sem NaN ou Inf."""
    serialized = json.dumps(obj, allow_nan=False)
    assert isinstance(serialized, str) and len(serialized) > 0


# ---------------------------------------------------------------------------
# 1. Estimadores (ARX, OE, MOESP, N4SID) com ruído conhecido, métricas e JSON
# ---------------------------------------------------------------------------
def test_estimators_expose_standardized_metrics_ic_pe_and_json_summary() -> None:
    """ARX, OE, MOESP e N4SID expõem train/val metrics (fit, r2, rmse, nrmse), AIC/AICc/BIC e diagnostics_summary."""
    a_true = [-1.4, 0.65]
    b_true = [0.8, 0.4]
    dt = 0.05
    n_total = 600
    t = np.arange(n_total, dtype=np.float64) * dt
    u = generate_prbs(n_total, register_length=9, levels=(-1.0, 1.0), seed=2026)
    rng = np.random.default_rng(1401)
    y_arx = _simulate_arx_plant(a_true, b_true, 1, u, noise=rng.normal(0.0, 0.03, size=n_total))
    y_oe = _simulate_arx_plant(a_true, b_true, 1, u, noise=None) + rng.normal(0.0, 0.03, size=n_total)

    ds_tr_arx, ds_va_arx = split_dataset(Dataset(t=t, u=u, y=y_arx, dt=dt, id="ds-ph14-arx"), train_ratio=0.7)
    ds_tr_oe, ds_va_oe = split_dataset(Dataset(t=t, u=u, y=y_oe, dt=dt, id="ds-ph14-oe"), train_ratio=0.7)

    results = [
        ("ARX", fit_arx(ds_tr_arx, val_dataset=ds_va_arx, na=2, nb=2, nk=1, seed=14)),
        ("OE", fit_oe(ds_tr_oe, val_dataset=ds_va_oe, nb=2, nf=2, nk=1, seed=14)),
        ("SUBSPACE", fit_subspace(ds_tr_oe, val_dataset=ds_va_oe, order=2, horizon=8, method="moesp", seed=14)),
        ("SUBSPACE", fit_subspace(ds_tr_oe, val_dataset=ds_va_oe, order=2, horizon=8, method="n4sid", seed=14)),
    ]

    for expected_family, res in results:
        assert res.status == "success", f"{expected_family} falhou: {res.error}"
        assert res.data is not None

        # Critérios de informação completos
        ic = res.diagnostics["information_criteria"]
        for key in ("aic", "aicc", "bic", "mdl", "fpe", "rss", "n_params", "n_eff"):
            assert key in ic, f"{expected_family} sem {key}"
            assert ic[key] is not None
            assert math.isfinite(float(ic[key]))
        assert ic["mdl"] == ic["bic"]
        assert ic["aicc"] >= ic["aic"]
        assert ic["n_params"] > 0 and ic["n_eff"] > ic["n_params"] + 1
        assert res.diagnostics["aicc"] == ic["aicc"]
        assert res.diagnostics["fpe"] == ic["fpe"]

        # Métricas consistentes em treino e validação (fit_percent, r2, rmse, nrmse)
        for part in ("train", "validation"):
            pm = res.data["metrics"][part]
            for mode in ("one_step_prediction", "free_simulation"):
                mm = pm[mode]
                for mkey in ("fit_percent", "r2", "rmse", "nrmse"):
                    assert mkey in mm and mm[mkey] is not None
                    assert math.isfinite(float(mm[mkey]))
                assert mm["fit_percent"] > 90.0
                assert 0.90 < mm["r2"] <= 1.0
                assert math.isclose(mm["fit_percent"], 100.0 * (1.0 - mm["nrmse"]), rel_tol=1e-9, abs_tol=1e-9)
                assert math.isclose(mm["r2"], 1.0 - mm["nrmse"] ** 2, rel_tol=1e-9, abs_tol=1e-9)

        # Diagnóstico de PE anexado
        pe = res.diagnostics["pe_diagnostics"]
        assert pe["is_persistently_exciting"] is True
        assert pe["max_order_satisfied"] == pe["order"]

        # Resumo padronizado serializável em JSON
        summary = res.diagnostics["diagnostics_summary"]
        assert summary["family"] == expected_family
        assert summary["readiness"]["checks"]["stable"] is True
        assert summary["readiness"]["checks"]["pe_satisfied"] is True
        assert summary["readiness"]["checks"]["has_validation"] is True
        _assert_json_finite(summary)
        _assert_json_finite(res.diagnostics)

    # validate_model também expõe r2/nrmse e diagnostics_summary serializável em JSON
    val_res = validate_model(results[0][1].data["identified_model"], ds_va_arx, train_dataset=ds_tr_arx)
    assert val_res.status == "success"
    assert val_res.data is not None
    assert "diagnostics_summary" in val_res.diagnostics
    assert val_res.data["validation_metrics"]["free_simulation"]["r2"] > 0.95
    assert val_res.data["residual_diagnostics"]["whiteness_passed"] is True
    assert val_res.data["residual_diagnostics"]["independence_passed"] is True
    _assert_json_finite(val_res.diagnostics)


# ---------------------------------------------------------------------------
# 2. Seleção de ordem (AIC, AICc, BIC/MDL) via select_model_order
# ---------------------------------------------------------------------------
def test_select_model_order_recovers_true_order_by_bic_arx_and_subspace() -> None:
    """select_model_order escolhe a ordem verdadeira por BIC frente a modelos sub- e super-parametrizados."""
    a_true = [-1.35, 0.60]
    b_true = [0.75, 0.35]
    dt = 0.1
    n_total = 700
    t = np.arange(n_total, dtype=np.float64) * dt
    u = generate_prbs(n_total, register_length=10, levels=(-1.0, 1.0), seed=909)
    rng = np.random.default_rng(1402)
    y_arx = _simulate_arx_plant(a_true, b_true, 1, u, noise=rng.normal(0.0, 0.04, size=n_total))
    ds_tr, ds_va = split_dataset(Dataset(t=t, u=u, y=y_arx, dt=dt), train_ratio=0.75)

    sel_arx = select_model_order(
        ds_tr,
        ds_va,
        family="arx",
        criterion="bic",
        na_range=(1, 2, 3),
        nb_range=(1, 2, 3),
        nk_range=(1,),
    )
    assert sel_arx.status == "success"
    assert sel_arx.data is not None
    assert sel_arx.data["best_order"] == {"na": 2, "nb": 2, "nk": 1}
    assert len(sel_arx.data["candidates"]) == 9
    # Verifica critério AICc e MDL também disponíveis nos candidatos
    for cand in sel_arx.data["candidates"]:
        assert cand["mdl"] == cand["bic"]
        assert cand["aicc"] is not None and math.isfinite(cand["aicc"])

    # Subespaços: sistema discreto de 2ª ordem com ruído branco pequeno
    A_true = np.array([[0.75, -0.4], [0.4, 0.75]], dtype=np.float64)
    B_true = np.array([[1.0], [0.3]], dtype=np.float64)
    C_true = np.array([[1.0, 0.2]], dtype=np.float64)
    x = np.zeros(2, dtype=np.float64)
    y_ss = np.zeros((n_total, 1), dtype=np.float64)
    noise_ss = rng.normal(0.0, 0.02, size=n_total)
    for k in range(n_total):
        y_ss[k, 0] = float((C_true @ x)[0]) + float(noise_ss[k])
        x = A_true @ x + B_true[:, 0] * u[k]
    ds_ss_tr, ds_ss_va = split_dataset(Dataset(t=t, u=u, y=y_ss, dt=dt), train_ratio=0.75)

    sel_sub = select_model_order(
        ds_ss_tr,
        ds_ss_va,
        family="moesp",
        criterion="bic",
        order_range=(1, 2, 3, 4),
        horizon=8,
    )
    assert sel_sub.status == "success"
    assert sel_sub.data is not None
    assert sel_sub.data["best_order"]["order"] == 2
    _assert_json_finite(sel_sub.data["candidates"])


def test_compute_information_criteria_exact_aicc_bic_fpe_formulas() -> None:
    """Confere fórmulas exatas de AIC, AICc, BIC/MDL, FPE e RSS em amostra conhecida."""
    rng = np.random.default_rng(1403)
    res = rng.normal(0.0, 0.2, size=100)
    d = 4
    ic = compute_information_criteria(res, n_parameters=d)

    rss_expected = float(np.sum(res**2))
    sigma2 = rss_expected / 100.0
    aic_exp = 100.0 * math.log(sigma2) + 2.0 * d
    aicc_exp = aic_exp + (2.0 * d * (d + 1)) / (100.0 - d - 1.0)
    bic_exp = 100.0 * math.log(sigma2) + d * math.log(100.0)
    fpe_exp = sigma2 * ((100.0 + d) / (100.0 - d))

    assert math.isclose(ic["rss"], rss_expected, rel_tol=1e-12)
    assert math.isclose(ic["aic"], aic_exp, rel_tol=1e-12)
    assert math.isclose(ic["aicc"], aicc_exp, rel_tol=1e-12)
    assert math.isclose(ic["bic"], bic_exp, rel_tol=1e-12)
    assert math.isclose(ic["mdl"], bic_exp, rel_tol=1e-12)
    assert math.isclose(ic["fpe"], fpe_exp, rel_tol=1e-12)
    assert ic["n_params"] == d and ic["n_eff"] == 100


# ---------------------------------------------------------------------------
# 3. Persistência de Excitação (PE): PRBS/multisseno vs constante/senoide
# ---------------------------------------------------------------------------
def test_persistence_of_excitation_prbs_multisine_vs_constant_and_single_sine() -> None:
    """PRBS e multisseno satisfazem PE de alta ordem; constante (ordem 0) e senoide única (ordem 2) falham em ordens altas."""
    n = 400
    k = np.arange(n, dtype=np.float64)

    # 1. PRBS satisfaz PE de ordem 8
    u_prbs = generate_prbs(n, register_length=9, seed=14)
    pe_prbs = check_persistence_of_excitation(u_prbs, order=8)
    assert pe_prbs.status == "success"
    assert pe_prbs.data is not None
    assert pe_prbs.data["is_persistently_exciting"] is True
    assert pe_prbs.data["max_order_satisfied"] == 8
    assert pe_prbs.diagnostics["numerical_rank"] == 8
    assert min(pe_prbs.diagnostics["covariance_eigenvalues"]) > 0.0

    # 2. Multisseno com 5 frequências distintas satisfaz PE de ordem 8 (até 2*5 = 10)
    freqs = [0.07, 0.19, 0.37, 0.71, 1.13]
    u_multi = sum(np.sin(w * k + 0.3 * idx) for idx, w in enumerate(freqs))
    pe_multi = check_persistence_of_excitation(u_multi, order=8)
    assert pe_multi.status == "success"
    assert pe_multi.data is not None
    assert pe_multi.data["is_persistently_exciting"] is True
    assert pe_multi.data["max_order_satisfied"] == 8

    # 3. Senoide única: PE exata de ordem 2, mas falha para ordem 6
    u_sine = np.sin(0.25 * k)
    pe_sine_ok = check_persistence_of_excitation(u_sine, order=2)
    assert pe_sine_ok.status == "success"
    assert pe_sine_ok.data is not None
    assert pe_sine_ok.data["is_persistently_exciting"] is True
    assert pe_sine_ok.data["max_order_satisfied"] == 2

    pe_sine_fail = check_persistence_of_excitation(u_sine, order=6)
    assert pe_sine_fail.status == "warning"
    assert pe_sine_fail.data is not None
    assert pe_sine_fail.data["is_persistently_exciting"] is False
    assert pe_sine_fail.data["max_order_satisfied"] == 2
    assert pe_sine_fail.diagnostics["numerical_rank"] == 2
    assert any(w.code == "PERSISTENCE_OF_EXCITATION_INSUFFICIENT" for w in pe_sine_fail.warnings)

    # 4. Sinal constante: max_order_satisfied == 0
    u_const = np.full(n, 5.0, dtype=np.float64)
    pe_const = check_persistence_of_excitation(u_const, order=4)
    assert pe_const.status == "warning"
    assert pe_const.data is not None
    assert pe_const.data["is_persistently_exciting"] is False
    assert pe_const.data["max_order_satisfied"] == 0
    assert any(w.code == "PERSISTENCE_OF_EXCITATION_INSUFFICIENT" for w in pe_const.warnings)


# ---------------------------------------------------------------------------
# 4. Brancura dos resíduos (Ljung-Box + bandas 95%/99%) e independência R_eu
# ---------------------------------------------------------------------------
def test_residual_whiteness_and_input_independence_pass_and_fail_cases() -> None:
    """Ruído branco independente passa Ljung-Box e bandas 95%/99%; colorido ou correlacionado com u falha."""
    n = 600
    rng = np.random.default_rng(1404)
    u = generate_prbs(n, register_length=10, seed=404)

    # Caso A: Ruído branco puro independente de u -> passa brancura e independência
    e_white = rng.normal(0.0, 0.1, size=n)
    diag_ok = analyze_residuals(e_white, u, max_lag=20)
    expected_b95 = float(scipy.stats.norm.ppf(0.975) / math.sqrt(n))
    expected_b99 = float(scipy.stats.norm.ppf(0.995) / math.sqrt(n))
    assert math.isclose(diag_ok["confidence_bounds"]["bound_95"], expected_b95, rel_tol=1e-12)
    assert math.isclose(diag_ok["confidence_bounds"]["bound_99"], expected_b99, rel_tol=1e-12)

    # Confere fórmula exata de Ljung-Box Q
    r_ee = diag_ok["autocorrelation"]
    q_manual = n * (n + 2) * sum((r_ee[tau] ** 2) / (n - tau) for tau in range(1, 21))
    assert math.isclose(diag_ok["ljung_box_q"], q_manual, rel_tol=1e-12)
    assert math.isclose(diag_ok["ljung_box_p_value"], float(scipy.stats.chi2.sf(q_manual, df=20)), rel_tol=1e-12)
    assert diag_ok["ljung_box_p_value"] > 0.05
    assert diag_ok["whiteness_passed"] is True
    assert diag_ok["independence_passed"] is True
    _assert_json_finite(diag_ok)

    # Caso B: Resíduos fortemente coloridos AR(1) (submodelagem) -> falha brancura
    e_colored = np.zeros(n, dtype=np.float64)
    for idx in range(1, n):
        e_colored[idx] = 0.8 * e_colored[idx - 1] + e_white[idx]
    diag_col = analyze_residuals(e_colored, u, max_lag=20)
    assert diag_col["ljung_box_p_value"] < 1e-6
    assert diag_col["whiteness_passed"] is False
    assert len(diag_col["autocorr_exceeding_95_lags"]) >= 3
    assert 1 in diag_col["autocorr_exceeding_95_lags"]
    assert diag_col["autocorr_exceeding_95_fraction"] > 0.1

    # Caso C: Dinâmica de entrada não modelada presente no resíduo -> falha independência
    e_unmodeled = e_white.copy()
    e_unmodeled[2:] += 0.35 * u[:-2]
    diag_dep = analyze_residuals(e_unmodeled, u, max_lag=20)
    assert diag_dep["independence_passed"] is False
    assert 2 in diag_dep["crosscorr_exceeding_95_lags"]
    assert diag_dep["max_abs_crosscorr"] > diag_dep["confidence_bounds"]["bound_99"]


# ---------------------------------------------------------------------------
# 5. Divisão cronológica reproduzível treino/validação com zero vazamento
# ---------------------------------------------------------------------------
def test_split_train_validation_chronological_deterministic_and_zero_leakage() -> None:
    """split_train_validation é determinístico, cronológico e ajusta média/escala exclusivamente no treino."""
    n_total = 300
    dt = 0.1
    t = np.arange(n_total, dtype=np.float64) * dt
    u_base = generate_prbs(n_total, register_length=8, seed=1405) + 10.0
    y_base = _simulate_arx_plant([-0.7], [0.5], 1, u_base - 10.0) + 25.0

    # Versão B: perturba drasticamente a partição de validação (índices >= 200)
    u_perturbed_val = u_base.copy()
    y_perturbed_val = y_base.copy()
    u_perturbed_val[200:] += 500.0
    y_perturbed_val[200:] -= 1000.0

    res_a = split_train_validation(
        t=t,
        u=u_base,
        y=y_base,
        dt=dt,
        n_train=200,
        n_val=100,
        detrend_mode="mean",
        normalize=True,
    )
    res_b = split_train_validation(
        t=t,
        u=u_perturbed_val,
        y=y_perturbed_val,
        dt=dt,
        n_train=200,
        n_val=100,
        detrend_mode="mean",
        normalize=True,
    )

    assert res_a.status == "success" and res_b.status == "success"
    assert res_a.data is not None and res_b.data is not None
    _assert_json_finite(res_a.data["split_metadata"])
    _assert_json_finite(res_a.data["preprocessing_info"])

    # Zero vazamento: estatísticas e partição de treino são IDÊNTICAS mesmo com validação perturbada!
    assert res_a.data["preprocessing_info"] == res_b.data["preprocessing_info"]
    ds_tr_a = Dataset.from_dict(res_a.data["train_dataset"])
    ds_tr_b = Dataset.from_dict(res_b.data["train_dataset"])
    ds_va_a = Dataset.from_dict(res_a.data["val_dataset"])
    np.testing.assert_allclose(ds_tr_a.u, ds_tr_b.u, rtol=0.0, atol=0.0)
    np.testing.assert_allclose(ds_tr_a.y, ds_tr_b.y, rtol=0.0, atol=0.0)

    # Ordem estritamente cronológica: fim do treino < início da validação
    assert float(ds_tr_a.t[-1]) < float(ds_va_a.t[0])
    assert ds_tr_a.n_samples == 200 and ds_va_a.n_samples == 100
    # Treino normalizado tem média ~0 e std ~1
    assert abs(float(np.mean(ds_tr_a.u))) < 1e-12
    assert math.isclose(float(np.std(ds_tr_a.u)), 1.0, rel_tol=1e-12)

    # Validação de parâmetros inválidos
    res_bad_ratio = split_train_validation(t=t, u=u_base, y=y_base, dt=dt, train_ratio=1.2)
    assert res_bad_ratio.status == "failure"
    res_bad_sizes = split_train_validation(t=t, u=u_base, y=y_base, dt=dt, n_train=250, n_val=100)
    assert res_bad_sizes.status == "failure"
