"""Private E/RBCDE version gate and same-stage native RPC evidence."""

import copy

import pytest

from control_lab.core.optimal_kernel_dispatch import resolve_kernel_route
from control_lab.core.rpc import dispatch
from control_lab.diagnostics import UnsupportedModelError
from tests.unit.f1.test_rust_cov_point_vi_c_refit import C_COUNTS, run
from tests.unit.f1.test_rust_cov_point_vi_refit import capable
from tests.unit.f1.test_rust_cov_rpc import req
from tests.unit.f6.test_ellipsoid_vi_d_native import KEYS as D_KEYS
from tests.unit.f6.test_ellipsoid_vi_d_native import matrix_problem
from tests.unit.f6.test_ellipsoid_vi_e_native import E, KEYS
from tests.unit.f6.test_rust_cov_gpi import compare

D_REQUIRED = tuple(k for k in D_KEYS if k != "rust_d_trajectory_adjoint_rows")


def problem_dto(cost, mode, terms):
    p = matrix_problem(cost, "zero", "D").to_dict()
    p["target"]["terminal_value"] = mode
    p["actor_loss"]["refinement"]["weights"] = {
        k.lower(): {"R": 0.3, "B": 0.7, "C": 1.1, "D": 1.3, "E": 0.4}[k] for k in terms
    }
    return p


def private():
    return {
        **capable(),
        "point_refit_e_attempted": True,
        "point_refit_e_version": 1,
        "terminal_kernel": E["terminal_fn"],
        "rust_kernels": dict(E),
    }


def route(adapters, **kwargs):
    return resolve_kernel_route(
        "optimal_control.meshless_train",
        kwargs.pop("engine", "rust_wasm"),
        training_method="harmonic_vi",
        point_terminal=True,
        refit=kwargs.pop("refit", True),
        refit_e=kwargs.pop("refit_e", True),
        adapters=adapters,
        **kwargs,
    )


@pytest.mark.parametrize("terms", ["E", "RBCDE"])
@pytest.mark.parametrize(
    "cost,mode",
    [("unit", "zero"), ("quadratic", "zero"), ("quadratic", "quadratic"), ("unit", "quadratic")],
)
def test_rust_max_point_e_rpc_matrix(terms, cost, mode):
    problem = problem_dto(cost, mode, terms)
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
    assert all(bool(actor["operation_counts"].get(k)) == ("D" in terms) for k in D_REQUIRED)
    if terms == "E":
        assert not actor["operation_counts"].get("rust_saved_rk4_rows")
    for k in KEYS + C_COUNTS + D_REQUIRED:
        assert not p["stages"]["critic_teacher"]["operation_counts"].get(k)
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
        "point_refit_e_attempted",
        "point_refit_e_version",
        "terminal_kernel",
        "domain_vi_fn",
        "vjp_fn",
        "network_forward",
        "network_vjp",
        "retained_rk4",
    ],
)
def test_rust_max_point_e_missing_capability(item):
    p = private()
    (p if item in p else p["rust_kernels"]).pop(item)
    assert route(p).force_unavailable


@pytest.mark.parametrize("v", [False, True, "1", 1.0, 2])
def test_rust_max_point_e_version(v):
    p = private()
    p["point_refit_e_version"] = v
    assert route(p).force_unavailable


@pytest.fixture
def combined_proof():
    p = problem_dto("quadratic", "quadratic", "RBCDE")
    frozen = run(p, "python", "critic")["result"]["critic_snapshot"]
    got = run(p, "rust_wasm", "actor", private(), frozen)
    assert got["error"] is None, got["error"]
    stages = list(got["result"]["engine_provenance"]["stages"].values())
    route(private(), refit_e_combined=True).require_execution(stages)
    return stages


def test_rust_max_point_e_mutants(combined_proof):
    r = route(private(), refit_e_combined=True)
    stages = combined_proof
    actor = next(s for s in stages if s["stage"] == "actor_refine")
    c = actor["operation_counts"]

    def rejects(updates):
        old = dict(c)
        c.update(updates)
        with pytest.raises(UnsupportedModelError):
            r.require_execution(stages)
        c.clear()
        c.update(old)

    for k in KEYS + C_COUNTS + D_REQUIRED:
        rejects({k: 0})
        rejects({k: True})
        rejects({k: -1})
    rejects({"rust_e_score_rk4_rows": c["rust_score_admitted_rk4_rows"] + 1})
    rejects({"rust_score_admitted_rk4_rows": c["rust_score_rk4_rows"] + 1})
    rejects({"rust_score_rk4_rows": c["rust_domain_rk4_rows"] + 1})
    rejects(
        {
            "rust_domain_rk4_rows": max(
                c["rust_score_rk4_rows"],
                c["rust_d_rollout_rows"],
                c["rust_c_visited_domain_rk4_rows"],
            )
        }
    )
    rejects({"rust_e_actor_raw_vjp_rows": c["rust_actor_mlp_raw_param_vjp_rows"] + 1})
    rejects({"python_e_rng_rows": c["rust_e_actor_raw_vjp_rows"] - 1})
    rejects({"rust_e_actor_raw_vjp_rows": c["rust_e_score_rk4_rows"] - 1})
    rejects({"rust_actor_mlp_raw_param_vjp_rows": c["rust_actor_mlp_vjp_rows"]})
    rejects(
        {
            "rust_terminal_rows": max(
                c["rust_c_terminal_rows"], c["rust_d_terminal_rows"], c["rust_e_terminal_rows"]
            )
        }
    )
    # Completed E cannot borrow credit from the teacher or a duplicate stage.
    old = c["rust_e_score_rk4_rows"]
    c["rust_e_score_rk4_rows"] = 0
    teacher = next(s for s in stages if s["stage"] == "critic_teacher")
    teacher["operation_counts"]["rust_e_score_rk4_rows"] = old
    with pytest.raises(UnsupportedModelError):
        r.require_execution(stages)
    teacher["operation_counts"].pop("rust_e_score_rk4_rows")
    c["rust_e_score_rk4_rows"] = old
    for row in (teacher, actor):
        for flag in (False, 1, "true", None):
            row["executed_in_rust"] = flag
            with pytest.raises(UnsupportedModelError):
                r.require_execution(stages)
        row["executed_in_rust"] = True
    with pytest.raises(UnsupportedModelError):
        r.require_execution([*stages, copy.deepcopy(actor)])
    # D input may be called again if the optional fused pullback declines.
    c["rust_d_actor_input_vjp_rows"] += 1
    c["rust_actor_mlp_input_vjp_rows"] += 1
    c["rust_actor_mlp_vjp_rows"] += 1
    r.require_execution(stages)


def test_rust_max_point_e_refusals_and_cancel():
    from control_lab.diagnostics import ValidationError

    p = problem_dto("unit", "zero", "RBCDE")
    frozen = run(p, "python", "critic")["result"]["critic_snapshot"]
    original = copy.deepcopy(frozen)
    bad = {**frozen, "critic_weights_hash": "0" * 64}
    assert run(p, "rust_wasm", "actor", private(), bad)["error"] is not None
    assert route(private(), refit=False).adapter is None
    assert route(private(), refit_e=False).adapter is None
    assert route(private(), engine="auto").adapter is None
    assert ("actor_refine", "rust_saved_rk4_rows") not in route(private()).required_stage_counts
    kernels = private()
    native = kernels["rust_kernels"]["network_vjp"]

    def refused(*args, **kwargs):
        if args[-1] == 3:
            raise ValidationError("Raw score VJP recusado.")
        return native(*args, **kwargs)

    kernels["rust_kernels"]["network_vjp"] = refused
    failed = run(p, "rust_wasm", "actor", kernels, frozen)
    assert failed["error"]["code"] == "UNSUPPORTED_MODEL"
    assert frozen == original
    cancelled = False

    def interrupt(*args, **kwargs):
        nonlocal cancelled
        result = native(*args, **kwargs)
        if args[-1] == 3:
            cancelled = True
        return result

    kernels["rust_kernels"]["network_vjp"] = interrupt
    got = dispatch(
        req("meshless_train", problem=p, phase="actor", weights=frozen, engine="rust_wasm"),
        meshless_rust_kernels=kernels,
        cancel_check=lambda: cancelled,
    )
    assert cancelled and got["error"]["code"] == "CANCELLED"
    assert frozen == original


@pytest.mark.parametrize(
    "terms,selection", [("DE", "actor"), ("RE", "actor"), ("E", "enumeration")]
)
def test_rust_max_point_e_unsupported(terms, selection):
    p = problem_dto("unit", "zero", terms)
    p["test_battery"]["action_selection"] = selection
    result = dispatch(
        req("meshless_prepare", problem=p, phase="actor", engine="rust_wasm"),
        meshless_rust_kernels=private(),
    )
    assert result["error"] is None, result["error"]
    assert "actor" not in result["result"]["engine_capabilities"]["supported_stages"]


def test_rust_max_point_e_only_fallback_and_optional_fused():
    from control_lab.diagnostics import ValidationError

    p = problem_dto("quadratic", "zero", "E")
    p["training"]["seed"] = 17
    frozen = run(p, "python", "critic")["result"]["critic_snapshot"]
    kernels = private()
    kernels["rust_kernels"].pop("trajectory_adjoint")
    result = run(p, "rust_wasm", "actor", kernels, frozen)
    assert result["error"] is None, result["error"]
    stages = list(result["result"]["engine_provenance"]["stages"].values())
    actor = next(s for s in stages if s["stage"] == "actor_refine")
    counts = actor["operation_counts"]
    assert all(counts.get(k, 0) > 0 for k in KEYS)
    assert not counts.get("rust_saved_rk4_rows")
    # Even otherwise authentic E-only evidence cannot carry D-specific credit.
    counts["rust_d_rollout_rows"] = 1
    with pytest.raises(UnsupportedModelError):
        route(kernels).require_execution(stages)
    counts.pop("rust_d_rollout_rows")

    def refused(*args, **kwargs):
        raise ValidationError("VJP bruto recusado.")

    kernels["rust_kernels"]["network_vjp"] = refused
    result = run(p, "rust_wasm", "actor", kernels, frozen)
    assert result["error"]["code"] == "UNSUPPORTED_MODEL"

    p = problem_dto("unit", "zero", "RBCDE")
    frozen = run(p, "python", "critic")["result"]["critic_snapshot"]
    kernels = private()
    kernels["rust_kernels"].pop("trajectory_adjoint")
    result = run(p, "rust_wasm", "actor", kernels, frozen)
    assert result["error"] is None, result["error"]
    counts = result["result"]["engine_provenance"]["stages"]["actor_refine"]["operation_counts"]
    assert all(counts.get(k, 0) > 0 for k in KEYS + D_REQUIRED)
    assert not counts.get("rust_d_trajectory_adjoint_rows")
