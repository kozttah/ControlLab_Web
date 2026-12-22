"""Independent F9 real-Worker E-point witness producer; no manufactured gold data."""

import copy
import hashlib
import json
import os
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest


from scripts.browser_harness import browser_harness as real_browser_harness
from tests.unit.f6.test_ellipsoid_vi_rb_native import refit_problem
from tests.unit.f7.rust_cov_route_browser import send
from tests.unit.f7.rust_point_d_absent_browser import without_fusion  # noqa: F401
from tests.unit.f7.rust_point_vi_absent_browser import impaired_wasm  # noqa: F401
from tests.wasm.test_rust_max_point_d import outputs_equal, assert_no_principal, accepted
from tests.wasm.test_rust_max_point_c import (
    artifact_identity as c_identity,
    assert_critic,
    canonical,
    count_totals,
    digest,
    frozen_from,
    no_native,
    reduced,
    C_NATIVE,
    ACTOR_NATIVE,
)

PROFILES = [
    (cost, terminal, terms)
    for cost, terminal in [
        ("unit", "zero"),
        ("quadratic", "zero"),
        ("quadratic", "quadratic"),
        ("unit", "quadratic"),
    ]
    for terms in ("E", "RBCDE")
]
D_BOUNDS = {
    "rust_d_rollout_rows": "rust_domain_rk4_rows",
    "rust_d_retained_vjp_rows": "rust_saved_rk4_rows",
    "rust_d_actor_input_vjp_rows": "rust_actor_mlp_input_vjp_rows",
    "rust_d_actor_param_vjp_rows": "rust_actor_mlp_param_vjp_rows",
    "rust_d_terminal_rows": "rust_terminal_rows",
}
D_FUSED = "rust_d_trajectory_adjoint_rows"
C_BOUNDS = {
    "rust_c_visited_domain_rk4_rows": "rust_domain_rk4_rows",
    "rust_c_objective_saved_rk4_rows": "rust_saved_rk4_rows",
    "rust_c_actor_mlp_vjp_rows": "rust_actor_mlp_vjp_rows",
    "rust_c_terminal_rows": "rust_terminal_rows",
    "rust_c_objective_terminal_rows": "rust_c_terminal_rows",
}


def problem_for(cost, terminal, terms):
    dto = refit_problem("quadratic" if cost == "quadratic" else "zero", terms).to_dict()
    dto["target"]["terminal_value"] = terminal
    dto["actor_loss"]["refinement"]["weights"] = {
        t.lower(): {"R": 0.3, "B": 0.7, "C": 1.1, "D": 1.3, "E": 0.2}[t] for t in terms
    }
    return json.loads(canonical(dto))


def artifact_identity():
    identity = c_identity()
    expected = json.loads(Path(os.environ["CONTROLLAB_MAX11L_PIN"]).read_text())
    assert expected == {k: identity[k] for k in ("source_sha", "source_tree", "manifest_sha256")}
    pins = [Path(os.environ[f"CONTROLLAB_MAX11{x}_PIN"]).resolve() for x in ("D", "H", "L")]
    dirs = [Path(os.environ[f"CONTROLLAB_MAX11{x}_EVIDENCE"]).resolve() for x in ("D", "H", "L")]
    assert len(set(pins)) == len(set(dirs)) == 3
    assert not any(pin.is_relative_to(directory) for pin in pins for directory in dirs)
    assert all(json.loads(p.read_text()) == expected for p in pins)
    assert all(a != b and not a.is_relative_to(b) for a in dirs for b in dirs if a != b)
    subprocess.run(
        [
            "git",
            "ls-files",
            "--error-unmatch",
            "tests/wasm/test_rust_max_point_e.py",
            "tests/performance/test_rust_max_point_e_evidence.py",
            "tests/oracles/test_rust_max_point_e_oracle.py",
        ],
        check=True,
        capture_output=True,
    )
    return identity


@pytest.fixture(scope="module", autouse=True)
def attested_build():
    artifact_identity()


@pytest.fixture
def browser_harness():
    # Function scope prevents an open sync Playwright loop when an impaired fixture starts.
    yield from real_browser_harness.__wrapped__()


def record(h, case, data):
    # Only synthetic profile data and public numerical RPC fields. Never emit request/lease IDs.
    directory = Path(os.getenv("CONTROLLAB_MAX11L_EVIDENCE", "reports/max11l-point-e"))
    directory.mkdir(parents=True, exist_ok=True)
    row = {
        "case": case,
        "identity": artifact_identity(),
        "browser": h.version,
        "browser_kind": os.getenv("CONTROLLAB_BROWSER", "chromium"),
        **data,
    }
    row["payload_sha256"] = digest(row["payload"])
    # Complete serialized row identity is checked by the independent evidence test.
    path = directory / (case + ".json")
    assert not path.exists(), "use a fresh evidence directory; do not overwrite"
    raw = canonical(row) + b"\n"
    with path.open("xb") as handle:
        handle.write(raw)
    with path.with_suffix(".sha256").open("x") as handle:
        handle.write(hashlib.sha256(raw).hexdigest() + "\n")
    return row


def assert_e(out, terms, fused=True):
    p = out["engine_provenance"]
    assert p["engine_requested"] == "rust_wasm" and p["engine_effective"] == "hybrid"
    assert p["execution_verified"] is True and p["executed_in_rust"] is True
    assert p["wasm_available"] is True and p["fallback_reason"] == "not_dispatched_to_wasm"
    totals = count_totals(p)
    stages = p["stages"]
    assert set(stages) == {"critic_teacher", "actor_refine", "diagnose"}
    for name in ("critic_teacher", "actor_refine"):
        stage = stages[name]
        assert stage["engine_effective"] == "hybrid" and stage["executed_in_rust"] is True
        assert stage["fallback_reason"] is None
        assert stage["wasm_available"] is True
        assert all(
            stage["operation_counts"].get(k, 0) > 0
            for k in (
                ("rust_domain_rk4_rows", "rust_saved_rk4_rows", "rust_terminal_rows")
                if name == "critic_teacher" or terms == "RBCDE"
                else ("rust_domain_rk4_rows", "rust_terminal_rows")
            )
        )
    actor = stages["actor_refine"]["operation_counts"]
    assert all(
        actor.get(k, 0) > 0
        for k in (ACTOR_NATIVE if terms == "RBCDE" else ACTOR_NATIVE - {"rust_saved_rk4_rows"})
    ), actor
    e_keys = {"rust_e_score_rk4_rows", "rust_e_actor_raw_vjp_rows", "rust_e_terminal_rows"}
    assert {k for k, v in actor.items() if v and k.startswith("rust_e_")} == e_keys
    assert all(actor[k] > 0 for k in e_keys)
    score, raw, terminal = (
        actor[k]
        for k in ("rust_e_score_rk4_rows", "rust_e_actor_raw_vjp_rows", "rust_e_terminal_rows")
    )
    admitted, attempted = actor["rust_score_admitted_rk4_rows"], actor["rust_score_rk4_rows"]
    raw_total = actor["rust_actor_mlp_raw_param_vjp_rows"]
    assert 0 < score <= admitted <= attempted <= actor["rust_domain_rk4_rows"]
    assert score <= raw <= raw_total and raw <= actor["python_e_rng_rows"]
    assert actor["python_e_return_rows"] > 0
    assert (
        terminal + actor.get("rust_c_terminal_rows", 0) + actor.get("rust_d_terminal_rows", 0)
        <= actor["rust_terminal_rows"]
    )
    assert (
        attempted
        + actor.get("rust_c_visited_domain_rk4_rows", 0)
        + actor.get("rust_d_rollout_rows", 0)
        <= actor["rust_domain_rk4_rows"]
    )
    assert (
        raw_total
        + actor.get("rust_actor_mlp_input_vjp_rows", 0)
        + actor.get("rust_actor_mlp_param_vjp_rows", 0)
        + actor.get("rust_c_actor_mlp_vjp_rows", 0)
        <= actor["rust_actor_mlp_vjp_rows"]
    )
    if terms == "E":
        assert not any(
            v
            for k, v in actor.items()
            if k.startswith(("rust_c_", "rust_d_"))
            or k
            in (
                "rust_saved_rk4_rows",
                "rust_actor_mlp_input_vjp_rows",
                "rust_actor_mlp_param_vjp_rows",
                "rust_actor_trajectory_rows",
            )
        )
    else:
        for key, bound in D_BOUNDS.items():
            assert 0 < actor[key] <= actor[bound], (key, actor)
        assert {k for k, v in actor.items() if v and k.startswith("rust_d_")} == (
            set(D_BOUNDS) | ({D_FUSED} if fused else set())
        )
        assert {k for k, v in actor.items() if v and k.startswith("rust_c_")} == (
            C_NATIVE if terms == "RBCDE" else set()
        )
        if terms == "RBCDE":
            for subcount, aggregate in C_BOUNDS.items():
                assert 0 < actor[subcount] <= actor[aggregate], (subcount, actor)
            assert (
                actor["rust_c_visited_domain_rk4_rows"]
                <= actor["c_visited_completed_rk4_rows"]
                <= actor["rust_domain_rk4_rows"]
            )
        for c_key, d_key, aggregate in (
            ("rust_c_visited_domain_rk4_rows", "rust_d_rollout_rows", "rust_domain_rk4_rows"),
            ("rust_c_objective_saved_rk4_rows", "rust_d_retained_vjp_rows", "rust_saved_rk4_rows"),
            ("rust_c_terminal_rows", "rust_d_terminal_rows", "rust_terminal_rows"),
        ):
            assert actor.get(c_key, 0) + actor[d_key] <= actor[aggregate]
        input_rows = actor["rust_actor_mlp_input_vjp_rows"]
        param = actor["rust_actor_mlp_param_vjp_rows"]
        total = actor["rust_actor_mlp_vjp_rows"]
        c_vjp = actor.get("rust_c_actor_mlp_vjp_rows", 0)
        assert input_rows + param + c_vjp <= total
        assert (
            actor["rust_d_actor_input_vjp_rows"] + actor["rust_d_actor_param_vjp_rows"] + c_vjp
            <= total
        )
        retained = actor["rust_d_retained_vjp_rows"]
        saved = actor["rust_saved_rk4_rows"]
        assert retained <= actor["rust_d_rollout_rows"]
        assert actor["rust_d_actor_param_vjp_rows"] <= retained
        assert param <= saved
        assert actor.get("rust_actor_trajectory_rows", 0) <= min(saved, input_rows)
        d_fused = actor.get(D_FUSED, 0)
        assert d_fused <= min(
            actor["rust_d_actor_input_vjp_rows"],
            retained,
            actor.get("rust_actor_trajectory_rows", 0),
        )
        assert bool(d_fused) == fused
        if not fused:
            assert actor.get("rust_actor_trajectory_rows", 0) == 0
    for name in ("critic_teacher", "diagnose"):
        assert not any(
            v
            for k, v in stages[name]["operation_counts"].items()
            if k.startswith(
                (
                    "rust_c_",
                    "rust_d_",
                    "rust_e_",
                    "rust_score_",
                    "rust_actor_mlp_raw_param_vjp_rows",
                    "rust_gn_",
                )
            )
        )
    assert not any(v for k, v in totals.items() if k.startswith("rust_gn_"))
    assert stages["diagnose"]["executed_in_rust"] is False
    assert stages["diagnose"]["wasm_available"] is True
    assert stages["diagnose"]["engine_effective"] == "python"
    assert stages["diagnose"]["fallback_reason"] == "not_dispatched_to_wasm"


def validate(row):
    case = row["case"]
    assert row["payload_sha256"] == digest(row["payload"])
    if case.startswith("matrix-refused-"):
        cost, terminal, terms = case.removeprefix("matrix-refused-").split("-")
        assert cost == "unit" and terminal == "quadratic" and terms in ("E", "RBCDE")
        assert row["payload"] == problem_for(cost, terminal, terms)
        assert row["order"] == ["python", "rust_wasm"]
        assert not any(
            k in row
            for k in ("critic", "frozen_after", "frozen_snapshot_sha256", "weights", "policy")
        )
        for engine in row["order"]:
            response = row[engine]
            assert response["status"] == "failure"
            assert response["result"] is None and response["error"]["code"] == "VALIDATION_ERROR"
            assert "quadrático" in response["error"]["message"]
        return

    accepted(row["critic"])
    frozen = frozen_from(row)
    assert digest(row["frozen_after"]) == row["frozen_snapshot_sha256"]
    assert row["frozen_after"] == frozen
    if case.startswith("positive-"):
        cost, terminal, terms = case.removeprefix("positive-").split("-")
        assert (cost, terminal, terms) in PROFILES and (cost, terminal) != ("unit", "quadratic")
        assert row["payload"] == problem_for(cost, terminal, terms)
        assert row["order"] == ["python", "rust_wasm", "auto", "legacy"]
        py, rs, auto, legacy = (accepted(row[k]) for k in row["order"])
        assert py["engine_provenance"]["engine_requested"] == "python"
        no_native(py, "python")
        assert_e(rs, terms)
        no_native(auto, "auto")
        no_native(legacy, "python")
        for out in (rs, auto, legacy):
            outputs_equal(row["payload"], frozen, py, out)
    elif case.startswith("negative-"):
        assert case.removeprefix("negative-") in (
            "missing_domain",
            "missing_terminal",
            "missing_retained_vjp",
            "404",
        )
        assert row["order"] == ["python", "rust_wasm", "forged", "auto"]
        assert row["payload"] == problem_for("quadratic", "quadratic", "RBCDE")
        failed = row["forced"]
        assert row["wasm_http_hit_count"] > 0
        assert failed["status"] == "failure"
        assert failed["result"] is None and failed["error"]["code"] == "UNSUPPORTED_MODEL"
        assert failed["error"]["parameters"]["reason"] == "wasm_unavailable"
        forged = row["forged"]
        assert (
            forged["status"] == "failure"
            and forged["result"] is None
            and forged["error"] is not None
        )
        retry = accepted(row["auto_retry"])
        no_native(retry, "auto")
        assert_critic(retry, frozen)
        py = accepted(row["python_reference"])
        no_native(py, "python")
        outputs_equal(row["payload"], frozen, py, retry)
    elif case == "cancel-retry":
        assert row["order"] == ["cancelled_rust", "python", "retry_rust"]
        expected = problem_for("quadratic", "quadratic", "E")
        expected["actor_loss"]["refinement"]["epochs"] = 3
        assert row["payload"] == expected
        assert row["cancel"]["accepted"] and row["cancel"]["completed"] >= 1
        failure = row["cancel"]["response"]
        assert failure["status"] == "failure"
        assert failure["result"] is None and failure["error"]["code"] == "CANCELLED"
        rs = accepted(row["retry"])
        assert_e(rs, "E")
        assert_critic(rs, frozen)
        py = accepted(row["python_reference"])
        no_native(py, "python")
        outputs_equal(row["payload"], frozen, py, rs)
    elif case == "optional-unfused":
        assert row["payload"] == problem_for("quadratic", "quadratic", "RBCDE")
        assert row["order"] == ["python", "rust_wasm"]
        assert row["wasm_http_hit_count"] > 0
        py, rs = (accepted(row[k]) for k in row["order"])
        no_native(py, "python")
        assert_e(rs, "RBCDE", fused=False)
        outputs_equal(row["payload"], frozen, py, rs)
    elif case == "unsupported":
        assert row["order"] == ["RE-python", "RE-rust_wasm", "BE-python", "BE-rust_wasm"]
        assert row["payload"] == problem_for("quadratic", "quadratic", "E")
        assert set(row["unsupported"]) == {"RE", "BE"}
        for terms, witness in row["unsupported"].items():
            p = problem_for("quadratic", "quadratic", terms)
            assert witness["payload"] == p and witness["payload_sha256"] == digest(p)
            out = accepted(witness["forced"])
            py = accepted(witness["python"])
            assert_no_principal(out)
            no_native(py, "python")
            outputs_equal(p, frozen, py, out)
    else:
        raise AssertionError(case)


@pytest.mark.parametrize("cost,terminal,terms", PROFILES)
def test_rust_max_point_e_positive(browser_harness, cost, terminal, terms):  # noqa: F811
    h = browser_harness
    p = problem_for(cost, terminal, terms)
    if (cost, terminal) == ("unit", "quadratic"):
        order = ["python", "rust_wasm"]
        arms = {
            engine: reduced(send(h, "meshless_train", p, engine, phase="critic"))
            for engine in order
        }
        validate(
            record(
                h,
                f"matrix-refused-{cost}-{terminal}-{terms}",
                {
                    "payload": p,
                    "order": order,
                    **arms,
                },
            )
        )
        return
    critic = reduced(send(h, "meshless_train", p, "python", phase="critic"))
    frozen = copy.deepcopy(accepted(critic)["critic_snapshot"])
    initial = digest(frozen)
    order = ["python", "rust_wasm", "auto", "legacy"]
    arms = {}
    for engine in order:
        arms[engine] = reduced(
            send(
                h,
                "meshless_train",
                p,
                None if engine == "legacy" else engine,
                phase="actor",
                weights=frozen,
            )
        )
    row = record(
        h,
        f"positive-{cost}-{terminal}-{terms}",
        {
            "payload": p,
            "critic": critic,
            "frozen_snapshot_sha256": initial,
            "frozen_after": frozen,
            "order": order,
            **arms,
        },
    )
    validate(row)


@pytest.mark.parametrize(
    "impaired_wasm",
    ["missing_domain", "missing_terminal", "missing_retained_vjp", "404"],
    indirect=True,
)
def test_rust_max_point_e_missing(impaired_wasm):  # noqa: F811
    h, mode, hits = impaired_wasm
    p = problem_for("quadratic", "quadratic", "RBCDE")
    critic = reduced(send(h, "meshless_train", p, "python", phase="critic"))
    frozen = copy.deepcopy(accepted(critic)["critic_snapshot"])
    initial = digest(frozen)
    py = reduced(send(h, "meshless_train", p, "python", phase="actor", weights=frozen))
    forced = reduced(send(h, "meshless_train", p, "rust_wasm", phase="actor", weights=frozen))
    forged = reduced(
        send(
            h,
            "meshless_train",
            p,
            "rust_wasm",
            phase="actor",
            weights=frozen,
            point_refit_e_attempted=True,
            point_refit_e_version=1,
        )
    )
    retry = reduced(send(h, "meshless_train", p, "auto", phase="actor", weights=frozen))
    validate(
        record(
            h,
            "negative-" + mode,
            {
                "payload": p,
                "critic": critic,
                "frozen_snapshot_sha256": initial,
                "frozen_after": frozen,
                "forced": forced,
                "forged": forged,
                "auto_retry": retry,
                "order": ["python", "rust_wasm", "forged", "auto"],
                "python_reference": py,
                "wasm_http_hit_count": len(hits),
            },
        )
    )


def test_rust_max_point_e_cancel(browser_harness):  # noqa: F811
    h = browser_harness
    p = problem_for("quadratic", "quadratic", "E")
    p["actor_loss"]["refinement"]["epochs"] = 3
    critic = reduced(send(h, "meshless_train", p, "python", phase="critic"))
    frozen = copy.deepcopy(accepted(critic)["critic_snapshot"])
    initial = digest(frozen)
    req = {
        "api_version": "1.0",
        "request_id": str(uuid4()),
        "project_id": "max11l-f9",
        "project_revision": 0,
        "operation": "optimal_control.meshless_train",
        "payload": {"problem": p, "phase": "actor", "engine": "rust_wasm", "weights": frozen},
        "options": {},
        "timeout_policy": {"hard_timeout_ms": 120000},
    }
    cancel = h.page.evaluate(
        """async req => {
      let completed=null, stop;
      const done=new Promise(resolve=>stop=resolve);
      const unsubscribe=app.client.subscribeMeshlessProgress(e=>{
        if(e.request_id!==req.request_id||e.progress.kind!=='meshless_train'||e.progress.completed<1||completed!==null)return;
        completed=e.progress.completed; stop(app.client.cancel(req.request_id,{forceTerminate:true}));
      });
      const response=await app.client.execute(req,{commitOnSuccess:false});
      unsubscribe(); return {completed,response,accepted:completed!==null&&await done};
    }""",
        req,
    )
    cancel["response"] = reduced(cancel["response"])
    py = reduced(send(h, "meshless_train", p, "python", phase="actor", weights=frozen))
    retry = reduced(send(h, "meshless_train", p, "rust_wasm", phase="actor", weights=frozen))
    validate(
        record(
            h,
            "cancel-retry",
            {
                "payload": p,
                "critic": critic,
                "frozen_snapshot_sha256": initial,
                "frozen_after": frozen,
                "cancel": cancel,
                "order": ["cancelled_rust", "python", "retry_rust"],
                "retry": retry,
                "python_reference": py,
            },
        )
    )


def test_rust_max_point_e_optional_unfused(without_fusion):  # noqa: F811
    h, hits = without_fusion
    p = problem_for("quadratic", "quadratic", "RBCDE")
    critic = reduced(send(h, "meshless_train", p, "python", phase="critic"))
    frozen = copy.deepcopy(accepted(critic)["critic_snapshot"])
    initial = digest(frozen)
    order = ["python", "rust_wasm"]
    arms = {
        engine: reduced(send(h, "meshless_train", p, engine, phase="actor", weights=frozen))
        for engine in order
    }
    validate(
        record(
            h,
            "optional-unfused",
            {
                "payload": p,
                "critic": critic,
                "frozen_snapshot_sha256": initial,
                "frozen_after": frozen,
                "order": order,
                "wasm_http_hit_count": len(hits),
                **arms,
            },
        )
    )


def test_rust_max_point_e_other_losses_auxiliary_only(browser_harness):  # noqa: F811
    h = browser_harness
    p = problem_for("quadratic", "quadratic", "E")
    critic = reduced(send(h, "meshless_train", p, "python", phase="critic"))
    frozen = copy.deepcopy(accepted(critic)["critic_snapshot"])
    initial = digest(frozen)
    unsupported = {}
    for terms in ("RE", "BE"):
        q = problem_for("quadratic", "quadratic", terms)
        unsupported[terms] = {
            "payload": q,
            "payload_sha256": digest(q),
            "python": reduced(
                send(h, "meshless_train", q, "python", phase="actor", weights=frozen)
            ),
            "forced": reduced(
                send(h, "meshless_train", q, "rust_wasm", phase="actor", weights=frozen)
            ),
        }
    validate(
        record(
            h,
            "unsupported",
            {
                "payload": p,
                "critic": critic,
                "frozen_snapshot_sha256": initial,
                "frozen_after": frozen,
                "unsupported": unsupported,
                "order": ["RE-python", "RE-rust_wasm", "BE-python", "BE-rust_wasm"],
            },
        )
    )
