"""Independent F9 numerical oracles for Phase 14 (T-PH14-01, T-PH14-02, T-PH14-03, T-PH14-04).

All expected trajectories, information criteria, persistence-of-excitation ranks, and residual
statistics are computed independently with pure NumPy/SciPy (DOP853, SVD, chi2.sf) without
calling producer evaluators to generate ground truth.
"""

from __future__ import annotations

import hashlib
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import scipy.integrate
import scipy.stats

from control_lab.core import Dataset, PDCController, TSStateSpace
from control_lab.fuzzy import derive_ts_femt, derive_ts_sector, derive_ts_tpmt
from control_lab.identification import (
    analyze_residuals,
    check_persistence_of_excitation,
    compute_information_criteria,
    fit_arx,
    fit_oe,
    fit_subspace,
    select_model_order,
    split_dataset,
)
from control_lab.io import export_pvm, import_pvm, load_ctrlab, load_pvm

REPO_ROOT = Path(__file__).resolve().parents[2]
OPT_IN = {"runtime_profile": "ts_pdc"}
TRAJ_TOL = 1e-6


# ---------------------------------------------------------------------------
# Independent helpers (no producer membership evaluators called)
# ---------------------------------------------------------------------------


def _assert_passive_pvm_roundtrip(pvm_json: str, expected_pvm: dict[str, Any]) -> None:
    raw = pvm_json.encode("utf-8")
    imported = import_pvm(raw)
    assert imported.error is None
    assert imported.data is not None
    assert imported.data["code_executed"] is False
    assert imported.assumptions["external_pathview_verified"] is False
    assert imported.data["pvm"] == expected_pvm
    loaded = load_pvm(raw)
    assert loaded == expected_pvm


def _independent_tpmt_weights(spec: dict[str, Any], state_names: tuple[str, ...], x: np.ndarray) -> np.ndarray:
    env = dict(zip(state_names, x.tolist()))
    factors: list[list[float]] = []
    for axis in spec["tpmt_axes"]:
        val = float(env[axis["variable"]])
        grid = np.asarray(axis["grid"], dtype=np.float64)
        table = np.asarray(axis["weights_table"], dtype=np.float64)
        factors.append([float(np.interp(val, grid, table[:, col])) for col in range(table.shape[1])])
    h = np.array(
        [
            math.prod(factors[dim][idx] for dim, idx in enumerate(fn["axis_basis_indices"]))
            for fn in spec["functions"]
        ],
        dtype=np.float64,
    )
    return h / float(np.sum(h))


def _independent_femt_kuhn_weights(mesh: dict[str, Any], x: np.ndarray) -> np.ndarray:
    axes_grids = [np.asarray(g, dtype=np.float64) for g in mesh["axes_grids"]]
    nodal_weights = np.asarray(mesh["nodal_weights"], dtype=np.float64)
    dim = len(axes_grids)
    strides = [len(g) for g in axes_grids]
    base_idx = np.zeros(dim, dtype=np.int64)
    frac = np.zeros(dim, dtype=np.float64)
    for d in range(dim):
        g = axes_grids[d]
        val = float(x[d])
        j = int(np.searchsorted(g, val, side="right")) - 1
        j = max(0, min(j, len(g) - 2))
        base_idx[d] = j
        frac[d] = (val - float(g[j])) / float(g[j + 1] - g[j])

    order = np.argsort(-frac, kind="mergesort")
    weights = np.zeros(dim + 1, dtype=np.float64)
    weights[0] = 1.0 - float(frac[order[0]])
    for k in range(1, dim):
        weights[k] = float(frac[order[k - 1]] - frac[order[k]])
    weights[dim] = float(frac[order[dim - 1]])

    h = np.zeros(nodal_weights.shape[1], dtype=np.float64)
    corner = base_idx.copy()
    for k in range(dim + 1):
        flat = int(np.ravel_multi_index(tuple(int(c) for c in corner), dims=strides))
        h += weights[k] * nodal_weights[flat]
        if k < dim:
            corner[order[k]] += 1
    return h / float(np.sum(h))


def _independent_femt_delaunay_weights(mesh: dict[str, Any], x: np.ndarray) -> np.ndarray:
    nodes = np.asarray(mesh["nodes"], dtype=np.float64)
    simplices = np.asarray(mesh["simplices"], dtype=np.int64)
    nodal_weights = np.asarray(mesh["nodal_weights"], dtype=np.float64)
    best_lam: np.ndarray | None = None
    best_simplex: np.ndarray | None = None
    best_min = -np.inf
    for simp in simplices:
        verts = nodes[simp]
        mat = (verts[1:] - verts[0]).T
        rhs = x - verts[0]
        lam_tail = np.linalg.solve(mat, rhs)
        lam = np.empty(verts.shape[0], dtype=np.float64)
        lam[0] = 1.0 - float(np.sum(lam_tail))
        lam[1:] = lam_tail
        min_l = float(np.min(lam))
        if min_l >= -1e-9:
            h = lam @ nodal_weights[simp]
            return h / float(np.sum(h))
        if min_l > best_min:
            best_min = min_l
            best_lam = lam
            best_simplex = simp
    assert best_lam is not None and best_simplex is not None
    h = best_lam @ nodal_weights[best_simplex]
    return h / float(np.sum(h))


def _independent_ts_pdc_step(
    plant: TSStateSpace,
    ctrl: PDCController,
    h: np.ndarray,
    x: np.ndarray,
    *,
    u_ff: np.ndarray | None = None,
    xi: np.ndarray | None = None,
    ki_per_rule: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    sign = -1.0 if ctrl.feedback_sign == "negative" else 1.0
    k_h = sum(float(h[j]) * ctrl.K_i[j] for j in range(ctrl.n_rules))
    u = sign * (k_h @ x)
    if xi is not None and ki_per_rule is not None:
        ki_h = sum(float(h[j]) * ki_per_rule[j] for j in range(ctrl.n_rules))
        u = u + sign * (ki_h @ xi)
    if u_ff is not None:
        u = u + u_ff
    dx = sum(float(h[i]) * (v["A"] @ x + v["B"] @ u) for i, v in enumerate(plant.vertices))
    y = sum(float(h[i]) * (v["C"] @ x + v["D"] @ u) for i, v in enumerate(plant.vertices))
    return dx, u, y


def _make_stabilizing_pdc(
    plant: TSStateSpace,
    *,
    sign: str = "negative",
    reference_map: np.ndarray | None = None,
    seed: int = 1409,
) -> PDCController:
    rng = np.random.default_rng(seed)
    gains = [
        np.round(0.30 * np.eye(plant.n_inputs, plant.n_states) + 0.08 * rng.standard_normal((plant.n_inputs, plant.n_states)), 4)
        for _ in range(plant.n_vertices)
    ]
    return PDCController(
        gains,
        feedback_sign=sign,
        membership_ref={
            "model_id": plant.id,
            "model_revision": plant.revision,
            "membership_version": plant.membership_spec["version"],
        },
        measurement_requirements={
            "required_premise_variables": list(plant.membership_spec["premise_variables"]),
            "requires_full_state": True,
            "allowed_ts_kinds": ["ts_measured"],
        },
        state_coordinates=plant.state_names,
        reference_map=reference_map,
        dt=plant.dt,
        id=f"pdc-oracle-{plant.id}",
    )


def _exec_exported_code(pvm: dict[str, Any], label: str) -> dict[str, Any]:
    ns: dict[str, Any] = {}
    exec(compile(pvm["codeContext"]["code"], label, "exec"), ns)  # noqa: S102
    return ns


# ---------------------------------------------------------------------------
# T-PH14-01 & T-PH14-02: Continuous TPMT, FEMT, Feedforward & Integral Oracles
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("sign", ["negative", "positive"])
def test_oracle_tpmt_continuous_trajectory_dop853(sign: str) -> None:
    """Independent DOP853 integration of TPMT TS/PDC vs exported .pvm codeContext."""
    res = derive_ts_tpmt(
        {"x1": [-1.0, 1.0], "x2": [-1.0, 1.0]},
        [["-1.1 + 0.25*sin(x1)", "0.2 + 0.1*x2"], ["0.1*x1", "-0.9 - 0.15*x2"]],
        [["1.0", "0.1*x1"], ["0.2", "0.8"]],
        C_expr=[["1.0", "0.15*x2"], ["0.0", "1.0"]],
        D_expr=[["0.05", "0.0"], ["0.0", "0.0"]],
        grid_points=5,
        hull_type="CNO",
        model_id="OracleTPMT",
        n_val_points=24,
    )
    assert res.data is not None, res.error
    plant = TSStateSpace.from_dict(res.data["ts_state_space"])
    ctrl = _make_stabilizing_pdc(plant, sign=sign, seed=1401)
    x0 = np.array([0.45, -0.35], dtype=np.float64)
    duration = 1.0
    scenario = {"initial_state": x0.tolist(), "duration": duration, "dt": 0.01, "adaptive": False}

    exported = export_pvm(plant, ctrl, scenario, **OPT_IN)
    assert exported.error is None and exported.data is not None
    pvm = exported.data["pvm"]
    _assert_passive_pvm_roundtrip(exported.data["pvm_json"], pvm)

    ns = _exec_exported_code(pvm, f"<oracle-tpmt-{sign}>")
    t_eval = np.linspace(0.0, duration, 101)

    def ref_rhs(_t: float, x: np.ndarray) -> np.ndarray:
        h = _independent_tpmt_weights(plant.membership_spec, plant.state_names, x)
        dx, _, _ = _independent_ts_pdc_step(plant, ctrl, h, x)
        return dx

    def pvm_rhs(t: float, x: np.ndarray) -> np.ndarray:
        return np.asarray(ns["pdc_rhs"](x, None, t), dtype=np.float64)

    sol_ref = scipy.integrate.solve_ivp(ref_rhs, (0.0, duration), x0, method="DOP853", t_eval=t_eval, rtol=1e-11, atol=1e-13)
    sol_pvm = scipy.integrate.solve_ivp(pvm_rhs, (0.0, duration), x0, method="DOP853", t_eval=t_eval, rtol=1e-11, atol=1e-13)
    assert sol_ref.success and sol_pvm.success

    err_x = float(np.max(np.abs(sol_ref.y - sol_pvm.y)))
    err_uy = 0.0
    for k in range(t_eval.size):
        xk_ref = sol_ref.y[:, k]
        xk_pvm = sol_pvm.y[:, k]
        h = _independent_tpmt_weights(plant.membership_spec, plant.state_names, xk_ref)
        _, u_ref, y_ref = _independent_ts_pdc_step(plant, ctrl, h, xk_ref)
        sig_pvm = np.asarray(ns["pdc_signals"](*xk_pvm), dtype=np.float64)
        err_uy = max(err_uy, float(np.max(np.abs(np.concatenate((u_ref, y_ref)) - sig_pvm))))

    assert err_x < TRAJ_TOL, f"TPMT state trajectory error {err_x:.3e} >= {TRAJ_TOL}"
    assert err_uy < TRAJ_TOL, f"TPMT control/output trajectory error {err_uy:.3e} >= {TRAJ_TOL}"


@pytest.mark.parametrize("mesh_kind", ["kuhn_delaunay", "delaunay"])
def test_oracle_femt_continuous_trajectory_dop853(mesh_kind: str) -> None:
    """Independent DOP853 integration of FEMT (kuhn_delaunay & delaunay) TS/PDC vs .pvm."""
    res = derive_ts_femt(
        {"x1": [-1.0, 1.0], "x2": [-1.0, 1.0]},
        [["-1.05 + 0.25*cos(x1)", "0.2 + 0.1*x2"], ["0.1*x1", "-0.95 + 0.1*x2"]],
        [["1.0", "0.15*x1"], ["0.25", "0.75"]],
        C_expr=[["1.0", "0.1*x2"], ["0.0", "1.0"]],
        D_expr=[["0.08", "0.0"], ["0.0", "0.04"]],
        grid_points=4,
        mesh_kind=mesh_kind,
        hull_type="CNO",
        model_id=f"OracleFEMT_{mesh_kind}",
        n_val_points=24,
    )
    assert res.data is not None, res.error
    plant = TSStateSpace.from_dict(res.data["ts_state_space"])
    ctrl = _make_stabilizing_pdc(plant, sign="negative", seed=1402)
    x0 = np.array([0.4, -0.3], dtype=np.float64)
    duration = 1.0
    scenario = {"initial_state": x0.tolist(), "duration": duration, "dt": 0.01, "adaptive": False}

    exported = export_pvm(plant, ctrl, scenario, **OPT_IN)
    assert exported.error is None and exported.data is not None
    pvm = exported.data["pvm"]
    _assert_passive_pvm_roundtrip(exported.data["pvm_json"], pvm)

    ns = _exec_exported_code(pvm, f"<oracle-femt-{mesh_kind}>")
    mesh = plant.membership_spec["femt_mesh"]
    t_eval = np.linspace(0.0, duration, 101)

    def eval_h(x: np.ndarray) -> np.ndarray:
        if mesh_kind == "kuhn_delaunay":
            return _independent_femt_kuhn_weights(mesh, x)
        return _independent_femt_delaunay_weights(mesh, x)

    def ref_rhs(_t: float, x: np.ndarray) -> np.ndarray:
        dx, _, _ = _independent_ts_pdc_step(plant, ctrl, eval_h(x), x)
        return dx

    def pvm_rhs(t: float, x: np.ndarray) -> np.ndarray:
        return np.asarray(ns["pdc_rhs"](x, None, t), dtype=np.float64)

    sol_ref = scipy.integrate.solve_ivp(ref_rhs, (0.0, duration), x0, method="DOP853", t_eval=t_eval, rtol=1e-11, atol=1e-13)
    sol_pvm = scipy.integrate.solve_ivp(pvm_rhs, (0.0, duration), x0, method="DOP853", t_eval=t_eval, rtol=1e-11, atol=1e-13)
    assert sol_ref.success and sol_pvm.success

    err_x = float(np.max(np.abs(sol_ref.y - sol_pvm.y)))
    err_uy = 0.0
    for k in range(t_eval.size):
        xk_ref = sol_ref.y[:, k]
        xk_pvm = sol_pvm.y[:, k]
        _, u_ref, y_ref = _independent_ts_pdc_step(plant, ctrl, eval_h(xk_ref), xk_ref)
        sig_pvm = np.asarray(ns["pdc_signals"](*xk_pvm), dtype=np.float64)
        err_uy = max(err_uy, float(np.max(np.abs(np.concatenate((u_ref, y_ref)) - sig_pvm))))

    assert err_x < TRAJ_TOL, f"FEMT ({mesh_kind}) state error {err_x:.3e} >= {TRAJ_TOL}"
    assert err_uy < TRAJ_TOL, f"FEMT ({mesh_kind}) control/output error {err_uy:.3e} >= {TRAJ_TOL}"


def test_oracle_feedforward_step_tracking_dop853() -> None:
    """Independent DOP853 integration of feedforward step reference tracking with N_bar."""
    res = derive_ts_sector(
        [{"name": "z", "expression": "x1"}],
        {"x1": [-1.0, 1.0], "x2": [-1.0, 1.0]},
        [["-1.0 + 0.2*z", "0.2"], ["0.1*z", "-0.9"]],
        [["1.0", "0.1*z"], ["0.2", "0.8"]],
        C_expr=[["1.0", "0.1*z"], ["0.0", "1.0"]],
        D_expr=[["0.05", "0.0"], ["0.0", "0.0"]],
        model_id="OracleFeedforward",
        n_val_points=12,
    )
    assert res.data is not None, res.error
    plant = TSStateSpace.from_dict(res.data["ts_state_space"])
    n_bar = np.array([[0.8, -0.15], [0.1, 0.7]], dtype=np.float64)
    ctrl = _make_stabilizing_pdc(plant, sign="negative", reference_map=n_bar, seed=1403)
    x0 = np.array([0.25, -0.2], dtype=np.float64)
    ref_val = np.array([0.35, -0.25], dtype=np.float64)
    step_t = 0.25
    duration = 0.8
    scenario = {
        "initial_state": x0.tolist(),
        "duration": duration,
        "dt": 0.01,
        "adaptive": False,
        "reference": {"type": "step", "value": ref_val.tolist(), "step_time": step_t},
    }

    exported = export_pvm(plant, ctrl, scenario, **OPT_IN)
    assert exported.error is None and exported.data is not None
    pvm = exported.data["pvm"]
    _assert_passive_pvm_roundtrip(exported.data["pvm_json"], pvm)
    ns = _exec_exported_code(pvm, "<oracle-feedforward>")

    def ref_rhs(t: float, x: np.ndarray) -> np.ndarray:
        h = np.array([0.5 * (1.0 + float(x[0])), 0.5 * (1.0 - float(x[0]))], dtype=np.float64)
        r_t = ref_val if t >= step_t else np.zeros_like(ref_val)
        dx, _, _ = _independent_ts_pdc_step(plant, ctrl, h, x, u_ff=n_bar @ r_t)
        return dx

    def pvm_rhs(t: float, x: np.ndarray) -> np.ndarray:
        return np.asarray(ns["pdc_rhs"](x, None, t), dtype=np.float64)

    # Split at step_t so DOP853 integrates each smooth segment cleanly
    t1 = np.linspace(0.0, step_t, 26, endpoint=False)
    t2 = np.linspace(step_t, duration, 56)

    s1_ref = scipy.integrate.solve_ivp(ref_rhs, (0.0, step_t), x0, method="DOP853", t_eval=t1, rtol=1e-11, atol=1e-13)
    s1_pvm = scipy.integrate.solve_ivp(pvm_rhs, (0.0, step_t), x0, method="DOP853", t_eval=t1, rtol=1e-11, atol=1e-13)
    s1_ref_end = scipy.integrate.solve_ivp(ref_rhs, (0.0, step_t), x0, method="DOP853", rtol=1e-11, atol=1e-13).y[:, -1]
    s1_pvm_end = scipy.integrate.solve_ivp(pvm_rhs, (0.0, step_t), x0, method="DOP853", rtol=1e-11, atol=1e-13).y[:, -1]

    s2_ref = scipy.integrate.solve_ivp(ref_rhs, (step_t, duration), s1_ref_end, method="DOP853", t_eval=t2, rtol=1e-11, atol=1e-13)
    s2_pvm = scipy.integrate.solve_ivp(pvm_rhs, (step_t, duration), s1_pvm_end, method="DOP853", t_eval=t2, rtol=1e-11, atol=1e-13)
    assert s1_ref.success and s1_pvm.success and s2_ref.success and s2_pvm.success

    t_all = np.concatenate((t1, t2))
    x_ref_all = np.hstack((s1_ref.y, s2_ref.y))
    x_pvm_all = np.hstack((s1_pvm.y, s2_pvm.y))

    err_x = float(np.max(np.abs(x_ref_all - x_pvm_all)))
    err_uy = 0.0
    for k in range(t_all.size):
        tk = float(t_all[k])
        r_t = ref_val if tk >= step_t else np.zeros_like(ref_val)
        xk_ref = x_ref_all[:, k]
        xk_pvm = x_pvm_all[:, k]
        h = np.array([0.5 * (1.0 + float(xk_ref[0])), 0.5 * (1.0 - float(xk_ref[0]))], dtype=np.float64)
        _, u_ref, y_ref = _independent_ts_pdc_step(plant, ctrl, h, xk_ref, u_ff=n_bar @ r_t)
        sig_pvm = np.asarray(ns["pdc_signals"](*xk_pvm, *r_t), dtype=np.float64)
        err_uy = max(err_uy, float(np.max(np.abs(np.concatenate((u_ref, y_ref)) - sig_pvm))))

    assert err_x < TRAJ_TOL, f"Feedforward state error {err_x:.3e} >= {TRAJ_TOL}"
    assert err_uy < TRAJ_TOL, f"Feedforward control/output error {err_uy:.3e} >= {TRAJ_TOL}"


def test_oracle_integral_tracking_dop853() -> None:
    """Independent DOP853 integration of augmented integral-action tracking (dxi/dt = r - y)."""
    res = derive_ts_tpmt(
        {"x1": [-1.0, 1.0], "x2": [-1.0, 1.0]},
        [["-1.1 + 0.2*sin(x1)", "0.2"], ["0.1*x1", "-1.0 - 0.1*x2"]],
        [["1.0", "0.1*x1"], ["0.2", "0.9"]],
        C_expr=[["1.0", "0.0"], ["0.0", "1.0"]],
        D_expr=[["0.0", "0.0"], ["0.0", "0.0"]],
        grid_points=5,
        hull_type="CNO",
        model_id="OracleIntegral",
        n_val_points=24,
    )
    assert res.data is not None, res.error
    plant = TSStateSpace.from_dict(res.data["ts_state_space"])
    ctrl = _make_stabilizing_pdc(plant, sign="negative", seed=1404)
    ki_base = np.array([[-0.35, 0.05], [0.02, -0.30]], dtype=np.float64)
    ki_per_rule = np.stack([ki_base * (1.0 + 0.03 * i) for i in range(plant.n_vertices)])
    x0 = np.array([0.3, -0.2], dtype=np.float64)
    xi0 = np.array([0.05, -0.04], dtype=np.float64)
    ref_val = np.array([0.2, -0.15], dtype=np.float64)
    duration = 1.0
    scenario = {
        "initial_state": x0.tolist(),
        "duration": duration,
        "dt": 0.01,
        "adaptive": False,
        "tracking_mode": "integral",
        "reference": ref_val.tolist(),
        "reference_step_time": 0.0,
        "integral_gains": ki_per_rule.tolist(),
        "integral_initial_state": xi0.tolist(),
    }

    exported = export_pvm(plant, ctrl, scenario, **OPT_IN)
    assert exported.error is None and exported.data is not None
    pvm = exported.data["pvm"]
    _assert_passive_pvm_roundtrip(exported.data["pvm_json"], pvm)
    ns = _exec_exported_code(pvm, "<oracle-integral>")

    x_aug0 = np.concatenate((x0, xi0))
    t_eval = np.linspace(0.0, duration, 101)

    def ref_rhs(_t: float, x_aug: np.ndarray) -> np.ndarray:
        x = x_aug[:2]
        xi = x_aug[2:]
        h = _independent_tpmt_weights(plant.membership_spec, plant.state_names, x)
        dx, _, y = _independent_ts_pdc_step(plant, ctrl, h, x, xi=xi, ki_per_rule=ki_per_rule)
        return np.concatenate((dx, ref_val - y))

    def pvm_rhs(t: float, x_aug: np.ndarray) -> np.ndarray:
        return np.asarray(ns["pdc_rhs"](x_aug, None, t), dtype=np.float64)

    sol_ref = scipy.integrate.solve_ivp(ref_rhs, (0.0, duration), x_aug0, method="DOP853", t_eval=t_eval, rtol=1e-11, atol=1e-13)
    sol_pvm = scipy.integrate.solve_ivp(pvm_rhs, (0.0, duration), x_aug0, method="DOP853", t_eval=t_eval, rtol=1e-11, atol=1e-13)
    assert sol_ref.success and sol_pvm.success

    err_xaug = float(np.max(np.abs(sol_ref.y - sol_pvm.y)))
    err_uy = 0.0
    for k in range(t_eval.size):
        xaug_ref = sol_ref.y[:, k]
        xaug_pvm = sol_pvm.y[:, k]
        h = _independent_tpmt_weights(plant.membership_spec, plant.state_names, xaug_ref[:2])
        _, u_ref, y_ref = _independent_ts_pdc_step(plant, ctrl, h, xaug_ref[:2], xi=xaug_ref[2:], ki_per_rule=ki_per_rule)
        sig_pvm = np.asarray(ns["pdc_signals"](*xaug_pvm, *ref_val), dtype=np.float64)
        err_uy = max(err_uy, float(np.max(np.abs(np.concatenate((u_ref, y_ref)) - sig_pvm))))

    assert err_xaug < TRAJ_TOL, f"Integral augmented state error {err_xaug:.3e} >= {TRAJ_TOL}"
    assert err_uy < TRAJ_TOL, f"Integral control/output error {err_uy:.3e} >= {TRAJ_TOL}"


# ---------------------------------------------------------------------------
# T-PH14-01 & T-PH14-02: Discrete-Time TS/PDC & Discrete Integral Tracking
# ---------------------------------------------------------------------------


def test_oracle_discrete_ts_pdc_and_integral_tracking() -> None:
    """Independent discrete recurrence x[k+1] vs exported pdc_step / pdc_signals."""
    dt = 0.05
    res = derive_ts_tpmt(
        {"x1": [-1.0, 1.0], "x2": [-1.0, 1.0]},
        [["0.45 + 0.1*sin(x1)", "0.08"], ["0.05*x1", "0.40 - 0.06*x2"]],
        [["0.25", "0.04*x1"], ["0.05", "0.20"]],
        C_expr=[["1.0", "0.05*x2"], ["0.0", "1.0"]],
        D_expr=[["0.02", "0.0"], ["0.0", "0.0"]],
        grid_points=4,
        hull_type="CNO",
        dt=dt,
        model_id="OracleDiscreteTPMT",
        n_val_points=16,
    )
    assert res.data is not None, res.error
    plant = TSStateSpace.from_dict(res.data["ts_state_space"])
    ctrl = _make_stabilizing_pdc(plant, sign="negative", seed=1405)

    # 1) Autonomous discrete regulation over 20 steps
    x0 = np.array([0.4, -0.3], dtype=np.float64)
    sc_reg = {"initial_state": x0.tolist(), "duration": 1.0, "dt": dt, "adaptive": False}
    exp_reg = export_pvm(plant, ctrl, sc_reg, **OPT_IN)
    assert exp_reg.error is None and exp_reg.data is not None
    _assert_passive_pvm_roundtrip(exp_reg.data["pvm_json"], exp_reg.data["pvm"])
    ns_reg = _exec_exported_code(exp_reg.data["pvm"], "<oracle-discrete-reg>")

    delta = np.zeros_like(x0)
    x_ref = x0.copy()
    max_err_reg = 0.0
    for _ in range(20):
        h = _independent_tpmt_weights(plant.membership_spec, plant.state_names, x_ref)
        x_next_ref, u_ref, y_ref = _independent_ts_pdc_step(plant, ctrl, h, x_ref)
        sig_pvm = np.asarray(ns_reg["pdc_signals"](*delta), dtype=np.float64)
        delta_next = np.asarray(ns_reg["pdc_step"](*delta), dtype=np.float64)
        max_err_reg = max(
            max_err_reg,
            float(np.max(np.abs(np.concatenate((x_ref, u_ref, y_ref)) - sig_pvm))),
            float(np.max(np.abs(x_next_ref - (delta_next + x0)))),
        )
        delta = delta_next
        x_ref = x_next_ref
    assert max_err_reg < TRAJ_TOL, f"Discrete regulation error {max_err_reg:.3e} >= {TRAJ_TOL}"

    # 2) Discrete integral tracking over 20 steps
    ki = np.array([[-0.18, 0.0], [0.0, -0.15]], dtype=np.float64)
    ki_stack = np.stack([ki for _ in range(plant.n_vertices)])
    ref_val = np.array([0.18, -0.12], dtype=np.float64)
    sc_int = {
        "initial_state": [0.15, -0.1],
        "duration": 1.0,
        "dt": dt,
        "tracking_mode": "integral",
        "reference": ref_val.tolist(),
        "integral_gain": ki.tolist(),
    }
    exp_int = export_pvm(plant, ctrl, sc_int, **OPT_IN)
    assert exp_int.error is None and exp_int.data is not None
    _assert_passive_pvm_roundtrip(exp_int.data["pvm_json"], exp_int.data["pvm"])
    ns_int = _exec_exported_code(exp_int.data["pvm"], "<oracle-discrete-int>")

    x0_i = np.array([0.15, -0.1], dtype=np.float64)
    xi_ref = np.zeros(2, dtype=np.float64)
    x_ref_i = x0_i.copy()
    delta_aug = np.zeros(4, dtype=np.float64)
    max_err_int = 0.0
    for _ in range(20):
        h = _independent_tpmt_weights(plant.membership_spec, plant.state_names, x_ref_i)
        x_next_ref, u_ref, y_ref = _independent_ts_pdc_step(plant, ctrl, h, x_ref_i, xi=xi_ref, ki_per_rule=ki_stack)
        xi_next_ref = xi_ref + dt * (ref_val - y_ref)
        sig_pvm = np.asarray(ns_int["pdc_signals"](*delta_aug, *ref_val), dtype=np.float64)
        delta_next = np.asarray(ns_int["pdc_step"](*delta_aug, *ref_val), dtype=np.float64)
        expected_aug = np.concatenate((x_next_ref, xi_next_ref))
        expected_sig = np.concatenate((x_ref_i, xi_ref, u_ref, y_ref))
        max_err_int = max(
            max_err_int,
            float(np.max(np.abs(expected_sig - sig_pvm))),
            float(np.max(np.abs(expected_aug - (delta_next + np.concatenate((x0_i, np.zeros(2))))))),
        )
        delta_aug = delta_next
        x_ref_i = x_next_ref
        xi_ref = xi_next_ref
    assert max_err_int < TRAJ_TOL, f"Discrete integral tracking error {max_err_int:.3e} >= {TRAJ_TOL}"


# ---------------------------------------------------------------------------
# T-PH14-03: Independent Identification Oracle (Pure NumPy/SciPy Formulas)
# ---------------------------------------------------------------------------


def _independent_prbs(n_samples: int, seed_bits: int = 0b101101001) -> np.ndarray:
    """9-bit maximal-length LFSR (x^9 + x^5 + 1) returning {-1.0, +1.0}."""
    reg = seed_bits & 0x1FF
    out = np.empty(n_samples, dtype=np.float64)
    for k in range(n_samples):
        bit = ((reg >> 8) ^ (reg >> 4)) & 1
        out[k] = 1.0 if (reg & 1) else -1.0
        reg = ((reg << 1) | bit) & 0x1FF
    return out


def _independent_arx_sim(a: list[float], b: list[float], u: np.ndarray, noise: np.ndarray | None = None) -> np.ndarray:
    n = u.size
    y = np.zeros(n, dtype=np.float64)
    for k in range(n):
        val = float(noise[k]) if noise is not None else 0.0
        if k >= 1:
            val += -a[0] * y[k - 1] + b[0] * u[k - 1]
        if k >= 2:
            val += -a[1] * y[k - 2] + b[1] * u[k - 2]
        y[k] = val
    return y


def test_oracle_identification_ic_pe_residuals_and_order_selection() -> None:
    """Independent NumPy/SciPy verification of RSS, AIC, AICc, BIC/MDL, FPE, PE rank, Ljung-Box & estimators."""
    a_true = [-1.35, 0.60]
    b_true = [0.75, 0.35]
    dt = 0.05
    n_total = 700
    t = np.arange(n_total, dtype=np.float64) * dt
    u = _independent_prbs(n_total)
    rng = np.random.default_rng(20261403)
    sigma = 0.025
    e_arx = rng.normal(0.0, sigma, size=n_total)
    e_oe = rng.normal(0.0, sigma, size=n_total)
    y_arx = _independent_arx_sim(a_true, b_true, u, noise=e_arx)
    y_oe = _independent_arx_sim(a_true, b_true, u, noise=None) + e_oe

    ds_tr_arx, ds_va_arx = split_dataset(Dataset(t=t, u=u, y=y_arx, dt=dt, id="oracle-arx"), train_ratio=0.7)
    ds_tr_oe, ds_va_oe = split_dataset(Dataset(t=t, u=u, y=y_oe, dt=dt, id="oracle-oe"), train_ratio=0.7)

    # 1) Independent Hankel PE rank check
    pe_order = 6
    u_tr = ds_tr_arx.u.reshape(-1)
    u_cent = u_tr - float(np.mean(u_tr))
    h_raw = np.column_stack([u_tr[pe_order - 1 - lag : u_tr.size - lag] for lag in range(pe_order)])
    h_cent = np.column_stack([u_cent[pe_order - 1 - lag : u_cent.size - lag] for lag in range(pe_order)])
    sv_raw = np.linalg.svd(h_raw, compute_uv=False)
    sv_cent = np.linalg.svd(h_cent, compute_uv=False)
    ref_pe_rank = min(
        int(np.sum(sv_raw > max(1e-10 * float(sv_raw[0]), 1e-14))),
        int(np.sum(sv_cent > max(1e-10 * float(sv_cent[0]), 1e-14))),
    )
    pe_res = check_persistence_of_excitation(ds_tr_arx, order=pe_order)
    assert pe_res.status == "success" and pe_res.data is not None
    assert pe_res.data["numerical_rank"] == ref_pe_rank == pe_order
    assert pe_res.data["max_order_satisfied"] == pe_order
    assert pe_res.data["is_persistently_exciting"] is True

    # 2) Independent RSS, AIC, AICc, BIC/MDL, FPE formula check on known residuals
    res_probe = rng.normal(0.0, 0.04, size=320)
    d_params = 4
    n_eff = res_probe.size
    ref_rss = float(np.sum(res_probe**2))
    ref_var = ref_rss / float(n_eff)
    ref_aic = float(n_eff * math.log(ref_var) + 2.0 * d_params)
    ref_aicc = float(ref_aic + (2.0 * d_params * (d_params + 1)) / float(n_eff - d_params - 1))
    ref_bic = float(n_eff * math.log(ref_var) + d_params * math.log(n_eff))
    ref_fpe = float(ref_var * (n_eff + d_params) / (n_eff - d_params))

    ic = compute_information_criteria(res_probe, n_parameters=d_params)
    assert abs(ic["rss"] - ref_rss) < 1e-12
    assert abs(ic["aic"] - ref_aic) < 1e-10
    assert abs(ic["aicc"] - ref_aicc) < 1e-10
    assert abs(ic["bic"] - ref_bic) < 1e-10
    assert abs(ic["mdl"] - ref_bic) < 1e-10
    assert abs(ic["fpe"] - ref_fpe) < 1e-12

    # 3) Independent Ljung-Box Q & p-value check
    max_lag = 15
    fit_dof = 4
    ec = res_probe - float(np.mean(res_probe))
    denom = float(np.dot(ec, ec))
    r_lags = [float(np.dot(ec[: n_eff - lag], ec[lag:]) / denom) for lag in range(1, max_lag + 1)]
    ref_q = float(n_eff * (n_eff + 2) * sum((r * r) / float(n_eff - lag) for lag, r in enumerate(r_lags, start=1)))
    ref_p = float(scipy.stats.chi2.sf(ref_q, df=max_lag - fit_dof))
    resid_diag = analyze_residuals(res_probe, u=u[:n_eff], max_lag=max_lag, fit_dof=fit_dof)
    assert abs(resid_diag["ljung_box_q"] - ref_q) < 1e-10
    assert abs(resid_diag["ljung_box_p_value"] - ref_p) < 1e-10

    # 4) Estimator accuracy against known 2nd-order LTI plant
    arx_res = fit_arx(ds_tr_arx, val_dataset=ds_va_arx, na=2, nb=2, nk=1, seed=14)
    oe_res = fit_oe(ds_tr_oe, val_dataset=ds_va_oe, nb=2, nf=2, nk=1, seed=14)
    moesp_res = fit_subspace(ds_tr_oe, val_dataset=ds_va_oe, order=2, horizon=8, method="moesp", seed=14)
    n4sid_res = fit_subspace(ds_tr_oe, val_dataset=ds_va_oe, order=2, horizon=8, method="n4sid", seed=14)

    for name, est in (("ARX", arx_res), ("OE", oe_res), ("MOESP", moesp_res), ("N4SID", n4sid_res)):
        assert est.status == "success" and est.data is not None, f"{name} failed: {est.error}"
        val_fit = est.data["metrics"]["validation"]["free_simulation"]["fit_percent"]
        assert val_fit > 95.0, f"{name} validation free-sim FIT% too low: {val_fit:.2f}"

    # Verify ARX recovers true polynomial parameters within statistical noise tolerance
    arx_tf = arx_res.data["identified_model"]["model"]
    a_est = np.asarray(arx_tf["den"][0][0]["data"], dtype=np.float64)[1:]
    b_est = np.asarray(arx_tf["num"][0][0]["data"], dtype=np.float64)
    assert float(np.max(np.abs(a_est - np.asarray(a_true)))) < 2e-2
    assert float(np.max(np.abs(b_est - np.asarray(b_true)))) < 2e-2

    # 5) select_model_order selects true order (2, 2) for ARX and order=2 for Subspace by BIC
    sel_arx = select_model_order(
        ds_tr_arx,
        val_dataset=ds_va_arx,
        family="arx",
        criterion="bic",
        na_range=(1, 2, 3),
        nb_range=(1, 2, 3),
        nk_range=(1,),
        seed=14,
    )
    assert sel_arx.status == "success" and sel_arx.data is not None
    assert sel_arx.data["best_order"]["na"] == 2
    assert sel_arx.data["best_order"]["nb"] == 2

    sel_sub = select_model_order(
        ds_tr_oe,
        val_dataset=ds_va_oe,
        family="subspace",
        subspace_method="moesp",
        criterion="bic",
        order_range=(1, 2, 3, 4),
        horizon=8,
        seed=14,
    )
    assert sel_sub.status == "success" and sel_sub.data is not None
    assert sel_sub.data["best_order"]["order"] == 2


# ---------------------------------------------------------------------------
# T-PH14-04: Gallery .ctrlab Bundle Integrity & Passivity Oracle
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "filename",
    [
        "pendulo_pdc_setor.ctrlab",
        "mimo_hinf_2x2.ctrlab",
        "anfis_multi_saida.ctrlab",
        "identificacao_arx_subespacos.ctrlab",
    ],
)
def test_oracle_gallery_ctrlab_bundle_passivity_and_byte_identity(filename: str) -> None:
    """All 4 gallery .ctrlab bundles exist in public/manual (and dist when built), match byte-for-byte, and load passively."""
    dist_manifest = REPO_ROOT / "web/dist/release-manifest.json"
    dist_path = REPO_ROOT / "web/dist/examples" / filename
    pub_path = REPO_ROOT / "web/public/examples" / filename
    manual_path = REPO_ROOT / "docs/manual/assets" / filename

    for path in (pub_path, manual_path):
        assert path.is_file(), f"Missing gallery bundle: {path}"

    pub_bytes = pub_path.read_bytes()
    manual_bytes = manual_path.read_bytes()

    assert pub_bytes[:4] == b"PK\x03\x04", f"Invalid ZIP magic in {pub_path}"
    pub_sha = hashlib.sha256(pub_bytes).hexdigest()
    assert pub_sha == hashlib.sha256(manual_bytes).hexdigest()

    if dist_manifest.is_file():
        assert dist_path.is_file(), f"Missing built gallery bundle: {dist_path}"
        dist_bytes = dist_path.read_bytes()
        assert dist_bytes[:4] == b"PK\x03\x04", f"Invalid ZIP magic in {dist_path}"
        assert pub_sha == hashlib.sha256(dist_bytes).hexdigest()

    loaded = load_ctrlab(pub_path)
    assert loaded.status == "success" and loaded.data is not None, loaded.error
    assert loaded.data["code_executed"] is False
    assert loaded.assumptions["passive_import"] is True
    assert loaded.diagnostics["hashes_verified"] is True
