import json
from pathlib import Path

import jsonschema
import pytest

from control_lab.core.meshless import MeshlessProblem, QuadraticCost
from control_lab.diagnostics import ResourceLimitError, ValidationError
from control_lab.io.meshless import (
    export_meshless_ctrlab,
    load_meshless_ctrlab,
    validate_meshless_record,
)


def example(n=6):
    var = {"lower": -1.0, "upper": 1.0}
    return {
        "mode": "meshless",
        "states": [dict(var, name=f"x{i}") for i in range(n)],
        "actions": [{"name": "u", "lower": -0.5, "upper": 2.0}],
        "dynamics": ["u"] + ["0"] * (n - 1),
        "dt": 0.1,
        "target": {"lower": [-0.1] * n, "upper": [0.1] * n},
        "test_battery": {
            "initial_states": [[0.5] * n, [-0.5] * n],
            "arrival_timeout": 1.0,
            "post_contact_window": 1.0,
        },
    }


@pytest.mark.parametrize("n", [6, 12, 20])
def test_dimensions(n):
    p = MeshlessProblem.from_dict(example(n))
    assert not p.use_gauss_newton
    assert p.nominal_action == (0.75,)
    assert p.training.points == 3072
    assert p == MeshlessProblem.from_dict(p.to_dict())


@pytest.mark.parametrize("n", [5, 21])
def test_out_of_profile(n):
    with pytest.raises(ValidationError, match="6 a 20"):
        MeshlessProblem.from_dict(example(n))


@pytest.mark.parametrize(
    "fault", ["gn", "action", "window", "target_start", "training", "warmup", "scale", "dsl"]
)
def test_bad_input(fault):
    d = example()
    if fault == "gn":
        d["use_gauss_newton"] = 1
    elif fault == "action":
        d["nominal_action"] = [3.0]
    elif fault == "window":
        d["test_battery"]["post_contact_window"] = 0.0
    elif fault == "target_start":
        d["test_battery"]["initial_states"][0] = [0.0] * 6
    elif fault == "training":
        d["training"] = {"points": 200}
    elif fault == "warmup":
        d["training"] = {"updates": 4, "warmup": 5}
    elif fault == "scale":
        d["states"][0].update(lower=-1e308, upper=1e308)
    else:
        d["dynamics"][0] = "open(1)"
    with pytest.raises(ValidationError):
        MeshlessProblem.from_dict(d)


def test_matrix_and_budget():
    d = example()
    d["cost"] = {
        "constant": 0.02,
        "q": [[float(i == j) for j in range(6)] for i in range(6)],
        "r": [[4.0]],
        "state_reference": [0.0] * 6,
        "action_reference": [0.2],
    }
    assert isinstance(MeshlessProblem.from_dict(d).cost, QuadraticCost)
    d["cost"]["q"][0][0] = -1.0
    with pytest.raises(ValidationError):
        MeshlessProblem.from_dict(d)
    d["cost"] = None
    d["test_battery"]["arrival_timeout"] = 1e9
    with pytest.raises(ResourceLimitError):
        MeshlessProblem.from_dict(d)


def test_persistence_and_invalidation():
    p = MeshlessProblem.from_dict(example())
    network = {
        "weights": [[[0.0] * 32] * 6, [[0.0] * 32] * 32, [[0.0]] * 32],
        "biases": [[0.0] * 32, [0.0] * 32, [0.0]],
    }
    record = validate_meshless_record(
        {
            "problem": p.to_dict(),
            "snapshot": {"synthesis_hash": p.synthesis_hash, "actor": network, "critic": network},
        }
    )
    key = p.battery_hash(record["snapshot"]["weights_hash"])
    record["diagnostic"] = {
        "battery_hash": key,
        "status": "completed_without_issues",
        "runs": [{"reason": "observation_complete", "uninterrupted": True}] * 2,
    }
    schema = Path("contracts/schemas/meshless_record.schema.json")
    jsonschema.validate(record, json.loads(schema.read_text()))
    assert load_meshless_ctrlab(export_meshless_ctrlab(record)) == record
    record["diagnostic"]["runs"][0] = {"reason": "cancelled"}
    with pytest.raises(ValidationError):
        validate_meshless_record(record)
    record["problem"]["test_battery"]["post_contact_window"] = 2.0
    changed = validate_meshless_record(record)
    assert changed["snapshot"] and changed["diagnostic"] == {"status": "pending"}
    record["problem"]["use_gauss_newton"] = True
    assert validate_meshless_record(record)["snapshot"] is None


@pytest.mark.parametrize("field", ["actor_hidden_layers", "critic_hidden_layers"])
@pytest.mark.parametrize("raw", [None, [], [1, 2, 3, 4], [0], [129], [True], [8.0], ["8"], "8"])
def test_rejects_invalid_network_widths(field, raw):
    with pytest.raises(ValidationError) as failure:
        MeshlessProblem.from_dict({**example(), field: raw})
    assert failure.value.parameters["field"].startswith(field)


def test_default_architecture_preserves_native_archive_identity():
    archive = Path("docs/manual/assets/rede_termica_6d.ctrlab")
    native = load_meshless_ctrlab(archive.read_bytes())
    assert native["snapshot"] is None  # Official gallery example is configuration only.
    raw = native["problem"]
    legacy = MeshlessProblem.from_dict(raw)
    assert (
        legacy.synthesis_hash == "be7ff590b54a60e7d07309f45f7921a18b5773d80d14c718daa3127f1d68b17c"
    )
    explicit = MeshlessProblem.from_dict(
        {**raw, "actor_hidden_layers": [32, 32], "critic_hidden_layers": [32, 32]}
    )
    assert legacy == explicit
    assert legacy.synthesis_hash == explicit.synthesis_hash
    assert legacy.to_dict() == explicit.to_dict()
    assert explicit.battery_hash("legacy-weights") == legacy.battery_hash("legacy-weights")


def test_nondefault_architectures_have_independent_shapes_and_invalidate_weights():
    p = MeshlessProblem.from_dict(
        {**example(), "actor_hidden_layers": [8], "critic_hidden_layers": [2, 3, 4]}
    )
    actor = {
        "weights": [[[0.25] * 8] * 6, [[0.5]] * 8],
        "biases": [[0.1] * 8, [-0.3]],
    }
    critic = {
        "weights": [[[0.5] * 2] * 6, [[0.1] * 3] * 2, [[0.1] * 4] * 3, [[0.125]] * 4],
        "biases": [[0.0] * 2, [0.25] * 3, [0.25] * 4, [0.0]],
    }
    r = validate_meshless_record(
        {
            "problem": p.to_dict(),
            "snapshot": {"synthesis_hash": p.synthesis_hash, "actor": actor, "critic": critic},
        }
    )
    assert load_meshless_ctrlab(export_meshless_ctrlab(r)) == r
    r["problem"]["critic_hidden_layers"] = [
        2,
        4,
        3,
    ]  # Order matters even when widths are a permutation.
    assert validate_meshless_record(r)["snapshot"] is None
    r["snapshot"]["synthesis_hash"] = MeshlessProblem.from_dict(r["problem"]).synthesis_hash
    with pytest.raises(ValidationError):
        validate_meshless_record(r)  # Correct hash alone cannot admit incompatible matrices.
    assert load_meshless_ctrlab(export_meshless_ctrlab(r, config_only=True))["snapshot"] is None
