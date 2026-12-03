"""Phase 14 tests: TPMT/FEMT recipes, constant/step tracking, and discrete TS/PDC .pvm export."""

from __future__ import annotations

import base64
import hashlib
import json

import numpy as np
import pytest
from jsonschema import Draft202012Validator

from control_lab.core import PDCController, TSStateSpace
from control_lab.core.rpc import dispatch_rpc
from control_lab.diagnostics import (
    DimensionMismatchError,
    HypothesisViolatedError,
    UnsupportedModelError,
    ValidationError,
)
from control_lab.fuzzy import (
    derive_ts_femt,
    derive_ts_sector,
    derive_ts_tpmt,
    evaluate_femt_delaunay,
    evaluate_femt_kuhn_delaunay,
)
from control_lab.io import export_pvm, import_pvm, make_pvm
from tests.unit.f1.test_io_ctrlab_and_pvm import (
    SCHEMAS_DIR,
    _assert_schema_valid,
    _file_request,
    schema_registry as schema_registry,
)

OPT_IN = {"runtime_profile": "ts_pdc"}
SCENARIO = {"initial_state": [0.4, -0.3], "duration": 0.5, "dt": 0.01, "adaptive": False}


def _make_pdc_for_plant(
    plant: TSStateSpace,
    *,
    sign: str = "negative",
    reference_map: np.ndarray | None = None,
    ctrl_id: str = "PDC 'Phase14'",
) -> PDCController:
    rng = np.random.default_rng(202614)
    gains = [
        np.round(0.25 + 0.15 * rng.standard_normal((plant.n_inputs, plant.n_states)), 4)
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
        id=ctrl_id,
    )


def _tpmt_plant_and_controller(
    *,
    sign: str = "negative",
    dt: float | None = None,
    external: bool = False,
    reference_map: np.ndarray | None = None,
) -> tuple[TSStateSpace, PDCController]:
    if external:
        a_expr = [["-1.0 + 0.3*w", "0.2"], ["0.1*x1", "-0.8"]]
        ext_bounds = {"w": [-1.0, 1.0]}
        measured_ext = ["w"]
    else:
        a_expr = [["-1.0 + 0.3*sin(x1)", "0.2 + 0.1*x2"], ["0.1*x1", "-0.8 - 0.15*x2"]]
        ext_bounds = None
        measured_ext = None

    res = derive_ts_tpmt(
        {"x1": [-1.0, 1.0], "x2": [-1.0, 1.0]},
        a_expr,
        [["1.0", "0.1*x1"], ["0.2", "0.8"]],
        C_expr=[["1.0", "0.0"], ["0.0", "1.0"]],
        D_expr=[["0.0", "0.0"], ["0.0", "0.0"]],
        external_bounds=ext_bounds,
        measured_externals=measured_ext,
        grid_points=5,
        hull_type="CNO",
        dt=dt,
        output_names=['Saída "TPMT"\n1', "Saída 2"],
        model_id='TPMT "Plant"\n2026',
        n_val_points=32,
    )
    assert res.data is not None, res.error
    plant = TSStateSpace.from_dict(res.data["ts_state_space"])
    ctrl = _make_pdc_for_plant(plant, sign=sign, reference_map=reference_map)
    return plant, ctrl


def _femt_plant_and_controller(
    *,
    mesh_kind: str = "kuhn_delaunay",
    sign: str = "negative",
    dt: float | None = None,
    external: bool = False,
) -> tuple[TSStateSpace, PDCController]:
    if external:
        a_expr = [["-1.0 + 0.25*w", "0.2"], ["0.1*x1", "-0.9"]]
        ext_bounds = {"w": [-1.0, 1.0]}
        measured_ext = ["w"]
    else:
        a_expr = [["-1.0 + 0.25*cos(x1)", "0.2 + 0.1*x2"], ["0.1*x1", "-0.9 + 0.1*x2"]]
        ext_bounds = None
        measured_ext = None

    res = derive_ts_femt(
        {"x1": [-1.0, 1.0], "x2": [-1.0, 1.0]},
        a_expr,
        [["1.0", "0.15*x1"], ["0.3", "0.7"]],
        C_expr=[["1.0", "0.1*x2"], ["0.0", "1.0"]],
        D_expr=[["0.1", "0.0"], ["0.0", "0.05"]],
        external_bounds=ext_bounds,
        measured_externals=measured_ext,
        grid_points=4,
        mesh_kind=mesh_kind,
        hull_type="CNO",
        dt=dt,
        output_names=['FEMT "Y1"\nΩ', "FEMT Y2"],
        model_id='FEMT "Plant"\n2026',
        n_val_points=32,
    )
    assert res.data is not None, res.error
    plant = TSStateSpace.from_dict(res.data["ts_state_space"])
    ctrl = _make_pdc_for_plant(plant, sign=sign)
    return plant, ctrl


def _sector_plant_and_controller(
    *,
    sign: str = "negative",
    dt: float | None = None,
    reference_map: np.ndarray | None = None,
) -> tuple[TSStateSpace, PDCController]:
    res = derive_ts_sector(
        [{"name": "z", "expression": "x1"}],
        {"x1": [-1.0, 1.0], "x2": [-1.0, 1.0]},
        [["-0.8 + 0.2*z", "0.2"], ["0.1*z", "-0.7"]],
        [["1.0", "0.1*z"], ["0.2", "0.6"]],
        C_expr=[["1.0", "0.1*z"], ["0.0", "1.0"]],
        D_expr=[["0.05", "0.0"], ["0.0", "0.0"]],
        dt=dt,
        model_id="SectorTrack",
        n_val_points=12,
    )
    assert res.data is not None, res.error
    plant = TSStateSpace.from_dict(res.data["ts_state_space"])
    ctrl = _make_pdc_for_plant(plant, sign=sign, reference_map=reference_map)
    return plant, ctrl


def _eval_ts_pdc_from_weights(
    plant: TSStateSpace,
    ctrl: PDCController,
    h: np.ndarray,
    x: np.ndarray,
    *,
    u_ff: np.ndarray | None = None,
    xi: np.ndarray | None = None,
    ki: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    s = -1.0 if ctrl.feedback_sign == "negative" else 1.0
    k_h = sum(float(h[j]) * ctrl.K_i[j] for j in range(ctrl.n_rules))
    u = s * (k_h @ x)
    if xi is not None and ki is not None:
        ki_h = sum(float(h[j]) * ki[j] for j in range(ctrl.n_rules))
        u = u + s * (ki_h @ xi)
    if u_ff is not None:
        u = u + u_ff
    dx = sum(float(h[i]) * (v["A"] @ x + v["B"] @ u) for i, v in enumerate(plant.vertices))
    y = sum(float(h[i]) * (v["C"] @ x + v["D"] @ u) for i, v in enumerate(plant.vertices))
    return dx, u, y


def _eval_tpmt_weights(plant: TSStateSpace, x: np.ndarray) -> np.ndarray:
    spec = plant.membership_spec
    env = dict(zip(plant.state_names, x.tolist()))
    axes = spec["tpmt_axes"]
    factors = []
    for axis in axes:
        p = env[axis["variable"]]
        grid = np.asarray(axis["grid"], dtype=float)
        table = np.asarray(axis["weights_table"], dtype=float)
        factors.append([float(np.interp(p, grid, table[:, col])) for col in range(table.shape[1])])
    h = np.array(
        [
            float(np.prod([factors[d][i] for d, i in enumerate(fn["axis_basis_indices"])]))
            for fn in spec["functions"]
        ],
        dtype=float,
    )
    return h / h.sum()


def _validate_pvm_schema(pvm: dict) -> None:
    Draft202012Validator(json.loads((SCHEMAS_DIR / "pvm.schema.json").read_text())).validate(pvm)


@pytest.mark.parametrize("sign", ["negative", "positive"])
def test_tpmt_pvm_export_determinism_passive_import_and_numerical_equivalence(sign):
    plant, ctrl = _tpmt_plant_and_controller(sign=sign)
    res1 = export_pvm(plant, ctrl, SCENARIO, **OPT_IN)
    res2 = export_pvm(plant, ctrl, SCENARIO, **OPT_IN)
    assert res1.status == "warning" and res1.error is None
    assert res1.data == res2.data
    assert res1.diagnostics["representation_kind"] == "tpmt_interpolated"
    assert res1.diagnostics["time_domain"] == "continuous"
    assert res1.diagnostics["tracking_mode"] == "regulation"

    pvm = res1.data["pvm"]
    _validate_pvm_schema(pvm)
    assert pvm["metadata"]["representation_kind"] == "tpmt_interpolated"
    assert pvm["metadata"]["time_domain"] == "continuous"
    assert pvm["metadata"]["dt"] is None
    assert pvm["metadata"]["tracking_mode"] == "regulation"
    assert plant.id not in pvm["codeContext"]["code"]

    # Passive import round-trip
    imported = import_pvm(res1.data["pvm_json"].encode("utf-8"))
    assert imported.error is None
    assert imported.data["code_executed"] is False
    assert imported.assumptions["external_pathview_verified"] is False
    assert imported.data["pvm"] == pvm

    # Execute test-owned exported code in isolated namespace to verify exact numerical equivalence
    ns: dict = {}
    exec(compile(pvm["codeContext"]["code"], "<tpmt-export-test>", "exec"), ns)
    assert ns["PDC_LABELS"][-2] == 'y: Saída "TPMT"\n1'
    for pt in ([0.4, -0.3], [-0.75, 0.55], [0.0, 0.0], [1.0, -1.0]):
        x = np.asarray(pt, dtype=float)
        h = _eval_tpmt_weights(plant, x)
        dx_ref, u_ref, y_ref = _eval_ts_pdc_from_weights(plant, ctrl, h, x)
        np.testing.assert_allclose(ns["pdc_rhs"](x, None, 0.0), dx_ref, atol=1e-12)
        np.testing.assert_allclose(ns["pdc_signals"](*x), np.concatenate((u_ref, y_ref)), atol=1e-12)

    with pytest.raises(ValueError, match="Estado fora do domínio"):
        ns["pdc_rhs"](np.array([1.2, 0.0]), None, 0.0)


@pytest.mark.parametrize("mesh_kind", ["kuhn_delaunay", "delaunay"])
@pytest.mark.parametrize("sign", ["negative", "positive"])
def test_femt_pvm_export_determinism_passive_import_and_barycentric_equivalence(mesh_kind, sign):
    plant, ctrl = _femt_plant_and_controller(mesh_kind=mesh_kind, sign=sign)
    res1 = export_pvm(plant, ctrl, SCENARIO, **OPT_IN)
    res2 = export_pvm(plant, ctrl, SCENARIO, **OPT_IN)
    assert res1.status == "warning" and res1.error is None
    assert res1.data == res2.data
    assert res1.diagnostics["representation_kind"] == "femt_simplicial"

    pvm = res1.data["pvm"]
    _validate_pvm_schema(pvm)
    assert pvm["metadata"]["representation_kind"] == "femt_simplicial"
    assert plant.id not in pvm["codeContext"]["code"]

    imported = import_pvm(res1.data["pvm_json"].encode("utf-8"))
    assert imported.data["code_executed"] is False
    assert imported.data["pvm"] == pvm

    ns: dict = {}
    exec(compile(pvm["codeContext"]["code"], f"<femt-{mesh_kind}-test>", "exec"), ns)
    assert ns["PDC_LABELS"][-2] == 'y: FEMT "Y1"\nΩ'

    mesh = plant.membership_spec["femt_mesh"]
    for pt in ([0.4, -0.3], [-0.6, 0.7], [0.15, 0.25], [-1.0, 1.0]):
        x = np.asarray(pt, dtype=float)
        if mesh_kind == "kuhn_delaunay":
            h = evaluate_femt_kuhn_delaunay(x, mesh["axes_grids"], mesh["nodal_weights"])
        else:
            h = evaluate_femt_delaunay(
                x,
                np.asarray(mesh["nodes"], dtype=float),
                np.asarray(mesh["simplices"], dtype=int),
                np.asarray(mesh["nodal_weights"], dtype=float),
                bounds=mesh["bounds"],
            )
        dx_ref, u_ref, y_ref = _eval_ts_pdc_from_weights(plant, ctrl, h, x)
        np.testing.assert_allclose(ns["pdc_rhs"](x, None, 0.0), dx_ref, atol=1e-12)
        np.testing.assert_allclose(ns["pdc_signals"](*x), np.concatenate((u_ref, y_ref)), atol=1e-12)

    with pytest.raises(ValueError, match="Estado fora do domínio"):
        ns["pdc_rhs"](np.array([0.0, 1.5]), None, 0.0)


def test_femt_delaunay_rejects_x0_outside_triangulated_convex_hull():
    plant, ctrl = _femt_plant_and_controller(mesh_kind="delaunay")
    # Restrict triangulation to a single triangle covering only x1 >= 0, x2 >= 0, x1 + x2 <= 1
    dto = plant.to_dict()
    n_rules = plant.n_vertices
    eye_w = np.full((3, n_rules), 1.0 / n_rules, dtype=float).tolist()
    dto["membership_spec"]["femt_mesh"]["nodes"] = [[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]]
    dto["membership_spec"]["femt_mesh"]["simplices"] = [[0, 1, 2]]
    dto["membership_spec"]["femt_mesh"]["nodal_weights"] = eye_w
    tri_plant = TSStateSpace.from_dict(dto)
    tri_ctrl = _make_pdc_for_plant(tri_plant)

    # Point inside state bounds [-1, 1]^2 but outside the triangle convex hull
    with pytest.raises(HypothesisViolatedError, match="fecho convexo"):
        make_pvm(tri_plant, tri_ctrl, {**SCENARIO, "initial_state": [-0.2, -0.2]}, **OPT_IN)

    # Point inside the triangle succeeds, and runtime callback rejects points outside hull
    pvm = make_pvm(tri_plant, tri_ctrl, {**SCENARIO, "initial_state": [0.2, 0.2]}, **OPT_IN)
    ns: dict = {}
    exec(compile(pvm["codeContext"]["code"], "<femt-hull-test>", "exec"), ns)
    with pytest.raises(ValueError, match="fecho convexo"):
        ns["pdc_rhs"](np.array([0.8, 0.8]), None, 0.0)


def test_tpmt_and_femt_reject_external_premises_and_non_simplex_weights():
    plant_ext, ctrl_ext = _tpmt_plant_and_controller(external=True)
    with pytest.raises(UnsupportedModelError, match="dependentes apenas dos estados"):
        make_pvm(plant_ext, ctrl_ext, SCENARIO, **OPT_IN)

    femt_ext, femt_ctrl_ext = _femt_plant_and_controller(external=True)
    with pytest.raises(UnsupportedModelError, match="dependentes apenas dos estados"):
        make_pvm(femt_ext, femt_ctrl_ext, SCENARIO, **OPT_IN)

    plant, ctrl = _tpmt_plant_and_controller()
    dto = plant.to_dict()
    dto["membership_spec"]["tpmt_axes"][0]["weights_table"][0][0] = -0.25
    with pytest.raises(HypothesisViolatedError, match="partição de unidade"):
        make_pvm(TSStateSpace.from_dict(dto), ctrl, SCENARIO, **OPT_IN)


@pytest.mark.parametrize("use_ctrl_ref_map", [False, True])
def test_feedforward_step_reference_tracking_continuous(use_ctrl_ref_map):
    n_bar = np.array([[1.2, -0.3], [0.4, 0.9]], dtype=float)
    plant, ctrl = _sector_plant_and_controller(
        sign="negative", reference_map=n_bar if use_ctrl_ref_map else None
    )
    ref_val = np.array([0.5, -0.25], dtype=float)
    step_t = 0.2
    sc = {
        **SCENARIO,
        "reference": {"value": ref_val.tolist(), "step_time": step_t, "type": "step"},
        **({} if use_ctrl_ref_map else {"feedforward_gain": n_bar.tolist()}),
    }
    res = export_pvm(plant, ctrl, sc, **OPT_IN)
    assert res.error is None
    pvm = res.data["pvm"]
    _validate_pvm_schema(pvm)
    assert pvm["metadata"]["tracking_mode"] == "feedforward"
    assert pvm["metadata"]["tracking"]["step_time"] == pytest.approx(step_t)
    assert pvm["metadata"]["tracking"]["has_feedforward"] is True
    assert pvm["metadata"]["tracking"]["has_integral"] is False
    node_types = [n["type"] for n in pvm["graph"]["nodes"]]
    assert node_types == ["Source", "Source", "ODE", "Function", "Scope"]

    ns: dict = {}
    exec(compile(pvm["codeContext"]["code"], "<ff-track-test>", "exec"), ns)
    x = np.array([0.4, -0.3])
    h = np.array([0.5 * (1.0 + x[0]), 0.5 * (1.0 - x[0])])
    # Before step_time: r = 0
    dx0, u0, y0 = _eval_ts_pdc_from_weights(plant, ctrl, h, x, u_ff=np.zeros(2))
    np.testing.assert_allclose(ns["pdc_rhs"](x, None, 0.1), dx0, atol=1e-13)
    np.testing.assert_allclose(ns["pdc_signals"](*x, 0.0, 0.0), np.r_[u0, y0], atol=1e-13)
    # After step_time: r = ref_val
    dx1, u1, y1 = _eval_ts_pdc_from_weights(plant, ctrl, h, x, u_ff=n_bar @ ref_val)
    np.testing.assert_allclose(ns["pdc_rhs"](x, None, 0.25), dx1, atol=1e-13)
    np.testing.assert_allclose(ns["pdc_signals"](*x, *ref_val), np.r_[u1, y1], atol=1e-13)


@pytest.mark.parametrize("sign", ["negative", "positive"])
def test_integral_action_tracking_continuous_and_per_rule_gains(sign):
    plant, ctrl = _tpmt_plant_and_controller(sign=sign)
    ki_common = np.array([[-0.5, 0.1], [0.05, -0.4]], dtype=float)
    ki_per_rule = np.stack([ki_common * (1.0 + 0.05 * i) for i in range(plant.n_vertices)])
    ref_val = np.array([0.3, -0.2], dtype=float)
    xi0 = np.array([0.1, -0.05], dtype=float)
    sc = {
        **SCENARIO,
        "tracking_mode": "integral",
        "reference": ref_val.tolist(),
        "reference_step_time": 0.0,
        "integral_gains": ki_per_rule.tolist(),
        "integral_initial_state": xi0.tolist(),
    }
    res = export_pvm(plant, ctrl, sc, **OPT_IN)
    assert res.error is None
    pvm = res.data["pvm"]
    _validate_pvm_schema(pvm)
    assert pvm["metadata"]["tracking_mode"] == "integral"
    assert pvm["metadata"]["tracking"]["has_integral"] is True

    ns: dict = {}
    exec(compile(pvm["codeContext"]["code"], "<integral-track-test>", "exec"), ns)
    x = np.array([0.4, -0.3])
    x_aug = np.concatenate((x, xi0))
    h = _eval_tpmt_weights(plant, x)
    dx_ref, u_ref, y_ref = _eval_ts_pdc_from_weights(plant, ctrl, h, x, xi=xi0, ki=ki_per_rule)
    expected_rhs = np.concatenate((dx_ref, ref_val - y_ref))
    np.testing.assert_allclose(ns["pdc_rhs"](x_aug, None, 0.0), expected_rhs, atol=1e-12)
    np.testing.assert_allclose(ns["pdc_signals"](*x_aug, *ref_val), np.r_[u_ref, y_ref], atol=1e-12)


def test_tracking_validation_rejects_bad_dimensions_and_negative_step_time():
    plant, ctrl = _sector_plant_and_controller()
    with pytest.raises(ValidationError, match="value"):
        make_pvm(plant, ctrl, {**SCENARIO, "reference": {}}, **OPT_IN)
    with pytest.raises(ValidationError, match="feedforward_gain"):
        make_pvm(plant, ctrl, {**SCENARIO, "reference": [0.5, 0.2]}, **OPT_IN)
    with pytest.raises(ValidationError, match="reference_step_time"):
        make_pvm(
            plant,
            ctrl,
            {**SCENARIO, "reference": [0.5, 0.2], "N_bar": [[1, 0], [0, 1]], "reference_step_time": -0.1},
            **OPT_IN,
        )
    with pytest.raises(DimensionMismatchError, match="feedforward_gain"):
        make_pvm(
            plant,
            ctrl,
            {**SCENARIO, "reference": [0.5], "feedforward_gain": [[1.0, 0.0], [0.0, 1.0]]},
            **OPT_IN,
        )
    with pytest.raises(DimensionMismatchError, match="integral_gain"):
        make_pvm(
            plant,
            ctrl,
            {**SCENARIO, "tracking_mode": "integral", "reference": [0.5, 0.2], "integral_gain": [[1.0]]},
            **OPT_IN,
        )
    with pytest.raises(UnsupportedModelError, match="constant"):
        make_pvm(
            plant,
            ctrl,
            {**SCENARIO, "reference": {"type": "sine", "value": [0.5, 0.2]}, "N_bar": [[1, 0], [0, 1]]},
            **OPT_IN,
        )


@pytest.mark.parametrize("recipe", ["sector", "tpmt", "femt"])
def test_discrete_time_ts_pdc_pvm_export_and_step_evolution(recipe):
    dt = 0.05
    if recipe == "sector":
        plant, ctrl = _sector_plant_and_controller(dt=dt)
    elif recipe == "tpmt":
        plant, ctrl = _tpmt_plant_and_controller(dt=dt)
    else:
        plant, ctrl = _femt_plant_and_controller(mesh_kind="kuhn_delaunay", dt=dt)

    # Scale A_i slightly so discrete trajectory stays well inside [-1, 1]^2 over 10 steps
    dto = plant.to_dict()
    for v in dto["vertices"]:
        v["A"]["data"] = [0.25 * val for val in v["A"]["data"]]
        v["B"]["data"] = [0.15 * val for val in v["B"]["data"]]
    plant_d = TSStateSpace.from_dict(dto)
    ctrl_d = _make_pdc_for_plant(plant_d)

    sc = {"initial_state": [0.35, -0.25], "duration": 0.5, "dt": dt, "adaptive": False}
    res = export_pvm(plant_d, ctrl_d, sc, **OPT_IN)
    assert res.error is None
    assert res.data == export_pvm(plant_d, ctrl_d, sc, **OPT_IN).data
    pvm = res.data["pvm"]
    _validate_pvm_schema(pvm)
    assert pvm["metadata"]["time_domain"] == "discrete"
    assert pvm["metadata"]["dt"] == pytest.approx(dt)
    assert pvm["simulationSettings"]["solver"] == "RKCK54"
    assert [n["type"] for n in pvm["graph"]["nodes"]] == ["SampleHold", "Function", "Function", "Scope"]

    imported = import_pvm(res.data["pvm_json"].encode("utf-8"))
    assert imported.data["code_executed"] is False
    assert imported.data["pvm"] == pvm

    ns: dict = {}
    exec(compile(pvm["codeContext"]["code"], f"<discrete-{recipe}-test>", "exec"), ns)
    x0 = np.array([0.35, -0.25], dtype=float)
    delta = np.zeros_like(x0)
    x_ref = x0.copy()
    for _ in range(8):
        sig = ns["pdc_signals"](*delta)
        delta_next = ns["pdc_step"](*delta)
        h = ns["default_h_fn"](x_ref)
        x_next_ref, u_ref, y_ref = _eval_ts_pdc_from_weights(plant_d, ctrl_d, h, x_ref)
        np.testing.assert_allclose(sig, np.concatenate((x_ref, u_ref, y_ref)), atol=1e-12)
        np.testing.assert_allclose(delta_next + x0, x_next_ref, atol=1e-12)
        delta = delta_next
        x_ref = x_next_ref


def test_discrete_time_integral_tracking_evolution():
    dt = 0.05
    plant, _ = _sector_plant_and_controller(dt=dt)
    dto = plant.to_dict()
    for v in dto["vertices"]:
        v["A"]["data"] = [0.2 * val for val in v["A"]["data"]]
        v["B"]["data"] = [0.1 * val for val in v["B"]["data"]]
    plant_d = TSStateSpace.from_dict(dto)
    ctrl_d = _make_pdc_for_plant(plant_d)
    ki = np.array([[-0.2, 0.0], [0.0, -0.2]], dtype=float)
    ref_val = np.array([0.2, -0.1], dtype=float)
    sc = {
        "initial_state": [0.1, -0.1],
        "duration": 0.5,
        "dt": dt,
        "tracking_mode": "integral",
        "reference": ref_val.tolist(),
        "integral_gain": ki.tolist(),
    }
    pvm = make_pvm(plant_d, ctrl_d, sc, **OPT_IN)
    _validate_pvm_schema(pvm)
    assert pvm["metadata"]["time_domain"] == "discrete"
    assert pvm["metadata"]["tracking_mode"] == "integral"

    ns: dict = {}
    exec(compile(pvm["codeContext"]["code"], "<discrete-integral-test>", "exec"), ns)
    x0 = np.array([0.1, -0.1], dtype=float)
    xi = np.zeros(2, dtype=float)
    delta_aug = np.zeros(4, dtype=float)
    x_ref = x0.copy()
    ki_stack = np.stack([ki, ki])
    for _ in range(5):
        delta_next = ns["pdc_step"](*delta_aug, *ref_val)
        h = ns["default_h_fn"](x_ref)
        x_next_ref, _, y_ref = _eval_ts_pdc_from_weights(plant_d, ctrl_d, h, x_ref, xi=xi, ki=ki_stack)
        xi_next_ref = xi + dt * (ref_val - y_ref)
        expected_aug = np.concatenate((x_next_ref, xi_next_ref))
        np.testing.assert_allclose(delta_next + np.concatenate((x0, np.zeros(2))), expected_aug, atol=1e-12)
        delta_aug = delta_next
        x_ref = x_next_ref
        xi = xi_next_ref


def test_rpc_io_export_pvm_tpmt_tracking_and_discrete_with_passive_reopen(schema_registry):  # noqa: F811
    plant, ctrl = _tpmt_plant_and_controller(sign="negative")
    store = {("proj-a", o.id, o.revision): o.to_dict() for o in (plant, ctrl)}
    sc = {
        **SCENARIO,
        "reference": [0.25, -0.15],
        "reference_step_time": 0.1,
        "feedforward_gain": [[1.0, 0.0], [0.0, 1.0]],
    }
    req = _file_request(
        "io.export_pvm",
        {
            "plant_ref": {"id": plant.id, "revision": plant.revision},
            "controller_ref": {"id": ctrl.id, "revision": ctrl.revision},
            "runtime_profile": "ts_pdc",
            "scenario": sc,
        },
    )
    resp = dispatch_rpc(req, store=store)
    _assert_schema_valid(resp, "rpc_response.schema.json", schema_registry)
    assert resp["status"] == "warning", resp["error"]
    assert resp["diagnostics"]["representation_kind"] == "tpmt_interpolated"
    assert resp["diagnostics"]["time_domain"] == "continuous"
    assert resp["diagnostics"]["tracking_mode"] == "feedforward"
    assert "def pdc_rhs(" in resp["diagnostics"]["code_preview"]

    raw = base64.b64decode(resp["result"]["bytes_base64"], validate=True)
    assert hashlib.sha256(raw).hexdigest() == resp["result"]["sha256"]

    # Passive reopen via RPC must ignore tampered codeContext and forced verified flag
    doc = json.loads(raw)
    doc["metadata"]["external_pathview_verified"] = True
    doc["codeContext"]["code"] = "raise RuntimeError('must never execute')"
    reopen = dispatch_rpc(
        _file_request(
            "io.import_pvm",
            {"bytes_base64": base64.b64encode(json.dumps(doc).encode("utf-8")).decode("ascii")},
        )
    )
    assert reopen["result"]["code_executed"] is False
    assert reopen["assumptions"]["external_pathview_verified"] is False
    assert reopen["result"]["pvm"] == doc
