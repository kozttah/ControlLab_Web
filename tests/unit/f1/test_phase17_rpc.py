"""Phase 17 checks against the canonical dispatcher and passive .ctrlab archive."""

from __future__ import annotations

import base64
from copy import deepcopy
import hashlib
import json
from math import exp
from pathlib import Path

import numpy as np
import pytest
from jsonschema import Draft202012Validator
from scipy.linalg import expm

from control_lab.core import ExperimentDefinition, StateSpace, dispatch, restore_model, tensor_to_array
from control_lab.core.controllers import DynamicController
from control_lab.diagnostics import ControlLabError
from control_lab.io.ctrlab import export_ctrlab_bytes, load_ctrlab_objects
from control_lab.io.pvm import simulate_pvm_graph


def _request(operation, payload, *, project_id="phase17", store=None, options=None):
    return dispatch({
        "api_version": "1.0", "request_id": f"test-{operation}", "project_id": project_id,
        "project_revision": 3, "operation": operation, "payload": payload, "options": options or {},
        "timeout_policy": {"hard_timeout_ms": 10000},
    }, store=store)


def _ref(dto):
    return {field: dto[field] for field in ("kind", "id", "revision")}


def _sources():
    plant = StateSpace([[-1]], [[1]], [[1]], [[0]], id="plant", revision=2).to_dict()
    controllers = [
        DynamicController(
            np.empty((0, 0)), np.empty((0, 1)), np.empty((1, 0)), [[gain]],
            feedback_sign="negative", interconnection_scheme="error_feedback",
            id=f"gain-{gain}", revision=4,
        ).to_dict()
        for gain in (2, 3)
    ]
    return plant, controllers


def _definition(plant, controllers):
    return {
        "kind": "ExperimentDefinition", "id": "ensaio-continuo", "revision": 3,
        "schema_version": "1.0.0", "metrics_version": "1.0.0",
        "time_domain": "continuous", "dt": 0.1, "n_steps": 3,
        "plant_ref": _ref(plant), "controller_refs": [_ref(c) for c in controllers],
        "units": {"output": "", "input": ""},
        "scenarios": [{"id": "nominal", "x0": [0], "reference": {"initial": 0, "final": 1, "index": 0}}],
    }


def test_continuous_experiment_rpc_and_project_round_trip():
    plant, controllers = _sources()
    definition = _definition(plant, controllers)
    out = _request("statespace.run_experiment", {
        "experiment": definition, "plants": [plant], "controllers": controllers,
    })
    assert out["status"] == "success", out
    assert out["assumptions"]["profile"] == "continuous_siso"
    assert out["assumptions"]["dt_role"] == "output_grid_seconds"
    schema = json.loads(Path("contracts/schemas/experiment_definition.schema.json").read_text())
    Draft202012Validator(schema).validate(out["result"]["experiment"])
    cell = out["result"]["result"]["cells"][0]
    assert cell["series"]["t"] == [0.1 * k for k in range(4)]
    assert cell["series"]["y"] == pytest.approx([
        2 / 3 * (1 - exp(-3 * t)) for t in cell["series"]["t"]
    ])
    archive = export_ctrlab_bytes(
        project_id="phase17", project_revision=3,
        models=[restore_model(plant)], controllers=[restore_model(c) for c in controllers],
        experiments=[restore_model(definition), restore_model(out["result"]["result"])],
    )
    assert [x.to_dict() for x in load_ctrlab_objects(archive)["experiments"]] == [
        definition, out["result"]["result"],
    ]


def test_continuous_definition_rejects_unsupported_saturation_and_preserves_legacy():
    plant, controllers = _sources()
    config = _definition(plant, controllers)
    unchanged = deepcopy(config)
    del unchanged["time_domain"]
    assert ExperimentDefinition.from_dict(unchanged).to_dict() == unchanged
    config["scenarios"][0]["saturation"] = {"lower": -2, "upper": 2}
    with pytest.raises(ControlLabError, match="saturação"):
        ExperimentDefinition.from_dict(config)
    result = _request("statespace.run_experiment", {"experiment": config})
    assert result["status"] == "failure"
    assert "saturação" in result["error"]["message"]
    with pytest.raises(ControlLabError, match="time_domain"):
        ExperimentDefinition.from_dict({**unchanged, "time_domain": "hybrid"})


def test_phase17_loop_dispatcher_uses_same_exact_scope_for_inspect_and_simulate():
    plant, controllers = _sources()
    controller = controllers[0]
    store = {("phase17", x["id"], x["revision"]): x for x in (plant, controller)}
    payload = {"plant_ref": _ref(plant), "controller_ref": _ref(controller)}
    op = "statespace.inspect_closed_loop"
    inspected = _request(op, payload, store=store)
    assert inspected["status"] == "success", inspected
    descriptor = inspected["result"]["descriptor"]
    assert descriptor["plant_ref"] == _ref(plant)
    assert descriptor["controller_ref"] == _ref(controller)
    assert descriptor["feedback_sign"] == "negative"
    simulated = _request("statespace.simulate_closed_loop", {
        **payload, "horizon": 0.3, "n_steps": 3, "reference": 1,
    }, store=store)
    assert simulated["status"] == "success", simulated
    result = simulated["result"]
    assert result["descriptor"] == descriptor
    assert result["signals"]["y"][-1][0] == pytest.approx(2 / 3 * (1 - exp(-0.9)))
    for bad_request in [
        _request(op, payload, project_id="other", store=store),
        _request(op, {**payload, "controller": controller}, store=store),
        _request(op, {**payload, "horizon": 0.3}, store=store),
        _request(op, payload, options={"allow_unscoped": True}, store=store),
        _request(op, payload, store={(x["id"], x["revision"]): x for x in (plant, controller)}),
    ]:
        assert bad_request["status"] == "failure"
        assert bad_request["error"]["code"] == "VALIDATION_ERROR"
    false_identity = {**store, ("phase17", plant["id"], plant["revision"]): {**plant, "id": "evil"}}
    result = _request(op, payload, store=false_identity)
    assert result["status"] == "failure" and "identidade" in result["error"]["message"]


def test_phase17_tuning_dispatcher_preserves_canonical_controller_and_reports_bad_inputs():
    plant, _ = _sources()
    op = "frequency.tune_siso"
    payload = {
        "plant": plant, "method": "manual", "structure": "PI",
        "parameters": {"Kp": 2, "Ki": 1},
    }
    result = _request(op, payload)
    assert result["status"] == "success", result
    assert restore_model(result["result"]["controller"]).kind == "DynamicController"
    assert result["result"]["structure"] == "PI"
    fail = _request(op, {**payload, "parameters": []})
    assert fail["status"] == "failure" and fail["error"]["code"] == "VALIDATION_ERROR"


def test_phase17_export_reuses_inspected_revision_and_explicit_effective_scenario():
    plant, _ = _sources()
    controller = DynamicController(
        [[0]], [[1]], [[1]], [[2]], feedback_sign="negative",
        interconnection_scheme="error_feedback", initial_state=[4.0], id="ctrl", revision=5,
    ).to_dict()
    store = {("phase17", x["id"], x["revision"]): x for x in (plant, controller)}
    pins = {"plant_ref": _ref(plant), "controller_ref": _ref(controller)}
    scenario = {"x0": [0.2], "controller_x0": [0.35], "reference": 1.8, "horizon": 1., "n_steps": 100}
    inspect_result = _request("statespace.inspect_closed_loop", pins, store=store)
    assert inspect_result["result"]["descriptor"]["exportable"] is True
    req = {**pins, **scenario}
    out = _request("statespace.export_closed_loop_pvm", req, store=store)
    assert out["status"] in ("warning", "success"), out
    file = out["result"]
    assert file["descriptor"] == inspect_result["result"]["descriptor"]
    assert file["scenario"] == {
        **scenario, "reference": [1.8], "dt": 0.01, "solver": "RK4", "adaptive": False,
    }
    assert controller["initial_state"]["data"] == [4.]
    raw = base64.b64decode(file["bytes_base64"], validate=True)
    assert file["size_bytes"] == len(raw)
    assert file["sha256"] == hashlib.sha256(raw).hexdigest()
    pvm = json.loads(raw)
    assert pvm["simulationSettings"]["duration"] == "1.0"
    assert pvm["simulationSettings"]["dt"] == "0.01"
    assert pvm["simulationSettings"]["solver"] == "RK4"
    assert pvm["simulationSettings"]["adaptive"] is False
    assert pvm["metadata"]["plant_ref"] == {"id": plant["id"], "revision": plant["revision"]}
    assert pvm["metadata"]["controller_ref"] == {"id": controller["id"], "revision": controller["revision"]}
    t = np.linspace(0, 1, 101)
    # Independent xdot=-x+u, zdot=r-x, u=z+2(r-x).
    a = np.array([[-3., 1.], [-1., 0.]])
    equilibrium = np.array([1.8, 1.8])
    initial = np.array([0.2, 0.35])
    expected = np.array([equilibrium + expm(a * ti) @ (initial - equilibrium) for ti in t])
    projection = simulate_pvm_graph(raw, t, raise_on_error=True)
    assert projection.assumptions["code_executed"] is False
    np.testing.assert_allclose(tensor_to_array(projection.data["y"])[:, 0], expected[:, 0], atol=1e-7)
    result = _request("statespace.simulate_closed_loop", req, store=store)["result"]
    assert result["descriptor"] == file["descriptor"]
    np.testing.assert_allclose(np.asarray(result["signals"]["y"])[:, 0], expected[:, 0], atol=1e-9)
    invalid = _request("statespace.export_closed_loop_pvm", {**req, "solver": "unsafe"}, store=store)
    assert invalid["status"] == "failure" and invalid["error"]["code"] == "VALIDATION_ERROR"


def test_phase17_external_export_refuses_noneligible_plant_without_silently_changing_it():
    plant, controllers = _sources()
    other_plant = deepcopy(plant)
    other_plant["matrices"]["D"]["data"][0] = 0.1
    payload = {"plant": other_plant, "controller": controllers[0]}
    descriptor = _request("statespace.inspect_closed_loop", payload)["result"]["descriptor"]
    assert descriptor["exportable"] is False and descriptor["export_reason"]
    outcome = _request("statespace.export_closed_loop_pvm", payload)
    assert outcome["status"] == "failure" and outcome["error"]["code"] == "UNSUPPORTED_MODEL"


def test_phase17_routes_keep_dispatch_registration_and_use_independent_adapters():
    from control_lab.core import RPC_API_VERSION, SUPPORTED_OPERATIONS
    from control_lab.core import rpc, rpc_workflows

    assert RPC_API_VERSION == "1.0"
    routes = {
        "statespace.build_experiment_pi": "_handle_build_experiment_pi",
        "statespace.run_experiment": "_handle_run_experiment",
        "statespace.inspect_closed_loop": "_handle_phase17_closed_loop",
        "statespace.simulate_closed_loop": "_handle_phase17_closed_loop",
        "statespace.export_closed_loop_pvm": "_handle_phase17_closed_loop",
        "frequency.tune_siso": "_handle_phase17_tune_siso",
    }
    assert set(routes) <= SUPPORTED_OPERATIONS
    for operation, handler_name in routes.items():
        handler = getattr(rpc_workflows, handler_name)
        assert getattr(rpc, handler_name) is handler
        assert rpc._DISPATCH_TABLE[operation] is handler


@pytest.mark.parametrize(("dt", "a", "b"), [(None, 0.0, 1.0), (0.25, 1.0, 0.25)])
def test_phase17_pi_adapter_preserves_public_envelope_and_integrator(dt, a, b):
    op = "statespace.build_experiment_pi"
    reply = _request(op, {"kp": 2.0, "ki": 3.0, "dt": dt})
    assert set(reply) == {
        "api_version",
        "request_id",
        "project_id",
        "project_revision",
        "status",
        "result",
        "assumptions",
        "diagnostics",
        "provenance",
        "warnings",
        "error",
    }
    assert {
        key: reply[key]
        for key in (
            "api_version",
            "request_id",
            "project_id",
            "project_revision",
            "status",
            "assumptions",
            "diagnostics",
            "warnings",
            "error",
        )
    } == {
        "api_version": "1.0",
        "request_id": f"test-{op}",
        "project_id": "phase17",
        "project_revision": 3,
        "status": "success",
        "assumptions": {"feedback": "negative_unity"},
        "diagnostics": {},
        "warnings": [],
        "error": None,
    }
    ctrl = restore_model(reply["result"]["controller"])
    assert ctrl.dt == dt
    assert ctrl.Ac.tolist() == [[a]] and ctrl.Bc.tolist() == [[b]]
    assert ctrl.Cc.tolist() == [[3.0]] and ctrl.Dc.tolist() == [[2.0]]

    denied = _request(op, {"kp": 2.0, "ki": 3.0, "dt": dt}, options={"project": "other"})
    assert denied["status"] == "failure" and denied["result"] is None
    assert denied["error"]["code"] == "VALIDATION_ERROR"
    assert denied["request_id"] == reply["request_id"]
