"""Adaptive budget mode, legacy archives and bounded RPC progress history."""

import pytest

from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.core.rpc_optimal_control import _BoundedHistory, _identity
from control_lab.diagnostics import ValidationError
from control_lab.io.optimal_control import (
    export_optimal_control_ctrlab,
    load_optimal_control_ctrlab,
    validate_optimal_control_record,
)
from tests.unit.f1.test_optimal_control_contract import problem


def adaptive(**changes):
    raw = problem(**changes)
    raw["grid"]["kind"] = "adaptive"
    return raw


def test_explicit_budget_mode_roundtrips_without_changing_legacy_identity():
    implicit = OptimalControlProblem.from_dict(adaptive())
    explicit = OptimalControlProblem.from_dict(adaptive(options={"max_refinements": 2}))
    assert _identity(implicit) == _identity(explicit)
    uncapped = OptimalControlProblem.from_dict(adaptive(options={"max_refinements": None}))
    assert implicit.max_refinements == 2 and uncapped.max_refinements is None
    assert _identity(uncapped)[1] != _identity(implicit)[1]
    source = {"version": "1.0", "problem": uncapped.to_dict()}
    reopened = load_optimal_control_ctrlab(export_optimal_control_ctrlab(source))
    assert reopened["problem"]["options"]["max_refinements"] is None
    assert _identity(OptimalControlProblem.from_dict(reopened["problem"])) == _identity(uncapped)


@pytest.mark.parametrize("limit", [0, 2, 9, 2**53 - 1])
def test_explicit_caps_are_preserved(limit):
    assert (
        OptimalControlProblem.from_dict(
            adaptive(options={"max_refinements": limit})
        ).max_refinements
        == limit
    )


@pytest.mark.parametrize("limit", [-1, 1.0, True, 2**53, "9"])
def test_rejects_noncanonical_caps(limit):
    with pytest.raises(ValidationError):
        OptimalControlProblem.from_dict(adaptive(options={"max_refinements": limit}))


def test_null_not_admitted_on_uniform_route():
    with pytest.raises(ValidationError):
        OptimalControlProblem.from_dict(problem(options={"max_refinements": None}))


@pytest.mark.parametrize("mode", [None, 2**53 - 1])
def test_iteration_guard_is_bounded_by_strict_node_growth(mode):
    doc = {
        "version": "1.0",
        "problem": adaptive(options={"max_refinements": mode}),
        "result": {
            "nodes": 26,
            "actions": 2,
            "status": "partial",
            "stop_reason": "resource_limit",
            "residual": 0.01,
            "iterations": 1000,
        },
    }
    # 17 initial nodes + at most 9 growth levels, 100 policy iterations per level.
    assert validate_optimal_control_record(doc)["result"]["iterations"] == 1000
    doc["result"]["iterations"] = 1001
    with pytest.raises(ValidationError):
        validate_optimal_control_record(doc)


def test_streaming_history_tracks_true_level_beyond_256_and_keeps_last_row():
    rows = _BoundedHistory(boundaries=True)
    for level in range(1200):
        for iteration in range(3):
            rows.append({"level": level, "iteration": iteration})
    sampled = rows.rows()
    assert rows.total == 3600 and len(sampled) <= 512 and len(rows._tail) <= 512
    assert sampled[0] == {"level": 0, "iteration": 0}
    assert sampled[-1] == rows.last == {"level": 1199, "iteration": 2}
    assert sampled == sorted(sampled, key=lambda x: (x["level"], x["iteration"]))
