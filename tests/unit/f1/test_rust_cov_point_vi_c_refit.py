"""Explicit capability and same-stage proof for frozen point VI C refit."""

import copy

import pytest

from control_lab.core.optimal_kernel_dispatch import resolve_kernel_route
from control_lab.core.rpc import dispatch
from control_lab.diagnostics import UnsupportedModelError
from tests.unit.f1.test_rust_cov_point_vi_refit import capable
from tests.unit.f1.test_rust_cov_rpc import req
from tests.unit.f6.test_ellipsoid_vi_rb_native import RB, refit_problem
from tests.unit.f6.test_rust_cov_gpi import compare

C_COUNTS = (
    "rust_c_visited_domain_rk4_rows",
    "rust_c_objective_saved_rk4_rows",
    "rust_c_actor_mlp_vjp_rows",
    "rust_c_terminal_rows",
    "rust_c_objective_terminal_rows",
)


def private():
    return {
        **capable(),
        "point_refit_c_attempted": True,
        "point_refit_c_version": 1,
        "terminal_kernel": RB["terminal_fn"],
        "rust_kernels": dict(RB),
    }


def route(adapters, **kwargs):
    return resolve_kernel_route(
        "optimal_control.meshless_train",
        kwargs.pop("engine", "rust_wasm"),
        training_method="harmonic_vi",
        point_terminal=True,
        refit=kwargs.pop("refit", True),
        refit_c=kwargs.pop("refit_c", True),
        adapters=adapters,
        **kwargs,
    )


def run(problem, engine, phase, kernels=None, weights=None):
    payload = dict(problem=problem, engine=engine, phase=phase)
    if weights is not None:
        payload["weights"] = weights
    return dispatch(req("meshless_train", **payload), meshless_rust_kernels=kernels)


@pytest.mark.parametrize("terms", ["C", "RBC"])
@pytest.mark.parametrize("mode", ["zero", "quadratic"])
def test_rust_max_point_c_rpc_parity(terms, mode):
    problem = refit_problem(mode, terms).to_dict()
    critic = run(problem, "python", "critic")
    assert critic["error"] is None, critic["error"]
    frozen = critic["result"]["critic_snapshot"]
    original = copy.deepcopy(frozen)
    expected = run(problem, "python", "actor", weights=frozen)
    got = run(problem, "rust_wasm", "actor", private(), frozen)
    assert got["error"] is None, got["error"]
    assert expected["error"] is None
    assert frozen == original
    a, b = expected["result"], got["result"]
    compare(
        {k: v for k, v in a["weights"].items() if k != "weights_hash"},
        {k: v for k, v in b["weights"].items() if k != "weights_hash"},
    )
    assert a["weights"]["critic"] == b["weights"]["critic"]
    p = b["engine_provenance"]
    stages = p["stages"]
    assert stages["critic_teacher"]["executed_in_rust"]
    assert stages["actor_refine"]["executed_in_rust"]
    assert all(stages["actor_refine"]["operation_counts"].get(k, 0) > 0 for k in C_COUNTS)
    assert all(k not in stages["critic_teacher"]["operation_counts"] for k in C_COUNTS)
    assert not stages["diagnose"]["executed_in_rust"]


@pytest.mark.parametrize(
    "item",
    [
        "point_refit_c_attempted",
        "point_refit_c_version",
        "terminal_kernel",
        "domain_vi_fn",
        "vjp_fn",
        "network_forward",
        "network_vjp",
        "retained_rk4",
    ],
)
def test_rust_max_point_c_missing_capability(item):
    p = private()
    (p if item in p else p["rust_kernels"]).pop(item)
    r = route(p)
    assert r.force_unavailable and r.adapter is None
    assert r.fallback_reason == "wasm_unavailable"


@pytest.mark.parametrize("version", [False, True, "1", 2, 1.0])
def test_rust_max_point_c_wrong_version(version):
    p = private()
    p["point_refit_c_version"] = version
    assert route(p).force_unavailable


def test_rust_max_point_c_requires_actual_actor_counts():
    r = route(private())
    assert r.adapter["ellipsoid_refit_c"] is True
    assert r.adapter["ellipsoid_refit_rb"] is False
    teacher = {
        "stage": "critic_teacher",
        "executed_in_rust": True,
        "operation_counts": dict(
            rust_domain_rk4_rows=3, rust_saved_rk4_rows=2, rust_terminal_rows=4
        ),
    }
    actor = {
        "stage": "actor_refine",
        "executed_in_rust": True,
        "operation_counts": {
            **teacher["operation_counts"],
            "rust_actor_mlp_forward_rows": 1,
            "rust_actor_mlp_vjp_rows": 1,
        },
    }
    other = {
        "stage": "diagnose",
        "executed_in_rust": True,
        "operation_counts": dict.fromkeys(C_COUNTS, 1),
    }
    with pytest.raises(UnsupportedModelError):
        r.require_execution([teacher, actor, other])
    actor["operation_counts"].update(dict.fromkeys(C_COUNTS, 1))
    r.require_execution([teacher, actor])
    for k in C_COUNTS:
        actor["operation_counts"][k] = 0
        with pytest.raises(UnsupportedModelError):
            r.require_execution([teacher, actor, other])
        actor["operation_counts"][k] = 1
    for required_stage in (teacher, actor):
        for flag in (False, 1, "true", None):
            required_stage["executed_in_rust"] = flag
            with pytest.raises(UnsupportedModelError):
                r.require_execution([teacher, actor, other])
        required_stage.pop("executed_in_rust")
        with pytest.raises(UnsupportedModelError):
            r.require_execution([teacher, actor, other])
        required_stage["executed_in_rust"] = True
    r.require_execution([teacher, actor])


def test_rust_max_point_c_negative_snapshot_and_auto():
    problem = refit_problem("zero", "C").to_dict()
    frozen = run(problem, "python", "critic")["result"]["critic_snapshot"]
    wrong = {**frozen, "critic_weights_hash": "0" * 64}
    got = run(problem, "rust_wasm", "actor", private(), wrong)
    assert got["error"] is not None
    old = private()
    old.pop("point_refit_c_attempted")
    got = run(problem, "rust_wasm", "actor", old, frozen)
    assert got["error"]["code"] == "UNSUPPORTED_MODEL"
    assert route(private(), engine="auto").adapter is None
    assert route(private(), refit=False).adapter is None
    assert route(private(), refit_c=False).adapter is None


@pytest.mark.parametrize(
    "terms, selection", [("CD", "actor"), ("CE", "actor"), ("RC", "actor"), ("C", "enumeration")]
)
def test_rust_max_point_c_unsupported_compositions(terms, selection):
    problem = refit_problem("zero", terms).to_dict()
    problem["test_battery"]["action_selection"] = selection
    if selection == "enumeration":
        problem["test_battery"]["action_points"] = 3
    result = dispatch(
        req("meshless_prepare", problem=problem, phase="actor", engine="rust_wasm"),
        meshless_rust_kernels=private(),
    )
    assert result["error"] is None, result["error"]
    capabilities = result["result"]["engine_capabilities"]
    assert "actor" not in capabilities["supported_stages"]


def test_rust_max_point_c_cancel_at_native_vjp_preserves_snapshot():
    problem = refit_problem("zero", "C").to_dict()
    frozen = run(problem, "python", "critic")["result"]["critic_snapshot"]
    saved = copy.deepcopy(frozen)
    kernels = private()
    native = kernels["rust_kernels"]["network_vjp"]
    cancelled = False

    def interrupted(*args, **kwargs):
        nonlocal cancelled
        result = native(*args, **kwargs)
        cancelled = True
        return result

    kernels["rust_kernels"]["network_vjp"] = interrupted
    result = dispatch(
        req("meshless_train", problem=problem, phase="actor", weights=frozen, engine="rust_wasm"),
        meshless_rust_kernels=kernels,
        cancel_check=lambda: cancelled,
    )
    assert cancelled
    assert result["error"]["code"] == "CANCELLED"
    assert frozen == saved
