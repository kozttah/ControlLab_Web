"""Private I02 contract, independent of existing protocol and runtime gates."""

from dataclasses import replace

import pytest

from control_lab.core.optimal_rust_contract import (
    VALID_EFFECTIVE_ENGINES,
    VALID_ENGINE_REQUESTS,
    build_stage_execution_provenance,
    validate_engine_selection,
)
from control_lab.core.optimal_webgpu_contract import (
    CONTRACT_VERSION,
    WebGPUPreference,
    WebGPUStageObservation,
    build_webgpu_stage_provenance,
    parse_webgpu_preference,
    refuse_unqualified_webgpu,
)
from control_lab.diagnostics import (
    UnsupportedModelError,
    ValidationError,
    strict_json_dumps,
    strict_json_loads,
)
from tests.unit.f1.test_optimal_control_rpc import call, problem


def request():
    return {"version": CONTRACT_VERSION, "engine": "webgpu", "reference_engine": "rust_wasm"}


def observation(**kwargs):
    return WebGPUStageObservation("job", "critic", "rust_wasm", True, 8, **kwargs)


def test_private_preference_round_trip_and_unconditional_gate():
    preference = parse_webgpu_preference(strict_json_loads(strict_json_dumps(request())))
    assert preference.to_dict() == request()
    with pytest.raises(UnsupportedModelError) as exc:
        refuse_unqualified_webgpu(preference)
    assert exc.value.parameters == {"engine": "webgpu", "reason": "gate_closed"}


@pytest.mark.parametrize(
    "change",
    [
        {"engine": "auto"},
        {"reference_engine": "auto"},
        {"reference_engine": True},
        {"reference_engine": None},
        {"version": "future"},
        {"adapter_available": True},
        {"gpu_accepted_rows": 8},
        {"token": "forged"},
        {"enabled": True},
    ],
)
def test_private_request_disallows_implicit_or_forged_authority(change):
    with pytest.raises(ValidationError):
        parse_webgpu_preference({**request(), **change})


@pytest.mark.parametrize("value", [None, [], "webgpu", True, {}, {"engine": "webgpu"}])
def test_private_request_requires_exact_envelope(value):
    with pytest.raises(ValidationError):
        parse_webgpu_preference(value)


def test_legacy_public_engine_enum_and_provenance_unchanged():
    assert VALID_ENGINE_REQUESTS == ("python", "rust_wasm", "auto")
    assert VALID_EFFECTIVE_ENGINES == ("python", "rust_wasm", "hybrid")
    assert validate_engine_selection(None) == "python"
    for engine in VALID_ENGINE_REQUESTS:
        assert validate_engine_selection(engine) == engine
    with pytest.raises(ValidationError):
        validate_engine_selection("webgpu")
    row = build_stage_execution_provenance(
        stage="critic",
        capability="vi",
        task_id="job",
        engine_requested="auto",
        wasm_available=True,
        operation_counts={"rust_vi_rows": 4},
    )
    assert row["engine_effective"] == "rust_wasm"
    assert row["executed_in_rust"] is True
    assert "gpu_accepted_rows" not in row
    result = call("optimal_control.prepare", {"problem": problem(), "engine": "webgpu"})
    assert result["status"] == "failure"
    assert result["error"]["code"] == "VALIDATION_ERROR"


def test_available_is_not_execution_and_failed_readback_is_not_credit():
    pref = parse_webgpu_preference(request())
    row = build_webgpu_stage_provenance(preference=pref, observation=observation())
    assert row["engine_effective"] is None
    assert not row["gpu_readback_observed"] and not row["gpu_contribution_observed"]
    assert row["peak_bytes"] is None
    failed = observation(
        outcome="complete",
        gpu_submissions=1,
        fallback_reason="device_lost",
        reference_rows=8,
        f64_rechecked_rows=8,
    )
    result = build_webgpu_stage_provenance(preference=pref, observation=failed)
    assert result["engine_effective"] == "rust_wasm"
    assert not result["gpu_readback_observed"] and not result["gpu_contribution_observed"]


def test_readback_without_admitted_rows_is_reference_only():
    row = observation(
        outcome="complete",
        gpu_submissions=1,
        gpu_readbacks=1,
        gpu_readback_rows=8,
        reference_rows=8,
        f64_rechecked_rows=8,
        fallback_reason="numerically_uncertain",
    )
    value = build_webgpu_stage_provenance(
        preference=parse_webgpu_preference(request()), observation=row
    )
    assert value["gpu_readback_observed"]
    assert not value["gpu_contribution_observed"]
    assert value["engine_effective"] == "rust_wasm"


def test_mixed_stage_counts_and_output_json():
    row = observation(
        outcome="complete",
        gpu_submissions=2,
        gpu_readbacks=2,
        gpu_readback_rows=8,
        gpu_accepted_rows=6,
        reference_rows=8,
        f64_rechecked_rows=2,
        fallback_reason="numerically_uncertain",
        peak_bytes=4096,
    )
    value = build_webgpu_stage_provenance(
        preference=parse_webgpu_preference(request()), observation=row
    )
    assert value["engine_requested"] == "webgpu"
    assert value["engine_effective"] == "webgpu_hybrid"
    assert value["gpu_contribution_observed"]
    assert value["outcome"] == "complete" and value["unfinished_rows"] == 0
    assert value["gpu_accepted_rows"] == 6 and value["f64_rechecked_rows"] == 2
    assert strict_json_loads(strict_json_dumps(value)) == value
    with pytest.raises(ValidationError):
        build_webgpu_stage_provenance(
            preference=parse_webgpu_preference(request()), observation=value
        )
    with pytest.raises(ValidationError):
        build_webgpu_stage_provenance(preference=WebGPUPreference("python"), observation=row)


@pytest.mark.parametrize(
    "changes",
    [
        {"gpu_submissions": True},
        {"gpu_submissions": -1},
        {"gpu_submissions": 2**53},
        {"gpu_readbacks": 1},
        {"gpu_readback_rows": 1},
        {"gpu_accepted_rows": 1},
        {"reference_rows": 9},
        {"f64_rechecked_rows": 1},
        {"adapter_available": 1},
        {"adapter_available": False, "gpu_submissions": 1},
        {"gpu_submissions": 1, "fallback_reason": "gate_closed"},
        {"gpu_submissions": 1, "gpu_readbacks": 1, "gpu_readback_rows": 9},
        {
            "gpu_submissions": 1,
            "gpu_readbacks": 1,
            "gpu_readback_rows": 4,
            "gpu_accepted_rows": 3,
            "reference_rows": 2,
        },
        {"peak_bytes": True},
        {"peak_bytes": -1},
        {"fallback_reason": "invented"},
        {"task_id": ""},
        {"stage": "x" * 65},
    ],
)
def test_malformed_observations_fail_closed(changes):
    with pytest.raises(ValidationError):
        replace(observation(), **changes)


def test_public_request_cannot_supply_private_evidence():
    result = call(
        "optimal_control.solve",
        {
            "problem": problem(),
            "engine": "python",
            "webgpu_preference": request(),
            "webgpu_provenance": {
                "gpu_accepted_rows": 8,
                "gpu_readback_observed": True,
            },
        },
    )
    # Unknown private arguments are not part of public solve payload schema.
    assert result["status"] == "failure"
    assert result["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize(
    "changes",
    [
        # F9 V1 mutants: silent fallback, contradictory availability,
        # four nonempty reads for one row, seven unclassified reference rows.
        {"outcome": "complete", "reference_rows": 8, "f64_rechecked_rows": 8},
        {"outcome": "incomplete", "fallback_reason": "adapter_unavailable"},
        {
            "outcome": "incomplete",
            "gpu_submissions": 4,
            "gpu_readbacks": 4,
            "gpu_readback_rows": 1,
            "fallback_reason": "invalid_readback",
        },
        {
            "outcome": "complete",
            "gpu_submissions": 1,
            "gpu_readbacks": 1,
            "gpu_readback_rows": 8,
            "gpu_accepted_rows": 1,
            "reference_rows": 8,
        },
        {"outcome": "incomplete"},
        {"outcome": "complete"},
        {"outcome": "pending", "gpu_submissions": 1},
        {
            "outcome": "incomplete",
            "reference_rows": 8,
            "f64_rechecked_rows": 8,
            "fallback_reason": "timeout",
        },
        {
            "outcome": "complete",
            "reference_rows": 8,
            "f64_rechecked_rows": 8,
            "fallback_reason": "numerically_uncertain",
            "gpu_submissions": 1,
            "gpu_readbacks": 1,
            "gpu_readback_rows": 0,
        },
    ],
)
def test_stage_outcome_accounting_rejects_inconsistent_records(changes):
    with pytest.raises(ValidationError):
        replace(observation(), **changes)


def test_partial_and_unavailable_reference_are_explicit():
    pref = parse_webgpu_preference(request())
    partial = observation(
        outcome="incomplete",
        gpu_submissions=2,
        gpu_readbacks=1,
        gpu_readback_rows=4,
        gpu_accepted_rows=4,
        reference_rows=4,
        fallback_reason="cancelled",
    )
    value = build_webgpu_stage_provenance(preference=pref, observation=partial)
    assert value["outcome"] == "incomplete"
    assert value["unfinished_rows"] == 4
    unavailable = replace(
        observation(),
        adapter_available=False,
        outcome="complete",
        reference_rows=8,
        f64_rechecked_rows=8,
        fallback_reason="adapter_unavailable",
    )
    value = build_webgpu_stage_provenance(preference=pref, observation=unavailable)
    assert value["engine_effective"] == "rust_wasm"
    assert value["outcome"] == "complete"
    assert not value["gpu_contribution_observed"]


class PretendString(str):
    def __eq__(self, other):
        return True

    __hash__ = str.__hash__


@pytest.mark.parametrize("field", ["version", "engine", "reference_engine"])
def test_exact_enum_types_in_private_request(field):
    with pytest.raises(ValidationError):
        parse_webgpu_preference({**request(), field: PretendString("forged")})


@pytest.mark.parametrize("field", ["reference_engine", "outcome", "fallback_reason"])
def test_exact_enum_types_in_observation(field):
    with pytest.raises(ValidationError):
        replace(observation(), **{field: PretendString("forged")})
