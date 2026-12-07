"""Phase 16 F1 integration through RPC and passive .ctrlab packaging."""

from __future__ import annotations

import copy
import hashlib
import json
import zipfile
from io import BytesIO
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from control_lab.core import Experiment, ExperimentDefinition, StateSpace, dispatch, restore_model
from control_lab.diagnostics import ControlLabError, ResourceLimitError, ValidationError
from control_lab.io.ctrlab import export_ctrlab_bytes, load_ctrlab_objects


def _request(operation, payload, *, project_id="examples", store=None):
    return dispatch({
        "api_version": "1.0", "request_id": f"test-{operation}", "project_id": project_id,
        "project_revision": 3, "operation": operation, "payload": payload, "options": {},
        "timeout_policy": {"hard_timeout_ms": 10000},
    }, store=store)


def _ref(dto):
    return {field: dto[field] for field in ("kind", "id", "revision")}


def _sources():
    controllers = []
    for gain in (0.25, 0.5):
        pi = _request("statespace.build_experiment_pi", {"kp": gain, "ki": 0, "dt": 0.1})
        assert pi["status"] == "success", pi
        assert pi["result"]["controller"]["Ac"]["shape"] == [0, 0]
        controllers.append(pi["result"]["controller"])
    plant = StateSpace([[0.5]], [[1]], [[1]], [[0]], dt=0.1, id="plant", revision=2).to_dict()
    config = {
        "kind": "ExperimentDefinition", "id": "ensaio", "revision": 3, "schema_version": "1.0.0",
        "dt": 0.1, "n_steps": 3, "plant_ref": _ref(plant),
        "controller_refs": [_ref(c) for c in controllers],
        "scenarios": [{
            "id": "nominal", "x0": [0],
            "reference": {"initial": 0, "final": 1, "index": 0},
            "requirements": [{"metric": "peak_u", "sense": "upper", "limit": 0.25, "tolerance": 0}],
        }],
        "units": {"output": "", "input": ""},
        "metrics_version": "1.0.0",
    }
    return config, plant, controllers


def _run(config, plant, controllers):
    return _request("statespace.run_experiment", {
        "experiment": config, "plants": [plant], "controllers": controllers,
    })


def _schema(dto, name):
    paths = Path("contracts/schemas")
    docs = [json.loads((paths / filename).read_text()) for filename in (
        "experiment_definition.schema.json", "experiment_result.schema.json",
    )]
    registry = Registry().with_resources((doc["$id"], Resource.from_contents(doc)) for doc in docs)
    target = next(doc for doc in docs if doc["$id"].endswith(f"/{name}.schema.json"))
    Draft202012Validator(target, registry=registry).validate(dto)


def test_phase16_experiment_rpc_replay_preserves_immutable_configuration_and_results():
    config, plant, controllers = _sources()
    original = copy.deepcopy(config)
    definition = ExperimentDefinition.from_dict(config)
    config["scenarios"][0]["x0"][0] = 999
    returned_copy = definition.to_dict()
    returned_copy["units"]["input"] = "changed"
    assert definition.to_dict() == original
    with pytest.raises(AttributeError):
        definition._revision = 5

    first = _run(definition.to_dict(), plant, controllers)
    second = _run(definition.to_dict(), plant, controllers)
    assert first["status"] == second["status"] == "success", (first, second)
    r1, r2 = first["result"]["result"], second["result"]["result"]
    assert r1["id"] != r2["id"]
    assert r2["definition_ref"] == _ref(original)
    assert r1["cells"] == r2["cells"]
    assert r1["cells"][0]["series"]["y"] == [0, 0.25, 0.3125, 0.328125]
    assert r1["cells"][1]["series"]["y"] == [0, 0.5, 0.5, 0.5]
    assert r1["cells"][0]["requirements"][0]["status"] == "met"
    assert r1["cells"][1]["requirements"][0]["status"] == "not_met"
    _schema(original, "experiment_definition")
    _schema(r1, "experiment_result")
    assert restore_model(r1).to_dict() == r1


def test_phase16_rejects_wrong_revision_and_cross_project_store():
    config, plant, controllers = _sources()
    wrong_revision = {**plant, "revision": plant["revision"] + 1}
    failed = _run(config, wrong_revision, controllers)
    assert failed["status"] == "failure" and failed["error"]["code"] == "VALIDATION_ERROR"
    assert _run(config, plant, [controllers[0], controllers[0]])["status"] == "failure"
    store = {("examples", a["id"], a["revision"]): a for a in [plant, *controllers]}
    assert _request("statespace.run_experiment", {"experiment": config}, store=store)["status"] == "success"
    rejected = _request("statespace.run_experiment", {"experiment": config}, project_id="other", store=store)
    assert rejected["status"] == "failure"
    # An unrelated globally named object does not stand in for a project-scoped revision.
    assert _request("statespace.run_experiment", {"experiment": config}, store={
        (plant["id"], plant["revision"]): plant,
    })["status"] == "failure"


def test_phase16_partial_failure_keeps_cell_identity_without_fake_data():
    config, plant, controllers = _sources()
    controllers[1] = {**controllers[1], "dt": 0.2}
    run = _run(config, plant, controllers)
    assert run["status"] == "warning", run
    a, b = run["result"]["result"]["cells"]
    assert a["controller_ref"] == _ref(controllers[0]) and a["status"] == "success"
    assert b["controller_ref"] == _ref(controllers[1]) and b["status"] == "failure"
    assert b["series"] is None and b["metrics"] is None
    assert b["requirements"][0]["status"] == "no_result"
    _schema(run["result"]["result"], "experiment_result")


def _tamper_valid_hashes(raw, path, transform):
    """Rewrite data and its hash to exercise semantic rather than hash validation."""
    with zipfile.ZipFile(BytesIO(raw)) as z:
        members = {name: z.read(name) for name in z.namelist()}
    data = json.loads(members[path])
    transform(data["items"])
    changed = json.dumps(data).encode()
    manifest = json.loads(members["manifest.json"])
    manifest["hashes"][path] = hashlib.sha256(changed).hexdigest()
    members[path] = changed
    members["manifest.json"] = json.dumps(manifest).encode()
    result = BytesIO()
    with zipfile.ZipFile(result, mode="w") as z:
        for name, blob in members.items():
            z.writestr(name, blob)
    return result.getvalue()


def test_phase16_archive_roundtrip_legacy_coexists_and_invalid_refs_fail_closed():
    config, plant, controllers = _sources()
    out = _run(config, plant, controllers)
    assert out["status"] == "success", out
    result = out["result"]["result"]
    legacy = Experiment(method="historical", id="legacy")
    archive = export_ctrlab_bytes(
        project_id="examples", project_revision=3,
        models=[restore_model(plant)], controllers=[restore_model(c) for c in controllers],
        experiments=[legacy, restore_model(config), restore_model(result)],
    )
    loaded = load_ctrlab_objects(archive)
    prior_archive = [x.to_dict() for x in loaded["experiments"]]
    assert prior_archive == [legacy.to_dict(), config, result]
    with pytest.raises(ValidationError, match="Dependência exata"):
        load_ctrlab_objects(_tamper_valid_hashes(
            archive, "models.json", lambda items: items[0].update(revision=999),
        ))
    assert [x.to_dict() for x in loaded["experiments"]] == prior_archive
    with pytest.raises(ValidationError, match="Definição exata"):
        export_ctrlab_bytes(
            project_id="examples", project_revision=3,
            models=[restore_model(plant)], controllers=[restore_model(c) for c in controllers],
            experiments=[restore_model(result)],
        )


def test_phase16_definition_rejects_bad_fields_and_limits():
    config, _, _ = _sources()
    with pytest.raises(ValidationError, match="campos"):
        ExperimentDefinition.from_dict({**config, "python": "not executable"})
    with pytest.raises(ValidationError):
        ExperimentDefinition.from_dict({**config, "dt": float("inf")})
    with pytest.raises(ValidationError):
        ExperimentDefinition.from_dict({**config, "revision": 2**53})
    bad = copy.deepcopy(config)
    bad["scenarios"][0]["x0"] = [0] * 129
    with pytest.raises(ResourceLimitError):
        ExperimentDefinition.from_dict(bad)


@pytest.mark.parametrize(("change", "error"), [
    (lambda cell: cell["series"]["r"].__setitem__(0, 2), "Sinal arquivado r"),
    (lambda cell: cell["series"]["d"].__setitem__(0, 1), "Sinal arquivado d"),
    (lambda cell: cell["series"]["u"].__setitem__(0, 99), "Atuação arquivada"),
    (lambda cell: cell["requirements"][0].update(value=0, status="met"), "Resultado do requisito"),
    (lambda cell: cell["requirements"][0].update(status="met"), "Resultado do requisito"),
])
def test_phase16_archive_rejects_semantically_inconsistent_stored_evidence(change, error):
    config, plant, controllers = _sources()
    result = _run(config, plant, controllers)["result"]["result"]
    archive = export_ctrlab_bytes(
        project_id="examples", project_revision=3,
        models=[restore_model(plant)], controllers=[restore_model(c) for c in controllers],
        experiments=[restore_model(config), restore_model(result)],
    )
    bad = _tamper_valid_hashes(
        archive, "experiments.json", lambda records: change(records[1]["cells"][1]),
    )
    with pytest.raises(ValidationError, match=error):
        load_ctrlab_objects(bad)


@pytest.mark.parametrize(("member", "edit", "message"), [
    ("models.json", lambda src: src.update(dt=0.2), "período"),
    ("models.json", lambda src: src["matrices"]["D"]["data"].__setitem__(0, 0.25), "estritamente própria"),
    ("models.json", lambda src: src["units"].update(outputs=["volts"]), "Unidade declarada"),
    ("controllers.json", lambda src: src.update(feedback_sign="positive"), "negativa"),
    ("experiments.json", lambda src: src["scenarios"][0].update(x0=[0, 0]), "x0|Condição inicial"),
])
def test_phase16_archive_rejects_incompatible_bindings_even_when_hash_and_ref_match(member, edit, message):
    config, plant, controllers = _sources()
    archive = export_ctrlab_bytes(
        project_id="examples", project_revision=3,
        models=[restore_model(plant)], controllers=[restore_model(c) for c in controllers],
        experiments=[restore_model(config)],
    )
    with pytest.raises(ControlLabError, match=message):
        load_ctrlab_objects(_tamper_valid_hashes(archive, member, lambda objects: edit(objects[0])))


def test_phase16_numerical_partial_failure_can_be_archived_with_valid_bindings():
    config, plant, controllers = _sources()
    extreme = _request("statespace.build_experiment_pi", {"kp": 1e308, "ki": 0, "dt": 0.1})
    assert extreme["status"] == "success"
    controllers[1] = extreme["result"]["controller"]
    config["controller_refs"][1] = _ref(controllers[1])
    scientific = _run(config, plant, controllers)
    assert scientific["status"] == "warning", scientific
    result = scientific["result"]["result"]
    assert [c["status"] for c in result["cells"]] == ["success", "failure"]
    archive = export_ctrlab_bytes(
        project_id="examples", project_revision=3,
        models=[restore_model(plant)], controllers=[restore_model(c) for c in controllers],
        experiments=[restore_model(config), restore_model(result)],
    )
    assert load_ctrlab_objects(archive)["experiments"][1].to_dict() == result
