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
