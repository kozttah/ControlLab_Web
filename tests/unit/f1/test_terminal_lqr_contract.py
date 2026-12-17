"""Point-target input contracts and passive archive migration."""

from copy import deepcopy

import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.diagnostics import ValidationError
from control_lab.io.meshless import export_meshless_ctrlab, load_meshless_ctrlab
from control_lab.io.optimal_control import (
    export_optimal_control_ctrlab,
    load_optimal_control_ctrlab,
)
from tests.unit.f1.test_meshless_contract import example
from tests.unit.f1.test_optimal_control_contract import problem


def test_nonnodal_point_archive_roundtrip_preserves_exact_reference():
    p = problem(target={"kind": "point_lqr", "point": [0.11]})
    parsed = OptimalControlProblem.from_dict(p)
    assert parsed.terminal_lqr is not None
    assert parsed.terminal_lqr.point == (0.11,)
    r = load_optimal_control_ctrlab(export_optimal_control_ctrlab({"version": "1.0", "problem": p}))
    assert r["problem"] == parsed.to_dict()
    assert r["requires_recalculation"]
    assert OptimalControlProblem.from_dict(problem()).to_dict()["target"] == {
        "lower": [0],
        "upper": [0],
    }


def test_meshless_preserves_point_and_reference_state_names():
    raw = example()
    raw["target"] = {
        "kind": "point_lqr",
        "point": [0.5] * 6,
        "constant_references": ["x5", "x3"],
        "use_local_lqr": False,
    }
    raw["test_battery"]["initial_states"][1][3] = 0.5
    raw["test_battery"]["initial_states"][1][5] = 0.5
    p = MeshlessProblem.from_dict(raw)
    assert p.terminal_lqr is not None
    assert p.terminal_lqr.constant_indices == (3, 5)
    assert not p.terminal_lqr.use_local_lqr
    imported = load_meshless_ctrlab(export_meshless_ctrlab({"problem": p.to_dict()}))
    assert imported["problem"]["target"]["constant_references"] == ["x3", "x5"]
    assert MeshlessProblem.from_dict(imported["problem"]).synthesis_hash == p.synthesis_hash
    enabled = deepcopy(raw)
    enabled["target"]["use_local_lqr"] = True
    switched = MeshlessProblem.from_dict(enabled)
    assert switched.synthesis_hash == p.synthesis_hash
    assert switched.battery_hash("frozen") != p.battery_hash("frozen")
    changed = deepcopy(raw)
    changed["target"]["point"][0] = 0.25
    assert MeshlessProblem.from_dict(changed).synthesis_hash != p.synthesis_hash
    changed["target"]["point"][3] = 0.25
    with pytest.raises(ValidationError):
        MeshlessProblem.from_dict(changed)


@pytest.mark.parametrize(
    "changes",
    [
        {"point": [1.1]},
        {"point": []},
        {"point": [True]},
        {"constant_references": ["other"]},
        {"constant_references": ["x"]},
        {"terminal_value": "quadratic"},
        {"use_local_lqr": 1},
        {"lower": [-0.1]},
    ],
)
def test_invalid_point_contract(changes):
    with pytest.raises(ValidationError):
        OptimalControlProblem.from_dict(
            problem(target={"kind": "point_lqr", "point": [0], **changes})
        )


def test_record_keeps_only_passive_point_evidence():
    setup = problem(target={"kind": "point_lqr", "point": [0.11]})
    evidence = {
        "x": [0.11],
        "u": [0],
        "active": [0],
        "a": [[1]],
        "b": [[0.125]],
        "p": [[1]],
        "k": [[0.8]],
        "rho": 0.1,
        "dynamics_residual": 0,
        "map_residual": 0,
        "riccati_residual": 0,
        "spectral_radius": 0.9,
        "verification": {"method": "sampled_numerical"},
    }
    outgoing = {"version": "1.0", "problem": setup, "target_lqr": evidence}
    restored = load_optimal_control_ctrlab(export_optimal_control_ctrlab(outgoing))
    assert restored["target_lqr"] == evidence
    assert restored["requires_recalculation"]
    assert "target_lqr" not in load_optimal_control_ctrlab(
        export_optimal_control_ctrlab(outgoing, config_only=True)
    )
    evidence["k"] = [[0.8, 1.2]]
    with pytest.raises(ValidationError):
        export_optimal_control_ctrlab(outgoing)
