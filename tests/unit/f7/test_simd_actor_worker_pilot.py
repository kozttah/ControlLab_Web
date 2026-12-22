"""Admission and RPC-stage regression, no browser or runtime timing claims."""

import copy

import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import ValidationError
from tests.performance import test_rust_cov_profiles as cov
from tests.unit.f7.simd_actor_worker_pilot import check_operation_counts, pilot_profile


@pytest.mark.parametrize("dimension,points", [(6, 3072), (12, 12288), (20, 12288)])
def test_wide_actor_admission(dimension, points):
    original = cov.profile_fixture(dimension, "harmonic_vi")
    invalid = copy.deepcopy(original)
    width = 32 if dimension == 6 else 64
    invalid["actor_hidden_layers"] = [width, width]
    with pytest.raises(ValidationError, match="Exija mais pontos"):
        MeshlessProblem.from_dict(invalid)
    invalid["training"]["points"] = points
    assert pilot_profile(dimension) == invalid


def test_three_rpc_stages_and_frozen_snapshot():
    p = pilot_profile(6)
    calls = []
    snapshot = {"critic": "sentinel"}
    weights = {"actor": "sentinel", "critic": "sentinel"}

    class H:
        def rpc(self, request):
            calls.append(request)
            payload = request["payload"]
            if payload.get("phase") == "critic":
                return {"result": {"critic_snapshot": snapshot}}
            if payload.get("phase") == "actor":
                assert payload["weights"] == snapshot
                return {"result": {"weights": weights}}
            assert request["operation"] == "optimal_control.meshless_diagnose"
            assert payload["weights"] == weights
            return {"result": {"diagnostic": {"runs": []}}}

    stages = cov.trial(H(), "python", p, "meshless_train", True)
    assert list(stages) == ["critic", "actor", "diagnose"]
    assert [r["operation"] for r in calls] == [
        "optimal_control.meshless_train",
        "optimal_control.meshless_train",
        "optimal_control.meshless_diagnose",
    ]
    assert [r["payload"].get("phase") for r in calls] == ["critic", "actor", None]
    assert all(r["payload"]["problem"] == p and r["payload"]["engine"] == "python" for r in calls)


def counters():
    return {
        "operation_counts": {"bridge_measured_us": 400, "rust_actor_mlp_forward_rows": 8},
        "stages": {
            "actor_refine": {
                "operation_counts": {"bridge_measured_us": 200, "rust_actor_mlp_forward_rows": 8}
            }
        },
    }


def test_bridge_latency_delta_is_not_count_delta():
    stock = counters()
    simd = copy.deepcopy(stock)
    simd["operation_counts"]["bridge_measured_us"] = 250
    simd["stages"]["actor_refine"]["operation_counts"]["bridge_measured_us"] = 150
    before = copy.deepcopy((stock, simd))
    check_operation_counts(stock, simd)
    assert (stock, simd) == before


@pytest.mark.parametrize("at_stage", [False, True])
def test_row_counter_delta_fails_even_if_latency_differs(at_stage):
    stock = counters()
    simd = copy.deepcopy(stock)
    simd["operation_counts"]["bridge_measured_us"] = 250
    group = simd["stages"]["actor_refine"] if at_stage else simd
    group["operation_counts"]["rust_actor_mlp_forward_rows"] -= 1
    with pytest.raises(AssertionError, match="rust_actor_mlp_forward_rows"):
        check_operation_counts(stock, simd)


def test_missing_timing_key_does_not_hide_schema_difference():
    stock = counters()
    simd = copy.deepcopy(stock)
    del simd["stages"]["actor_refine"]["operation_counts"]["bridge_measured_us"]
    with pytest.raises(AssertionError, match="actor_refine"):
        check_operation_counts(stock, simd)
