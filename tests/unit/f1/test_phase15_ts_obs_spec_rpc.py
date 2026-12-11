"""Unit tests for WP-PH15-05C-F1-TS-OBS-SPEC-RPC.

Covers:
1. Registration and capabilities of `fuzzy.derive_ts_unmeasured_observer_spec`.
2. Symbolic TS (via `fuzzy.derive_ts_sector`) and vertex-only TS with 1 measured premise
   + 1 unmeasured premise (2^2 = 4 plant rules -> r_m = 2 measured rules): validation of
   all 3 modes (`dmvt_nonlinearity`, `gradient_factorization`, `user_defined`), absence
   of double-counting in `Am_vertices`, automatic generation of `delta_A_vertices` /
   `delta_C_vertices`, and rejection of `user_defined` without `delta_A_vertices`.
3. End-to-end RPC pipeline:
   `fuzzy.derive_ts_unmeasured_observer_spec`
   -> `optimization.ts_unmeasured_observer_lmi`
   -> `DynamicController.from_dict(observer_controller)` + `store` registration
      + `interconnection_scheme == "observer_based"`
   -> `fuzzy.simulate_ts_unmeasured_observer` converging ||x(t) - x_hat(t)|| -> 0.
4. `ts_model_ref` resolution from `store` and backward compatibility with explicit
   `A_vertices` / `C_vertices`.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pytest

from control_lab.core.controllers import DynamicController
from control_lab.core.models import StateSpace, TSStateSpace
from control_lab.core.rpc import RPC_API_VERSION, SUPPORTED_OPERATIONS, dispatch_rpc
from control_lab.diagnostics import strict_json_dumps


def _make_req(
    operation: str,
    payload: dict[str, Any],
    *,
    options: dict[str, Any] | None = None,
    request_id: str = "req-ph15-05c",
    project_id: str = "proj-ph15-05c",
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


def _build_symbolic_4rule_ts_via_rpc() -> dict[str, Any]:
    """Derives a 4-rule symbolic qLPV TSStateSpace (z1=x1 measured, z2=sin(x2)/x2 unmeasured)."""
    resp = dispatch_rpc(
        _make_req(
            "fuzzy.derive_ts_sector",
            {
                "premises": [
                    {"name": "z1", "expression": "x1", "measured": True},
                    {"name": "z2", "expression": "sin(x2)/(x2)", "measured": False},
                ],
                "state_bounds": {
                    "x1": [-1.0, 1.0],
                    "x2": [-math.pi / 3.0, math.pi / 3.0],
                },
                "A_expr": [
                    ["-2.0 + 0.4 * z1", "2.0 + z2"],
                    ["-1.0", "-3.5 - 2.0 * z2"],
                ],
                "B_expr": [["0.0"], ["1.0"]],
                "C_expr": [["1.0", "0.0"]],
                "model_id": "ts-sym-4r-ph15-05c",
            },
        )
    )
    _assert_json_finite(resp)
    assert resp["status"] in ("success", "warning")
    ts_dict: dict[str, Any] = resp["result"]["ts_state_space"]
    assert len(ts_dict["vertices"]) == 4
    return ts_dict


def _build_vertex_only_4rule_ts() -> TSStateSpace:
    """Builds a 4-rule vertex-only TSStateSpace (z1 measured, z2 unmeasured -> r_m = 2)."""
    a_00 = np.array([[-1.5, 1.25], [-1.0, -3.5]], dtype=np.float64)
    a_01 = np.array([[-1.5, 0.75], [-1.0, -2.5]], dtype=np.float64)
    a_10 = np.array([[-2.5, 1.25], [-1.0, -3.5]], dtype=np.float64)
    a_11 = np.array([[-2.5, 0.75], [-1.0, -2.5]], dtype=np.float64)
    b_c = np.array([[0.0], [1.0]], dtype=np.float64)
    c_c = np.array([[1.0, 0.0]], dtype=np.float64)
    d_c = np.array([[0.0]], dtype=np.float64)

    return TSStateSpace(
        vertices=[
            {"vertex_id": f"r{idx + 1}", "A": a_mat, "B": b_c, "C": c_c, "D": d_c}
            for idx, a_mat in enumerate((a_00, a_01, a_10, a_11))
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
        id="ts-vo-4r-ph15-05c",
    )


def test_derive_ts_unmeasured_observer_spec_registered_and_capabilities() -> None:
    op = "fuzzy.derive_ts_unmeasured_observer_spec"
    assert op in SUPPORTED_OPERATIONS

    for cap_op in ("core.capabilities", "rpc.capabilities", "worker.ping"):
        resp = dispatch_rpc(_make_req(cap_op, {}))
        _assert_json_finite(resp)
        assert resp["status"] == "success"
        assert op in resp["result"]["supported_operations"]


def test_symbolic_and_vertex_only_4rule_all_three_modes_and_validations() -> None:
    ts_sym_dict = _build_symbolic_4rule_ts_via_rpc()
    ts_vo = _build_vertex_only_4rule_ts()

    # --- A. Symbolic model (4 plant rules -> 2 measured rules) ---
    resp_sym_dmvt = dispatch_rpc(
        _make_req(
            "fuzzy.derive_ts_unmeasured_observer_spec",
            {"ts_model": ts_sym_dict, "method": "dmvt_nonlinearity"},
        )
    )
    _assert_json_finite(resp_sym_dmvt)
    assert resp_sym_dmvt["status"] == "success"
    res_dmvt = resp_sym_dmvt["result"]
    assert res_dmvt["code_executed"] is False
    assert resp_sym_dmvt["assumptions"]["code_executed"] is False
    assert resp_sym_dmvt["assumptions"]["measured_base_decomposition"] is True
    assert res_dmvt["method"] == "dmvt_nonlinearity"
    assert res_dmvt["n_plant_rules"] == 4
    assert res_dmvt["n_measured_rules"] == 2
    assert res_dmvt["n_perturbations"] == 4
    assert res_dmvt["measured_indices"] == [0]
    assert res_dmvt["unmeasured_indices"] == [1]
    assert res_dmvt["measured_premises"] == ["z1"]
    assert res_dmvt["unmeasured_premises"] == ["z2"]
    assert res_dmvt["Am_vertices"] == res_dmvt["measured_A_vertices"]
    assert res_dmvt["Cm_vertices"] == res_dmvt["measured_C_vertices"]

    # Absence of double-counting: column 1 of Am_vertices has only constant 2.0 (no z2 contribution)
    expected_am_0 = np.array([[-1.6, 2.0], [-1.0, -3.5]])
    expected_am_1 = np.array([[-2.4, 2.0], [-1.0, -3.5]])
    assert np.allclose(res_dmvt["Am_vertices"][0], expected_am_0, atol=1e-12)
    assert np.allclose(res_dmvt["Am_vertices"][1], expected_am_1, atol=1e-12)
    for da_mat, dc_mat in zip(res_dmvt["delta_A_vertices"], res_dmvt["delta_C_vertices"]):
        da_np = np.asarray(da_mat, dtype=np.float64)
        dc_np = np.asarray(dc_mat, dtype=np.float64)
        assert np.allclose(da_np[:, 0], 0.0, atol=1e-14)
        assert np.allclose(dc_np, 0.0, atol=1e-14)

    # Gradient factorization on symbolic model -> coupled directional SVD (2 vertices instead of 4)
    resp_sym_gf = dispatch_rpc(
        _make_req(
            "fuzzy.derive_ts_unmeasured_observer_spec",
            {"ts_model": ts_sym_dict},
            options={"method": "gradient_factorization"},
        )
    )
    _assert_json_finite(resp_sym_gf)
    assert resp_sym_gf["status"] == "success"
    res_gf = resp_sym_gf["result"]
    assert res_gf["method"] == "gradient_factorization"
    assert res_gf["n_plant_rules"] == 4
    assert res_gf["n_measured_rules"] == 2
    assert res_gf["n_perturbations"] == 2
    assert np.allclose(res_gf["Am_vertices"][0], expected_am_0, atol=1e-12)
    assert np.allclose(res_gf["Am_vertices"][1], expected_am_1, atol=1e-12)
    for da_mat in res_gf["delta_A_vertices"]:
        da_np = np.asarray(da_mat, dtype=np.float64)
        assert float(da_np[1, 1]) == pytest.approx(-2.0 * float(da_np[0, 1]), abs=1e-11)

    # User-defined mode on symbolic model
    custom_da = [[[0.0, 0.4], [0.0, -0.8]], [[0.0, 1.1], [0.0, -2.2]]]
    resp_sym_ud = dispatch_rpc(
        _make_req(
            "fuzzy.derive_ts_unmeasured_observer_spec",
            {"ts_model": ts_sym_dict, "method": "user_defined", "delta_A_vertices": custom_da},
        )
    )
    _assert_json_finite(resp_sym_ud)
    assert resp_sym_ud["status"] == "success"
    res_ud = resp_sym_ud["result"]
    assert res_ud["method"] == "user_defined"
    assert res_ud["n_measured_rules"] == 2
    assert res_ud["n_perturbations"] == 2
    assert np.allclose(res_ud["delta_A_vertices"][0], custom_da[0])
    assert len(res_ud["delta_C_vertices"]) == 2

    # --- B. Vertex-only model (4 plant rules -> 2 measured rules) ---
    for mode, expected_pert in (("dmvt_nonlinearity", 4), ("gradient_factorization", 2)):
        resp_vo = dispatch_rpc(
            _make_req(
                "fuzzy.derive_ts_unmeasured_observer_spec",
                {"ts_model": ts_vo.to_dict(), "method": mode},
            )
        )
        _assert_json_finite(resp_vo)
        assert resp_vo["status"] == "success"
        r_vo = resp_vo["result"]
        assert r_vo["n_plant_rules"] == 4
        assert r_vo["n_measured_rules"] == 2
        assert r_vo["n_perturbations"] == expected_pert
        assert np.allclose(r_vo["Am_vertices"][0], [[-1.5, 1.0], [-1.0, -3.0]])
        assert np.allclose(r_vo["Am_vertices"][1], [[-2.5, 1.0], [-1.0, -3.0]])

    # --- C. Rejection of user_defined without delta_A_vertices + invalid model errors ---
    resp_ud_missing = dispatch_rpc(
        _make_req(
            "fuzzy.derive_ts_unmeasured_observer_spec",
            {"ts_model": ts_vo.to_dict(), "method": "user_defined"},
        )
    )
    _assert_json_finite(resp_ud_missing)
    assert resp_ud_missing["status"] == "failure"
    assert resp_ud_missing["error"]["code"] == "VALIDATION_ERROR"

    resp_missing_model = dispatch_rpc(_make_req("fuzzy.derive_ts_unmeasured_observer_spec", {}))
    _assert_json_finite(resp_missing_model)
    assert resp_missing_model["status"] == "failure"
    assert resp_missing_model["error"]["code"] == "VALIDATION_ERROR"

    ss_lti = StateSpace(A=[[-1.0]], B=[[1.0]], C=[[1.0]], D=[[0.0]], dt=None)
    resp_wrong_kind = dispatch_rpc(
        _make_req("fuzzy.derive_ts_unmeasured_observer_spec", {"model": ss_lti.to_dict()})
    )
    _assert_json_finite(resp_wrong_kind)
    assert resp_wrong_kind["status"] == "failure"
    assert resp_wrong_kind["error"]["code"] == "UNSUPPORTED_MODEL"

    poly_ts = ts_vo.with_revision(
        1,
        kind="polytopic_uncertain",
        premise_availability={
            "mode": "unknown_uncertain",
            "measured_premises": [],
            "unmeasured_premises": ["z1", "z2"],
            "estimator_required_for_pdc": True,
        },
    )
    resp_poly = dispatch_rpc(
        _make_req("fuzzy.derive_ts_unmeasured_observer_spec", {"ts_model": poly_ts.to_dict()})
    )
    _assert_json_finite(resp_poly)
    assert resp_poly["status"] == "failure"
    assert resp_poly["error"]["code"] == "UNSUPPORTED_MODEL"

    disc_ts = ts_vo.with_revision(1, dt=0.05)
    resp_disc = dispatch_rpc(
        _make_req("fuzzy.derive_ts_unmeasured_observer_spec", {"ts_model": disc_ts.to_dict()})
    )
    _assert_json_finite(resp_disc)
    assert resp_disc["status"] == "failure"
    assert resp_disc["error"]["code"] == "UNSUPPORTED_MODEL"


def test_full_pipeline_spec_to_lmi_observer_controller_and_simulation_convergence() -> None:
    ts_sym_dict = _build_symbolic_4rule_ts_via_rpc()
    ts_sym_obj = TSStateSpace.from_dict(ts_sym_dict)
    store: dict[Any, Any] = {("proj-ph15-05c", ts_sym_obj.id, ts_sym_obj.revision): ts_sym_obj}

    # Step 1: Derive spec via RPC using ts_model_ref in store
    resp_spec = dispatch_rpc(
        _make_req(
            "fuzzy.derive_ts_unmeasured_observer_spec",
            {
                "ts_model_ref": {"id": ts_sym_obj.id, "revision": ts_sym_obj.revision},
                "method": "gradient_factorization",
            },
        ),
        store=store,
    )
    _assert_json_finite(resp_spec)
    assert resp_spec["status"] == "success"
    assert resp_spec["result"]["n_measured_rules"] == 2
    assert resp_spec["result"]["n_perturbations"] == 2

    # Step 2: Synthesize observer LMI via ts_model_ref -> canonical DynamicController in store
    resp_lmi = dispatch_rpc(
        _make_req(
            "optimization.ts_unmeasured_observer_lmi",
            {
                "ts_model_ref": {"id": ts_sym_obj.id, "revision": ts_sym_obj.revision},
                "method": "gradient_factorization",
                "alpha": 0.4,
                "solve": True,
            },
        ),
        store=store,
    )
    _assert_json_finite(resp_lmi)
    assert resp_lmi["status"] in ("success", "warning")
    res_lmi = resp_lmi["result"]
    assert res_lmi["solved"] is True
    assert res_lmi["n_rules"] == 2
    assert res_lmi["n_measured_rules"] == 2
    assert len(res_lmi["L_i"]) == 2
    assert res_lmi["measured_premises"] == ["z1"]
    assert res_lmi["unmeasured_premises"] == ["z2"]
    assert len(res_lmi["measured_A_vertices"]) == 2
    assert len(res_lmi["delta_A_vertices"]) == 2

    # Validate canonical DynamicController round-trip and store registration
    obs_dict = res_lmi["observer_controller"]
    obs_ref = res_lmi["observer_controller_ref"]
    obs_ctrl = DynamicController.from_dict(obs_dict)
    assert obs_ctrl.id == f"obs-ts-{ts_sym_obj.id}"
    assert obs_ctrl.id == obs_ref["id"]
    assert obs_ctrl.revision == obs_ref["revision"]
    assert obs_ctrl.interconnection_scheme == "observer_based"
    assert obs_ctrl.feedback_sign == "negative"
    assert obs_ctrl.state_names == ("x1_hat", "x2_hat")
    assert obs_ctrl.ports == {
        "inputs": [
            {"name": "y", "role": "y", "size": 1},
            {"name": "u", "role": "u_ff", "size": 1},
        ],
        "outputs": [{"name": "x_hat", "role": "aux", "size": 2}],
    }
    assert ("proj-ph15-05c", obs_ctrl.id, obs_ctrl.revision) in store
    assert obs_ctrl.provenance["ts_observer"]["observer_kind"] == "TSUnmeasuredObserver"
    assert obs_ctrl.provenance["ts_observer"]["method"] == "gradient_factorization"

    # Step 3: Simulate full nonlinear/4-rule plant vs 2-rule measured-premise observer
    resp_sim = dispatch_rpc(
        _make_req(
            "fuzzy.simulate_ts_unmeasured_observer",
            {
                "ts_model_ref": {"id": ts_sym_obj.id, "revision": ts_sym_obj.revision},
                "method": "gradient_factorization",
                "observer_gains": res_lmi["L_i"],
                "x0": [0.7, -0.8],
                "x_hat0": [-0.4, 0.6],
                "t_span": [0.0, 6.0],
                "dt": 0.01,
                "u": [0.25],
                "convergence_tol": 1e-3,
            },
        ),
        store=store,
    )
    _assert_json_finite(resp_sim)
    assert resp_sim["status"] == "success"
    res_sim = resp_sim["result"]
    assert res_sim["converged"] is True
    assert res_sim["max_final_error"] < 1e-3
    assert res_sim["max_final_error"] < 0.01 * res_sim["initial_error_norm"]
    assert len(res_sim["y"]) == res_sim["n_steps"]
    assert len(res_sim["y_hat"]) == res_sim["n_steps"]


def test_store_ref_user_defined_inference_and_explicit_vertices_backward_compat() -> None:
    ts_vo = _build_vertex_only_4rule_ts()
    store: dict[Any, Any] = {("proj-ph15-05c", ts_vo.id, ts_vo.revision): ts_vo}

    # 1. Passing delta_A_vertices without explicit method on ts_model infers user_defined
    custom_da = [[[0.0, -0.3], [0.0, 0.6]], [[0.0, 0.3], [0.0, -0.6]]]
    resp_ud_lmi = dispatch_rpc(
        _make_req(
            "optimization.ts_unmeasured_observer_lmi",
            {
                "ts_model_ref": {"id": ts_vo.id, "revision": ts_vo.revision},
                "delta_A_vertices": custom_da,
                "observer_id": "custom-obs-4r",
                "alpha": 0.3,
                "solve": True,
            },
        ),
        store=store,
    )
    _assert_json_finite(resp_ud_lmi)
    assert resp_ud_lmi["status"] in ("success", "warning")
    assert resp_ud_lmi["result"]["method"] == "user_defined"
    assert resp_ud_lmi["result"]["n_measured_rules"] == 2
    assert resp_ud_lmi["result"]["observer_controller"]["id"] == "custom-obs-4r"
    assert ("proj-ph15-05c", "custom-obs-4r", 0) in store

    # Closed-loop simulation with K_i of length r_m = 2 on the 4-rule plant
    resp_sim_vo = dispatch_rpc(
        _make_req(
            "fuzzy.simulate_ts_unmeasured_observer",
            {
                "ts_model_ref": {"id": ts_vo.id, "revision": ts_vo.revision},
                "delta_A_vertices": custom_da,
                "observer_gains": resp_ud_lmi["result"]["L_i"],
                "controller_gains": [[[0.2, 0.5]], [[0.3, 0.6]]],
                "feedback_sign": "negative",
                "x0": [0.6, -0.5],
                "x_hat0": [0.0, 0.0],
                "t_span": [0.0, 5.0],
                "dt": 0.01,
                "convergence_tol": 1e-3,
            },
        ),
        store=store,
    )
    _assert_json_finite(resp_sim_vo)
    assert resp_sim_vo["status"] == "success"
    assert resp_sim_vo["result"]["converged"] is True
    assert resp_sim_vo["assumptions"]["method"] == "user_defined"

    # 2. Backward compatibility with explicit A_vertices / C_vertices (no ts_model, no B_vertices)
    a_exp = [[[-1.5, 1.0], [-0.5, -2.5]], [[-2.0, 1.0], [-0.5, -3.0]]]
    c_exp = [[[1.0, 0.0]]]
    j_min = [[0.0, -0.2], [0.0, -0.2]]
    j_max = [[0.0, 0.2], [0.0, 0.2]]

    resp_exp_compile = dispatch_rpc(
        _make_req(
            "optimization.ts_unmeasured_observer_lmi",
            {
                "A_vertices": a_exp,
                "C_vertices": c_exp,
                "jacobian_min": j_min,
                "jacobian_max": j_max,
                "solve": False,
            },
        )
    )
    _assert_json_finite(resp_exp_compile)
    assert resp_exp_compile["status"] == "success"
    assert resp_exp_compile["result"]["n_measured_rules"] == 2
    assert len(resp_exp_compile["result"]["delta_A_vertices"]) == 4

    resp_exp_lmi = dispatch_rpc(
        _make_req(
            "optimization.ts_unmeasured_observer_lmi",
            {
                "A_vertices": a_exp,
                "C_vertices": c_exp,
                "jacobian_min": j_min,
                "jacobian_max": j_max,
                "alpha": 0.2,
                "solve": True,
            },
        )
    )
    _assert_json_finite(resp_exp_lmi)
    assert resp_exp_lmi["status"] in ("success", "warning")
    obs_exp = DynamicController.from_dict(resp_exp_lmi["result"]["observer_controller"])
    assert obs_exp.ports == {
        "inputs": [{"name": "y", "role": "y", "size": 1}],
        "outputs": [{"name": "x_hat", "role": "aux", "size": 2}],
    }

    resp_exp_sim = dispatch_rpc(
        _make_req(
            "fuzzy.simulate_ts_unmeasured_observer",
            {
                "A_vertices": a_exp,
                "C_vertices": c_exp,
                "jacobian_min": j_min,
                "jacobian_max": j_max,
                "premise_weights": [0.4, 0.6],
                "observer_gains": resp_exp_lmi["result"]["L_i"],
                "x0": [0.8, -0.4],
                "x_hat0": [0.0, 0.0],
                "t_span": [0.0, 5.0],
                "dt": 0.02,
                "convergence_tol": 1e-3,
            },
        )
    )
    _assert_json_finite(resp_exp_sim)
    assert resp_exp_sim["status"] == "success"
    assert resp_exp_sim["result"]["converged"] is True


def test_observer_rpc_preserves_full_plant_weighting_with_measured_observer_rules():
    plant = _build_symbolic_4rule_ts_via_rpc()
    request = _make_req(
        "fuzzy.simulate_ts_unmeasured_observer",
        {
            "ts_model": plant,
            "observer_gains": [[[3.0], [2.0]], [[3.0], [2.0]]],
            "controller_gains": [[[2.0, -3.0]]] * 4,
            "feedback_sign": "negative",
            "x0": [0.2, -0.1],
            "x_hat0": [0.2, 0.0],
            "t_span": [0.0, 0.2],
            "dt": 0.01,
        },
    )
    out = dispatch_rpc(request)
    _assert_json_finite(out)
    assert out["status"] == "success", out.get("error")
    assert out["diagnostics"]["n_rules"] == 2
    assert len(plant["vertices"]) == 4
    x, u = (np.asarray(out["result"][field]) for field in ("x", "u"))
    assert u.shape == (len(x), 1)
    # Identical full-rule PDC gains give this oracle irrespective of interpolation.
    np.testing.assert_allclose(u[:, 0], -2 * x[:, 0] + 3 * x[:, 1], atol=1e-12, rtol=0)
