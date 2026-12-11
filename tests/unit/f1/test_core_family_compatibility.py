"""Compatibility of the canonical façades and previously published projects."""

from pathlib import Path

import pytest

from control_lab import core
from control_lab.core import models, rpc
from control_lab.io import export_ctrlab_bytes, load_ctrlab_objects

ASSETS = Path(__file__).resolve().parents[3] / "docs/manual/assets"


@pytest.mark.parametrize(
    ("filename", "expected_kinds"),
    [
        ("anfis_multi_saida.ctrlab", {"Dataset", "FuzzySystem"}),
        ("identificacao_arx_subespacos.ctrlab", {"Dataset"}),
        ("mimo_hinf_2x2.ctrlab", {"StateSpace"}),
        (
            "pendulo_pdc_setor.ctrlab",
            {"StateSpace", "ts_measured", "StateFeedbackController", "Experiment"},
        ),
    ],
)
def test_archived_project_preserves_typed_models_and_serialization(filename, expected_kinds):
    original = load_ctrlab_objects(ASSETS / filename)
    fields = ("models", "controllers", "experiments")
    objects = [obj for field in fields for obj in original[field]]
    assert {obj.kind for obj in objects} == expected_kinds
    for obj in objects:
        payload = obj.to_dict()
        assert type(obj) is getattr(core, type(obj).__name__)
        restored = core.restore_model(obj.to_json())
        assert type(restored) is type(obj)
        assert restored.to_dict() == payload
        with pytest.raises(AttributeError, match="imutável"):
            setattr(restored, "revision", obj.revision + 1)

    manifest = original["manifest"]
    repackaged = export_ctrlab_bytes(
        project_id=manifest["project_id"],
        project_revision=manifest["project_revision"],
        **{field: original[field] for field in fields},
        datasets={k: v["content"] for k, v in original["datasets"].items()},
    )
    after = load_ctrlab_objects(repackaged)
    for field in fields:
        assert [obj.to_json() for obj in after[field]] == [obj.to_json() for obj in original[field]]
    assert {k: v["sha256"] for k, v in original["datasets"].items()} == {
        k: v["sha256"] for k, v in after["datasets"].items()
    }


def test_canonical_facades_and_rpc_capabilities_share_public_contract():
    for name in (
        "Dataset",
        "Experiment",
        "FuzzySystem",
        "IdentifiedModel",
        "StateSpace",
        "TransferFunction",
        "TSStateSpace",
    ):
        assert getattr(core, name) is getattr(models, name)
    assert core.dispatch is rpc.dispatch_rpc is rpc.dispatch
    reply = core.dispatch(
        {
            "api_version": "1.0",
            "request_id": "typed-families",
            "project_id": "compatibility",
            "project_revision": 1,
            "operation": "core.capabilities",
            "payload": {},
            "options": {},
            "timeout_policy": {"hard_timeout_ms": 5000},
        }
    )
    assert reply["status"] == "success"
    assert set(reply["result"]["supported_operations"]) == rpc.SUPPORTED_OPERATIONS
    assert rpc.SUPPORTED_OPERATIONS == rpc._DISPATCH_TABLE.keys()
