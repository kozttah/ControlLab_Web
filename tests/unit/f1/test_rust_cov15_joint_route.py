"""Joint/enum point VI real CPython RPC proof, exact COV15 roster."""

import copy

import pytest

from control_lab.core.optimal_kernel_dispatch import resolve_kernel_route
from control_lab.core.rpc import dispatch
from control_lab.diagnostics import UnsupportedModelError, ValidationError
from tests.unit.f1.test_rust_cov_point_vi_e_refit import private as previous
from tests.unit.f1.test_rust_cov_rpc import req
from tests.unit.f6.test_ellipsoid_vi_joint_native import (
    CASES,
    check_hashes,
    check_stages,
    problem,
)
from tests.unit.f6.test_rust_cov_gpi import compare


def private():
    p = previous()
    p.update(
        point_refit_c_attempted=True,
        point_refit_c_version=1,
        point_refit_d_attempted=True,
        point_refit_d_version=1,
        point_joint_vi_attempted=True,
        point_joint_vi_version=1,
    )
    return p


def route(terms="RBCDE", *, enum=False, kernels=None):
    return resolve_kernel_route(
        "optimal_control.meshless_train",
        "rust_wasm",
        training_method="harmonic_vi",
        point_terminal=True,
        joint_vi=not enum,
        refit=enum,
        refit_enum=enum,
        refit_rb=set(terms) <= set("RB"),
        refit_has_b="B" in terms,
        refit_c=terms in ("C", "RBC"),
        refit_d=terms in ("D", "RBCD"),
        refit_d_has_c="C" in terms,
        refit_e=terms in ("E", "RBCDE"),
        refit_e_combined=terms == "RBCDE",
        adapters=private() if kernels is None else kernels,
    )


def dto(mode, cost, terms):
    if cost.endswith("quadratic") and cost.split("-")[0] != "quadratic":
        p = problem(mode, cost.split("-")[0] + "-zero", terms).to_dict()
        p["target"]["terminal_value"] = "quadratic"
        return p
    return problem(mode, cost, terms).to_dict()


def run(p, engine="rust_wasm", *, kernels=None, phase=None, weights=None, **kwargs):
    payload = {"problem": p}
    if engine is not None:
        payload["engine"] = engine
    if phase is not None:
        payload["phase"] = phase
    if weights is not None:
        payload["weights"] = weights
    return dispatch(req("meshless_train", **payload), meshless_rust_kernels=kernels, **kwargs)


def ok(r):
    assert r["error"] is None, r["error"]
    return r["result"]


def refuse(r, code="UNSUPPORTED_MODEL"):
    assert r["error"]["code"] == code, r
    assert r["result"] is None


def frozen(p):
    return ok(run(p, "python", phase="critic"))["critic_snapshot"]


def clean(value):
    if isinstance(value, dict):
        return {
            k: clean(v)
            for k, v in value.items()
            if k
            not in {
                "weights_hash",
                "battery_hash",
                "critic_hash",
                "critic_weights_hash",
                "final_critic_hash",
                "diagnostic_hash",
                "synthesis_hash",
                "target_lqr",
                "training_seconds",
                "engine_provenance",
                "workspace_snapshot",
            }
        }
    if isinstance(value, list):
        return [clean(v) for v in value]
    return value


def check_native(out, mode, terms):
    prov = out["engine_provenance"]
    stages = list(prov["stages"].values())
    r = route(terms, enum=mode == "refit-enum")
    r.require_execution(stages)
    r.require_point_provenance(prov, stages)
    # F6 checker consumes scientific stage map; relabel RPC teacher only.
    maps = {s["stage"]: s["operation_counts"] for s in stages if s["stage"] != "diagnose"}
    if mode == "refit-enum":
        maps["teacher_refit"] = maps.pop("critic_teacher")
    check_stages(
        {
            "engine_report": {
                "executed_in_rust": True,
                "stages": maps,
                "python_retained_operations": ["diagnostic_battery"],
            }
        },
        mode,
        terms,
    )
    check_hashes(
        {
            "critic": out["weights"]["critic"],
            "vi_history": out["vi_history"],
            "validation": out["validation"],
            "history": out["history"],
        },
        mode,
    )


@pytest.mark.parametrize("mode,cost,terms", CASES, ids=["-".join(c) for c in CASES])
def test_rust_cov15_joint_matrix(mode, cost, terms):
    p = dto(mode, cost, terms)
    if cost in ("unit-quadratic", "symbolic-quadratic"):
        for engine in ("python", "rust_wasm"):
            refuse(
                run(
                    p,
                    engine,
                    kernels=private() if engine == "rust_wasm" else None,
                    phase="actor" if mode == "refit-enum" else None,
                    weights={} if mode == "refit-enum" else None,
                ),
                "VALIDATION_ERROR",
            )
        return
    w = frozen(p) if mode == "refit-enum" else None
    orig = copy.deepcopy(w)
    options = {"phase": "actor", "weights": w} if w is not None else {}
    py = ok(run(p, "python", **options))
    rs = ok(run(p, kernels=private(), **options))
    assert w == orig
    if w is not None:
        assert py["weights"]["critic"] == rs["weights"]["critic"] == w["critic"]
    check_native(rs, mode, terms)
    check_hashes(
        {
            "critic": py["weights"]["critic"],
            "vi_history": py["vi_history"],
            "validation": py["validation"],
            "history": py["history"],
        },
        mode,
    )
    from control_lab.core.meshless import MeshlessProblem
    from control_lab.io.meshless import build_critic_snapshot

    for out in (py, rs):
        signed = build_critic_snapshot(MeshlessProblem.from_dict(p), out["weights"]["critic"])
        assert signed["critic_weights_hash"] == out["weights"]["critic_weights_hash"]
    compare(clean(py), clean(rs))
    for out in (py, rs):
        diagnostic = out["diagnostic"]
        assert diagnostic["decisions"] > 0
        if mode.endswith("enum"):
            assert diagnostic["action_selection"] == "enumeration"
            assert diagnostic["candidate_evaluations"] > 0
        else:
            assert "candidate_evaluations" not in diagnostic
        assert all(r["control_modes"][0] == "external" for r in diagnostic["runs"])


@pytest.fixture(scope="module")
def evidence():
    p = dto("joint-actor", "quadratic-zero", "RBCDE")
    out = ok(run(p, kernels=private()))
    return out["engine_provenance"]


def test_rust_cov15_joint_critic_only():
    p = dto("joint-actor", "unit-zero", "R")
    out = ok(run(p, phase="critic", kernels=private()))
    assert set(out["engine_provenance"]["stages"]) == {"critic_vi"} and "weights" not in out
    assert out["engine_provenance"]["operation_counts"]["rust_terminal_rows"] > 0


def test_rust_cov15_joint_legacy_with_weights():
    p = dto("refit-enum", "unit-zero", "RBCDE")
    w = frozen(p)
    out = ok(run(p, kernels=private(), weights=w))
    check_native(out, "refit-enum", "RBCDE")
    assert out["weights"]["critic"] == w["critic"]


def test_rust_cov15_joint_auto_python():
    p = dto("joint-actor", "unit-zero", "R")
    for engine in ("auto", "python", None):
        out = ok(run(p, engine, kernels=private()))
        assert not out.get("engine_provenance", {}).get("executed_in_rust", False)


def unsupported(terms):
    p = dto("joint-actor", "unit-zero", terms)
    out = ok(run(p, kernels=private()))
    prov = out["engine_provenance"]
    assert prov["fallback_reason"] == "main_method_uses_python_for_point_target"
    assert not prov["stages"]["critic_vi"]["executed_in_rust"]
    assert not prov["stages"]["actor_refine"]["executed_in_rust"]


def test_rust_cov15_joint_unsupported_de():
    unsupported("DE")


def test_rust_cov15_joint_unsupported_cde():
    unsupported("CDE")


def test_rust_cov15_joint_missing_marker():
    p = dto("joint-actor", "unit-zero", "R")
    k = private()
    k.pop("point_joint_vi_attempted")
    refuse(run(p, kernels=k))


def test_rust_cov15_joint_wrong_versions():
    p = dto("joint-actor", "unit-zero", "R")
    for val in (None, False, True, "1", 1.0, 2):
        k = private()
        k["point_joint_vi_version"] = val
        refuse(run(p, kernels=k))
    for val in (False, 1, "true", None):
        k = private()
        k["point_joint_vi_attempted"] = val
        refuse(run(p, kernels=k))


def test_rust_cov15_joint_partial_kernels():
    p = dto("joint-actor", "unit-zero", "R")
    for key in (
        "terminal_kernel",
        "domain_vi_fn",
        "vjp_fn",
        "network_forward",
        "network_vjp",
        "retained_rk4",
    ):
        k = private()
        (k if key in k else k["rust_kernels"]).pop(key)
        refuse(run(p, kernels=k))


def test_rust_cov15_joint_malformed_stage_flags(evidence):
    stage = copy.deepcopy(list(evidence["stages"].values()))
    r = route()
    for row in stage[:2]:
        for key in ("executed_in_rust", "wasm_available"):
            for val in (1, False, "true"):
                row[key] = val
                with pytest.raises(UnsupportedModelError):
                    r.require_execution(stage)
            row[key] = True


def test_rust_cov15_joint_misplaced_counts(evidence):
    stage = copy.deepcopy(list(evidence["stages"].values()))
    stage[0]["operation_counts"]["rust_e_terminal_rows"] = 1
    with pytest.raises(UnsupportedModelError):
        route().require_execution(stage)


def test_rust_cov15_joint_duplicate_stage(evidence):
    stage = list(evidence["stages"].values())
    with pytest.raises(UnsupportedModelError):
        route().require_execution([*stage, stage[0]])


def test_rust_cov15_joint_counter_aggregates(evidence):
    for key in (
        "rust_e_actor_raw_vjp_rows",
        "rust_d_rollout_rows",
        "rust_c_objective_saved_rk4_rows",
    ):
        stage = copy.deepcopy(list(evidence["stages"].values()))
        actor = next(s for s in stage if s["stage"] == "actor_refine")
        actor["operation_counts"][key] = 10**9
        with pytest.raises(UnsupportedModelError):
            route().require_execution(stage)

    # Coherent per-stage/top sums do not make impossible native work
    # authentic. Start with the actual positive RPC and mutate one fact.
    for stage_name, key, value in (
        ("critic_vi", "rust_actor_vjp_rows", 10**9),
        ("actor_refine", "rust_vi_compose_rows", 10**9),
        ("actor_refine", "rust_invented_rows", 1),
        ("critic_vi", "wasm_invented_rows", 1),
        ("critic_vi", "rust_actor_vjp_batches", 10**9),
        ("critic_vi", "rust_saved_rk4_rows", 10**9),
        ("actor_refine", "rust_score_rk4_batches", 10**9),
        ("actor_refine", "rust_actor_trajectory_batches", 10**9),
        ("actor_refine", "rust_actor_mlp_forward_rows", 10**9),
        ("critic_vi", "rust_terminal_rows", 10**9),
    ):
        p = copy.deepcopy(evidence)
        row = p["stages"][stage_name]["operation_counts"]
        p["operation_counts"][key] = p["operation_counts"].get(key, 0) + value - row.get(key, 0)
        row[key] = value
        stages = list(p["stages"].values())
        with pytest.raises(UnsupportedModelError):
            route().require_execution(stages)
        with pytest.raises(UnsupportedModelError):
            route().require_point_provenance(p, stages)

    # Real optional harmonic composition remains admitted, while a bounded
    # fabricated compose count on an adapter without this callback is refused.
    from control_lab.optimization.optimal_control.rust_bridge import compose_vi_adjoint_native

    k = private()
    k["rust_kernels"]["compose_fn"] = compose_vi_adjoint_native
    out = ok(run(dto("joint-actor", "quadratic-zero", "RBCDE"), kernels=k))
    p = out["engine_provenance"]
    stages = list(p["stages"].values())
    assert all(
        s["operation_counts"].get("rust_vi_compose_rows", 0) > 0
        for s in stages
        if s["stage"] != "diagnose"
    )
    route(kernels=k).require_point_provenance(p, stages)
    with pytest.raises(UnsupportedModelError):
        route().require_execution(stages)


def test_rust_cov15_joint_global_stage_sums(evidence):
    stage = list(evidence["stages"].values())
    p = copy.deepcopy(evidence)
    p["operation_counts"]["rust_terminal_rows"] += 1
    with pytest.raises(UnsupportedModelError):
        route().require_point_provenance(p, stage)
    for key, val in (("fallback_reason", None), ("wasm_available", 1), ("execution_verified", 1)):
        p = copy.deepcopy(evidence)
        p[key] = val
        with pytest.raises(UnsupportedModelError):
            route().require_point_provenance(p, stage)
    p = copy.deepcopy(evidence)
    p["stages"]["actor_refine"]["executed_in_rust"] = 1
    with pytest.raises(UnsupportedModelError):
        route().require_point_provenance(p, stage)


def test_rust_cov15_joint_e_fallback_no_credit():
    p = dto("joint-actor", "unit-zero", "RBCDE")
    k = private()
    native = k["rust_kernels"]["network_vjp"]

    def refused(*args, **kw):
        if args[-1] == 3:
            raise ValidationError("raw VJP recusado")
        return native(*args, **kw)

    k["rust_kernels"]["network_vjp"] = refused
    refuse(run(p, kernels=k))


def test_rust_cov15_joint_invalid_snapshot():
    p = dto("refit-enum", "unit-zero", "R")
    w = frozen(p)
    w["critic_weights_hash"] = "0" * 64
    refuse(run(p, kernels=private(), phase="actor", weights=w), "VALIDATION_ERROR")


def cancel_progress(p, stop_phase, **opts):
    seen = []

    def stopped():
        return any(s.get("phase") == stop_phase for s in seen)

    result = run(p, kernels=private(), progress=seen.append, cancel_check=stopped, **opts)
    assert stopped()
    refuse(result, "CANCELLED")


def test_rust_cov15_joint_joint_cancel_vi():
    cancel_progress(dto("joint-actor", "unit-zero", "R"), "vi")


def test_rust_cov15_joint_joint_cancel_actor():
    cancel_progress(dto("joint-actor", "unit-zero", "RBCDE"), "refinement")


def test_rust_cov15_joint_refit_cancel():
    p = dto("refit-enum", "unit-zero", "RBCDE")
    w = frozen(p)
    original = copy.deepcopy(w)
    cancel_progress(p, "refinement", phase="actor", weights=w)
    assert w == original


def test_rust_cov15_joint_retry_preserves_snapshot():
    p = dto("refit-enum", "unit-zero", "RBCDE")
    w = frozen(p)
    original = copy.deepcopy(w)
    cancel_progress(p, "refinement", phase="actor", weights=w)
    out = ok(run(p, kernels=private(), phase="actor", weights=w))
    check_native(out, "refit-enum", "RBCDE")
    assert w == original and out["weights"]["critic"] == w["critic"]
