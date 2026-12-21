"""F9 contract witnesses for bounded integers and budget-only adaptive refinement."""

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from control_lab.io.optimal_control import (
    export_optimal_control_ctrlab,
    load_optimal_control_ctrlab,
)

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = json.loads(
    (ROOT / "contracts/schemas/optimal_control_record.schema.json").read_text(encoding="utf-8")
)
ABSENT = object()
MAX_SAFE = 2**53 - 1


def record(limit=ABSENT, kind="adaptive"):
    grid = {"points": [17], "action_points": [3]}
    if kind is not None:
        grid["kind"] = kind
    result = {
        "version": "1.0",
        "problem": {
            "states": [{"name": "x", "lower": -1, "upper": 1}],
            "actions": [{"name": "u", "lower": -1, "upper": 1}],
            "dynamics": ["u"],
            "target": {"lower": [0], "upper": [0]},
            "dt": 0.125,
            "grid": grid,
        },
        "requires_recalculation": True,
    }
    if limit is not ABSENT:
        result["problem"]["options"] = {"max_refinements": limit}
    return result


@pytest.mark.parametrize(
    ("kind", "limit", "valid"),
    [
        ("adaptive", None, True),
        ("adaptive", ABSENT, True),
        ("adaptive", 0, True),
        ("adaptive", 2, True),
        ("adaptive", 3, True),
        ("adaptive", 8, True),
        ("adaptive", 9, True),
        ("adaptive", MAX_SAFE, True),
        ("adaptive", MAX_SAFE + 1, False),
        ("adaptive", -1, False),
        ("adaptive", 9.5, False),
        ("adaptive", True, False),
        ("uniform", None, False),
        (None, None, False),
        ("uniform", 9, True),
    ],
)
def test_archive_schema_limit(kind, limit, valid):
    Draft202012Validator.check_schema(SCHEMA)
    assert Draft202012Validator(SCHEMA).is_valid(record(limit, kind)) == valid


@pytest.mark.parametrize("limit", [ABSENT, 0, 2, 3, 8, 9, None, MAX_SAFE])
def test_archive_roundtrip_preserves_refinement_cap(limit):
    reopened = load_optimal_control_ctrlab(export_optimal_control_ctrlab(record(limit)))
    assert reopened["problem"]["options"]["max_refinements"] == (2 if limit is ABSENT else limit)
    assert reopened["requires_recalculation"] is True
    Draft202012Validator(SCHEMA).validate(reopened)


def test_rpc_budget_stop_reuses_last_policy_and_rejects_cross_config_token(monkeypatch):
    from control_lab.optimization.optimal_control import adaptive, adaptive_tensor
    from tests.unit.f1.test_optimal_control_rpc import call, simulate, solve

    p = record(9)["problem"]
    p["states"][0]["lower"] = 0
    p["target"]["upper"] = [0.125]
    p["grid"].update(points=[5], action_points=[2], profile="mobile")
    p["options"]["adaptive_tolerance"] = 1e-6
    explicit = solve(p)["result"]
    assert explicit["adaptive_history"][-1]["level"] == 9
    assert explicit["nodes"] == 21
    manual_rollout = simulate(explicit, x=[0.75], horizon=1)["result"]

    # Deterministic estimator threshold only; no physical OOM is induced.
    ceiling = adaptive.GRID_LIMITS["mobile"]
    monkeypatch.setitem(adaptive.GRID_LIMITS, "mobile", (*ceiling[:3], 2_155_000))
    allocated = []
    cartesian = adaptive_tensor._cartesian

    def record_allocation(axes):
        out = cartesian(axes)
        allocated.append(len(out))
        return out

    monkeypatch.setattr(adaptive_tensor, "_cartesian", record_allocation)
    p["options"]["max_refinements"] = None
    reply = solve(p)
    result = reply["result"]
    assert result["adaptive_status"] == "resource_limit"
    assert result["adaptive_resource_reason"] == "adaptive_peak_memory"
    usage = result["adaptive_resource_usage"]
    assert (usage["nodes"], usage["actions"], usage["pairs"]) == (22, 2, 44)
    assert usage["estimated_peak_bytes"] > usage["memory_budget_bytes"] == 2_155_000
    assert result["status"] == "partial"
    assert result["adaptive_history"][-1]["sampled_defect"] > 1e-6
    assert max(allocated) == result["nodes"] == explicit["nodes"]
    assert result["policy_status"] == explicit["policy_status"] == "converged"
    assert result["adaptive_history"][-1]["level"] == 9
    assert result["config_hash"] != explicit["config_hash"]
    assert result["solution_token"] != explicit["solution_token"]
    wrong = call(
        "optimal_control.rollout",
        {
            "problem": result["problem"],
            "solution_token": explicit["solution_token"],
            "initial_state": [0.75],
            "horizon": 1,
        },
    )
    assert wrong["status"] == "failure"
    capped_rollout = simulate(result, x=[0.75], horizon=1)["result"]
    for key in ("times", "states", "actions", "stop_reason", "accumulated_cost"):
        assert capped_rollout[key] == manual_rollout[key]
