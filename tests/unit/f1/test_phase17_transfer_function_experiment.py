"""Native SISO TF sources enter the RPC and archive without losing their identity."""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from control_lab.core import ExperimentDefinition, StateSpace, TransferFunction, dispatch, restore_model
from control_lab.core.tensors import compute_canonical_sha256
from control_lab.diagnostics import ValidationError
from control_lab.io.ctrlab import export_ctrlab_bytes, load_ctrlab_objects


def _req(op, payload, *, project="project", store=None):
    return dispatch({
        "api_version": "1.0", "request_id": f"test-{op}", "project_id": project,
        "project_revision": 1, "operation": op, "payload": payload, "options": {},
        "timeout_policy": {"hard_timeout_ms": 10000},
    }, store=store)


def _ref(dto):
    return {k: dto[k] for k in ("kind", "id", "revision")}


def _controls(dt, gains=((2.0, 0.0), (2.0, 2.0))):
    ctrls = []
    for kp, ki in gains:
        out = _req("statespace.build_experiment_pi", {"kp": kp, "ki": ki, "dt": dt})
        assert out["status"] == "success", out
        ctrls.append(out["result"]["controller"])
    return ctrls


def _config(plant, ctrls, *, dt=0.1, continuous=True):
    return {
        "kind": "ExperimentDefinition", "id": "comparison", "revision": 1, "schema_version": "1.0.0",
        "time_domain": "continuous" if continuous else "discrete", "dt": dt, "n_steps": 4,
        "plant_ref": _ref(plant), "controller_refs": [_ref(c) for c in ctrls],
        "scenarios": [{
            "id": "nominal", "x0": [],
            "reference": {"initial": 0.0, "final": 1.0, "index": 0},
        }],
        "units": {"output": "", "input": ""}, "metrics_version": "1.0.0",
    }


def _run(config, plants, ctrls):
    return _req("statespace.run_experiment", {
        "experiment": config, "plants": plants, "controllers": ctrls,
    })


def _schema(dto, model):
    schemas = [json.loads((Path("contracts/schemas") / path).read_text()) for path in (
        "experiment_definition.schema.json", "experiment_result.schema.json",
    )]
    registry = Registry().with_resources((x["$id"], Resource.from_contents(x)) for x in schemas)
    schema = next(d for d in schemas if d["$id"].endswith(f"/{model}.schema.json"))
    return Draft202012Validator(schema, registry=registry).is_valid(dto)


def test_continuous_tf_rpc_uses_original_revision_and_p_and_pi_oracles():
    plant = TransferFunction(
        [1.0], [1.0, 1.0], id="first-order", revision=7,
        input_names=["cmd físico"], output_names=["saída medida"],
        units={"inputs": ["V"], "outputs": ["m"]},
    ).to_dict()
    ctrls = _controls(None)
    assert ctrls[0]["dt"] is None and ctrls[0]["Ac"]["shape"] == [0, 0]
    assert ctrls[1]["dt"] is None
    assert [
        ctrls[1][name]["data"] for name in ("Ac", "Bc", "Cc", "Dc")
    ] == [[0.0], [1.0], [2.0], [2.0]]
    assert ctrls[1]["provenance"]["integrator"] == "continuous"
    config = _config(plant, ctrls)
    config["units"] = {"input": "V", "output": "m"}
    assert _schema(config, "experiment_definition")
    old_digest = compute_canonical_sha256(plant)
    out = _run(config, [plant], ctrls)
    assert out["status"] == "success", out
    result = out["result"]["result"]
    assert result["engine_version"].endswith("/ experiment 1.2.0")
    assert _schema(result, "experiment_result")
    assert compute_canonical_sha256(plant) == old_digest
    assert config == out["result"]["experiment"]
    a, b = result["cells"]
    t = [k / 10 for k in range(5)]
    assert a["plant_ref"] == b["plant_ref"] == _ref(plant)
    assert a["series"]["y"] == pytest.approx(
        [2 / 3 * (1 - math.exp(-3 * tk)) for tk in t], rel=0, abs=1e-12,
    )
    assert b["series"]["y"] == pytest.approx(
        [1 - math.exp(-2 * tk) for tk in t], rel=0, abs=1e-12,
    )
    mismatched_units = copy.deepcopy(config)
    mismatched_units["units"]["output"] = "saída medida"  # names are not units
    bad = _run(mismatched_units, [plant], ctrls)
    assert bad["status"] == "warning"
    assert all(c["diagnostics"][0]["code"] == "HYPOTHESIS_VIOLATED"
               for c in bad["result"]["result"]["cells"])


@pytest.mark.parametrize(("order", "num"), [("ascending", [0, 0, 1]), ("descending", [1, 0, 0])])
def test_discrete_tf_encodes_exact_delay_in_inverse_power(order, num):
    plant = TransferFunction(
        num, [1], dt=0.1, variable="z^-1", poly_order=order, id="two-unit-delays", revision=2,
    ).to_dict()
    ctrls = _controls(0.1, ((0.25, 0.0), (0.5, 0.0)))
    cfg = _config(plant, ctrls, continuous=False)
    result = _run(cfg, [plant], ctrls)
    assert result["status"] == "success", result
    c0, c1 = result["result"]["result"]["cells"]
    # y[k] = u[k-2]; right-limit step starts at sample 0.
    assert c0["series"]["y"] == pytest.approx([0, 0, 0.25, 0.25, 0.1875])
    assert c1["series"]["y"] == pytest.approx([0, 0, 0.5, 0.5, 0.25])


def test_strictly_proper_companion_preserves_tiny_nonzero_leading_numerator():
    tf = TransferFunction([1e-16, 1], [1, 0, 0], dt=0.1).to_dict()
    ctrls = _controls(0.1)
    out = _run(_config(tf, ctrls, continuous=False), [tf], ctrls)
    c0 = out["result"]["result"]["cells"][0]
    # G(z)=1e-16 z^-1 + z^-2. A numerical threshold on top coefficient gives 0 here.
    assert c0["series"]["y"][1] == pytest.approx(2e-16, rel=0, abs=1e-30)


def test_archive_pins_tf_coefficients_kind_and_revision_across_replay():
    plant = TransferFunction([1], [1, 1], id="plant", revision=7).to_dict()
    newer = TransferFunction([3], [1, 1], id="plant", revision=8).to_dict()
    ctrls = _controls(None)
    cfg = _config(plant, ctrls)
    first = _run(cfg, [plant], ctrls)
    assert first["status"] == "success", first
    old = first["result"]["result"]
    archive = export_ctrlab_bytes(
        project_id="project", project_revision=1, models=[restore_model(x) for x in (plant, newer)],
        controllers=[restore_model(x) for x in ctrls],
        experiments=[restore_model(x) for x in (cfg, old)],
    )
    loaded = load_ctrlab_objects(archive)
    assert [compute_canonical_sha256(x.to_dict()) for x in loaded["models"]] == [
        compute_canonical_sha256(x) for x in (plant, newer)
    ]
    assert [obj.to_dict() for obj in loaded["experiments"]] == [cfg, old]
    store = {
        ("project", x["kind"], x["id"], x["revision"]): x for x in (plant, newer, *ctrls)
    }
    second = _req("statespace.run_experiment", {"experiment": cfg}, store=store)
    assert second["status"] == "success", second
    assert second["result"]["result"]["id"] != old["id"]
    assert second["result"]["result"]["cells"] == old["cells"]

    with pytest.raises(ValidationError, match="Dependência exata"):
        export_ctrlab_bytes(
            project_id="project", project_revision=1, models=[restore_model(newer)],
            controllers=[restore_model(x) for x in ctrls], experiments=[restore_model(cfg)],
        )


def test_scenario_override_may_use_original_states_of_another_realization():
    tf = TransferFunction([1], [1, 1], id="plant", revision=7).to_dict()
    # The same ID/revision but different kind does not shadow the original TF.
    ss = StateSpace([[-1]], [[1]], [[1]], [[0]], id="plant", revision=7).to_dict()
    ctrls = _controls(None)
    cfg = _config(tf, ctrls)
    scenario = cfg["scenarios"][0]
    cfg["scenarios"].append({**scenario, "id": "alternate", "plant_ref": _ref(ss), "x0": [0.8]})
    assert _schema(cfg, "experiment_definition")
    out = _run(cfg, [tf, ss], ctrls)
    assert out["status"] == "success", out
    pairs = out["result"]["result"]["cells"][:2]
    assert [(p["plant_ref"]["kind"], p["series"]["y"][0]) for p in pairs] == [
        ("TransferFunction", 0), ("StateSpace", 0.8)
    ]


@pytest.mark.parametrize("x0", [[0], [1], [0, 0]])
def test_transfer_functions_accept_only_explicit_rest_sentinel(x0):
    tf = TransferFunction([1], [1, 1]).to_dict()
    cfg = _config(tf, _controls(None))
    cfg["scenarios"][0]["x0"] = x0
    assert not _schema(cfg, "experiment_definition")
    with pytest.raises(ValidationError, match="repouso inicial"):
        ExperimentDefinition.from_dict(cfg)


@pytest.mark.parametrize(("plant", "code"), [
    (TransferFunction([1, 1], [1, 2]), "HYPOTHESIS_VIOLATED"),
    (TransferFunction([1], [1, 2], provenance={"transport_delay": 0.1}), "UNSUPPORTED_MODEL"),
    (TransferFunction([[[1], [2]]], [[[1, 2], [1, 4]]]), "DIMENSION_MISMATCH"),
])
def test_invalid_transfer_function_profiles_fail_without_synthetic_series(plant, code):
    dto = plant.to_dict()
    ctrls = _controls(None)
    cfg = _config(dto, ctrls)
    out = _run(cfg, [dto], ctrls)
    assert out["status"] == "warning", out
    for cell in out["result"]["result"]["cells"]:
        assert cell["status"] == "failure" and cell["series"] is None
        assert cell["diagnostics"][0]["code"] == code
    declared = _run(cfg, [{**dto, "transport_delay": 0.1}], ctrls)
    assert declared["status"] == "failure"
    assert declared["error"]["code"] == "UNSUPPORTED_MODEL"
