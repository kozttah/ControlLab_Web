"""Private D/RBCD version gate and same-stage native RPC evidence."""

import copy

import pytest

from control_lab.core.optimal_kernel_dispatch import resolve_kernel_route
from control_lab.core.rpc import dispatch
from control_lab.diagnostics import UnsupportedModelError
from tests.unit.f1.test_rust_cov_point_vi_c_refit import C_COUNTS, run
from tests.unit.f1.test_rust_cov_point_vi_refit import capable
from tests.unit.f1.test_rust_cov_rpc import req
from tests.unit.f6.test_ellipsoid_vi_d_native import D, KEYS, matrix_problem
from tests.unit.f6.test_rust_cov_gpi import compare

REQUIRED = tuple(k for k in KEYS if k != "rust_d_trajectory_adjoint_rows")


def private():
    return {
        **capable(),
        "point_refit_d_attempted": True,
        "point_refit_d_version": 1,
        "terminal_kernel": D["terminal_fn"],
        "rust_kernels": dict(D),
    }


def route(adapters, **kwargs):
    return resolve_kernel_route(
        "optimal_control.meshless_train",
        kwargs.pop("engine", "rust_wasm"),
        training_method="harmonic_vi",
        point_terminal=True,
        refit=kwargs.pop("refit", True),
        refit_d=kwargs.pop("refit_d", True),
        adapters=adapters,
        **kwargs,
    )


@pytest.mark.parametrize("terms", ["D", "RBCD"])
@pytest.mark.parametrize(
    "cost,mode",
    [("unit", "zero"), ("quadratic", "zero"), ("quadratic", "quadratic"), ("unit", "quadratic")],
)
def test_rust_max_point_d_rpc_matrix(terms, cost, mode):
    problem = matrix_problem(cost, "zero" if cost == "unit" else mode, terms).to_dict()
    problem["target"]["terminal_value"] = mode
    if cost == "unit" and mode == "quadratic":
        a = run(problem, "python", "critic")
        b = run(problem, "rust_wasm", "critic", private())
        assert a["error"] is not None and b["error"] is not None
        assert a["error"]["code"] == b["error"]["code"] == "VALIDATION_ERROR"
        assert "quadrático" in a["error"]["message"]
        return
    frozen = run(problem, "python", "critic")["result"]["critic_snapshot"]
    original = copy.deepcopy(frozen)
    expected = run(problem, "python", "actor", weights=frozen)
    got = run(problem, "rust_wasm", "actor", private(), frozen)
    assert expected["error"] is None, expected["error"]
    assert got["error"] is None, got["error"]
    assert frozen == original
    a, b = expected["result"], got["result"]
    compare(
        {k: v for k, v in a["weights"].items() if k != "weights_hash"},
        {k: v for k, v in b["weights"].items() if k != "weights_hash"},
    )
    assert a["weights"]["critic"] == b["weights"]["critic"]
    p = b["engine_provenance"]
    actor = p["stages"]["actor_refine"]
    assert actor["executed_in_rust"] is True
    assert all(actor["operation_counts"].get(k, 0) > 0 for k in KEYS)
    assert all(bool(actor["operation_counts"].get(k)) == ("C" in terms) for k in C_COUNTS)
    assert all(k not in p["stages"]["critic_teacher"]["operation_counts"] for k in KEYS)
    for k, count in p["operation_counts"].items():
        assert count == sum(s["operation_counts"].get(k, 0) for s in p["stages"].values())
    # Auto and omitted preference keep their previous Python refit route.
    for engine in ("auto", None):
        payload = dict(problem=problem, phase="actor", weights=frozen)
        if engine is not None:
            payload["engine"] = engine
        result = dispatch(req("meshless_train", **payload), meshless_rust_kernels=private())
        assert result["error"] is None, result["error"]
        prov = result["result"].get("engine_provenance", {})
        assert not any(prov.get("operation_counts", {}).get(k, 0) for k in KEYS)


@pytest.mark.parametrize(
    "item",
    [
        "point_refit_d_attempted",
        "point_refit_d_version",
        "terminal_kernel",
        "domain_vi_fn",
        "vjp_fn",
        "network_forward",
        "network_vjp",
        "retained_rk4",
    ],
)
def test_rust_max_point_d_missing_capability(item):
    p = private()
    (p if item in p else p["rust_kernels"]).pop(item)
    assert route(p).force_unavailable


@pytest.mark.parametrize("v", [False, True, "1", 1.0, 2])
def test_rust_max_point_d_version(v):
    p = private()
    p["point_refit_d_version"] = v
    assert route(p).force_unavailable


def test_rust_max_point_d_stage_proof():
    r = route(private())
    teacher = dict(
        stage="critic_teacher",
        executed_in_rust=True,
        operation_counts=dict(
            rust_domain_rk4_rows=20, rust_saved_rk4_rows=20, rust_terminal_rows=20
        ),
    )
    counts = {
        **teacher["operation_counts"],
        "rust_actor_mlp_forward_rows": 20,
        "rust_actor_mlp_vjp_rows": 40,
        "rust_actor_mlp_input_vjp_rows": 20,
        "rust_actor_mlp_param_vjp_rows": 20,
        **dict.fromkeys(REQUIRED, 1),
    }
    actor = dict(stage="actor_refine", executed_in_rust=True, operation_counts=counts)
    r.require_execution([teacher, actor])
    for k in REQUIRED:
        for false in (0, True, 21):
            counts[k] = false
            with pytest.raises(UnsupportedModelError):
                r.require_execution([teacher, actor])
        counts[k] = 1
    for row in (teacher, actor):
        row["executed_in_rust"] = 1
        with pytest.raises(UnsupportedModelError):
            r.require_execution([teacher, actor])
        row["executed_in_rust"] = True
    with pytest.raises(UnsupportedModelError):
        r.require_execution([teacher, actor, copy.deepcopy(actor)])
    with pytest.raises(UnsupportedModelError):
        r.require_execution(
            [
                teacher,
                actor,
                dict(
                    stage="diagnose",
                    executed_in_rust=True,
                    operation_counts={"rust_d_rollout_rows": 1, "rust_domain_rk4_rows": 1},
                ),
            ]
        )
    counts["rust_d_trajectory_adjoint_rows"] = 1
    with pytest.raises(UnsupportedModelError):
        r.require_execution([teacher, actor])


def test_rust_max_point_d_refusals():
    p = matrix_problem("unit", "zero", "D").to_dict()
    frozen = run(p, "python", "critic")["result"]["critic_snapshot"]
    bad = {**frozen, "critic_weights_hash": "0" * 64}
    assert run(p, "rust_wasm", "actor", private(), bad)["error"] is not None
    assert route(private(), refit=False).adapter is None
    assert route(private(), refit_d=False).adapter is None
    assert route(private(), engine="auto").adapter is None
    assert route(private(), refit_d_has_c=True).adapter["ellipsoid_refit_c"] is True


def test_rust_max_point_d_optional_fused_and_whole_fallback():
    p = matrix_problem("unit", "zero", "D").to_dict()
    frozen = run(p, "python", "critic")["result"]["critic_snapshot"]
    kernels = private()
    kernels["rust_kernels"].pop("trajectory_adjoint")
    got = run(p, "rust_wasm", "actor", kernels, frozen)
    assert got["error"] is None, got["error"]
    counts = got["result"]["engine_provenance"]["stages"]["actor_refine"]["operation_counts"]
    assert all(counts.get(k, 0) > 0 for k in REQUIRED)
    assert counts.get("rust_d_trajectory_adjoint_rows", 0) == 0

    from control_lab.diagnostics import ValidationError

    def refused(*args, **kwargs):
        raise ValidationError("Fronteira nativa recusada.")

    kernels["rust_kernels"]["network_forward"] = refused
    failed = run(p, "rust_wasm", "actor", kernels, frozen)
    assert failed["error"]["code"] == "UNSUPPORTED_MODEL"


def test_rust_max_point_d_cancel_native_vjp():
    p = matrix_problem("unit", "zero", "D").to_dict()
    frozen = run(p, "python", "critic")["result"]["critic_snapshot"]
    original = copy.deepcopy(frozen)
    kernels = private()
    native = kernels["rust_kernels"]["network_vjp"]
    cancelled = False

    def interrupt(*args, **kwargs):
        nonlocal cancelled
        value = native(*args, **kwargs)
        cancelled = True
        return value

    kernels["rust_kernels"]["network_vjp"] = interrupt
    result = dispatch(
        req("meshless_train", problem=p, phase="actor", weights=frozen, engine="rust_wasm"),
        meshless_rust_kernels=kernels,
        cancel_check=lambda: cancelled,
    )
    assert cancelled and result["error"]["code"] == "CANCELLED"
    assert original == frozen


@pytest.mark.parametrize(
    "terms,selection", [("DE", "actor"), ("RD", "actor"), ("D", "enumeration")]
)
def test_rust_max_point_d_unsupported_profiles(terms, selection):
    p = matrix_problem("unit", "zero", "D").to_dict()
    p["actor_loss"]["refinement"]["weights"] = dict.fromkeys(terms.lower(), 1.0)
    p["test_battery"]["action_selection"] = selection
    result = dispatch(
        req("meshless_prepare", problem=p, phase="actor", engine="rust_wasm"),
        meshless_rust_kernels=private(),
    )
    assert result["error"] is None, result["error"]
    assert "actor" not in result["result"]["engine_capabilities"]["supported_stages"]


def test_rust_max_point_d_combined_credit_limits():
    r = route(private(), refit_d_has_c=True)
    teacher = dict(
        stage="critic_teacher",
        executed_in_rust=True,
        operation_counts=dict(
            rust_domain_rk4_rows=30, rust_saved_rk4_rows=30, rust_terminal_rows=30
        ),
    )
    counts = {
        **teacher["operation_counts"],
        "rust_actor_mlp_forward_rows": 30,
        "rust_actor_mlp_vjp_rows": 75,
        "rust_actor_mlp_input_vjp_rows": 30,
        "rust_actor_mlp_param_vjp_rows": 30,
        **dict.fromkeys(REQUIRED, 15),
        **dict.fromkeys(C_COUNTS, 15),
    }
    actor = dict(stage="actor_refine", executed_in_rust=True, operation_counts=counts)
    r.require_execution([teacher, actor])
    for key in ("rust_d_rollout_rows", "rust_d_retained_vjp_rows", "rust_d_terminal_rows"):
        counts[key] = 16
        with pytest.raises(UnsupportedModelError):
            r.require_execution([teacher, actor])
        counts[key] = 15
    for key in C_COUNTS:
        counts[key] = 0
        with pytest.raises(UnsupportedModelError):
            r.require_execution([teacher, actor])
        counts[key] = 15

    # Distinct callbacks: both the physical aggregates and C+D attribution
    # must fit the same-stage total VJP; credit from other stages is irrelevant.
    for total in (60, 30, 15):
        counts["rust_actor_mlp_vjp_rows"] = total
        with pytest.raises(UnsupportedModelError):
            r.require_execution([teacher, actor])
    counts["rust_actor_mlp_vjp_rows"] = 75
    counts["rust_actor_mlp_input_vjp_rows"] = 15
    counts["rust_actor_mlp_param_vjp_rows"] = 15
    counts["rust_actor_mlp_vjp_rows"] = 30
    with pytest.raises(UnsupportedModelError):
        r.require_execution([teacher, actor])
    counts["rust_actor_mlp_vjp_rows"] = 45
    counts["rust_actor_trajectory_rows"] = 30
    counts["rust_d_trajectory_adjoint_rows"] = 30
    with pytest.raises(UnsupportedModelError):
        r.require_execution([teacher, actor])
    counts["rust_d_trajectory_adjoint_rows"] = 15
    counts["rust_actor_trajectory_rows"] = 15
    r.require_execution([teacher, actor])
    counts["rust_d_trajectory_adjoint_rows"] = 0
    for key in ("rust_d_rollout_rows", "rust_d_retained_vjp_rows"):
        counts[key] = 1
        with pytest.raises(UnsupportedModelError):
            r.require_execution([teacher, actor])
        counts[key] = 15
    # An input retry after a refused fused adjoint is permitted.
    counts["rust_actor_mlp_input_vjp_rows"] = 20
    counts["rust_d_actor_input_vjp_rows"] = 20
    counts["rust_actor_mlp_vjp_rows"] = 50
    r.require_execution([teacher, actor])
