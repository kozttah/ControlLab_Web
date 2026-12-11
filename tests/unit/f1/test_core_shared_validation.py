"""Regression checks for shared validation behind established public boundaries."""

import io
import zipfile

import numpy as np
import pytest

from control_lab.core import StateFeedbackController, StateSpace, dispatch
from control_lab.diagnostics import ValidationError
from control_lab.io import import_pvm, load_ctrlab, load_ctrlab_objects, validate_ctrlab_manifest


def request(operation, payload, *, revision=1):
    return dict(
        api_version="1.0",
        request_id="f1-shared-validation",
        project_id="f1-compatibility",
        project_revision=revision,
        operation=operation,
        payload=payload,
        options={},
        timeout_policy={"hard_timeout_ms": 5000},
    )


def test_boolean_revision_is_not_an_integer_at_any_public_boundary():
    obj = StateSpace([[-1.0]], [[1.0]], [[1.0]], [[0.0]], revision=1)
    with pytest.raises(ValidationError, match="recebido True"):
        obj.evolve(revision=True)

    reply = dispatch(request("core.capabilities", {}, revision=True))
    assert reply["project_revision"] == 0
    assert reply["error"]["code"] == "VALIDATION_ERROR"

    manifest = {
        "format": "ctrlab",
        "schema_version": "1.0.0",
        "app_version": "1.0.0",
        "created_at": "2026-12-10T00:00:00Z",
        "project_id": "manifest-f1",
        "project_revision": True,
        "hashes": {},
        "capabilities": {"required_features": []},
    }
    with pytest.raises(ValidationError, match="manifest.project_revision.*True"):
        validate_ctrlab_manifest(manifest)
    manifest["project_revision"] = 1
    assert validate_ctrlab_manifest(manifest)["project_revision"] == 1


def test_invalid_document_byte_diagnostics_keep_the_originating_file_context():
    pvm = import_pvm(b"\xff{}")
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as writable:
        writable.writestr("manifest.json", b"\xff{}")
    project = load_ctrlab(archive.getvalue())
    for result, context in ((pvm, ".pvm"), (project, "manifest.json")):
        assert result.status == "failure"
        assert result.error.code == "VALIDATION_ERROR"
        assert result.error.parameters == {"context": context}
        assert f"Conteúdo {context} não é UTF-8 válido" in result.error.message
    with pytest.raises(ValidationError) as err:
        load_ctrlab_objects(archive.getvalue())
    assert err.value.parameters == {"context": "manifest.json"}


@pytest.mark.parametrize(
    "obj",
    [
        StateSpace([[-1.0]], [[1.0]], [[1.0]], [[0.0]], id="ss", revision=1),
        StateFeedbackController([[2.0]], feedback_sign="negative", id="k", revision=1),
    ],
)
def test_evolve_keeps_type_validation_and_with_revision_as_authority(obj):
    change = {"provenance": {"source": "shared-forwarding"}}
    implicit = obj.evolve(**change)
    explicit = obj.evolve(revision=6, **change)
    assert type(implicit) is type(explicit) is type(obj)
    assert obj.revision == 1 and implicit.revision == 2
    assert explicit.to_json() == obj.with_revision(6, **change).to_json()
    assert implicit.to_json() == obj.with_revision(None, **change).to_json()
    with pytest.raises(ValidationError, match="regressão"):
        obj.evolve(revision=0, **change)


def test_manual_observer_default_equals_explicit_uniform_premise_weights():
    payload = {
        "A_vertices": [[[-1.0]], [[-3.0]]],
        "B_vertices": [[[1.0]], [[1.0]]],
        "C_vertices": [[[1.0]], [[1.0]]],
        "observer_gains": [[[0.5]], [[1.5]]],
        "x0": [1.0],
        "x_hat0": [0.0],
        "t_span": [0.0, 0.4],
        "dt": 0.1,
        "u": [0.0],
    }
    op = "fuzzy.simulate_ts_unmeasured_observer"
    default = dispatch(request(op, payload))
    explicit = dispatch(request(op, {**payload, "premise_weights": [0.5, 0.5]}))
    assert default["status"] == explicit["status"] == "success"
    assert default["result"] == explicit["result"]
    # An independent scalar benchmark also catches a nonuniform default.
    times = default["result"]["t"]
    np.testing.assert_allclose(
        np.ravel(default["result"]["x"]), np.exp(-2 * np.asarray(times)), rtol=5e-4
    )
