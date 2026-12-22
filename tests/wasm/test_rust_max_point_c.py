"""Independent F9 real-Worker C-point witness producer; no manufactured gold data."""

import copy
import hashlib
import json
import os
import subprocess
from pathlib import Path
from uuid import uuid4

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.io.meshless import validate_refit_critic
from scripts.browser_harness import DIST, browser_harness as real_browser_harness
from tests.unit.f6.test_ellipsoid_vi_rb_native import refit_problem
from tests.unit.f6.test_rust_cov_gpi import compare
from tests.unit.f7.rust_cov_route_browser import send
from tests.unit.f7.rust_point_vi_absent_browser import impaired_wasm  # noqa: F401

PROFILES = [(terminal, terms) for terminal in ("zero", "quadratic") for terms in ("C", "RBC")]
C_NATIVE = {
    "rust_c_visited_domain_rk4_rows",
    "rust_c_objective_saved_rk4_rows",
    "rust_c_actor_mlp_vjp_rows",
    "rust_c_terminal_rows",
    "rust_c_objective_terminal_rows",
}
ACTOR_NATIVE = {
    "rust_domain_rk4_rows",
    "rust_saved_rk4_rows",
    "rust_terminal_rows",
    "rust_actor_mlp_forward_rows",
    "rust_actor_mlp_vjp_rows",
}
SCIENCE = ("history", "vi_history", "diagnostic", "target_lqr")
DROP = {
    "task_id",
    "request_id",
    "project_id",
    "training_seconds",
    "mean_actor_latency_seconds",
    "mean_decision_latency_seconds",
    "max_decision_latency_seconds",
}


def problem_for(terminal, terms):
    dto = refit_problem(terminal, terms).to_dict()
    dto["actor_loss"]["refinement"]["weights"] = {
        t.lower(): {"R": 0.3, "B": 0.7, "C": 1.1, "D": 0.4, "E": 0.2}[t] for t in terms
    }
    return json.loads(canonical(dto))


def clean(value):
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items() if k not in DROP}
    if isinstance(value, list):
        return [clean(v) for v in value]
    return value


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def artifact_identity():
    """Attest all packaged assets against a separately supplied run pin."""
    expected = json.loads(Path(os.environ["CONTROLLAB_MAX11D_PIN"]).read_text())
    assert set(expected) == {"source_sha", "source_tree", "manifest_sha256"}
    manifest = DIST / "release-manifest.json"
    data = json.loads(manifest.read_bytes())
    entries = {a["path"]: a for a in data["assets"]}
    assert len(entries) == len(data["assets"])
    for name, entry in entries.items():
        relative = Path(name)
        assert not relative.is_absolute() and ".." not in relative.parts
        f = DIST / relative
        assert f.is_file() and not f.is_symlink() and f.resolve().is_relative_to(DIST.resolve())
        assert f.stat().st_size == entry["size"] and sha(f) == entry["sha256"], name
    files = {
        "worker_sha256": "worker/pyodide_worker.js",
        "wasm_sha256": "wasm/optimal_control_rust.wasm",
        "app_sha256": "app/main.js",
    }
    wheels = [
        name for name in entries if name.startswith("wheels/control_lab-") and name.endswith(".whl")
    ]
    assert len(wheels) == 1
    files["wheel_sha256"] = wheels[0]
    subprocess.run(["git", "diff", "--exit-code"], check=True, capture_output=True)
    subprocess.run(
        [
            "git",
            "ls-files",
            "--error-unmatch",
            "tests/wasm/test_rust_max_point_c.py",
            "tests/performance/test_rust_max_point_c_evidence.py",
        ],
        check=True,
        capture_output=True,
    )
    actual = {
        "source_tree": subprocess.check_output(["git", "write-tree"], text=True).strip(),
        "source_sha": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "manifest_sha256": sha(manifest),
    }
    assert actual == expected, "build differs from separately frozen source/tree/manifest"
    return {
        **actual,
        **{k: entries[name]["sha256"] for k, name in files.items()},
        "asset_count": len(entries),
    }


@pytest.fixture(scope="module", autouse=True)
def attested_build():
    artifact_identity()


@pytest.fixture
def browser_harness():
    # Function scope prevents an open sync Playwright loop when an impaired fixture starts.
    yield from real_browser_harness.__wrapped__()


def reduced(response):
    if response["result"] is None:
        error = response.get("error")
        return {"status": response["status"], "error": clean(error), "result": None}
    out = response["result"]
    fields = (
        "critic_snapshot",
        "weights",
        "weights_hash",
        "diagnostic_hash",
        "history",
        "vi_history",
        "diagnostic",
        "validation",
        "transition_failures",
        "target_lqr",
        "seed",
        "engine_provenance",
    )
    return {
        "status": response["status"],
        "error": clean(response.get("error")),
        "result": clean({k: out[k] for k in fields if k in out}),
    }


def record(h, case, data):
    # Only synthetic profile data and public numerical RPC fields. Never emit request/lease IDs.
    directory = Path(os.getenv("CONTROLLAB_MAX11D_EVIDENCE", "reports/max11d-point-c"))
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


def frozen_from(row):
    assert row["critic"]["error"] is None
    frozen = row["critic"]["result"]["critic_snapshot"]
    no_native(row["critic"]["result"], "python")
    assert digest(
        validate_refit_critic(MeshlessProblem.from_dict(row["payload"]), frozen)
    ) == digest(frozen["critic"])
    assert digest(frozen) == row["frozen_snapshot_sha256"]
    return frozen


def count_totals(p):
    assert isinstance(p["stages"], dict) and p["stages"]
    totals = {}
    for name, stage in p["stages"].items():
        assert stage["stage"] == name
        assert stage["engine_requested"] == p["engine_requested"]
        counts = stage["operation_counts"]
        assert isinstance(counts, dict)
        assert all(type(n) is int and n >= 0 for n in counts.values())
        assert stage["executed_in_rust"] is any(
            v > 0 for k, v in counts.items() if k.startswith(("rust_", "wasm_"))
        )
        for key, value in counts.items():
            totals[key] = totals.get(key, 0) + value
    assert totals == p["operation_counts"]  # build_execution_provenance sums stages exactly
    assert all(type(n) is int and n >= 0 for n in p["operation_counts"].values())
    return totals


def no_native(out, requested):
    p = out["engine_provenance"]  # immediate RPC always contains provenance, including legacy
    assert p["engine_requested"] == requested and p["engine_effective"] == "python"
    assert p["execution_verified"] is True and p["executed_in_rust"] is False
    assert not any(v for k, v in count_totals(p).items() if k.startswith(("rust_", "wasm_")))
    for stage in p["stages"].values():
        assert stage["engine_effective"] == "python" and stage["executed_in_rust"] is False


def assert_auxiliary_only(out):
    """Historic point fallback: Python teacher/actor; native terminal and replay only."""
    p = out["engine_provenance"]
    reason = "main_method_uses_python_for_point_target"
    assert p["engine_requested"] == "rust_wasm" and p["engine_effective"] == "hybrid"
    assert p["execution_verified"] is True and p["executed_in_rust"] is True
    assert p["wasm_available"] is True and p["fallback_reason"] == reason
    totals = count_totals(p)
    stages = p["stages"]
    assert set(stages) == {"critic_teacher", "actor_refine", "terminal_evaluation", "diagnose"}
    allowed_native = {
        "critic_teacher": set(),
        "actor_refine": set(),
        "terminal_evaluation": {"rust_terminal_rows", "rust_terminal_batches"},
        "diagnose": {"rust_sim_rows", "rust_sim_batches", "rust_sim_ok_rows"},
    }
    for name, stage in stages.items():
        counts = stage["operation_counts"]
        observed = {k for k, v in counts.items() if v and k.startswith(("rust_", "wasm_"))}
        assert observed == allowed_native[name], (name, observed)
        if name in ("critic_teacher", "actor_refine"):
            assert stage["engine_effective"] == "python" and stage["executed_in_rust"] is False
            assert stage["fallback_reason"] == reason
        else:
            assert stage["engine_effective"] == "hybrid" and stage["executed_in_rust"] is True
            assert stage["fallback_reason"] is None
    terminal = stages["terminal_evaluation"]["operation_counts"]
    diagnostic = stages["diagnose"]["operation_counts"]
    assert 0 < terminal["rust_terminal_batches"] <= terminal["rust_terminal_rows"]
    assert 0 < diagnostic["rust_sim_batches"] <= diagnostic["rust_sim_rows"]
    assert 0 < diagnostic["rust_sim_ok_rows"] <= diagnostic["rust_sim_rows"]
    assert not any(
        v for k, v in totals.items() if k.startswith(("rust_c_", "rust_actor_", "rust_gn_"))
    )


def assert_critic(out, frozen):
    assert out["weights"]["critic"] == frozen["critic"]
    for k in ("critic_weights_hash", "critic_config_hash"):
        assert out["weights"][k] == frozen[k]


def assert_rust(out):
    p = out["engine_provenance"]
    assert p["engine_requested"] == "rust_wasm" and p["engine_effective"] == "hybrid"
    assert p["execution_verified"] is True and p["executed_in_rust"] is True
    totals = count_totals(p)
    assert not any(v for k, v in totals.items() if k.startswith("rust_gn_"))
    stages = p["stages"]
    assert "critic_vi" not in stages
    for name in ("critic_teacher", "actor_refine"):
        assert stages[name]["executed_in_rust"] and stages[name]["fallback_reason"] is None
    teacher = stages["critic_teacher"]["operation_counts"]
    assert all(
        teacher.get(k, 0) > 0
        for k in ("rust_domain_rk4_rows", "rust_saved_rk4_rows", "rust_terminal_rows")
    )
    actor = stages["actor_refine"]["operation_counts"]
    assert all(actor.get(k, 0) > 0 for k in ACTOR_NATIVE | C_NATIVE), actor
    for subcount, aggregate in (
        ("rust_c_visited_domain_rk4_rows", "rust_domain_rk4_rows"),
        ("rust_c_objective_saved_rk4_rows", "rust_saved_rk4_rows"),
        ("rust_c_actor_mlp_vjp_rows", "rust_actor_mlp_vjp_rows"),
        ("rust_c_terminal_rows", "rust_terminal_rows"),
        ("rust_c_objective_terminal_rows", "rust_c_terminal_rows"),
    ):
        assert 0 < actor[subcount] <= actor[aggregate], (subcount, aggregate, actor)
    assert (
        actor["rust_c_visited_domain_rk4_rows"]
        <= actor["c_visited_completed_rk4_rows"]
        <= actor["rust_domain_rk4_rows"]
    )
    for name in ("critic_teacher", "diagnose"):
        assert not any(stages[name]["operation_counts"].get(k, 0) for k in C_NATIVE)
    assert not stages["diagnose"]["executed_in_rust"]


def check_runs(payload, diagnostic):
    assert (
        diagnostic["executed"]
        == diagnostic["requested"]
        == len(payload["test_battery"]["initial_states"])
    )
    assert diagnostic["runs"]
    for initial, r in zip(
        payload["test_battery"]["initial_states"], diagnostic["runs"], strict=True
    ):
        assert r["initial_state"] == initial and r["states"][0] == initial
        assert len(r["states"]) == len(r["times"]) == len(r["actions"]) + 1
        assert len(r["actions"]) > 0 and np.isfinite(r["actions"]).all()
        assert np.isfinite(r["states"]).all() and np.isfinite(r["times"]).all()
        assert np.all(np.asarray(r["states"]) >= [a["lower"] for a in payload["states"]])
        assert np.all(np.asarray(r["states"]) <= [a["upper"] for a in payload["states"]])
        assert np.all(np.diff(r["times"]) > 0)
        assert np.all(np.asarray(r["actions"]) >= [a["lower"] for a in payload["actions"]])
        assert np.all(np.asarray(r["actions"]) <= [a["upper"] for a in payload["actions"]])
        assert r["transition_status"] in (
            None,
            "domain_exit",
            "invalid_cost",
            "invalid_action",
            "numerical_failure",
        )
        for key in ("reached", "stayed", "window_completed", "final_in_target", "uninterrupted"):
            assert type(r[key]) is bool
        assert r["window_completed"] == (
            r["reached"] and r["stop_reason"] == "observation_complete"
        )
        assert r["stop_reason"] == r["reason"]
        exits, returns = r["exits"], r["returns"]
        assert type(exits) is int and type(returns) is int and exits >= returns >= 0
        assert (
            np.isfinite(r["outside_time"])
            and 0 <= r["outside_time"] <= payload["test_battery"]["post_contact_window"]
        )
        assert r["stayed"] == (r["window_completed"] and exits == 0)
        assert r["uninterrupted"] == r["stayed"]
        assert r["final_in_target"] == (r["reached"] and exits == returns)
        assert (r["arrival_cost"] is not None) == r["reached"]
        assert (r["arrival_time"] is not None) == r["reached"]
        assert (r["terminal_cost"] is not None) == r["reached"]
        assert np.isfinite(r["final_target_value"]) and r["final_target_value"] >= 0
        assert np.isfinite(r["max_distance"]) and r["max_distance"] >= 0
        labels = r["control_modes"]
        assert len(labels) == len(r["actions"]) and set(labels) <= {"lqr", "external"}
        assert r["switches"] == sum(a != b for a, b in zip(labels[:-1], labels[1:], strict=True))
        if r["reached"]:
            assert r["arrival_time"] in r["times"]
            assert np.isfinite(r["arrival_cost"]) and r["arrival_cost"] >= 0
            assert np.isfinite(r["terminal_cost"]) and r["terminal_cost"] >= 0
        else:
            assert exits == returns == 0 and r["outside_time"] == 0
    assert diagnostic["arrived"] == sum(r["reached"] for r in diagnostic["runs"])
    assert diagnostic["windows_completed"] == sum(r["window_completed"] for r in diagnostic["runs"])
    assert diagnostic["uninterrupted"] == sum(r["stayed"] for r in diagnostic["runs"])


def check_history(payload, out):
    assert all(k in out for k in SCIENCE + ("weights", "validation"))
    expected = payload["actor_loss"]["refinement"]
    active = {k.upper(): v for k, v in expected["weights"].items() if v > 0}
    assert out["history"] and len(out["history"]) == expected["epochs"]
    assert len(out["vi_history"]) == 1 and out["vi_history"][0]["stop_reason"] == "reused_critic"
    critic_hash = out["vi_history"][0]["critic_hash"]
    assert critic_hash
    for i, row in enumerate(out["history"], 1):
        assert row["phase"] == "refinement" and row["iteration"] == i
        assert row["critic_hash"] == critic_hash and set(row["terms"]) == set(active)
        for name, term in row["terms"].items():
            assert set(term) == {"value", "weighted", "gradient_norm", "invalid"}
            assert all(np.isfinite(v) for v in term.values())
            assert term["gradient_norm"] >= 0 and term["invalid"] >= 0
            assert term["weighted"] == pytest.approx(
                active[name] * term["value"], abs=1e-8, rel=1e-8
            )
    val = out["validation"]
    assert (
        0 <= val["admissible"] <= val["points"]
        and val["points"] == payload["training"]["validation_points"]
    )
    assert val["critic_hash"] == critic_hash and val["vi_evaluations"] >= 0


def outputs_equal(payload, frozen, reference, actual):
    for out in (reference, actual):
        assert_critic(out, frozen)
        check_runs(payload, out["diagnostic"])
        check_history(payload, out)
    for key in ("actor", "critic"):
        compare(reference["weights"][key], actual["weights"][key])
    # Battery hash derives from raw floating weights and need not be bitwise across engines.
    for key in SCIENCE + ("validation", "transition_failures", "seed"):
        if key not in reference and key not in actual:
            continue
        if key == "diagnostic":
            compare(
                {k: v for k, v in reference[key].items() if k != "battery_hash"},
                {k: v for k, v in actual[key].items() if k != "battery_hash"},
            )
        else:
            compare(reference[key], actual[key])


def accepted(response):
    assert response["error"] is None and response["result"] is not None, response
    return response["result"]


def validate(row):
    case = row["case"]
    assert row["payload_sha256"] == digest(row["payload"])
    frozen = frozen_from(row)
    assert digest(row["frozen_after"]) == row["frozen_snapshot_sha256"]
    assert row["frozen_after"] == frozen
    if case.startswith("positive-"):
        terminal, terms = case.removeprefix("positive-").split("-")
        assert row["payload"] == problem_for(terminal, terms)
        assert row["order"] == ["python", "rust_wasm", "auto", "legacy"]
        py, rs, auto, legacy = (accepted(row[k]) for k in row["order"])
        assert py["engine_provenance"]["engine_requested"] == "python"
        no_native(py, "python")
        assert_rust(rs)
        no_native(auto, "auto")
        no_native(legacy, "python")
        for out in (rs, auto, legacy):
            outputs_equal(row["payload"], frozen, py, out)
    elif case.startswith("negative-"):
        assert row["order"] == ["python", "rust_wasm", "auto"]
        assert row["payload"] == problem_for("quadratic", "RBC")
        failed = row["forced"]
        assert row["wasm_http_hit_count"] > 0
        assert failed["result"] is None and failed["error"]["code"] == "UNSUPPORTED_MODEL"
        assert failed["error"]["parameters"]["reason"] == "wasm_unavailable"
        retry = accepted(row["auto_retry"])
        no_native(retry, "auto")
        assert_critic(retry, frozen)
        py = accepted(row["python_reference"])
        no_native(py, "python")
        outputs_equal(row["payload"], frozen, py, retry)
    elif case == "cancel-retry":
        assert row["order"] == ["cancelled_rust", "python", "retry_rust"]
        expected = problem_for("quadratic", "C")
        expected["actor_loss"]["refinement"]["epochs"] = 3
        assert row["payload"] == expected
        assert row["cancel"]["accepted"] and row["cancel"]["completed"] >= 1
        failure = row["cancel"]["response"]
        assert failure["result"] is None and failure["error"]["code"] == "CANCELLED"
        rs = accepted(row["retry"])
        assert_rust(rs)
        assert_critic(rs, frozen)
        py = accepted(row["python_reference"])
        no_native(py, "python")
        outputs_equal(row["payload"], frozen, py, rs)
    elif case == "unsupported":
        assert row["order"] == ["CD-python", "CD-rust_wasm", "CE-python", "CE-rust_wasm"]
        assert row["payload"] == problem_for("quadratic", "C")
        assert set(row["unsupported"]) == {"CD", "CE"}
        for terms, witness in row["unsupported"].items():
            p = problem_for("quadratic", terms)
            assert witness["payload"] == p and witness["payload_sha256"] == digest(p)
            out = accepted(witness["forced"])
            py = accepted(witness["python"])
            assert_auxiliary_only(out)
            no_native(py, "python")
            assert (
                out["engine_provenance"]["fallback_reason"]
                == "main_method_uses_python_for_point_target"
            )
            outputs_equal(p, frozen, py, out)
    else:
        raise AssertionError(case)


@pytest.mark.parametrize("terminal,terms", PROFILES)
def test_rust_max_point_c_positive(browser_harness, terminal, terms):  # noqa: F811
    h = browser_harness
    p = problem_for(terminal, terms)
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
        f"positive-{terminal}-{terms}",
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


def test_rust_max_point_c_missing(impaired_wasm):  # noqa: F811
    h, mode, hits = impaired_wasm
    p = problem_for("quadratic", "RBC")
    critic = reduced(send(h, "meshless_train", p, "python", phase="critic"))
    frozen = copy.deepcopy(accepted(critic)["critic_snapshot"])
    initial = digest(frozen)
    py = reduced(send(h, "meshless_train", p, "python", phase="actor", weights=frozen))
    forced = reduced(send(h, "meshless_train", p, "rust_wasm", phase="actor", weights=frozen))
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
                "auto_retry": retry,
                "order": ["python", "rust_wasm", "auto"],
                "python_reference": py,
                "wasm_http_hit_count": len(hits),
            },
        )
    )


def test_rust_max_point_c_cancel(browser_harness):  # noqa: F811
    h = browser_harness
    p = problem_for("quadratic", "C")
    p["actor_loss"]["refinement"]["epochs"] = 3
    critic = reduced(send(h, "meshless_train", p, "python", phase="critic"))
    frozen = copy.deepcopy(accepted(critic)["critic_snapshot"])
    initial = digest(frozen)
    req = {
        "api_version": "1.0",
        "request_id": str(uuid4()),
        "project_id": "max11d-f9",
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


def test_rust_max_point_c_other_losses_auxiliary_only(browser_harness):  # noqa: F811
    h = browser_harness
    p = problem_for("quadratic", "C")
    critic = reduced(send(h, "meshless_train", p, "python", phase="critic"))
    frozen = copy.deepcopy(accepted(critic)["critic_snapshot"])
    initial = digest(frozen)
    unsupported = {}
    for terms in ("CD", "CE"):
        q = problem_for("quadratic", terms)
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
                "order": ["CD-python", "CD-rust_wasm", "CE-python", "CE-rust_wasm"],
            },
        )
    )
