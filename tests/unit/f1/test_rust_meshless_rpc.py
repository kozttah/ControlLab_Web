"""Exercise the serialized RPC boundary with a trusted out-of-band kernel adapter."""

import json

import pytest

from control_lab.core.rpc import dispatch
from control_lab.optimization.optimal_control import actor_loss_train
from tests.unit.f1.test_meshless_contract import example


def _problem():
    return {
        **example(),
        "training_method": "harmonic_vi",
        "critic_hidden_layers": [4],
        "actor_hidden_layers": [4],
    }


def _request(operation="train", **payload):
    return {
        "api_version": "1.0",
        "options": {},
        "timeout_policy": {"hard_timeout_ms": 30000},
        "request_id": "req-perf-f1",
        "project_id": "project-perf-f1",
        "project_revision": 0,
        "operation": f"optimal_control.meshless_{operation}",
        "payload": {"problem": _problem(), **payload},
    }


@pytest.fixture
def instrument(monkeypatch):
    calls = []
    operations = []
    adapter = {
        "vi_fn": lambda: operations.append("vi"),
        "vjp_fn": lambda: operations.append("vjp"),
    }
    network = {
        "weights": [[[0.0] * 4 for _ in range(6)], [[0.0] for _ in range(4)]],
        "biases": [[0.0] * 4, [0.0]],
    }

    def train(problem, *, critic_weights, critic_only, progress, cancelled, engine, rust_kernels):
        del progress, cancelled
        calls.append((engine, rust_kernels, critic_only, critic_weights))
        stages = {}
        if rust_kernels:
            rust_kernels["vi_fn"]()
            stages["critic_vi"] = {"rust_vi_batches": 1}
            if not critic_only:
                rust_kernels["vjp_fn"]()
                stages["actor_refine"] = {"rust_actor_vjp_batches": 1}
        return {
            "actor": network,
            "critic": network,
            "history": [],
            "vi_history": [{"epoch": 1}],
            "training_seconds": 0.1,
            "validation": {},
            "diagnostic": {
                "status": "completed_without_issues",
                "runs": [
                    {"reason": "observation_complete", "stayed": True}
                    for _ in problem.test_battery.initial_states
                ],
            },
            "engine_report": {"stages": stages},
        }

    monkeypatch.setattr(actor_loss_train, "train_harmonic_vi", train)
    return adapter, calls, operations


@pytest.mark.parametrize(
    "mode,available",
    [("python", True), ("auto", True), ("auto", False), ("rust_wasm", False), ("rust_wasm", True)],
)
def test_prepare_capabilities(mode, available, instrument):
    adapter, calls, _ = instrument
    result = dispatch(
        _request("prepare", engine=mode),
        meshless_rust_kernels=adapter if available else None,
    )["result"]["engine_capabilities"]
    assert result["wasm_available"] is available
    assert result["engine_effective"] == (
        "rust_wasm" if available and mode in ("auto", "rust_wasm") else "python"
    )
    assert result["supported_stages"] == (["vi", "actor"] if available else [])
    assert not calls


def test_staged_roundtrip_uses_signed_critic_and_reporting_tracks_calls(instrument):
    adapter, calls, operations = instrument
    critic = dispatch(_request(phase="critic", engine="rust_wasm"), meshless_rust_kernels=adapter)[
        "result"
    ]
    assert critic["engine_provenance"]["stages"]["critic_vi"]["executed_in_rust"]
    assert operations == ["vi"]
    assert calls[0] == ("rust_wasm", adapter, True, None)
    snapshot = critic["critic_snapshot"]
    response = dispatch(
        _request(phase="actor", engine="rust_wasm", weights=snapshot), meshless_rust_kernels=adapter
    )
    assert response["error"] is None, response["error"]
    actor = response["result"]
    assert calls[1][:3] == ("rust_wasm", adapter, False)
    assert json.loads(json.dumps(calls[1][3])) == snapshot["critic"]
    assert actor["weights"]["critic"] == snapshot["critic"]
    stages = actor["engine_provenance"]["stages"]
    assert stages["critic_teacher"]["operation_counts"]["rust_vi_batches"] == 1
    assert stages["actor_refine"]["operation_counts"]["rust_actor_vjp_batches"] == 1
    assert operations == ["vi", "vi", "vjp"]


def test_joint_auto_executes_rust_and_reports_python_when_bridge_unavailable(instrument):
    adapter, calls, operations = instrument
    for mode in ("rust_wasm", "auto"):
        p = dispatch(_request(engine=mode), meshless_rust_kernels=adapter)["result"][
            "engine_provenance"
        ]
        assert p["engine_requested"] == mode
        assert p["engine_effective"] == "hybrid"
        assert p["executed_in_rust"]
    p = dispatch(_request(engine="auto"))["result"]["engine_provenance"]
    assert p["engine_requested"] == "auto"
    assert p["engine_effective"] == "python"
    assert not p["executed_in_rust"]
    assert p["fallback_reason"] == "wasm_unavailable"
    assert calls == [("rust_wasm", adapter, False, None)] * 2 + [("python", None, False, None)]
    assert operations == ["vi", "vjp"] * 2


@pytest.mark.parametrize(
    "kwargs,payload,code",
    [
        ({}, {}, "UNSUPPORTED_MODEL"),
        ({"meshless_rust_kernels": {"vi_fn": lambda: None}}, {}, "UNSUPPORTED_MODEL"),
        ({"cancel_check": lambda: True}, {}, "CANCELLED"),
        ({}, {"rust_kernels": {}}, "VALIDATION_ERROR"),
    ],
)
def test_refusal_and_cancel_do_not_start_training(instrument, kwargs, payload, code):
    _, calls, operations = instrument
    result = dispatch(_request(phase="critic", engine="rust_wasm", **payload), **kwargs)
    assert result["error"]["code"] == code
    assert not calls
    assert not operations


def test_available_but_unused_wasm_is_not_success(monkeypatch, instrument):
    adapter, _, _ = instrument
    monkeypatch.setattr(
        actor_loss_train,
        "train_harmonic_vi",
        lambda *args, **kw: {
            "vi_history": [],
            "engine_report": {"stages": {}},
        },
    )
    result = dispatch(_request(phase="critic", engine="rust_wasm"), meshless_rust_kernels=adapter)
    assert result["error"]["code"] == "UNSUPPORTED_MODEL"
    assert result["error"]["parameters"]["reason"] == "no_wasm_execution"


def test_forced_gpi_is_not_reported_as_supported(instrument):
    adapter, calls, operations = instrument
    problem = {**_problem(), "training_method": "gpi"}
    prepared = dispatch(
        _request("prepare", problem=problem, engine="rust_wasm"),
        meshless_rust_kernels=adapter,
    )["result"]["engine_capabilities"]
    assert prepared["wasm_available"]
    assert prepared["engine_effective"] == "python"
    assert not prepared["supported_stages"]
    r = dispatch(_request(problem=problem, engine="rust_wasm"), meshless_rust_kernels=adapter)
    assert r["error"]["parameters"]["reason"] == "unsupported_meshless_profile"
    assert not calls and not operations


def test_cancellation_during_forced_training_releases_lock(monkeypatch, instrument):
    adapter, _, _ = instrument
    cancelled = False
    original = actor_loss_train.train_harmonic_vi

    def train(*args, **kwargs):
        nonlocal cancelled
        result = original(*args, **kwargs)
        cancelled = True
        return result

    monkeypatch.setattr(actor_loss_train, "train_harmonic_vi", train)
    req = _request(phase="critic", engine="rust_wasm")
    r = dispatch(req, cancel_check=lambda: cancelled, meshless_rust_kernels=adapter)
    assert r["error"]["code"] == "CANCELLED"
    assert dispatch(req, meshless_rust_kernels=adapter)["error"] is None
