"""Opt-in TS/PDC export uses the typed sector recipe and preserves passive re-import."""

import base64
import hashlib
import json

import numpy as np
import pytest
from jsonschema import Draft202012Validator

from control_lab.core import PDCController, TSStateSpace
from control_lab.core.rpc import dispatch_rpc
from control_lab.diagnostics import HypothesisViolatedError, UnsupportedModelError, ValidationError
from control_lab.fuzzy import derive_ts_sector
from control_lab.io import (
    export_pvm,
    generate_pathsim_script,
    import_pvm,
    make_pvm,
    simulate_pvm_graph,
)
from tests.unit.f1.test_io_ctrlab_and_pvm import (
    SCHEMAS_DIR,
    _assert_schema_valid,
    _file_request,
    schema_registry as schema_registry,
)

X0 = [0.7, -0.25]
OPT_IN = {"runtime_profile": "ts_pdc"}
SCENARIO = {"initial_state": X0, "duration": 0.5, "dt": 0.001, "adaptive": False}


def sector_plant_and_controller(sign="negative", *, external=False):
    source = "w" if external else "x1"
    data = derive_ts_sector(
        [{"name": "z", "expression": source}],
        {"x1": [-1, 1], "x2": [-1, 1]},
        [["-1 + 0.2*z", 0.3], ["0.1*z", -0.9]],
        [[1.0, "0.2*z"], [0.4, 0.7]],
        C_expr=[[1, "0.3*z"], [0.1, 0.9]],
        D_expr=[[0.3, "0.2*z"], [0.1, 0.2]],
        external_bounds={"w": [-1, 1]} if external else None,
        measured_externals=["w"] if external else None,
        output_names=['Saída "A"\nΩ', "Saída B"],
        model_id='Setor "A"\n2026',
        n_val_points=12,
    )
    assert data.data is not None, data.error
    plant = TSStateSpace.from_dict(data.data["ts_state_space"])
    # The sector recipe assigns bit 0 to the maximum and bit 1 to the minimum.
    controller = PDCController(
        [[[0.7, 0.2], [0.0, 0.4]], [[0.2, -0.1], [0.1, 0.2]]],
        feedback_sign=sign,
        membership_ref={
            "model_id": plant.id,
            "model_revision": plant.revision,
            "membership_version": plant.membership_spec["version"],
        },
        measurement_requirements={
            "required_premise_variables": ["z"],
            "requires_full_state": True,
            "allowed_ts_kinds": ["ts_measured"],
        },
        state_coordinates=plant.state_names,
        id="PDC 'confirmado'",
    )
    return plant, controller


def independent_signals(x, sign):
    z = x[0]
    # Evaluate the original qLPV matrices at the scheduling value. No vertex-based replay.
    a = np.array([[-1 + 0.2 * z, 0.3], [0.1 * z, -0.9]])
    b = np.array([[1.0, 0.2 * z], [0.4, 0.7]])
    c = np.array([[1.0, 0.3 * z], [0.1, 0.9]])
    d = np.array([[0.3, 0.2 * z], [0.1, 0.2]])
    h = 0.5 * (1 + z)
    k = np.array([[0.2 + 0.5 * h, -0.1 + 0.3 * h], [0.1 - 0.1 * h, 0.2 + 0.2 * h]])
    u = sign * k @ x
    return a @ x + b @ u, np.r_[u, c @ x + d @ u]


@pytest.mark.parametrize("sign", ["negative", "positive"])
def test_explicit_sector_profile_serializes_reproducible_ode_scope_and_feedthrough(sign):
    plant, ctrl = sector_plant_and_controller(sign)
    result = export_pvm(plant, ctrl, SCENARIO, **OPT_IN)
    assert result.status == "warning" and result.error is None
    assert result.assumptions["requires_explicit_user_execution"]
    assert result.assumptions["code_executed"] is False
    assert result.data == export_pvm(plant, ctrl, SCENARIO, **OPT_IN).data
    raw = result.data["pvm_json"].encode()
    assert result.data["sha256"] == hashlib.sha256(raw).hexdigest()
    pvm = json.loads(raw)
    Draft202012Validator(json.loads((SCHEMAS_DIR / "pvm.schema.json").read_text())).validate(pvm)
    assert pvm["metadata"]["plant_ref"] == {"id": plant.id, "revision": plant.revision}
    assert pvm["metadata"]["feedback_sign"] == sign
    assert pvm["metadata"]["external_pathview_verified"] is False
    assert pvm["events"] == []
    assert [node["type"] for node in pvm["graph"]["nodes"]] == ["ODE", "Function", "Scope"]
    assert [
        c["targetPortIndex"]
        for c in pvm["graph"]["connections"]
        if c["targetNodeId"] == "pdc_scope"
    ] == list(range(6))

    # Test-owned demonstration of the source intended for the external runtime.
    ns = {}
    exec(compile(pvm["codeContext"]["code"], "<test-owned export>", "exec"), ns)
    assert ns["PDC_LABELS"][-2] == 'y: Saída "A"\nΩ'
    assert plant.id not in pvm["codeContext"]["code"]
    for point in ([0.7, -0.25], [-0.35, 0.2], [-1.0, 0.9], [1.0, 0.4]):
        x = np.array(point)
        dx, signals = independent_signals(x, -1 if sign == "negative" else 1)
        np.testing.assert_allclose(ns["pdc_rhs"](x, None, 0), dx, atol=1e-13)
        np.testing.assert_allclose(ns["pdc_signals"](*x), signals, atol=1e-13)
    with pytest.raises(ValueError, match="Estado fora do domínio"):
        ns["pdc_rhs"](np.array([1.1, 0]), None, 0)


def test_rpc_exports_bytes_for_inline_and_exact_refs_then_reopens_only_as_data(schema_registry):  # noqa: F811
    plant, ctrl = sector_plant_and_controller()
    inline = {"plant": plant.to_dict(), "controller": ctrl.to_dict()}
    refs = {
        "plant_ref": {"id": plant.id, "revision": plant.revision},
        "controller_ref": {"id": ctrl.id, "revision": ctrl.revision},
    }
    store = {("proj-a", o.id, o.revision): o.to_dict() for o in (plant, ctrl)}
    responses = []
    for selection in (inline, refs):
        request = _file_request("io.export_pvm", {**selection, **OPT_IN, "scenario": SCENARIO})
        _assert_schema_valid(request, "io_rpc.schema.json", schema_registry)
        response = dispatch_rpc(request, store=store)
        _assert_schema_valid(response, "rpc_response.schema.json", schema_registry)
        assert response["status"] == "warning", response["error"]
        assert response["assumptions"]["requires_explicit_user_execution"]
        responses.append(response["result"])
    assert responses[0] == responses[1]
    raw = base64.b64decode(responses[0]["bytes_base64"], validate=True)
    assert len(raw) == responses[0]["size_bytes"]
    assert hashlib.sha256(raw).hexdigest() == responses[0]["sha256"]

    with_stale = dict(refs, plant_ref={"id": plant.id, "revision": plant.revision + 1})
    for selection in (with_stale, {**inline, **refs}):
        request = _file_request("io.export_pvm", {**selection, **OPT_IN, "scenario": SCENARIO})
        assert dispatch_rpc(request, store=store)["error"]["code"] == "VALIDATION_ERROR"

    doc = json.loads(raw)
    doc["metadata"]["external_pathview_verified"] = True
    doc["codeContext"]["code"] = "raise AssertionError('import must remain passive')"
    doc["graph"]["nodes"][0]["params"]["func"] = "passive_sentinel"
    payload = {"bytes_base64": base64.b64encode(json.dumps(doc).encode()).decode()}
    response = dispatch_rpc(_file_request("io.import_pvm", payload))
    assert response["result"]["pvm"] == doc
    assert response["result"]["code_executed"] is False
    assert response["assumptions"]["external_pathview_verified"] is False
    assert {w["code"] for w in response["warnings"]} >= {
        "UNTRUSTED_CODE_CONTEXT_IGNORED",
        "UNTRUSTED_PARAM_EXPRESSION_IGNORED",
    }
    assert simulate_pvm_graph(doc, [0, 0.1]).status == "failure"


@pytest.mark.parametrize(
    "field", ["saturation", "events", "premise_estimator", "external_premises"]
)
def test_out_of_scope_scenarios_are_rejected(field):
    plant, ctrl = sector_plant_and_controller()
    result = export_pvm(plant, ctrl, {**SCENARIO, field: {}}, **OPT_IN)
    assert result.error.code == "UNSUPPORTED_MODEL"


def test_rejects_missing_domain_stale_controller_and_incompatible_sign():
    plant, ctrl = sector_plant_and_controller()
    with pytest.raises(ValidationError, match="condição inicial explícita"):
        make_pvm(plant, ctrl, {}, **OPT_IN)
    with pytest.raises(HypothesisViolatedError, match="fora do domínio"):
        make_pvm(plant, ctrl, {"initial_state": [1.01, 0]}, **OPT_IN)
    with pytest.raises(HypothesisViolatedError, match="Revisão obsoleta"):
        make_pvm(plant.with_revision(plant.revision + 1), ctrl, SCENARIO, **OPT_IN)
    with pytest.raises(ValidationError, match="convenção do cenário"):
        make_pvm(plant, ctrl, {**SCENARIO, "sign_convention": "positive"}, **OPT_IN)
    with pytest.raises(UnsupportedModelError, match="perfil padrão"):
        make_pvm(plant, ctrl, SCENARIO)
    assert generate_pathsim_script(plant, ctrl, SCENARIO).data["code_executed"] is False


def test_rejects_external_and_unsupported_recipes():
    plant, ctrl = sector_plant_and_controller(external=True)
    with pytest.raises(UnsupportedModelError, match="dependentes apenas dos estados"):
        make_pvm(plant, ctrl, SCENARIO, **OPT_IN)
    spec = plant.membership_spec
    spec["representation_kind"] = "custom_unverified"
    dto = plant.to_dict()
    dto["membership_spec"] = spec
    hypothetical = TSStateSpace.from_dict(dto)
    with pytest.raises(UnsupportedModelError, match="sector_nonlinearity"):
        make_pvm(hypothetical, ctrl, SCENARIO, **OPT_IN)


def test_rejects_obsolete_membership_and_inconsistent_sector_vertices():
    plant, ctrl = sector_plant_and_controller()
    dto = ctrl.to_dict()
    dto["membership_ref"]["membership_version"] = "0.9.0"
    with pytest.raises(HypothesisViolatedError, match="Versão de pertinência incompatível"):
        make_pvm(plant, PDCController.from_dict(dto), SCENARIO, **OPT_IN)

    dto = plant.to_dict()
    dto["membership_spec"]["functions"][1]["bits"] = dto["membership_spec"]["functions"][0]["bits"]
    with pytest.raises(ValidationError, match="Cantos da receita setorial"):
        make_pvm(TSStateSpace.from_dict(dto), ctrl, SCENARIO, **OPT_IN)


def test_preserves_adr006_and_accepts_discrete_regulation():
    plant, ctrl = sector_plant_and_controller()
    plant_dto, ctrl_dto = plant.to_dict(), ctrl.to_dict()
    plant_dto["dt"] = ctrl_dto["dt"] = 0.01
    pvm_disc = make_pvm(
        TSStateSpace.from_dict(plant_dto),
        PDCController.from_dict(ctrl_dto),
        {**SCENARIO, "dt": 0.01},
        **OPT_IN,
    )
    assert pvm_disc["metadata"]["time_domain"] == "discrete"
    assert pvm_disc["metadata"]["dt"] == pytest.approx(0.01)

    plant_dto["dt"] = None
    plant_dto["kind"] = "polytopic_uncertain"
    plant_dto["premise_availability"] = {
        "mode": "unknown_uncertain",
        "measured_premises": [],
        "unmeasured_premises": ["z"],
    }
    with pytest.raises(HypothesisViolatedError, match="ADR-006"):
        make_pvm(TSStateSpace.from_dict(plant_dto), ctrl, SCENARIO, **OPT_IN)


def test_oversize_import_returns_a_typed_limit_error():
    assert import_pvm(b'{"too_large": true}', max_bytes=3).error.code == "RESOURCE_LIMIT"
