"""Staged coverage contract at the serialized RPC boundary, not a Wasm proof."""

import pytest

from control_lab.core.rpc import dispatch
from tests.unit.f1.test_meshless_rpc import problem as meshless
from tests.unit.f1.test_optimal_control_contract import problem as grid


def req(operation, **payload):
    return {
        "api_version": "1.0",
        "request_id": "coverage-probe",
        "project_id": "coverage",
        "project_revision": 0,
        "operation": "optimal_control." + operation,
        "payload": payload,
        "options": {},
        "timeout_policy": {"hard_timeout_ms": 30000},
    }


def forbidden(*args, **kwargs):
    raise AssertionError("An unverified route executed an adapter")


@pytest.mark.parametrize("engine", ["python", "auto", "rust_wasm"])
def test_grid_preparation_does_not_advertise_unverified_stages(engine):
    r = dispatch(
        req(
            "prepare",
            problem=grid(grid={"kind": "adaptive", "points": [17], "action_points": [2]}),
            engine=engine,
        ),
        grid_rust_kernels={"transport": forbidden, "howard": forbidden},
    )["result"]["engine_capabilities"]
    assert r["engine_requested"] == engine
    assert r["engine_effective"] == "python" and r["supported_stages"] == []


@pytest.mark.parametrize("field", ["rust_kernels", "grid_rust_kernels", "meshless_rust_kernels"])
def test_serialized_payload_cannot_supply_callback_maps(field):
    response = dispatch(req("prepare", problem=grid(), **{field: {"transport": False}}))
    assert response["error"]["code"] == "VALIDATION_ERROR"


def test_critic_preparation_does_not_offer_actor_and_uses_same_gate_as_training():
    p = {**meshless(), "training_method": "harmonic_vi"}
    bridge = {"vi_fn": forbidden, "vjp_fn": forbidden}
    r = dispatch(
        req("meshless_prepare", problem=p, engine="auto", phase="critic"),
        meshless_rust_kernels=bridge,
    )["result"]["engine_capabilities"]
    assert r["supported_stages"] == ["vi"]
    bridge.pop("vjp_fn")
    r = dispatch(
        req("meshless_prepare", problem=p, engine="rust_wasm", phase="critic"),
        meshless_rust_kernels=bridge,
    )["result"]["engine_capabilities"]
    assert r["engine_effective"] == "python" and r["fallback_reason"] == "wasm_unavailable"
    response = dispatch(
        req("meshless_train", problem=p, engine="rust_wasm", phase="critic"),
        meshless_rust_kernels=bridge,
    )
    assert response["error"]["code"] == "UNSUPPORTED_MODEL"
    assert response["error"]["parameters"]["reason"] == r["fallback_reason"]


def test_grid_rollout_explicit_request_records_python_without_enabling_kernel():
    p = grid()
    bridge = {"rollout": forbidden, "transport": forbidden, "howard": forbidden}
    solve = dispatch(req("solve", problem=p), grid_rust_kernels=bridge)
    assert solve["error"] is None
    result = dispatch(
        req(
            "rollout",
            problem=p,
            solution_token=solve["result"]["solution_token"],
            initial_state=[0.5],
            horizon=0.125,
            engine="rust_wasm",
        ),
        grid_rust_kernels=bridge,
    )["result"]
    provenance = result["engine_provenance"]
    assert provenance["engine_effective"] == "python" and not provenance["executed_in_rust"]
    assert provenance["fallback_reason"] == "wasm_unavailable"
    assert provenance["operation_counts"]["python_rollout_actions"] == len(result["actions"])
