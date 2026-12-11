"""F1 structural, semantic and passive archive checks for the stationary bench."""

import json
from pathlib import Path

import jsonschema
import numpy as np
import pytest

from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.diagnostics import ResourceLimitError, ValidationError
from control_lab.io import optimal_control as io
from control_lab.io.ctrlab import export_ctrlab_bytes, load_ctrlab_objects


def problem(**changes):
    return {
        "version": "1.0",
        "states": [{"name": "x", "lower": -1, "upper": 1, "unit": "m"}],
        "actions": [{"name": "u", "lower": -1, "upper": 1, "unit": "m/s"}],
        "dynamics": ["u"],
        "target": {"lower": [0], "upper": [0]},
        "cost": "",
        "dt": 0.125,
        "grid": {"kind": "uniform", "points": [17], "action_points": [2], "profile": "mobile"},
        "model_revision": 3,
        **changes,
    }


def record():
    return {
        "version": "1.0",
        "problem": problem(),
        "observation": {"initial_state": [0.5], "horizon": 0.25, "step": 0.125},
        "result": {
            "status": "converged",
            "stop_reason": "policy_stable",
            "nodes": 17,
            "actions": 2,
            "iterations": 2,
            "residual": 1e-10,
            "values": [abs(i / 8) / (1 + abs(i / 8)) for i in range(-8, 9)],
            "policy": [1] * 8 + [-1] + [0] * 8,
        },
    }


def test_point_target_stationary_default_cost_and_canonicalization():
    p = OptimalControlProblem.from_dict(problem(dynamics=["0,5*u"]))
    assert p.contains_target([0.0]) and not p.contains_target([0.01])
    np.testing.assert_array_equal(p.dynamics_at([0.5], [1]), [0.5])
    assert p.cost_at([0.5], [1]) == 1
    assert p.cost_assurance == "time_minimum"
    assert p.to_dict()["dynamics"] == ["0.5*u"]
    assert p.to_dict()["model_revision"] == 3
    assert OptimalControlProblem.from_dict(p.to_dict()).to_dict() == p.to_dict()
    assert p.grid_budget()["pairs"] == 34
    assert p.grid_budget()["stencil_width"] == 2


def test_structured_cost_and_declarations_are_not_assumed_certified_for_free_cost():
    p = OptimalControlProblem.from_dict(
        problem(cost={"constant": 2, "state_weights": [3], "action_matrix": [[4]]})
    )
    assert p.cost_at([0.5], [1]) == 6.75
    assert p.cost_assurance == "structured_positive_convex"
    p = OptimalControlProblem.from_dict(problem(cost="x*x"))
    assert p.cost_at([0], [0]) == 0
    assert p.cost_at([0.25], [1]) == 0.0625
    assert p.cost_assurance == "user_declared_not_certified"


@pytest.mark.parametrize(
    "change, field",
    [
        ({"version": "2.0"}, "version"),
        ({"horizon": 30}, "problem"),
        ({"dt": True}, "dt"),
        ({"dt": float("inf")}, "dt"),
        ({"dynamics": ["x", "u"]}, "dynamics"),
        ({"dynamics": ["t+u"]}, "dynamics[0]"),
        ({"dynamics": ["open(1)"]}, "dynamics[0]"),
        ({"dynamics": ["sqrt(x)"]}, "dynamics[0]"),
        ({"actions": [{"name": "x", "lower": -1, "upper": 1}]}, "states/actions"),
        ({"states": [{"name": "pi", "lower": -1, "upper": 1}]}, "states[0].name"),
        ({"states": [{"name": "x", "lower": 2, "upper": 1}]}, "states[0]"),
        ({"target": {"lower": [0], "upper": [2]}}, "target"),
        ({"target": {"lower": [0.01], "upper": [0.02]}}, "target[0]"),
        ({"grid": {"kind": "invalid", "points": [17], "action_points": [2]}}, "grid.kind"),
        ({"cost": "-1"}, "cost"),
        ({"cost": "2-u*u"}, "cost"),
        ({"cost": {"constant": 1, "state_weights": [0], "action_matrix": [[-1]]}}, "cost"),
    ],
)
def test_rejects_invalid_field_with_typed_diagnostic(change, field):
    with pytest.raises(ValidationError) as e:
        OptimalControlProblem.from_dict(problem(**change))
    assert e.value.parameters["field"] == field


def test_cost_guards_at_states_not_seen_in_preview_samples():
    p = OptimalControlProblem.from_dict(problem(cost="0.1-exp(-100*(x-0.25)^2)"))
    with pytest.raises(ValidationError) as e:
        p.cost_at([0.25], [0])
    assert e.value.parameters["field"] == "cost"


def test_budget_rejects_before_building_axes(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Grid axes must not be allocated.")

    monkeypatch.setattr(np, "linspace", forbidden)
    with pytest.raises(ResourceLimitError) as e:
        OptimalControlProblem.from_dict(
            problem(
                states=[{"name": f"x{i}", "lower": -1, "upper": 1} for i in range(5)],
                dynamics=["u"] * 5,
                target={"lower": [0] * 5, "upper": [0] * 5},
                grid={
                    "kind": "uniform",
                    "points": [101] * 5,
                    "action_points": [2],
                    "profile": "mobile",
                },
            )
        )
    assert e.value.parameters["field"] == "grid"
    assert e.value.parameters["nodes"] == 101**5


def test_portable_record_schema_and_deterministic_legacy_archive():
    source = record()
    data = io.export_optimal_control_ctrlab(
        source, {"project_id": "test", "exports": {"legacy.txt": "keep"}}
    )
    assert data == io.export_optimal_control_ctrlab(
        source, {"project_id": "test", "exports": {"legacy.txt": "keep"}}
    )
    restored = io.load_optimal_control_ctrlab(data)
    assert restored == io.validate_optimal_control_record(source)
    assert restored["requires_recalculation"] is True
    assert "horizon" not in restored["problem"]
    assert restored["observation"]["horizon"] == 0.25
    legacy_load = load_ctrlab_objects(data)
    assert legacy_load["manifest"]["project_id"] == "test"
    assert legacy_load["artifacts"]["exports/legacy.txt"]["content"] == "keep"
    schema = (
        Path(__file__).resolve().parents[3] / "contracts/schemas/optimal_control_record.schema.json"
    )
    jsonschema.Draft202012Validator(json.loads(schema.read_text())).validate(restored)


def test_project_limit_and_config_only_do_not_silently_truncate(monkeypatch):
    source = record()
    monkeypatch.setattr(
        io,
        "MAX_RECORD_BYTES",
        len(json.dumps(io.validate_optimal_control_record(source, config_only=True)).encode()),
    )
    with pytest.raises(ResourceLimitError):
        io.export_optimal_control_ctrlab(source)
    restored = io.load_optimal_control_ctrlab(
        io.export_optimal_control_ctrlab(source, config_only=True)
    )
    assert restored["requires_recalculation"] is True
    assert "result" not in restored and restored["observation"]["step"] == 0.125


def test_partial_and_invalid_policies_are_not_treated_as_reusable():
    source = record()
    source["result"]["status"] = "partial"
    source["requires_recalculation"] = False
    assert io.validate_optimal_control_record(source)["requires_recalculation"] is True
    source["result"]["policy"][0] = 99
    with pytest.raises(ValidationError) as e:
        io.validate_optimal_control_record(source)
    assert e.value.parameters["field"] == "result.policy[0]"


def test_passive_archive_does_not_accept_legacy_member_as_executable():
    raw = export_ctrlab_bytes(
        {"exports": {"optimal_control.json": '{"problem":{"dynamics":["open(1)"]}}'}}
    )
    with pytest.raises(ValidationError):
        io.load_optimal_control_ctrlab(raw)


def test_aligned_decimal_point_target_and_single_control_action_are_canonical():
    p = OptimalControlProblem.from_dict(
        problem(
            target={"lower": [0.3], "upper": [0.3]},
            grid={"points": [21], "action_points": [1]},
        )
    )
    assert p.state_axes()[0][13] == 0.3
    assert p.contains_target([p.state_axes()[0][13]])
    np.testing.assert_array_equal(p.action_axes()[0], [0.0])
    assert p.grid_budget()["actions"] == 1


def test_affine_in_actions_is_only_a_structural_claim():
    assert OptimalControlProblem.from_dict(
        problem(dynamics=["sin(x)*u+x^2"])
    ).dynamics_is_affine_in_actions
    assert not OptimalControlProblem.from_dict(
        problem(dynamics=["sin(u)*x"])
    ).dynamics_is_affine_in_actions


@pytest.mark.parametrize("dimension", [1, 2, 3, 4, 5])
def test_adaptive_dimension_contract_and_round_trip(dimension):
    data = {
        "states": [{"name": f"x{i}", "lower": -1, "upper": 1} for i in range(dimension)],
        "actions": [{"name": "u", "lower": -1, "upper": 1}],
        "dynamics": ["u"] + ["0"] * (dimension - 1),
        "target": {"lower": [0] * dimension, "upper": [0] * dimension},
        "dt": 0.125,
        "grid": {"kind": "adaptive", "points": [3] * dimension, "action_points": [2]},
    }
    if dimension > 3:
        with pytest.raises(ValidationError) as exc:
            OptimalControlProblem.from_dict(data)
        assert exc.value.parameters["field"] == "grid.kind"
        return
    p = OptimalControlProblem.from_dict(data)
    assert p.grid_kind == "adaptive"
