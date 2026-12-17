"""Independent affine-shape and legacy archive references for meshless networks."""

import hashlib
import json
from copy import deepcopy
from pathlib import Path

import jsonschema
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.core.rpc_meshless import budget
from control_lab.diagnostics import ValidationError
from control_lab.io.meshless import (
    export_meshless_ctrlab,
    load_meshless_ctrlab,
    validate_meshless_record,
)

# Produced by native export on 786bd7f; actor is an analytically zero command
# in an asymmetric box. No expected values come from trained weights.
LEGACY = Path(__file__).resolve().parent / "fixtures" / "meshless_legacy_1p0.ctrlab"
LEGACY_SHA = "02098d4b154a995e3553a9d32e0f58a5456fbddfccf69367871be2cc272787bd"
LEGACY_CONFIG = "6955b5d463db8682249aec016c677157848520f0ce927da7d29009fd1a39721a"
SCHEMA = Path(__file__).resolve().parents[2] / "contracts/schemas/meshless_record.schema.json"


def _network(*dimensions):
    pairs = list(zip(dimensions[:-1], dimensions[1:], strict=True))
    return {
        "weights": [[[0.0] * b for _ in range(a)] for a, b in pairs],
        "biases": [[0.0] * b for _, b in pairs],
    }


def test_native_legacy_project_keeps_policy_and_defaults():
    archive = LEGACY.read_bytes()
    assert hashlib.sha256(archive).hexdigest() == LEGACY_SHA
    record = load_meshless_ctrlab(archive)
    old = record["snapshot"]
    assert old["synthesis_hash"] == LEGACY_CONFIG
    assert [len(b) for b in old["actor"]["biases"]] == [32, 32, 1]
    assert "actor_hidden_layers" not in record["problem"]
    assert "critic_hidden_layers" not in record["problem"]
    record["problem"].update(actor_hidden_layers=[32, 32], critic_hidden_layers=[32, 32])
    equivalent = load_meshless_ctrlab(export_meshless_ctrlab(record))
    assert equivalent["snapshot"]["weights_hash"] == old["weights_hash"]
    assert equivalent["snapshot"]["synthesis_hash"] == LEGACY_CONFIG


def test_native_custom_shape_budget_and_snapshot_binding():
    record = load_meshless_ctrlab(LEGACY.read_bytes())
    record["problem"].update(actor_hidden_layers=[9], critic_hidden_layers=[11, 7, 5])
    assert validate_meshless_record(record)["snapshot"] is None
    problem = MeshlessProblem.from_dict(record["problem"])
    plan = budget(problem)
    assert plan["actor_parameters"] == 63 + 10
    assert plan["critic_parameters"] == 77 + 84 + 40 + 6
    record["snapshot"] = {
        "synthesis_hash": problem.synthesis_hash,
        "actor": _network(6, 9, 1),
        "critic": _network(6, 11, 7, 5, 1),
    }
    restored = load_meshless_ctrlab(export_meshless_ctrlab(record))
    jsonschema.validate(restored, json.loads(SCHEMA.read_text()))
    assert restored["problem"]["actor_hidden_layers"] == [9]
    assert restored["problem"]["critic_hidden_layers"] == [11, 7, 5]
    assert [len(b) for b in restored["snapshot"]["critic"]["biases"]] == [11, 7, 5, 1]
    altered = deepcopy(restored)
    altered["snapshot"]["critic"]["weights"][2][0].pop()
    with pytest.raises(ValidationError):
        validate_meshless_record(altered)


@pytest.mark.parametrize("widths", [[], [0], [129], [1, 1, 1, 1], [True], [1.5], "9"])
def test_invalid_dimensions_are_rejected(widths):
    record = load_meshless_ctrlab(LEGACY.read_bytes())
    record["problem"]["actor_hidden_layers"] = widths
    with pytest.raises(ValidationError):
        validate_meshless_record(record, config_only=True)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(record, json.loads(SCHEMA.read_text()))
