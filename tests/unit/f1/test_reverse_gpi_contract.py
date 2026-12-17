"""Structural contract and legacy-compatible persistence for reverse GPI."""

import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import ValidationError
from control_lab.io.meshless import export_meshless_ctrlab, load_meshless_ctrlab
from tests.unit.f1.test_meshless_contract import example


def test_missing_method_legacy_identity():
    legacy = MeshlessProblem.from_dict(example())
    explicit = MeshlessProblem.from_dict({**example(), "training_method": "gpi"})
    assert legacy.synthesis_hash == explicit.synthesis_hash
    assert legacy.to_dict() == explicit.to_dict()
    assert "training_method" not in explicit.to_dict()
    assert legacy.training.updates == 64


def test_direct_defaults_and_roundtrip():
    payload = {**example(), "training_method": "direct_gpi"}
    direct = MeshlessProblem.from_dict(payload)
    assert direct.training_method == "direct_gpi"
    assert (direct.training.updates, direct.training.warmup, direct.training.block_size) == (
        40,
        0,
        1,
    )
    assert direct.synthesis_hash != MeshlessProblem.from_dict(example()).synthesis_hash
    reopened = load_meshless_ctrlab(export_meshless_ctrlab({"problem": payload}))
    assert MeshlessProblem.from_dict(reopened["problem"]) == direct
    assert (
        MeshlessProblem.from_dict({**payload, "training": {"block_size": 5}}).training.block_size
        == 5
    )


@pytest.mark.parametrize(
    "updates",
    [
        {"training_method": "direct"},
        {"training_method": None},
        {"use_gauss_newton": True},
        {"training": {"warmup": 1}},
        {"training": {"block_size": 2}},
    ],
)
def test_direct_rejects_incompatible_settings(updates):
    with pytest.raises(ValidationError):
        MeshlessProblem.from_dict({**example(), "training_method": "direct_gpi", **updates})


def test_direct_eight_actions_nominal_quadratic_and_enum_cap():
    raw = {**example(), "training_method": "direct_gpi"}
    raw["actions"] = [dict(name=f"u{i}", lower=-1, upper=2) for i in range(8)]
    raw["dynamics"][0] = "u7"
    raw["cost"] = {
        "constant": 1,
        "q": [[float(i == j) for j in range(6)] for i in range(6)],
        "r": [[float(i == j) for j in range(8)] for i in range(8)],
        "state_reference": [0] * 6,
        "action_reference": [0] * 8,
    }
    direct = MeshlessProblem.from_dict(raw)
    assert direct.nominal_action == (0.5,) * 8
    assert len(direct.cost.r) == len(direct.cost.action_reference) == 8
    with pytest.raises(ValidationError):
        MeshlessProblem.from_dict({**raw, "training_method": "gpi"})
    from control_lab.diagnostics import ResourceLimitError

    raw["test_battery"]["action_selection"] = "enumeration"
    with pytest.raises(ResourceLimitError):
        MeshlessProblem.from_dict(raw)
    raw["actions"].append(dict(name="u8", lower=-1, upper=2))
    with pytest.raises(ValidationError):
        MeshlessProblem.from_dict(raw)
