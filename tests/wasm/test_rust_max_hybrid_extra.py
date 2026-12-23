"""Five bounded functional MAX17A witnesses; never speed/Auto proof."""

from copy import deepcopy
from dataclasses import replace
import hashlib
import json
import math
import os
from pathlib import Path
from uuid import uuid4

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.diagnostics import ValidationError
from scripts.browser_harness import browser_harness  # noqa: F401
from tests.performance.rust_cov_python_baseline import uniform_case
from tests.performance.test_rust_cov_profiles import profile_fixture
from tests.unit.f6.test_optimal_control_adaptive_tensor import adaptive_problem
from tests.wasm import test_rust_cov15_adapt as adapt
from tests.wasm.test_rust_cov15_joint import (
    exact_wire,
    frozen_digest,
    normalize_network,
    portable_hash,
    scientific_compare,
    typed_problem,
)

ENGINES = ("python", "rust_wasm")
CASES = (
    "adaptive3-tolerance",
    "adaptive4-refused",
    "adaptive5-refused",
    "vi20d8-joint",
    "vi20d8-refit",
)
HASHES = {
    "adaptive3-tolerance": "f20b381330c737e1b80a6fe06dc5810016a3fc428186f2c998cbb67af62ebad1",
    "adaptive4-refused": "1813c832a185e151cea88171ac2861d31df6b5153d0d828e515a2da037e62886",
    "adaptive5-refused": "fc07c68ef064f491504d9f52797006ab6708d9723ac2c7a90e57a5c6fee4cf7a",
    "vi20d8-joint": "0b5eb1a0ef389e57e3d4e7e1359e40a0bef44b73e79e1d9aa01958ce4b14a005",
    "vi20d8-refit": "0b5eb1a0ef389e57e3d4e7e1359e40a0bef44b73e79e1d9aa01958ce4b14a005",
}


def sha(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def payload(case):
    if case == "adaptive3-tolerance":
        # Accepted aligned integrator witness; prospectively chose 0.09 between
        # Python coarse 0.09246 and level-one 0.08333, before paired Worker run.
        return replace(adaptive_problem(3), max_refinements=None, adaptive_tolerance=0.09).to_dict()
    if case in ("adaptive4-refused", "adaptive5-refused"):
        p = uniform_case(int(case[8]))
        p["grid"]["kind"] = "adaptive"
        p["options"] = {"max_refinements": None, "adaptive_tolerance": 0.09}
        return p
    # Historical BOX20D8 exact coupled plant and short battery; increase
    # topology to PERF14x14 and 768/96 points above parameter cap, keep three updates.
    p = profile_fixture(20, "harmonic_vi", gn=False)
    p.update(actor_hidden_layers=[14, 14], critic_hidden_layers=[14, 14])
    p["training"].update(points=768, validation_points=96, batch_size=64)
    p["actor_loss"] = {
        "horizon": 2,
        "pretrain": {"epochs": 1, "weights": {"r": 1}},
        "refinement": {"epochs": 1, "weights": {"r": 0.3, "b": 0.7, "c": 1.1, "d": 1.3, "e": 0.4}},
    }
    # Worker receives JSON, not NumPy scalars from fixture's np.sin starts.
    # Preserve the exact serialized DTO and all numeric values; no comparator
    # relaxation, rounding, coercion of strings/bools, or changed workload.
    wire = json.loads(json.dumps(p, allow_nan=False))
    assert sha(wire) == sha(p)
    return wire


def test_max17a_extra_roster():
    assert set(HASHES) == set(CASES)
    for case in CASES:
        dto = payload(case)
        assert sha(dto) == HASHES[case]
        if case.endswith("refused"):
            with pytest.raises(ValidationError) as info:
                OptimalControlProblem.from_dict(dto)
            assert info.value.parameters["field"] == "grid.kind"
        elif case.startswith("adaptive"):
            p = OptimalControlProblem.from_dict(dto)
            assert p.max_refinements is None and p.adaptive_tolerance == 0.09
        else:
            p = MeshlessProblem.from_dict(dto)
            assert (len(p.states), len(p.actions)) == (20, 8)
            assert p.training.points == 768 and p.training.updates == 3
    assert payload("vi20d8-joint") == payload("vi20d8-refit")
    dto = payload("vi20d8-joint")
    observed = json.loads(json.dumps(MeshlessProblem.from_dict(dto).to_dict(), allow_nan=False))
    typed_problem(observed, dto)
    initial = dto["test_battery"]["initial_states"][0]
    assert all(type(value) is float for value in initial)
    exact_wire(observed["test_battery"]["initial_states"][0], initial)
    # A one-ULP mutation must still fail the exact wire contract; normalization
    # only models the existing JSON transport representation.
    tampered = deepcopy(observed)
    tampered["test_battery"]["initial_states"][0][0] = math.nextafter(initial[0], math.inf)
    assert sha(tampered) != sha(observed)
    with pytest.raises(AssertionError):
        typed_problem(tampered, dto)
    with pytest.raises(AssertionError):
        exact_wire(tampered["test_battery"]["initial_states"][0], initial)


def request(h, operation, p, engine, **args):
    rid = str(uuid4())
    # Equal UI deadline for both engines; no timing claim.
    timeout = 900000 if operation == "meshless_train" else 120000
    r = h.rpc(
        dict(
            api_version="1.0",
            request_id=rid,
            project_id="max17a-extra",
            project_revision=0,
            operation="optimal_control." + operation,
            payload=dict(problem=deepcopy(p), engine=engine, **args),
            options={},
            timeout_policy={"hard_timeout_ms": timeout},
        )
    )
    assert r["request_id"] == rid
    return r


def emit(case, summary):
    directory = Path(os.environ["MAX17A_EXTRA_PRIVATE_RECEIPTS"])
    assert directory.is_dir()
    row = {
        "case": case,
        "dto_sha256": HASHES[case],
        "science": "passed",
        "promotion_evidence": False,
        "timing_evidence": False,
        **summary,
    }
    with (directory / (case + ".json")).open("x") as target:
        json.dump(row, target, sort_keys=True, allow_nan=False)


def counters(out):
    return {
        name: {
            k: v
            for k, v in stage["operation_counts"].items()
            if k.startswith(("rust_", "python_")) and type(v) is int and 0 <= v <= 2**53 - 1
        }
        for name, stage in out["engine_provenance"]["stages"].items()
    }


def adaptive_case(h, case, p):
    if case.endswith("refused"):
        for engine in ENGINES:
            r = request(h, "prepare", p, engine)
            assert r["result"] is None and r["error"]["code"] == "VALIDATION_ERROR"
            assert r["error"]["parameters"]["field"] == "grid.kind"
        emit(
            case,
            {
                "outcome": "typed_refusal",
                "reason": "adaptive supports 1–3 states only",
                "rpc_count": 2,
            },
        )
        return
    probes = [[0.25, 0.5, 0.5], [0.75, 0.5, 0.5]]
    arms = {}
    for engine in ENGINES:
        r = request(h, "solve", p, engine)
        solve = adapt.reduced(r, True)
        out = solve["result"]
        adapt.solve_contract(solve)
        adapt.assert_observed_problem(out["problem"], p)
        adapt.strict_provenance(out, engine, "solve")
        assert out["adaptive_status"] == "indicator_tolerance"
        history = out["adaptive_history"]
        assert len(history) >= 2 and history[0]["sampled_defect"] > 0.09
        assert history[-1]["sampled_defect"] <= 0.09
        assert [x["level"] for x in history] == list(range(len(history)))
        assert history[-1]["nodes"] > history[0]["nodes"]
        traces = []
        for x in probes:
            trace = adapt.reduced(
                request(
                    h,
                    "rollout",
                    p,
                    engine,
                    solution_token=r["result"]["solution_token"],
                    initial_state=x,
                    horizon=0.75,
                    step=0.0625,
                ),
                False,
            )
            adapt.trajectory_contract(trace, p, out["actions"], x, False)
            adapt.strict_provenance(trace["result"], engine, "rollout")
            traces.append(trace)
        arms[engine] = (solve, traces)
    py, rs = (arms[e] for e in ENGINES)
    adapt.compare_grid(py[0], rs[0])
    for x, y in zip(py[1], rs[1], strict=True):
        adapt.compare_rollout(x, y)
    emit(
        case,
        {
            "outcome": "indicator_tolerance",
            "rpc_count": 6,
            "levels": [
                {k: x[k] for k in ("level", "nodes", "sampled_defect")}
                for x in rs[0]["result"]["adaptive_history"]
            ],
            "rust_principal": counters(rs[0]["result"]),
        },
    )


def training_result(response, p, engine, *, snapshot=None):
    assert response["status"] in ("success", "warning") and response["error"] is None
    out = response["result"]
    typed = typed_problem(out["problem"], p)
    actor, critic = (normalize_network(out["weights"][k]) for k in ("actor", "critic"))
    w = out["weights"]
    assert w["weights_hash"] == out["weights_hash"] == portable_hash([actor, critic])
    assert w["synthesis_hash"] == typed.synthesis_hash
    assert w["critic_config_hash"] == typed.critic_config_hash
    assert w["critic_weights_hash"] == portable_hash(critic)
    digest = frozen_digest(critic)
    assert out["validation"]["critic_hash"] == digest
    assert out["history"] and all(row["critic_hash"] == digest for row in out["history"])
    if snapshot is not None:
        exact_wire(w["critic"], snapshot["critic"])
        assert w["critic_weights_hash"] == snapshot["critic_weights_hash"]
        assert out["vi_history"] == [{"stop_reason": "reused_critic", "critic_hash": digest}]
    else:
        assert [x["epoch"] for x in out["vi_history"]] == list(range(1, typed.training.updates + 1))
        assert out["vi_history"][-1]["final_critic_hash"] == digest
    assert (
        typed.battery_hash(w["weights_hash"])
        == out["diagnostic_hash"]
        == out["diagnostic"]["battery_hash"]
    )
    exact_wire(out["workspace_snapshot"]["snapshot"], w)
    assert set(out["history"][-1]["terms"]) == set("RBCDE")
    for row in out["history"][-1]["terms"].values():
        assert set(row) == {"value", "weighted", "gradient_norm", "invalid"}
        assert all(type(v) in (float, int) and math.isfinite(v) for v in row.values())
        assert row["gradient_norm"] >= 0
    assert (
        out["diagnostic"]["executed"]
        == out["diagnostic"]["requested"]
        == len(p["test_battery"]["initial_states"])
    )
    for run, x in zip(out["diagnostic"]["runs"], p["test_battery"]["initial_states"], strict=True):
        exact_wire(run["initial_state"], x)
        assert run["actions"] and len(run["states"]) == len(run["actions"]) + 1
        assert np.isfinite(run["states"]).all() and np.isfinite(run["actions"]).all()
        assert np.all(np.abs(np.asarray(run["actions"])) <= 1 + 1e-8)
    prov = out["engine_provenance"]
    assert prov["engine_requested"] == engine and prov["execution_verified"] is True
    assert prov["executed_in_rust"] is (engine == "rust_wasm")
    if engine == "rust_wasm":
        assert prov["engine_effective"] == "hybrid"
        stage = prov["stages"]["critic_teacher" if snapshot is not None else "critic_vi"][
            "operation_counts"
        ]
        assert stage["rust_vi_rows"] > 0
        actor = prov["stages"]["actor_refine"]["operation_counts"]
        assert all(
            actor.get(k, 0) > 0
            for k in (
                "rust_actor_mlp_vjp_rows",
                "rust_score_rk4_rows",
                "rust_actor_trajectory_rows",
            )
        )
    else:
        assert prov["engine_effective"] == "python"
        assert not any(k.startswith("rust_") and v > 0 for k, v in prov["operation_counts"].items())
    return out


def vi_case(h, case, p):
    refit = case.endswith("refit")
    snapshot = None
    if refit:
        r = request(h, "meshless_train", p, "python", phase="critic")
        assert r["status"] in ("success", "warning") and r["error"] is None
        precursor = r["result"]
        assert "diagnostic" not in precursor and "weights" not in precursor
        snapshot = deepcopy(precursor["critic_snapshot"])
        assert snapshot["critic_config_hash"] == MeshlessProblem.from_dict(p).critic_config_hash
        assert snapshot["critic_weights_hash"] == portable_hash(
            normalize_network(snapshot["critic"])
        )
    results = []
    for engine in ENGINES:
        extra = {"phase": "actor", "weights": snapshot} if refit else {}
        r = request(h, "meshless_train", p, engine, **extra)
        results.append(training_result(r, p, engine, snapshot=snapshot))
    py, rs = results
    for field in ("actor", "critic"):
        scientific_compare(py["weights"][field], rs["weights"][field], (field,))
    for field in ("history", "vi_history", "validation", "diagnostic"):
        scientific_compare(py[field], rs[field], (field,))
    emit(
        case,
        {
            "outcome": "functional_hybrid",
            "rpc_count": 2 + int(refit),
            "frozen_critic": refit,
            "actor_terms": sorted(rs["history"][-1]["terms"]),
            "rust_principal": counters(rs),
        },
    )


@pytest.mark.parametrize("case", CASES, ids=CASES)
def test_max17a_extra_worker(browser_harness, case):  # noqa: F811
    p = payload(case)
    assert sha(p) == HASHES[case]
    if case.startswith("adaptive"):
        adaptive_case(browser_harness, case, p)
    else:
        vi_case(browser_harness, case, p)
