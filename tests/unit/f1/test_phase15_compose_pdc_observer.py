"""Independent numerical and contract checks for WP-PH15-05G."""
import copy
import json
from pathlib import Path
from uuid import uuid4

import numpy as np
import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from control_lab.core import DynamicController, PDCController, dispatch


def sources(*, sign="negative", dt=None, partial=True):
    a = [[-2, 1], [0, -3]]
    c = [[2, 1]]
    l0 = [[1], [2]]
    l1 = [[3], [4]]
    pdc = PDCController(
        [[[2, 4]], [[6, 8]]], feedback_sign=sign, dt=dt, id="pdc-ts", revision=3,
        membership_ref={"model_id": "plant", "model_revision": 7, "membership_version": "1.0.0"},
        measurement_requirements={
            "required_premise_variables": ["z", "w"] if partial else ["z"],
            "requires_full_state": True,
            "allowed_ts_kinds": ["ts_partially_observed"] if partial else ["ts_measured"],
        },
        state_coordinates=["x1", "x2"],
    )
    observer = DynamicController(
        [[-6, -1], [-6, -6]], [[2, 1], [3, 3]], [[1, 0], [0, 1]], [[0, 0], [0, 0]],
        dt=dt, id="observer-ts", revision=9, initial_state=[2, 5],
        state_names=["x1_hat", "x2_hat"], feedback_sign="negative",
        interconnection_scheme="observer_based",
        ports={"inputs": [{"name": "y", "role": "y", "size": 1}, {"name": "u", "role": "u_ff", "size": 1}],
               "outputs": [{"name": "x_hat", "role": "aux", "size": 2}]},
        provenance={"ts_observer": {
            "observer_kind": "TSUnmeasuredObserver" if partial else "TSMeasuredObserver",
            "plant_ref": {"id": "plant", "revision": 7},
            "measured_premises": ["z"], "unmeasured_premises": ["w"] if partial else [],
            "measured_A_vertices": [a, a], "measured_C_vertices": [c, c],
            "n_measured_rules": 2, "L_i": [l0, l1],
            "delta_A_vertices": [[[1, 0], [0, 0]]], "delta_C_vertices": [[[0.5, 0]]],
        }},
    )
    return {"pdc": pdc.to_dict(), "observer": observer.to_dict()}


def call(payload, *, store=None, options=None):
    return dispatch({
        "api_version": "1.0", "request_id": str(uuid4()), "project_id": "the-project",
        "project_revision": 0, "operation": "core.compose_pdc_observer",
        "payload": payload, "options": options or {}, "timeout_policy": {"hard_timeout_ms": 10000},
    }, store=store)


@pytest.mark.parametrize(("sign", "dt", "partial", "expected"), [
    ("negative", None, True, [[-10, -7], [-18, -24]]),
    ("positive", 0.1, False, [[-2, 5], [6, 12]]),
])
def test_realization(sign, dt, partial, expected):
    payload = sources(sign=sign, dt=dt, partial=partial)
    preserved = copy.deepcopy(payload)
    out = call(payload)
    assert payload == preserved
    assert out["status"] == "warning", out
    assert any("separação" in str(w) for w in out["warnings"])
    schema_files = Path("contracts/schemas").glob("*.schema.json")
    schemas = {f.name: json.loads(f.read_text()) for f in schema_files}
    registry = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in schemas.values())
    Draft202012Validator(schemas["rpc_response.schema.json"], registry=registry).validate(out)
    dto = out["result"]["controller"]
    Draft202012Validator(schemas["controller.schema.json"], registry=registry).validate(dto)
    c = DynamicController.from_dict(dto)
    np.testing.assert_array_equal(c.Ac, expected)
    np.testing.assert_array_equal(c.Bc, [[2], [3]])
    np.testing.assert_array_equal(c.Cc, [[4, 6]])
    np.testing.assert_array_equal(c.Dc, [[0]])
    np.testing.assert_array_equal(c.initial_state, [2, 5])
    assert c.feedback_sign == sign and c.dt == dt
    assert c.ports == {"inputs": [{"name": "y", "role": "y", "size": 1}],
                       "outputs": [{"name": "u", "role": "u", "size": 1}]}
    law = c.provenance["ts_observer_pdc_composite"]
    assert law["pdc"]["K_i"] == payload["pdc"]["K_i"]
    assert law["observer"]["L_i"] == [[[1], [2]], [[3], [4]]]
    assert law["premise_sources"] == ({"z": "measured", "w": "estimation_required"} if partial else {"z": "measured"})
    assert law["nominal_only"] is True and law["closed_loop_verified"] is False


@pytest.mark.parametrize(("path", "v", "code"), [
    (("observer", "dt"), 0.1, "HYPOTHESIS_VIOLATED"),
    (("pdc", "membership_ref", "model_revision"), 8, "HYPOTHESIS_VIOLATED"),
    (("pdc", "measurement_requirements", "required_premise_variables"), ["unknown"], "HYPOTHESIS_VIOLATED"),
    (("pdc", "measurement_requirements", "allowed_ts_kinds"), ["ts_measured"], "HYPOTHESIS_VIOLATED"),
    (("observer", "provenance", "ts_observer", "L_i"), [[[1]], [[2]]], "DIMENSION_MISMATCH"),
    (("observer", "provenance", "ts_observer", "L_i"), [[[1], [2]]], "DIMENSION_MISMATCH"),
    (("observer", "provenance", "ts_observer", "measured_premises"), ["z", "w"], "HYPOTHESIS_VIOLATED"),
    (("observer", "provenance", "ts_observer", "L_i"), [[[float("inf")], [2]], [[3], [4]]], "VALIDATION_ERROR"),
])
def test_typed_failures(path, v, code):
    payload = sources()
    node = payload
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = v
    out = call(payload)
    assert out["status"] == "failure"
    assert out["error"]["code"] == code, out


def test_only_exact_project_revisions_and_no_inline_ref_ambiguity():
    p = sources()
    refs = {"pdc_ref": {"id": "pdc-ts", "revision": 3}, "observer_ref": {"id": "observer-ts", "revision": 9}}
    entries = {("the-project", "pdc-ts", 3): p["pdc"], ("the-project", "observer-ts", 9): p["observer"]}
    assert call(refs, store=entries)["status"] == "warning"
    wrong = {("other", "pdc-ts", 3): p["pdc"], ("the-project", "observer-ts", 9): p["observer"]}
    assert call(refs, store=wrong)["status"] == "failure"
    assert call({**p, "pdc_ref": refs["pdc_ref"]}, store=entries)["status"] == "failure"
    assert call({**p, "code": "raise RuntimeError()"})["status"] == "failure"
    assert call(p, options={"dt": 1})["status"] == "failure"


def test_exact_observer_actuation_rules_or_explicit_reference_requirement():
    payload = sources()
    out = call(payload)
    law = out["result"]["controller"]["provenance"]["ts_observer_pdc_composite"]
    assert law["observer_B_source"] == "requires_plant_ref"
    assert law["premise_estimation_verified"] is False
    metadata = payload["observer"]["provenance"]["ts_observer"]
    metadata["measured_B_vertices"] = [[[0], [2]], [[2], [4]]]
    out = call(payload)
    law = out["result"]["controller"]["provenance"]["ts_observer_pdc_composite"]
    assert law["observer_B_source"] == "embedded"
    assert law["observer"]["measured_B_vertices"] == metadata["measured_B_vertices"]
    metadata["measured_B_vertices"][1][0][0] = 99
    assert call(payload)["error"]["code"] == "HYPOTHESIS_VIOLATED"
