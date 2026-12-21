"""RPC capability admission and fail-closed routing; not a Wasm benchmark."""

import numpy as np
import pytest

from control_lab.core.optimal_kernel_dispatch import resolve_kernel_route
from control_lab.core.rpc import dispatch
from control_lab.diagnostics import CancelledError, ResourceLimitError, ValidationError
from tests.unit.f1.test_rust_cov_rpc import forbidden, grid, meshless, req


@pytest.mark.parametrize(
    "method,key",
    [("gpi", "rust_gpi_kernels"), ("direct_gpi", "rust_direct_gpi_kernels")],
)
def test_training_gate_isolated_by_profile_and_never_auto_promoted(method, key):
    group = {
        "vi_fn": forbidden,
        "vjp_fn": forbidden,
        "network_forward": forbidden,
        "network_vjp": forbidden,
        "retained_rk4": True,
    }
    p = {**meshless(), "training_method": method}
    if method == "direct_gpi":
        p["training"] = {"warmup": 0}
    bridge = {"stages_attempted": True, key: group}
    for engine in ("auto", "rust_wasm"):
        prepared = dispatch(
            req("meshless_prepare", problem=p, engine=engine), meshless_rust_kernels=bridge
        )
        assert prepared["error"] is None
        cap = prepared["result"]["engine_capabilities"]
        assert cap["wasm_available"]
        assert cap["supported_stages"] == [method]
        assert cap["engine_effective"] == ("rust_wasm" if engine == "rust_wasm" else "python")
    group.pop("network_vjp")
    refused = dispatch(
        req("meshless_train", problem=p, engine="rust_wasm"), meshless_rust_kernels=bridge
    )
    assert refused["error"]["code"] == "UNSUPPORTED_MODEL"
    assert refused["error"]["parameters"]["reason"] == "wasm_unavailable"


def test_terminal_only_route_never_enables_box_training():
    route = resolve_kernel_route(
        "optimal_control.meshless_train",
        "rust_wasm",
        training_method="harmonic_vi",
        point_terminal=True,
        adapters={"terminal_kernel": forbidden, "vi_fn": forbidden, "vjp_fn": forbidden},
    )
    assert route.adapter is None
    assert route.stage_adapter("terminal_kernel") is forbidden
    assert route.supported_stages == ("terminal_evaluation",)


@pytest.fixture
def rollout_request():
    p = grid()
    solve = dispatch(req("solve", problem=p))
    assert solve["error"] is None
    return {
        "problem": p,
        "solution_token": solve["result"]["solution_token"],
        "initial_state": [0.5],
        "horizon": 0.125,
    }


def integrator(_graph, x, u, duration, *, mode, substeps, bounds):
    assert mode == 0 and substeps == 1
    du = duration[:, None] * u
    return (
        x + du,
        np.stack([x, x + du / 2, x + du / 2, x + du], axis=1),
        np.zeros(len(x), dtype=np.int32),
    )


def test_rollout_requires_real_work_and_keeps_original_lease(rollout_request):
    calls = 0

    def measured(*args, **kwargs):
        nonlocal calls
        calls += 1
        return integrator(*args, **kwargs)

    private = {"stages_attempted": True, "sim_kernels": {"sim_fn": measured}}
    py = dispatch(req("rollout", engine="auto", **rollout_request), grid_rust_kernels=private)[
        "result"
    ]
    assert calls == 0
    assert py["engine_provenance"]["fallback_reason"] == "auto_profile_not_promoted"
    r = dispatch(req("rollout", engine="rust_wasm", **rollout_request), grid_rust_kernels=private)
    assert r["error"] is None
    p = r["result"]
    assert p["states"] == py["states"]
    assert p["actions"] == py["actions"]
    assert p["engine_provenance"]["operation_counts"]["rust_sim_batches"] == calls > 0
    assert p["engine_provenance"]["engine_effective"] == "hybrid"
    nothing = dispatch(
        req("rollout", engine="rust_wasm", **{**rollout_request, "horizon": 0}),
        grid_rust_kernels=private,
    )
    assert nothing["error"]["parameters"]["reason"] == "no_wasm_execution"
    missing = dispatch(
        req("rollout", engine="rust_wasm", **rollout_request),
        grid_rust_kernels={"stages_attempted": True},
    )
    assert missing["error"]["parameters"]["reason"] == "wasm_unavailable"
    assert dispatch(req("rollout", **rollout_request))["error"] is None


@pytest.mark.parametrize(
    "error,code",
    [
        (ValidationError, "VALIDATION_ERROR"),
        (ResourceLimitError, "RESOURCE_LIMIT"),
        (CancelledError, "CANCELLED"),
    ],
)
def test_rollout_kernel_error_never_retries_or_consumes_lease(rollout_request, error, code):
    calls = 0

    def fail(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise error("test")

    r = dispatch(
        req("rollout", engine="rust_wasm", **rollout_request),
        grid_rust_kernels={"stages_attempted": True, "sim_kernels": {"sim_fn": fail}},
    )
    assert r["error"]["code"] == code
    assert calls == 1
    assert dispatch(req("rollout", **rollout_request))["error"] is None


def test_forced_vi_uses_enhanced_group_and_auto_keeps_previous_adapter():
    nested = {"vi_fn": forbidden, "vjp_fn": forbidden, "score_rollout_batches": True}
    bridge = {"vi_fn": forbidden, "vjp_fn": forbidden, "rust_kernels": nested}
    for requested, expected in (("rust_wasm", nested), ("auto", bridge)):
        route = resolve_kernel_route(
            "optimal_control.meshless_train",
            requested,
            training_method="harmonic_vi",
            adapters=bridge,
            refit=True,
        )
        assert route.adapter is expected
        assert route.supported_stages == ("critic_teacher", "actor")


@pytest.mark.parametrize("method", ["gpi", "direct_gpi"])
def test_gpi_work_counts_measure_host_completion_not_admission(method):
    from control_lab.core.optimal_rust_contract import build_stage_execution_provenance
    from control_lab.core.rpc_meshless import _completed_gpi_counts

    def provenance(history):
        return build_stage_execution_provenance(
            stage=method,
            capability=method,
            task_id="gpi-stage",
            engine_requested="rust_wasm",
            wasm_available=True,
            operation_counts=_completed_gpi_counts(
                {"history": history, "gpi_kernel_counts": {"rust_rk4_batches": 2}},
            ),
        )

    aborted = provenance([])
    assert not aborted["mixed_path"]
    assert aborted["operation_counts"]["python_critic_completed_fits"] == 0
    successful = provenance([{"phase": "training"}])
    assert successful["engine_effective"] == "hybrid"
    assert successful["operation_counts"]["python_critic_completed_fits"] == 1
    assert successful["operation_counts"]["python_validation_completed_passes"] == 1


def test_invalid_terminal_buffers_in_rollout_keep_validation_and_lease():
    p = grid(target={"kind": "point_lqr", "point": [0.11]})
    solved = dispatch(req("solve", problem=p))
    assert solved["error"] is None
    rollout = {
        "problem": p,
        "solution_token": solved["result"]["solution_token"],
        "initial_state": [0.11],
        "horizon": 0.125,
    }

    def malformed(*args, **kwargs):
        return np.zeros((0, 4)), np.zeros((0, 1)), np.zeros((0, 1))

    response = dispatch(
        req("rollout", **rollout, engine="rust_wasm"),
        grid_rust_kernels={
            "stages_attempted": True,
            "terminal_kernel": malformed,
            "sim_kernels": {"sim_fn": forbidden},
        },
    )
    assert response["error"]["code"] == "VALIDATION_ERROR"
    assert response["result"] is None
    assert dispatch(req("rollout", **rollout))["error"] is None
