"""Exact real-Worker joint VI/refit enum roster; no timing or auxiliary-credit claim."""

import copy
import hashlib
import struct
from itertools import product

import numpy as np
import pytest

from scripts.browser_harness import browser_harness  # noqa: F401
from tests.unit.f6.test_rust_cov_gpi import compare
from tests.unit.f7.rust_cov_route_browser import result, send
from tests.unit.f7.rust_point_c_browser import C_COUNTS
from tests.unit.f7.rust_point_d_browser import D_BOUNDS, D_FUSED
from tests.unit.f7.rust_point_e_browser import E_COUNTS, E_TOTALS, point_e
from tests.unit.f7.rust_point_rb_browser import PHYSICAL, same_critic

MODES = ("joint-actor", "joint-enum", "refit-enum")
COSTS = (
    "unit-zero",
    "quadratic-zero",
    "quadratic-quadratic",
    "symbolic-zero",
    "unit-quadratic",
    "symbolic-quadratic",
)
TERMS = ("R", "B", "RB", "C", "RBC", "D", "RBCD", "E", "RBCDE")
CASES = tuple(product(MODES, COSTS, TERMS))
TERM_COUNTERS = {*C_COUNTS, *D_BOUNDS, D_FUSED, *E_COUNTS, *E_TOTALS}
# Physical counts legitimately emitted by the point VI objective. Teacher
# search counters do not belong to actor_refine; actor MLP/score counts do
# not belong to critic_vi/critic_teacher (or the host diagnostic).
PHYSICAL_COUNTS = {
    "rust_domain_rk4_batches",
    "rust_domain_rk4_rows",
    "rust_vi_batches",
    "rust_vi_rows",
    "rust_vi_compose_rows",
    "rust_saved_rk4_rows",
    "rust_actor_vjp_batches",
    "rust_actor_vjp_rows",
    "rust_terminal_batches",
    "rust_terminal_rows",
}
TEACHER_COUNTS = PHYSICAL_COUNTS
ACTOR_COUNTS = PHYSICAL_COUNTS | {
    "rust_actor_mlp_forward_batches",
    "rust_actor_mlp_forward_rows",
    "rust_actor_mlp_vjp_batches",
    "rust_actor_mlp_vjp_rows",
}


def active_actor_counts(terms):
    allowed = set(ACTOR_COUNTS)
    if "C" in terms:
        allowed.update(C_COUNTS)
    if "D" in terms:
        allowed.update(
            (
                *D_BOUNDS,
                D_FUSED,
                "rust_actor_mlp_param_vjp_rows",
                "rust_actor_mlp_input_vjp_rows",
                "rust_actor_trajectory_batches",
                "rust_actor_trajectory_rows",
            )
        )
    if "E" in terms:
        allowed.update((*E_COUNTS, *E_TOTALS, "rust_score_rk4_batches"))
    return allowed


def joint_problem(mode, cost_mode, terms):
    cost, terminal = cost_mode.split("-")
    p = point_e("quadratic" if cost == "quadratic" else "unit", terminal, terms)
    if cost == "symbolic":
        p["cost"] = "1+0.1*x0*x0+0.03*u0*u0"
    p["test_battery"]["action_selection"] = "enumeration" if mode.endswith("enum") else "actor"
    # Exact F6 exterior starts. Old starts were inside the resolved ellipse
    # and bypassed actor and enumerative controls entirely.
    p["test_battery"]["initial_states"] = [[0.8, 0.6, 0, 0, 0, 0], [-0.8, -0.6, 0, 0, 0, 0]]
    return p


def verify_hashes(out, refit):
    critic = out["weights"]["critic"]
    params = [
        np.asarray(x, dtype="<f8")
        for pair in zip(critic["weights"], critic["biases"], strict=True)
        for x in pair
    ]
    digest = hashlib.sha256(b"ControlLab frozen harmonic critic v1\0")
    digest.update(struct.pack("<Q", len(params)))
    for a in params:
        digest.update(struct.pack("<Q", a.ndim))
        for d in a.shape:
            digest.update(struct.pack("<Q", d))
        digest.update(a.tobytes(order="C"))
    final = digest.hexdigest()
    last = out["vi_history"][-1]
    if refit:
        assert last == {"stop_reason": "reused_critic", "critic_hash": final}
    else:
        assert last["stop_reason"] == "epoch_limit"
        assert last["final_critic_hash"] == final
        assert last["final_teacher_evaluations"] > 0
        assert [row["epoch"] for row in out["vi_history"]] == [1, 2]
        assert all(
            row["train_evaluations"] > 0 and row["validation_evaluations"] > 0
            for row in out["vi_history"]
        )
    assert out["validation"]["critic_hash"] == final
    assert out["history"]
    assert all(row["critic_hash"] == final for row in out["history"])


def comparable(value):
    # Validate exact hashes within each arm, compare independent floating
    # point results with the historical numerical comparator, not SHA equality.
    if isinstance(value, dict):
        return {
            k: comparable(v)
            for k, v in value.items()
            if k
            not in {
                "critic_hash",
                "final_critic_hash",
                "battery_hash",
                "mean_decision_latency_seconds",
                "mean_actor_latency_seconds",
            }
        }
    if isinstance(value, list):
        return [comparable(v) for v in value]
    return value


def compare_training(py, rs, frozen=None):
    for out in (py, rs):
        verify_hashes(out, frozen is not None)
        # On the JS wire integral floats are numbers, so canonical Python
        # JSON hash reconstruction is not valid here. Require exact binding
        # in the result and its portable snapshot, and validate critic FP64
        # bytes independently above.
        digest = out["diagnostic_hash"]
        assert isinstance(digest, str) and len(digest) == 64
        assert all(ch in "0123456789abcdef" for ch in digest)
        assert digest == out["diagnostic"]["battery_hash"]
        assert digest == out["workspace_snapshot"]["diagnostic"]["battery_hash"]
        if frozen is not None:
            same_critic(out, frozen)
    for part in ("actor", "critic"):
        compare(py["weights"][part], rs["weights"][part])
    for key in ("history", "vi_history", "validation", "diagnostic"):
        compare(comparable(py[key]), comparable(rs[key]))
    for key in ("x", "u", "p", "k", "rho", "a", "b"):
        np.testing.assert_allclose(
            py["target_lqr"][key], rs["target_lqr"][key], atol=1e-8, rtol=1e-8
        )


def assert_success_envelope(response):
    assert response["error"] is None
    assert response["status"] in {"success", "warning"}
    assert response["api_version"] == "1.0"
    assert response["project_id"] == "cov13-route" and response["project_revision"] == 0
    assert response["provenance"]["algorithm"] == "optimal_control.meshless_train"
    out = response["result"]
    assert isinstance(out, dict)
    assert out["engine_provenance"]["task_id"] == response["request_id"]
    if "diagnostic" in out:
        status = out["diagnostic"]["status"]
        assert status in {"completed_with_issues", "completed_without_issues"}
        assert out["workspace_snapshot"]["diagnostic"]["status"] == status
    return out


def compare_envelopes(left, right):
    py, rs = assert_success_envelope(left), assert_success_envelope(right)
    assert left["status"] == right["status"]
    assert left["warnings"] == right["warnings"]
    assert left["assumptions"] == right["assumptions"]
    assert left["diagnostics"] == right["diagnostics"]
    assert py.get("status") == rs.get("status")
    if "diagnostic" in py:
        assert py["diagnostic"]["status"] == rs["diagnostic"]["status"]
        assert (
            py["workspace_snapshot"]["diagnostic"]["status"]
            == rs["workspace_snapshot"]["diagnostic"]["status"]
        )
    return py, rs


def assert_control_response(response, requested="python", *, refit=False, critic_only=False):
    out = assert_success_envelope(response)
    p = out["engine_provenance"]
    fallback = None if requested == "python" else "auto_profile_not_promoted"
    assert requested in ("python", "auto")
    assert p["engine_requested"] == requested and p["engine_effective"] == "python"
    assert p["execution_verified"] is True
    assert p["wasm_available"] is False and p["executed_in_rust"] is False
    assert p["mixed_path"] is False and p["fallback_reason"] == fallback
    stages = p["stages"]
    expected = {"critic_teacher" if refit else "critic_vi"}
    if not critic_only:
        expected.add("actor_refine")
    assert set(stages) == expected
    summed = {}
    for name, stage in stages.items():
        assert stage["stage"] == name and stage["task_id"] == p["task_id"]
        assert stage["engine_requested"] == requested and stage["engine_effective"] == "python"
        assert stage["wasm_available"] is False and stage["executed_in_rust"] is False
        assert stage["mixed_path"] is False and stage["fallback_reason"] == fallback
        for key, count in stage["operation_counts"].items():
            assert not key.startswith(("rust_", "wasm_", "bridge_"))
            assert type(count) is int and count >= 0
            summed[key] = summed.get(key, 0) + count
    assert all(type(v) is int and v >= 0 for v in p["operation_counts"].values())
    assert p["operation_counts"] == summed
    return out


def frozen_critic(h, p):
    response = send(h, "meshless_train", p, "python", phase="critic")
    out = assert_control_response(response, critic_only=True)
    assert out["critic_snapshot"] and "weights" not in out and "diagnostic" not in out
    return out["critic_snapshot"]


def assert_forged_wire_refusal(h, p):
    forged = send(
        h, "meshless_train", p, "rust_wasm", point_joint_vi_attempted=True, point_joint_vi_version=1
    )
    assert forged["status"] == "failure" and forged["result"] is None
    assert forged["error"]["code"] == "VALIDATION_ERROR"
    assert forged["error"]["parameters"]["field"] == "payload"
    return forged


def assert_stage(stage, *, principal):
    assert stage["engine_requested"] == "rust_wasm"
    assert stage["wasm_available"] is True
    counts = stage["operation_counts"]
    assert all(type(v) is int and v >= 0 for v in counts.values())
    rust = any(k.startswith(("rust_", "wasm_")) and v > 0 for k, v in counts.items())
    host = any(k.startswith("python_") and v > 0 for k, v in counts.items())
    assert stage["executed_in_rust"] is rust is principal
    assert stage["mixed_path"] is (rust and host)
    assert stage["engine_effective"] == (
        "hybrid" if rust and host else "rust_wasm" if rust else "python"
    )
    assert stage["fallback_reason"] == (None if principal else "not_dispatched_to_wasm")
    return counts


def assert_physical_counts(counts, allowed):
    assert not {k for k in counts if k.startswith(("rust_", "wasm_"))} - allowed
    saved = counts.get("rust_saved_rk4_rows", 0)
    vjp = counts.get("rust_actor_vjp_rows", 0)
    vi = counts.get("rust_vi_rows", 0)
    domain = counts.get("rust_domain_rk4_rows", 0)
    assert 0 <= saved <= vjp <= vi <= domain
    assert vjp + counts.get("vjp_rejected_rows", 0) <= vi
    assert counts.get("rust_vi_compose_rows", 0) <= vi
    # Completed physical calls cannot exceed their row counts.
    for stem, width in (
        ("rust_domain_rk4", 128),
        ("rust_vi", 128),
        ("rust_actor_vjp", 128),
        ("rust_terminal", 8192),
        ("rust_actor_mlp_forward", 512),
        ("rust_actor_mlp_vjp", 512),
        ("rust_actor_trajectory", 128),
        ("rust_score_rk4", 128),
    ):
        batch = counts.get(stem + "_batches", 0)
        rows = counts.get(stem + "_rows", 0)
        assert batch <= rows <= width * batch
    assert counts.get("rust_actor_vjp_batches", 0) <= counts.get("rust_vi_batches", 0)
    assert counts.get("rust_vi_batches", 0) + counts.get("rust_score_rk4_batches", 0) <= counts.get(
        "rust_domain_rk4_batches", 0
    )
    assert (
        vi + counts.get("rust_score_rk4_rows", 0) + counts.get("rust_c_visited_domain_rk4_rows", 0)
        <= domain
    )
    assert counts.get("rust_d_rollout_rows", 0) <= vi


def assert_worker_callbacks(teacher, actor):
    # Physical trace and science counters have distinct semantics. Point
    # ellipsoid disables native greedy orchestration; after actor forward
    # the bridge remains in its actor trace bucket during final teacher
    # validation. Reconcile completed physical rows across the entire RPC,
    # not counterfeit stage-local bridge attribution. The F6/F1 scientific
    # stage maps independently identify teacher vs actor.
    for counts in (teacher, actor):
        assert counts["bridge_copy_bytes"] > 0
        assert counts["bridge_measured_us"] >= 0
        for name in (
            "rk4",
            "retained_rk4",
            "vjp",
            "retained_vjp",
            "greedy",
            "gn",
            "greedy_callback",
            "gn_callback",
            "compose",
            "forward",
            "networkVjp",
            "trajectory",
        ):
            calls = counts.get(f"bridge_{name}_calls", 0)
            rows = counts.get(f"bridge_{name}_rows", 0)
            assert (calls == 0) == (rows == 0) and calls <= rows

    def total(key):
        return teacher.get(key, 0) + actor.get(key, 0)

    assert (
        0
        < total("rust_domain_rk4_rows")
        <= total("bridge_rk4_rows") + total("bridge_retained_rk4_rows")
    )
    assert (
        0
        < total("rust_actor_vjp_rows")
        <= total("bridge_vjp_rows") + total("bridge_retained_vjp_rows")
    )
    assert 0 < total("rust_saved_rk4_rows") <= total("bridge_retained_vjp_rows")
    assert teacher["bridge_retained_rk4_rows"] > 0 and teacher["bridge_retained_vjp_rows"] > 0
    assert not teacher.get("bridge_forward_rows", 0) and not teacher.get(
        "bridge_networkVjp_rows", 0
    )
    assert actor["bridge_forward_rows"] >= actor["rust_actor_mlp_forward_rows"] > 0
    assert actor["bridge_networkVjp_rows"] >= actor["rust_actor_mlp_vjp_rows"] > 0
    assert total("bridge_greedy_calls") == total("rust_greedy_calls") == 0


def assert_composed_joint(out, mode, terms):
    prov = out["engine_provenance"]
    assert prov["execution_verified"] is True
    assert prov["executed_in_rust"] is True and prov["wasm_available"] is True
    assert prov["engine_requested"] == "rust_wasm" and prov["engine_effective"] == "hybrid"
    assert prov["fallback_reason"] == "not_dispatched_to_wasm"
    stages = prov["stages"]
    teacher_name = "critic_teacher" if mode == "refit-enum" else "critic_vi"
    assert set(stages) == {teacher_name, "actor_refine", "diagnose"}
    assert all(
        stage["stage"] == name and stage["task_id"] == prov["task_id"]
        for name, stage in stages.items()
    )
    assert prov["mixed_path"] is True
    teacher = assert_stage(stages[teacher_name], principal=True)
    actor = assert_stage(stages["actor_refine"], principal=True)
    diag = assert_stage(stages["diagnose"], principal=False)
    assert_physical_counts(teacher, TEACHER_COUNTS)
    assert_physical_counts(actor, active_actor_counts(terms))
    assert_worker_callbacks(teacher, actor)

    assert all(teacher[k] > 0 for k in (*PHYSICAL, "rust_actor_vjp_rows"))
    assert not teacher.get("rust_actor_mlp_vjp_rows")
    assert not any(k.startswith(("rust_", "wasm_", "bridge_")) for k in diag)
    assert not any(teacher.get(k, 0) or diag.get(k, 0) for k in TERM_COUNTERS)
    assert bool(teacher.get("python_vi_iterations")) == (mode != "refit-enum")
    assert actor["rust_actor_mlp_forward_rows"] > 0 and actor["rust_actor_mlp_vjp_rows"] > 0
    assert bool(actor.get("rust_domain_rk4_rows")) == bool(set(terms) & set("BCDE"))
    assert bool(actor.get("rust_saved_rk4_rows")) == bool(set(terms) & set("BCD"))
    assert bool(actor.get("rust_terminal_rows")) == bool(set(terms) & set("BCDE"))
    for letter, fields in (("C", C_COUNTS), ("D", D_BOUNDS), ("E", E_COUNTS)):
        assert all(bool(actor.get(k, 0)) == (letter in terms) for k in fields)
    c_bounds = {
        "rust_c_visited_domain_rk4_rows": "rust_domain_rk4_rows",
        "rust_c_objective_saved_rk4_rows": "rust_saved_rk4_rows",
        "rust_c_actor_mlp_vjp_rows": "rust_actor_mlp_vjp_rows",
        "rust_c_terminal_rows": "rust_terminal_rows",
        "rust_c_objective_terminal_rows": "rust_c_terminal_rows",
    }
    for k, upper in c_bounds.items():
        if "C" in terms:
            assert 0 < actor[k] <= actor[upper]
    for c, d, total in (
        ("rust_c_visited_domain_rk4_rows", "rust_d_rollout_rows", "rust_domain_rk4_rows"),
        ("rust_c_objective_saved_rk4_rows", "rust_d_retained_vjp_rows", "rust_saved_rk4_rows"),
        ("rust_c_terminal_rows", "rust_d_terminal_rows", "rust_terminal_rows"),
    ):
        assert actor.get(c, 0) + actor.get(d, 0) <= actor.get(total, 0)
    assert (
        actor.get("rust_actor_mlp_input_vjp_rows", 0)
        + actor.get("rust_actor_mlp_param_vjp_rows", 0)
        + actor.get("rust_c_actor_mlp_vjp_rows", 0)
        <= actor["rust_actor_mlp_vjp_rows"]
    )
    for k, upper in D_BOUNDS.items():
        if "D" in terms:
            assert 0 < actor[k] <= actor[upper]
    if "D" in terms:
        assert (
            0
            <= actor.get(D_FUSED, 0)
            <= min(
                actor.get("rust_actor_trajectory_rows", 0),
                actor["rust_d_actor_input_vjp_rows"],
                actor["rust_d_retained_vjp_rows"],
            )
        )
    else:
        assert not actor.get(D_FUSED)
    if "E" in terms:
        score, raw, terminal = (actor[k] for k in E_COUNTS)
        admitted, attempted, raw_total = (actor[k] for k in E_TOTALS)
        assert 0 < score <= admitted <= attempted <= actor["rust_domain_rk4_rows"]
        assert 0 < score <= raw <= min(raw_total, actor["python_e_rng_rows"])
        assert terminal <= actor["rust_terminal_rows"]
        assert (
            attempted
            + actor.get("rust_c_visited_domain_rk4_rows", 0)
            + actor.get("rust_d_rollout_rows", 0)
            <= actor["rust_domain_rk4_rows"]
        )
        assert (
            terminal + actor.get("rust_c_terminal_rows", 0) + actor.get("rust_d_terminal_rows", 0)
            <= actor["rust_terminal_rows"]
        )
        assert (
            raw_total
            + actor.get("rust_actor_mlp_input_vjp_rows", 0)
            + actor.get("rust_actor_mlp_param_vjp_rows", 0)
            + actor.get("rust_c_actor_mlp_vjp_rows", 0)
            <= actor["rust_actor_mlp_vjp_rows"]
        )
    else:
        assert not any(actor.get(k, 0) for k in (*E_TOTALS, "rust_score_rk4_batches"))
    # Exact union+sums including keys only present in a single stage.
    summed = {}
    for counts in (teacher, actor, diag):
        for k, v in counts.items():
            summed[k] = summed.get(k, 0) + v
    assert all(type(v) is int and v >= 0 for v in prov["operation_counts"].values())
    assert prov["operation_counts"] == summed
    return actor


def assert_selector(p, out, selector):
    diagnostic = out["diagnostic"]
    target = out["target_lqr"]
    active = target["active"]
    matrix = np.asarray(target["p"])
    assert diagnostic["decisions"] > 0 and diagnostic["executed"] == len(
        p["test_battery"]["initial_states"]
    )
    for run, initial in zip(diagnostic["runs"], p["test_battery"]["initial_states"], strict=True):
        assert run["initial_state"] == initial
        e = np.asarray(initial)[active] - np.asarray(target["x"])[active]
        assert e @ matrix @ e > target["rho"]
        assert run["control_modes"][0] == "external" and run["actions"]
        if selector == "enumeration":
            # Exact grid catalog semantics rather than a coincident LQR action.
            for action, spec in zip(run["actions"][0], p["actions"], strict=True):
                points = diagnostic["action_points"]
                assert any(
                    abs(action - q) <= 1e-12
                    for q in np.linspace(spec["lower"], spec["upper"], points)
                )
    if selector == "enumeration":
        assert diagnostic["action_selection"] == "enumeration"
        assert diagnostic["candidate_evaluations"] > 0
    else:
        assert "candidate_evaluations" not in diagnostic


def matrix_case(h, mode, cost_mode, terms):
    """Return raw RPC results only in memory, for independently pinned F9 runner."""
    p = joint_problem(mode, cost_mode, terms)
    if cost_mode in ("unit-quadratic", "symbolic-quadratic"):
        # On refit negatives train a signed snapshot on the corresponding
        # valid zero-tail problem so JS signature validation cannot hide the
        # intended cost/terminal contract refusal.
        invalid_args = {}
        if mode == "refit-enum":
            valid = copy.deepcopy(p)
            valid["target"]["terminal_value"] = "zero"
            invalid_args = {"phase": "actor", "weights": frozen_critic(h, valid)}
        answers = [
            send(h, "meshless_train", p, engine, **invalid_args)
            for engine in ("python", "rust_wasm")
        ]
        for response in answers:
            assert response["status"] == "failure"
            assert response["error"]["code"] == "VALIDATION_ERROR"
            assert "quadrático" in response["error"]["message"]
            assert response["result"] is None
        return {"input": p, "responses": answers, "refit_args": invalid_args}
    frozen = frozen_critic(h, p) if mode == "refit-enum" else None
    original = copy.deepcopy(frozen)
    args = {"phase": "actor", "weights": frozen} if frozen else {}
    py_response = send(h, "meshless_train", p, "python", **args)
    rs_response = send(h, "meshless_train", p, "rust_wasm", **args)
    py, rs = compare_envelopes(py_response, rs_response)
    assert_control_response(py_response, refit=frozen is not None)
    assert_composed_joint(rs, mode, terms)
    compare_training(py, rs, frozen)
    if cost_mode == "symbolic-zero":
        assert isinstance(rs["problem"]["cost"], str)
        assert rs["problem"]["cost"] == py["problem"]["cost"]
    for out in (py, rs):
        assert_selector(p, out, "enumeration" if mode.endswith("enum") else "actor")
    assert frozen == original
    return {"input": p, "python": py, "rust_wasm": rs, "frozen": frozen}


@pytest.mark.parametrize("mode,cost_mode,terms", CASES, ids=["-".join(c) for c in CASES])
def test_rust_cov15_joint_matrix(browser_harness, mode, cost_mode, terms):  # noqa: F811
    matrix_case(browser_harness, mode, cost_mode, terms)


def test_rust_cov15_joint_critic_only(browser_harness):  # noqa: F811
    h = browser_harness
    p = joint_problem("joint-enum", "quadratic-quadratic", "RBCDE")
    prepared = result(send(h, "meshless_prepare", p, "rust_wasm"))
    assert "weights" not in prepared and "critic_snapshot" not in prepared
    assert not set(prepared["engine_capabilities"]["supported_stages"]) & {
        "vi",
        "actor",
        "critic_vi",
        "actor_refine",
    }
    py_response = send(h, "meshless_train", p, "python", phase="critic")
    rs_response = send(h, "meshless_train", p, "rust_wasm", phase="critic")
    py, rs = compare_envelopes(py_response, rs_response)
    assert_control_response(py_response, critic_only=True)
    stages = rs["engine_provenance"]["stages"]
    assert set(stages) == {"critic_vi"}
    assert all(assert_stage(stages["critic_vi"], principal=True)[k] > 0 for k in PHYSICAL)
    assert "weights" not in rs and "diagnostic" not in rs and rs["critic_snapshot"]
    compare(py["critic_snapshot"]["critic"], rs["critic_snapshot"]["critic"])


def test_rust_cov15_joint_legacy_with_weights(browser_harness):  # noqa: F811
    h = browser_harness
    p = joint_problem("refit-enum", "quadratic-quadratic", "RBCDE")
    frozen = frozen_critic(h, p)
    py_response = send(h, "meshless_train", p, "python", phase="actor", weights=frozen)
    rs_response = send(h, "meshless_train", p, "rust_wasm", weights=frozen)
    py, rs = compare_envelopes(py_response, rs_response)
    assert_control_response(py_response, refit=True)
    assert_composed_joint(rs, "refit-enum", "RBCDE")
    compare_training(py, rs, frozen)
    assert_selector(p, rs, "enumeration")


def test_rust_cov15_joint_auto_python(browser_harness):  # noqa: F811
    h = browser_harness
    # A healthy build must reject the private wire fields themselves, not
    # incidentally reject a valid ignored payload on an impaired backend.
    assert_forged_wire_refusal(h, joint_problem("joint-actor", "quadratic-zero", "RBCDE"))
    for mode in ("joint-actor", "joint-enum", "refit-enum"):
        p = joint_problem(mode, "quadratic-quadratic", "RBCDE")
        frozen = frozen_critic(h, p) if mode == "refit-enum" else None
        args = {"phase": "actor", "weights": frozen} if frozen else {}
        py_response = send(h, "meshless_train", p, "python", **args)
        assert_control_response(py_response, refit=frozen is not None)
        for engine in ("auto", None):
            auto_response = send(h, "meshless_train", p, engine, **args)
            py, out = compare_envelopes(py_response, auto_response)
            assert_control_response(
                auto_response, requested=engine or "python", refit=frozen is not None
            )
            compare_training(py, out, frozen)
            assert_selector(p, out, "enumeration" if mode.endswith("enum") else "actor")


def unsupported(h, terms):
    for mode in ("joint-actor", "joint-enum", "refit-enum"):
        p = joint_problem(mode, "quadratic-quadratic", terms)
        frozen = frozen_critic(h, p) if mode == "refit-enum" else None
        args = {"phase": "actor", "weights": frozen} if frozen else {}
        py_response = send(h, "meshless_train", p, "python", **args)
        rs_response = send(h, "meshless_train", p, "rust_wasm", **args)
        py, rs = compare_envelopes(py_response, rs_response)
        assert_control_response(py_response, refit=frozen is not None)
        prov = rs["engine_provenance"]
        assert prov["fallback_reason"] == "main_method_uses_python_for_point_target"
        for name in ("critic_teacher" if frozen else "critic_vi", "actor_refine"):
            assert prov["stages"][name]["executed_in_rust"] is False
            assert not any(
                k.startswith("rust_") and v
                for k, v in prov["stages"][name]["operation_counts"].items()
            )
        assert prov["stages"]["terminal_evaluation"]["operation_counts"]["rust_terminal_rows"] > 0
        compare_training(py, rs, frozen)


def test_rust_cov15_joint_unsupported_de(browser_harness):  # noqa: F811
    unsupported(browser_harness, "DE")


def test_rust_cov15_joint_unsupported_cde(browser_harness):  # noqa: F811
    unsupported(browser_harness, "CDE")


def test_rust_cov15_joint_enum_diagnostic(browser_harness):  # noqa: F811
    # Same seed/model/critic+actor training, deliberately different replay
    # selector. Neither diagnostic may borrow native training credits.
    h = browser_harness
    actor = matrix_case(h, "joint-actor", "quadratic-zero", "RBCDE")
    enumeration = matrix_case(h, "joint-enum", "quadratic-zero", "RBCDE")
    for engine in ("python", "rust_wasm"):
        for part in ("critic", "actor"):
            compare(actor[engine]["weights"][part], enumeration[engine]["weights"][part])
        assert enumeration[engine]["diagnostic"]["candidate_evaluations"] > 0
        assert "candidate_evaluations" not in actor[engine]["diagnostic"]
    # Comparator falsifiers on copies only (not Worker execution evidence).
    # A coherent top-level sum cannot legitimize an unknown native key, a
    # physically impossible VJP count or native work in the host diagnostic.
    for stage, key, increment in (
        ("actor_refine", "rust_unclassified_rows", 1),
        ("actor_refine", "rust_actor_vjp_rows", 10**9),
        ("diagnose", "rust_terminal_rows", 1),
        ("critic_vi", "rust_actor_mlp_forward_rows", 1),
        ("actor_refine", "rust_greedy_calls", 1),
    ):
        forged = copy.deepcopy(enumeration["rust_wasm"])
        prov = forged["engine_provenance"]
        counters = prov["stages"][stage]["operation_counts"]
        counters[key] = counters.get(key, 0) + increment
        totals = prov["operation_counts"]
        totals[key] = totals.get(key, 0) + increment
        with pytest.raises(AssertionError):
            assert_composed_joint(forged, "joint-enum", "RBCDE")
