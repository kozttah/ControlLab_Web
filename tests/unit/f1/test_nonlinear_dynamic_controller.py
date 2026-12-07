"""Independent exact scalar tests of the explicit sector composition."""

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from control_lab.core import DynamicController, NonlinearDynamicController, PDCController, TSStateSpace, dispatch, restore_model
from control_lab.diagnostics import HypothesisViolatedError, ValidationError
from control_lab.io import export_ctrlab_bytes, load_ctrlab_objects


def _fixture(dt=None, *, measured=False, expr="x", missing_b=False):
    ms = {
        "version": "1.0.0", "sum_to_one_domain": True, "representation_kind": "sector_nonlinearity",
        "premise_variables": ["z"],
        "sector_premises": [{"name": "z", "min": 0, "max": 2, "measured": measured, "expression": expr}],
        "functions": [{"bits": [0]}, {"bits": [1]}],
    }
    vs = [
        {"vertex_id": f"v{i}", "A": [[a]], "B": [[b]], "C": [[c]], "D": [[0]]}
        for i, (a, b, c) in enumerate([(-1, 2, 1), (-3, 4, 1 if measured else 2)])
    ]
    kind = "ts_measured" if measured else "ts_partially_observed"
    plant = TSStateSpace(
        vs, id="sector", revision=3, state_names=["x"], kind=kind, dt=dt,
        membership_spec=ms, domain={"bounds": {"x": [0, 2], "z": [0, 2]}},
        premise_availability={"mode": "all_measured" if measured else "partially_observed",
                              "measured_premises": ["z"] if measured else [],
                              "unmeasured_premises": [] if measured else ["z"]},
    )
    pdc = PDCController(
        [[[2]], [[4]]], dt=dt, feedback_sign="negative",
        membership_ref={"model_id": "sector", "model_revision": 3, "membership_version": "1.0.0"},
        measurement_requirements={"required_premise_variables": ["z"], "requires_full_state": True,
                                  "allowed_ts_kinds": [kind]},
    )
    obs = {
        "plant_ref": {"id": "sector", "revision": 3},
        "L_i": [[[0.25]], [[0.75]]] if measured else [[[0.5]]],
        "measured_A_vertices": [[[-1]], [[-3]]] if measured else [[[-2]]],
        "measured_C_vertices": [[[1]], [[1]]] if measured else [[[1.5]]],
        "unmeasured_premises": [] if measured else ["z"],
        "measured_premises": ["z"] if measured else [],
    }
    if not missing_b:
        obs["measured_B_vertices"] = [[[2]], [[4]]] if measured else [[[3]]]
    observer = DynamicController(
        [[-2.5 if measured else -2.75]], [[0.5, 3]], [[1]], [[0, 0]], dt=dt,
        feedback_sign="negative", interconnection_scheme="observer_based",
        ports={"inputs": [{"name": "y", "role": "y", "size": 1}, {"name": "u", "role": "u_ff", "size": 1}],
               "outputs": [{"name": "x_hat", "role": "aux", "size": 1}]},
        provenance={"ts_observer": obs}, initial_state=[0.5],
    )
    return plant, pdc, observer


@pytest.mark.parametrize(("dt", "meaning"), [(None, "derivative"), (0.1, "next_state")])
def test_exact_nonlinear_evaluation_uses_same_actuation(dt, meaning):
    ctrl = NonlinearDynamicController(*_fixture(dt))
    first = ctrl.evaluate([0.5], [1])
    assert first == {"u": [-1.75], "y_hat": [0.875], "state_update": [-7.3125], "update_kind": meaning}
    second = ctrl.evaluate([1.5], [1])
    assert second["u"] == [-3.75] and second["state_update"] == [-12.0625]
    # Same nominal gains at both points could not produce these two u/x_hat ratios.
    assert first["u"][0] / 0.5 != second["u"][0] / 1.5
    assert restore_model(ctrl.to_dict()).evaluate([0.5], [1]) == first
    assert ctrl.nominal_preview.Cc[0][0] == 3
    assert "Ac" not in ctrl.to_dict()
    archive = export_ctrlab_bytes(project_id="nl", project_revision=0, controllers=[ctrl])
    loaded = load_ctrlab_objects(archive)["controllers"][0]
    assert loaded.kind == "NonlinearDynamicController" and loaded.evaluate([0.5], [1]) == first


def test_measured_schedule_uses_y_but_pdc_multiplies_estimated_state():
    ctrl = NonlinearDynamicController(*_fixture(measured=True))
    out = ctrl.evaluate([0.5], [1.5])
    # 3/4 of rule 0: A=-1.5, B=2.5, K=2.5, L=0.375.
    assert out == {"u": [-1.25], "y_hat": [0.5], "state_update": [-3.5], "update_kind": "derivative"}


def test_rejects_unknown_scheduling_and_old_observer_without_b():
    with pytest.raises(HypothesisViolatedError, match="sinal externo"):
        NonlinearDynamicController(*_fixture(expr="u"))
    with pytest.raises(HypothesisViolatedError, match="B por regra"):
        NonlinearDynamicController(*_fixture(missing_b=True))
    ctrl = NonlinearDynamicController(*_fixture())
    with pytest.raises(HypothesisViolatedError, match="fora"):
        ctrl.evaluate([2.2], [1])
    dto = ctrl.to_dict()
    with pytest.raises(ValidationError, match="DTO inválido"):
        NonlinearDynamicController.from_dict({**dto, "code": "raise RuntimeError()"})


def test_schema_and_rpc_roundtrip_keep_linear_and_nonlinear_types_distinct():
    plant, pdc, observer = _fixture()
    request = {
        "api_version": "1.0", "request_id": "nl-1", "project_id": "p", "project_revision": 0,
        "operation": "core.compose_nonlinear_pdc_observer", "options": {}, "timeout_policy": {"hard_timeout_ms": 10000},
        "payload": {"plant": plant.to_dict(), "pdc": pdc.to_dict(), "observer": observer.to_dict()},
    }
    result = dispatch(request)
    assert result["status"] == "warning", result
    dto = result["result"]["controller"]
    files = {p.name: json.loads(p.read_text()) for p in Path("contracts/schemas").glob("*.schema.json")}
    registry = Registry().with_resources((value["$id"], Resource.from_contents(value)) for value in files.values())
    Draft202012Validator(files["controller.schema.json"], registry=registry).validate(dto)
    assert dto["kind"] == "NonlinearDynamicController"
    response = dispatch({**request, "operation": "core.evaluate_nonlinear_controller",
                         "payload": {"controller": dto, "x_hat": [0.5], "y": [1]}})
    assert response["status"] == "warning", response
    assert response["result"]["state_update"] == [-7.3125]


def test_mixed_premises_do_not_schedule_observer_gain_on_unmeasured_state():
    # Four rules, binary order 00, 01, 10, 11. z1=y=x1 is measured, z2=x2_hat.
    # A applies a rule-dependent coefficient to x2, B also varies with z2.
    bits = [[0, 0], [0, 1], [1, 0], [1, 1]]
    plant = TSStateSpace(
        [
            {"vertex_id": f"r{i}", "A": [[0, a], [0, 0]], "B": [[b], [0]], "C": [[1, 0]], "D": [[0]]}
            for i, (a, b) in enumerate([(1, 1), (3, 3), (5, 1), (7, 3)])
        ],
        kind="ts_partially_observed", id="mix", revision=1, state_names=["x1", "x2"],
        premise_availability={"mode": "partially_observed", "measured_premises": ["z1"], "unmeasured_premises": ["z2"]},
        domain={"bounds": {"x1": [0, 2], "x2": [0, 2]}},
        membership_spec={
            "version": "1.0.0", "representation_kind": "sector_nonlinearity", "premise_variables": ["z1","z2"],
            "sum_to_one_domain": True, "functions": [{"bits": b} for b in bits],
            "sector_premises": [{"name": f"z{i}", "expression": f"x{i}", "min": 0, "max": 2} for i in (1,2)],
        },
    )
    pdc = PDCController(
        [[[1, 0]], [[2, 0]], [[3, 0]], [[4, 0]]],
        membership_ref={"model_id":"mix", "model_revision":1, "membership_version":"1.0.0"},
        measurement_requirements={"required_premise_variables": ["z1","z2"],"requires_full_state":True,
                                  "allowed_ts_kinds":["ts_partially_observed"]}, feedback_sign="negative",
    )
    obs = DynamicController(
        [[-2, 4], [0, 0]], [[2, 2], [0, 0]], [[1, 0], [0, 1]], [[0, 0], [0, 0]],
        ports={"inputs": [{"name":"y","role":"y","size":1},{"name":"u","role":"u_ff","size":1}],
               "outputs":[{"name":"x_hat","role":"aux","size":2}]},
        interconnection_scheme="observer_based", feedback_sign="negative",
        provenance={"ts_observer":{"plant_ref":{"id":"mix","revision":1},
                                  "measured_premises":["z1"],"unmeasured_premises":["z2"],
                                  "measured_A_vertices":[[[0,2],[0,0]],[[0,6],[0,0]]],
                                  "measured_B_vertices":[[[2],[0]],[[2],[0]]],
                                  "measured_C_vertices":[[[1,0]],[[1,0]]],
                                  "L_i":[[[1],[0]],[[3],[0]]] }},
    )
    ctrl = NonlinearDynamicController(plant, pdc, obs)
    # x1 estimate 0.5, y=1.5 => measured gain 1.5 regardless of x2.
    # x2=0.5: weights [3,9,1,3]/16; A12=3.5, B1=2.5, K1=2.25.
    assert ctrl.evaluate([0.5,0.5],[1.5]) == {
        "u":[-1.125], "y_hat":[0.5], "state_update":[0.4375,0.], "update_kind":"derivative",
    }
    # x2=1.5: weights [9,3,3,1]/16; A12=2.5, B1=1.5, K1=1.75.
    assert ctrl.evaluate([0.5,1.5],[1.5]) == {
        "u":[-0.875], "y_hat":[0.5], "state_update":[3.9375,0.], "update_kind":"derivative",
    }


def test_rejects_swapped_vertex_identity_and_incompatible_coordinate_order():
    plant, pdc, obs = _fixture()
    raw = plant.to_dict()
    functions = raw["membership_spec"]["functions"]
    functions[0]["vertex_id"], functions[1]["vertex_id"] = "v1", "v0"
    with pytest.raises(HypothesisViolatedError, match="identidade"):
        NonlinearDynamicController(TSStateSpace.from_dict(raw), pdc, obs)
    p = pdc.with_revision(state_coordinates=["other"])
    o = obs.with_revision(state_names=["other_hat"])
    with pytest.raises(HypothesisViolatedError, match="nomes"):
        NonlinearDynamicController(plant, p, o)
