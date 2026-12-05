"""Unit tests for WP-PH15-01-F1-MISSING-ENGINE-RPCS (13 new Phase 15 RPC handlers)."""

from __future__ import annotations

import base64
import copy
from typing import Any

import numpy as np
import pytest

from control_lab.core.models import Dataset, StateSpace, TSStateSpace, TransferFunction
from control_lab.core.rpc import RPC_API_VERSION, SUPPORTED_OPERATIONS, dispatch_rpc
from control_lab.diagnostics import strict_json_dumps
from control_lab.io.ctrlab import parse_csv_dataset
from control_lab.io.pvm import export_pvm

PHASE15_OPERATIONS: tuple[str, ...] = (
    "identification.select_model_order",
    "identification.preprocess_dataset",
    "identification.split_train_validation",
    "identification.check_persistence_of_excitation",
    "identification.generate_prbs",
    "frequency.design_pid",
    "frequency.design_lead",
    "frequency.design_lag",
    "frequency.design_lead_lag",
    "io.extract_lti_from_pvm",
    "io.dataset_to_csv",
    "optimization.ts_unmeasured_observer_lmi",
    "fuzzy.simulate_ts_unmeasured_observer",
)


def _make_req(
    operation: str,
    payload: dict[str, Any],
    *,
    options: dict[str, Any] | None = None,
    request_id: str = "req-ph15-01",
    project_id: str = "proj-ph15",
    project_revision: int = 1,
) -> dict[str, Any]:
    return {
        "api_version": RPC_API_VERSION,
        "request_id": request_id,
        "project_id": project_id,
        "project_revision": project_revision,
        "operation": operation,
        "payload": payload,
        "options": options or {},
        "timeout_policy": {
            "hard_timeout_ms": 15000,
            "cancel_on_supersede": True,
        },
    }


def _assert_json_finite(resp: dict[str, Any]) -> None:
    encoded = strict_json_dumps(resp)
    assert isinstance(encoded, str) and len(encoded) > 0


def _make_arx_dataset(n_samples: int = 160, dt: float = 0.1, seed: int = 42) -> Dataset:
    rng = np.random.default_rng(seed)
    t = np.arange(n_samples, dtype=np.float64) * dt
    u = rng.choice([-1.0, 1.0], size=(n_samples, 1)).astype(np.float64)
    y = np.zeros((n_samples, 1), dtype=np.float64)
    for k in range(2, n_samples):
        y[k, 0] = 1.2 * y[k - 1, 0] - 0.35 * y[k - 2, 0] + 0.5 * u[k - 1, 0] + 0.01 * float(rng.standard_normal())
    return Dataset(t=t, u=u, y=y, dt=dt, id="ds_arx_ph15")


def _make_siso_plant() -> TransferFunction:
    # G(s) = 4 / (s^2 + 2s + 1)
    return TransferFunction(num=[4.0], den=[1.0, 2.0, 1.0], dt=None, id="plant_siso_ph15")


def _make_ts_partially_observed() -> TSStateSpace:
    a1 = np.array([[-1.0, 1.0], [0.0, -2.0]], dtype=np.float64)
    a2 = np.array([[-1.2, 1.0], [0.0, -2.5]], dtype=np.float64)
    b = np.array([[0.0], [1.0]], dtype=np.float64)
    c = np.array([[1.0, 0.0]], dtype=np.float64)
    d = np.array([[0.0]], dtype=np.float64)
    return TSStateSpace(
        vertices=[
            {"vertex_id": "v1", "A": a1, "B": b, "C": c, "D": d},
            {"vertex_id": "v2", "A": a2, "B": b, "C": c, "D": d},
        ],
        kind="ts_partially_observed",
        membership_spec={"version": "1.0.0", "premise_variables": ["x2"], "sum_to_one_domain": True},
        premise_availability={
            "mode": "partially_observed",
            "measured_premises": [],
            "unmeasured_premises": ["x2"],
            "estimator_required_for_pdc": True,
        },
        domain={"bounds": {"x1": [-2.0, 2.0], "x2": [-2.0, 2.0]}},
        dt=None,
        state_names=["x1", "x2"],
        input_names=["u1"],
        output_names=["y1"],
        id="ts_obs_ph15",
    )


# ---------------------------------------------------------------------------
# 0. Capabilities & SUPPORTED_OPERATIONS registration
# ---------------------------------------------------------------------------


def test_all_13_operations_registered_and_advertised() -> None:
    for op in PHASE15_OPERATIONS:
        assert op in SUPPORTED_OPERATIONS

    for cap_op in ("core.capabilities", "rpc.capabilities"):
        resp = dispatch_rpc(_make_req(cap_op, {}))
        _assert_json_finite(resp)
        assert resp["status"] == "success"
        advertised = set(resp["result"]["supported_operations"])
        for op in PHASE15_OPERATIONS:
            assert op in advertised


# ---------------------------------------------------------------------------
# 1. Identification (5 operations)
# ---------------------------------------------------------------------------


def test_identification_generate_prbs_happy_and_errors() -> None:
    store: dict[Any, Any] = {}
    resp1 = dispatch_rpc(
        _make_req(
            "identification.generate_prbs",
            {"n_samples": 128, "dt": 0.05, "amplitude": 2.0, "register_bits": 7, "clock_period": 2, "seed": 7},
        ),
        store=store,
    )
    resp2 = dispatch_rpc(
        _make_req(
            "identification.generate_prbs",
            {"n_samples": 128, "dt": 0.05, "amplitude": 2.0, "register_bits": 7, "clock_period": 2, "seed": 7},
        )
    )
    _assert_json_finite(resp1)
    assert resp1["status"] == "success"
    assert resp1["result"]["u"] == resp2["result"]["u"]
    assert len(resp1["result"]["u"]) == 128
    assert set(resp1["result"]["u"]).issubset({-2.0, 2.0})
    assert resp1["result"]["dataset"]["kind"] == "Dataset"
    assert resp1["result"]["dataset_ref"]["id"] == "prbs_dataset"

    # Bounds guard > 100_000
    resp_big = dispatch_rpc(_make_req("identification.generate_prbs", {"n_samples": 100_001, "dt": 0.1}))
    _assert_json_finite(resp_big)
    assert resp_big["status"] == "failure"
    assert resp_big["error"]["code"] == "RESOURCE_LIMIT"

    # Invalid n_samples
    resp_bad = dispatch_rpc(_make_req("identification.generate_prbs", {"n_samples": 0, "dt": 0.1}))
    _assert_json_finite(resp_bad)
    assert resp_bad["status"] == "failure"
    assert resp_bad["error"]["code"] == "VALIDATION_ERROR"


def test_identification_check_persistence_of_excitation() -> None:
    prbs_resp = dispatch_rpc(
        _make_req("identification.generate_prbs", {"n_samples": 200, "dt": 0.1, "register_bits": 8, "seed": 1})
    )
    assert prbs_resp["status"] == "success"

    pe_ok = dispatch_rpc(
        _make_req(
            "identification.check_persistence_of_excitation",
            {"dataset": prbs_resp["result"]["dataset"], "order": 4, "rtol": 1e-10},
        )
    )
    _assert_json_finite(pe_ok)
    assert pe_ok["status"] == "success"
    assert pe_ok["result"]["is_persistently_exciting"] is True
    assert pe_ok["result"]["numerical_rank"] == 4
    assert pe_ok["result"]["max_order_satisfied"] == 4
    assert len(pe_ok["result"]["covariance_eigenvalues"]) == 4

    # Constant signal is not persistently exciting
    pe_const = dispatch_rpc(
        _make_req(
            "identification.check_persistence_of_excitation",
            {"u": [1.0] * 50, "order": 3},
        )
    )
    _assert_json_finite(pe_const)
    assert pe_const["status"] in ("success", "warning")
    assert pe_const["result"]["is_persistently_exciting"] is False
    assert pe_const["result"]["max_order_satisfied"] == 0

    # Validation error on missing signal
    pe_err = dispatch_rpc(_make_req("identification.check_persistence_of_excitation", {"order": 2}))
    _assert_json_finite(pe_err)
    assert pe_err["status"] == "failure"
    assert pe_err["error"]["code"] == "VALIDATION_ERROR"


def test_identification_preprocess_dataset() -> None:
    ds = _make_arx_dataset(100)
    ds_shifted = ds.with_revision(1, u=ds.u + 3.0, y=ds.y + 5.0)
    store: dict[Any, Any] = {}

    resp = dispatch_rpc(
        _make_req(
            "identification.preprocess_dataset",
            {"dataset": ds_shifted.to_dict(), "detrend": "mean", "standardize": True},
        ),
        store=store,
    )
    _assert_json_finite(resp)
    assert resp["status"] == "success"
    assert resp["result"]["dataset"]["kind"] == "Dataset"
    stats = resp["result"]["fit_stats"]
    assert stats == resp["result"]["stats"]
    assert stats["detrend_mode"] == "mean"
    assert stats["normalized"] is True

    # Apply fitted stats without leakage to another dataset
    resp_apply = dispatch_rpc(
        _make_req(
            "identification.preprocess_dataset",
            {"dataset": ds_shifted.to_dict(), "fit_stats": stats},
        )
    )
    _assert_json_finite(resp_apply)
    assert resp_apply["status"] == "success"
    assert resp_apply["result"]["fit_stats"]["applied_from_external_fit_stats"] is True

    # Invalid detrend mode
    resp_err = dispatch_rpc(
        _make_req(
            "identification.preprocess_dataset",
            {"dataset": ds.to_dict(), "detrend": "invalid_mode"},
        )
    )
    _assert_json_finite(resp_err)
    assert resp_err["status"] == "failure"


def test_identification_split_train_validation() -> None:
    ds = _make_arx_dataset(120)
    resp = dispatch_rpc(
        _make_req(
            "identification.split_train_validation",
            {"dataset": ds.to_dict(), "train_ratio": 0.75, "detrend": "mean", "normalize": True},
        )
    )
    _assert_json_finite(resp)
    assert resp["status"] == "success"
    assert resp["result"]["train_dataset"]["kind"] == "Dataset"
    assert resp["result"]["val_dataset"]["kind"] == "Dataset"
    assert resp["result"]["split_info"]["n_train"] == 90
    assert resp["result"]["split_info"]["n_val"] == 30
    assert resp["result"]["fit_stats"]["detrend_mode"] == "mean"

    # Explicit n_train / n_val
    resp_n = dispatch_rpc(
        _make_req(
            "identification.split_train_validation",
            {"dataset": ds.to_dict(), "n_train": 80, "n_val": 40},
        )
    )
    _assert_json_finite(resp_n)
    assert resp_n["status"] == "success"
    assert resp_n["result"]["split_info"]["n_train"] == 80
    assert resp_n["result"]["split_info"]["n_val"] == 40

    # Invalid ratio
    resp_err = dispatch_rpc(
        _make_req(
            "identification.split_train_validation",
            {"dataset": ds.to_dict(), "train_ratio": 1.5},
        )
    )
    _assert_json_finite(resp_err)
    assert resp_err["status"] == "failure"


def test_identification_select_model_order() -> None:
    ds = _make_arx_dataset(180)
    resp = dispatch_rpc(
        _make_req(
            "identification.select_model_order",
            {
                "dataset": ds.to_dict(),
                "family": "arx",
                "criterion": "bic",
                "na_range": [1, 2, 3],
                "nb_range": [1, 2],
                "nk_range": [1],
                "train_ratio": 0.7,
            },
        )
    )
    _assert_json_finite(resp)
    assert resp["status"] in ("success", "warning")
    assert resp["result"]["family"] == "arx"
    assert resp["result"]["criterion"] == "bic"
    assert resp["result"]["best_order"]["na"] == 2
    assert len(resp["result"]["candidates"]) == 6
    assert resp["result"]["best_identified_model"]["kind"] == "IdentifiedModel"

    # Subspace family with orders alias
    resp_sub = dispatch_rpc(
        _make_req(
            "identification.select_model_order",
            {
                "dataset": ds.to_dict(),
                "family": "moesp",
                "orders": [1, 2],
                "criterion": "bic",
            },
        )
    )
    _assert_json_finite(resp_sub)
    assert resp_sub["status"] in ("success", "warning")
    assert resp_sub["result"]["family"] == "subspace"

    # Invalid family
    resp_err = dispatch_rpc(
        _make_req(
            "identification.select_model_order",
            {"dataset": ds.to_dict(), "family": "unknown_family"},
        )
    )
    _assert_json_finite(resp_err)
    assert resp_err["status"] == "failure"


# ---------------------------------------------------------------------------
# 2. Frequency SISO Design (4 operations)
# ---------------------------------------------------------------------------


def test_frequency_design_pid_lead_lag_lead_lag() -> None:
    plant = _make_siso_plant()
    store: dict[Any, Any] = {}

    # 2a. PID auto-tuned with plant
    pid_auto = dispatch_rpc(
        _make_req(
            "frequency.design_pid",
            {"plant": plant.to_dict(), "target_bandwidth": 2.0, "phase_margin_deg": 55.0, "N": 25.0},
        ),
        store=store,
    )
    _assert_json_finite(pid_auto)
    assert pid_auto["status"] in ("success", "warning")
    assert pid_auto["result"]["controller"]["kind"] == "DynamicController"
    assert pid_auto["result"]["controller_tf"]["kind"] == "TransferFunction"
    assert set(pid_auto["result"]["parameters"].keys()) == {"Kp", "Ki", "Kd", "N"}

    # 2b. PID explicit gains without plant
    pid_exp = dispatch_rpc(
        _make_req("frequency.design_pid", {"Kp": 2.0, "Ki": 0.5, "Kd": 0.1, "N": 15.0})
    )
    _assert_json_finite(pid_exp)
    assert pid_exp["status"] == "success"
    assert pid_exp["result"]["structure"] == "PID"
    assert pid_exp["result"]["parameters"]["Kp"] == pytest.approx(2.0)

    # 2c. Lead compensator
    lead_resp = dispatch_rpc(
        _make_req(
            "frequency.design_lead",
            {"plant": plant.to_dict(), "phase_margin_deg": 55.0, "wc": 3.0},
        )
    )
    _assert_json_finite(lead_resp)
    assert lead_resp["status"] in ("success", "warning")
    assert lead_resp["result"]["controller"]["kind"] == "DynamicController"
    assert 0.0 < lead_resp["result"]["parameters"]["alpha"] < 1.0

    # 2d. Lag compensator
    lag_resp = dispatch_rpc(
        _make_req(
            "frequency.design_lag",
            {"plant": plant.to_dict(), "phase_margin_deg": 50.0, "dc_gain_boost": 4.0},
        )
    )
    _assert_json_finite(lag_resp)
    assert lag_resp["status"] in ("success", "warning")
    assert lag_resp["result"]["controller"]["kind"] == "DynamicController"
    assert lag_resp["result"]["parameters"]["beta"] > 1.0

    # 2e. Lead-Lag compensator
    ll_resp = dispatch_rpc(
        _make_req(
            "frequency.design_lead_lag",
            {"plant": plant.to_dict(), "mode": "lead_lag", "phase_margin_deg": 55.0, "dc_gain_boost": 3.0},
        )
    )
    _assert_json_finite(ll_resp)
    assert ll_resp["status"] in ("success", "warning")
    assert ll_resp["result"]["controller"]["kind"] == "DynamicController"
    assert ll_resp["result"]["parameters"]["beta"] > 1.0

    # Validation error: discrete plant rejected
    disc_plant = TransferFunction(num=[0.5], den=[1.0, -0.5], dt=0.1, variable="z")
    err_disc = dispatch_rpc(_make_req("frequency.design_lead", {"plant": disc_plant.to_dict()}))
    _assert_json_finite(err_disc)
    assert err_disc["status"] == "failure"

    # Validation error: missing plant on design_lag
    err_no_plant = dispatch_rpc(_make_req("frequency.design_lag", {"phase_margin_deg": 50.0}))
    _assert_json_finite(err_no_plant)
    assert err_no_plant["status"] == "failure"


# ---------------------------------------------------------------------------
# 3. I/O (2 operations)
# ---------------------------------------------------------------------------


def test_io_extract_lti_from_pvm_passive_and_nonlinear_rejection() -> None:
    ss_plant = StateSpace(
        A=[[-1.0, 0.5], [0.0, -2.0]],
        B=[[0.0], [1.0]],
        C=[[1.0, 0.0]],
        D=[[0.0]],
        dt=None,
        id="ss_pvm_ph15",
    )
    exp = export_pvm(ss_plant, name="linear_test_pvm")
    assert exp.status != "failure" and exp.data is not None
    pvm_dict = exp.data["pvm"]
    pvm_json = exp.data["pvm_json"]
    pvm_b64 = base64.b64encode(pvm_json.encode("utf-8")).decode("ascii")

    # Happy path via dict, JSON string, and bytes_base64
    for payload in ({"pvm": pvm_dict}, {"pvm": pvm_json}, {"bytes_base64": pvm_b64}):
        resp = dispatch_rpc(_make_req("io.extract_lti_from_pvm", payload))
        _assert_json_finite(resp)
        assert resp["status"] in ("success", "warning")
        assert resp["result"]["code_executed"] is False
        assert resp["assumptions"]["code_executed"] is False
        assert resp["diagnostics"]["code_executed"] is False
        assert resp["result"]["model"]["kind"] == "StateSpace"
        assert resp["result"]["n_states"] == 2

    # ADR-013 passivity: malicious codeContext.code MUST NEVER execute
    malicious_pvm = copy.deepcopy(pvm_dict)
    malicious_pvm["codeContext"]["code"] = "raise RuntimeError('MUST_NEVER_EXECUTE')"
    resp_passive = dispatch_rpc(_make_req("io.extract_lti_from_pvm", {"pvm": malicious_pvm}))
    _assert_json_finite(resp_passive)
    assert resp_passive["status"] == "warning"
    assert resp_passive["result"]["code_executed"] is False
    assert any(w["code"] == "UNTRUSTED_CODE_CONTEXT_IGNORED" for w in resp_passive["warnings"])

    # Nonlinear PVM with active saturation cleanly rejected with typed error
    sat_exp = export_pvm(
        ss_plant,
        scenario={"saturation": {"enabled": True, "u_min": -1.0, "u_max": 1.0}},
        name="nonlinear_sat_pvm",
    )
    assert sat_exp.status != "failure" and sat_exp.data is not None
    resp_nl = dispatch_rpc(_make_req("io.extract_lti_from_pvm", {"pvm": sat_exp.data["pvm"]}))
    _assert_json_finite(resp_nl)
    assert resp_nl["status"] == "failure"
    assert resp_nl["error"]["code"] == "UNSUPPORTED_MODEL"

    # Validation error: missing both pvm and bytes_base64
    resp_empty = dispatch_rpc(_make_req("io.extract_lti_from_pvm", {}))
    _assert_json_finite(resp_empty)
    assert resp_empty["status"] == "failure"
    assert resp_empty["error"]["code"] == "VALIDATION_ERROR"


def test_io_dataset_to_csv() -> None:
    ds = _make_arx_dataset(25)
    store: dict[Any, Any] = {("proj-ph15", ds.id, ds.revision): ds}

    resp = dispatch_rpc(
        _make_req(
            "io.dataset_to_csv",
            {"dataset": ds.to_dict(), "delimiter": ",", "include_metadata_comments": True},
        )
    )
    _assert_json_finite(resp)
    assert resp["status"] == "success"
    assert resp["result"]["media_type"] == "text/csv; charset=utf-8"
    assert resp["result"]["n_samples"] == 25
    assert resp["result"]["columns"] == ["t", "u1", "y1"]
    assert resp["result"]["filename"].endswith(".csv")

    # Round-trip CSV parsing
    parsed = parse_csv_dataset(resp["result"]["csv_text"])
    assert parsed.n_samples == 25
    assert np.allclose(parsed.u, ds.u)
    assert np.allclose(parsed.y, ds.y)

    # Via dataset_ref from store
    resp_ref = dispatch_rpc(
        _make_req(
            "io.dataset_to_csv",
            {"dataset_ref": {"id": ds.id, "revision": ds.revision}, "filename": "custom_out"},
        ),
        store=store,
    )
    _assert_json_finite(resp_ref)
    assert resp_ref["status"] == "success"
    assert resp_ref["result"]["filename"] == "custom_out.csv"

    # Invalid delimiter
    resp_err = dispatch_rpc(
        _make_req("io.dataset_to_csv", {"dataset": ds.to_dict(), "delimiter": "|"})
    )
    _assert_json_finite(resp_err)
    assert resp_err["status"] == "failure"


# ---------------------------------------------------------------------------
# 4. Optimization & Fuzzy: TS Unmeasured Observer (2 operations)
# ---------------------------------------------------------------------------


def test_ts_unmeasured_observer_lmi_and_simulation_end_to_end() -> None:
    ts_model = _make_ts_partially_observed()

    # 4a. Compile-only mode (solve=False): 0 measured premises -> r_m = 1 measured rule
    resp_compile = dispatch_rpc(
        _make_req(
            "optimization.ts_unmeasured_observer_lmi",
            {"ts_model": ts_model.to_dict(), "alpha": 0.2, "solve": False},
        )
    )
    _assert_json_finite(resp_compile)
    assert resp_compile["status"] == "success"
    assert resp_compile["result"]["solved"] is False
    assert resp_compile["result"]["n_rules"] == 1
    assert resp_compile["result"]["n_measured_rules"] == 1

    # 4b. Full LMI synthesis + verification + gain recovery
    resp_lmi = dispatch_rpc(
        _make_req(
            "optimization.ts_unmeasured_observer_lmi",
            {
                "ts_model": ts_model.to_dict(),
                "decay_rate": 0.3,
                "lipschitz_bound": 0.05,
                "solve": True,
            },
        )
    )
    _assert_json_finite(resp_lmi)
    assert resp_lmi["status"] in ("success", "warning")
    assert resp_lmi["result"]["solved"] is True
    assert resp_lmi["result"]["P_min_eigenvalue"] > 0.0
    gains_l = resp_lmi["result"]["L_i"]
    assert len(gains_l) == 1
    assert len(gains_l[0]) == 2 and len(gains_l[0][0]) == 1
    assert resp_lmi["result"]["observer_controller"]["kind"] == "DynamicController"

    # 4c. Simulate TS unmeasured observer with recovered gains
    resp_sim = dispatch_rpc(
        _make_req(
            "fuzzy.simulate_ts_unmeasured_observer",
            {
                "ts_model": ts_model.to_dict(),
                "observer_gains": gains_l,
                "x0": [1.0, -0.5],
                "x_hat0": [0.0, 0.0],
                "t_span": [0.0, 6.0],
                "dt": 0.02,
                "u": [0.2],
                "convergence_tol": 0.1,
            },
        )
    )
    _assert_json_finite(resp_sim)
    assert resp_sim["status"] == "success"
    res_sim = resp_sim["result"]
    assert len(res_sim["t"]) > 100
    assert len(res_sim["x"]) == len(res_sim["t"])
    assert len(res_sim["x_hat"]) == len(res_sim["t"])
    assert len(res_sim["e"]) == len(res_sim["t"])
    assert len(res_sim["y"]) == len(res_sim["t"])
    assert len(res_sim["u"]) == len(res_sim["t"])
    assert res_sim["max_final_error"] < res_sim["initial_error_norm"]
    assert res_sim["converged"] is True

    # 4d. Validation errors: polytopic_uncertain rejected, missing gains rejected, step limit enforced
    poly_ts = ts_model.with_revision(
        1,
        kind="polytopic_uncertain",
        premise_availability={
            "mode": "unknown_uncertain",
            "measured_premises": [],
            "unmeasured_premises": ["x2"],
            "estimator_required_for_pdc": True,
        },
    )
    resp_poly = dispatch_rpc(
        _make_req("optimization.ts_unmeasured_observer_lmi", {"ts_model": poly_ts.to_dict()})
    )
    _assert_json_finite(resp_poly)
    assert resp_poly["status"] == "failure"
    assert resp_poly["error"]["code"] == "UNSUPPORTED_MODEL"

    resp_no_gains = dispatch_rpc(
        _make_req(
            "fuzzy.simulate_ts_unmeasured_observer",
            {"ts_model": ts_model.to_dict(), "x0": [1.0, 0.0], "x_hat0": [0.0, 0.0]},
        )
    )
    _assert_json_finite(resp_no_gains)
    assert resp_no_gains["status"] == "failure"
    assert resp_no_gains["error"]["code"] == "VALIDATION_ERROR"

    resp_too_many = dispatch_rpc(
        _make_req(
            "fuzzy.simulate_ts_unmeasured_observer",
            {
                "ts_model": ts_model.to_dict(),
                "observer_gains": gains_l,
                "x0": [1.0, 0.0],
                "x_hat0": [0.0, 0.0],
                "t_span": [0.0, 100.0],
                "dt": 1e-4,
            },
        )
    )
    _assert_json_finite(resp_too_many)
    assert resp_too_many["status"] == "failure"
    assert resp_too_many["error"]["code"] == "RESOURCE_LIMIT"
