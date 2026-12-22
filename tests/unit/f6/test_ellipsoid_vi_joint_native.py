"""Joint VI point composition, exact roster and frozen teacher/actor invariants."""

from itertools import product

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import ValidationError
from control_lab.optimization.optimal_control import actor_loss_train as training
from control_lab.optimization.optimal_control.harmonic_vi import frozen_critic
from control_lab.optimization.optimal_control.meshless_gpi import Network
from tests.unit.f6.test_ellipsoid_vi_d_native import D, matrix_problem
from tests.unit.f6.test_rust_cov_gpi import compare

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
WEIGHTS = dict(R=0.3, B=0.7, C=1.1, D=1.3, E=0.4)
CASES = tuple(product(MODES, COSTS, TERMS))


def problem(mode, cost_mode, terms):
    cost, terminal = cost_mode.split("-")
    p = matrix_problem("quadratic" if cost == "quadratic" else "unit", "zero", "D")
    dto = p.to_dict()
    dto["target"]["terminal_value"] = terminal
    if cost == "symbolic":
        dto["cost"] = "1+0.1*x0*x0+0.03*u0*u0"
    dto["actor_loss"]["refinement"]["weights"] = {k.lower(): WEIGHTS[k] for k in terms}
    dto["test_battery"]["action_selection"] = "enumeration" if mode.endswith("enum") else "actor"
    # The inherited starts both lie inside the actual synthesized LQR ellipse,
    # so they bypass the selected actor/enumeration rule. These are distinct
    # exterior starts for every admissible cost/terminal pair.
    dto["test_battery"]["initial_states"] = [[0.8, 0.6, 0, 0, 0, 0], [-0.8, -0.6, 0, 0, 0, 0]]
    return MeshlessProblem.from_dict(dto)


def kernels(mode, terms):
    out = {
        **D,
        "ellipsoid_refit_rb": set(terms) <= {"R", "B"},
        "ellipsoid_refit_c": "C" in terms,
        "ellipsoid_refit_d": "D" in terms,
        "ellipsoid_refit_e": "E" in terms,
    }
    if mode.startswith("joint"):
        out["ellipsoid_joint_vi"] = True
    return out


def train(p, mode, terms, **options):
    return training.train_harmonic_vi(
        p, engine="rust_wasm", rust_kernels=kernels(mode, terms), **options
    )


def hash_weights(weights):
    return frozen_critic(
        [
            np.asarray(x)
            for pair in zip(weights["weights"], weights["biases"], strict=True)
            for x in pair
        ]
    )[1]


def comparable(value):
    # Hashes authorize snapshots within an arm, not numerical equality of two
    # independently rounded critics. Validate each against its own weights.
    if isinstance(value, dict):
        return {
            k: comparable(v)
            for k, v in value.items()
            if k not in {"engine_report", "target_lqr", "critic_hash", "final_critic_hash"}
        }
    if isinstance(value, list):
        return [comparable(v) for v in value]
    return value


def check_hashes(result, mode):
    digest = hash_weights(result["critic"])
    last = result["vi_history"][-1]
    if mode.startswith("joint"):
        assert last["stop_reason"] == "epoch_limit"
        assert last["final_critic_hash"] == digest and last["final_teacher_evaluations"] > 0
        assert [h["epoch"] for h in result["vi_history"]] == [1, 2]
        assert all(
            h["train_evaluations"] and h["validation_evaluations"] for h in result["vi_history"]
        )
    else:
        assert last == {"stop_reason": "reused_critic", "critic_hash": digest}
    assert result["validation"]["critic_hash"] == digest
    assert all(h["critic_hash"] == digest for h in result["history"])


def check_stages(result, mode, terms):
    report = result["engine_report"]
    assert report["executed_in_rust"] is True
    stage = "critic_vi" if mode.startswith("joint") else "teacher_refit"
    assert set(report["stages"]) == {stage, "actor_refine"}
    critic, actor = report["stages"][stage], report["stages"]["actor_refine"]
    assert all(
        critic[k] > 0
        for k in (
            "rust_domain_rk4_rows",
            "rust_saved_rk4_rows",
            "rust_actor_vjp_rows",
            "rust_terminal_rows",
        )
    )
    assert not critic.get("rust_actor_mlp_vjp_rows")
    assert actor["rust_actor_mlp_forward_rows"] > 0 and actor["rust_actor_mlp_vjp_rows"] > 0
    assert bool(actor.get("rust_domain_rk4_rows")) == bool(set(terms) & set("BCDE"))
    assert bool(actor.get("rust_saved_rk4_rows")) == bool(set(terms) & set("BCD"))
    assert bool(actor.get("rust_terminal_rows")) == bool(set(terms) & set("BCDE"))
    for letter, keys in (
        (
            "C",
            (
                "rust_c_visited_domain_rk4_rows",
                "rust_c_objective_saved_rk4_rows",
                "rust_c_actor_mlp_vjp_rows",
                "rust_c_terminal_rows",
            ),
        ),
        (
            "D",
            (
                "rust_d_rollout_rows",
                "rust_d_retained_vjp_rows",
                "rust_d_actor_input_vjp_rows",
                "rust_d_actor_param_vjp_rows",
                "rust_d_terminal_rows",
            ),
        ),
        ("E", ("rust_e_score_rk4_rows", "rust_e_actor_raw_vjp_rows", "rust_e_terminal_rows")),
    ):
        for k in keys:
            assert bool(actor.get(k)) == (letter in terms) and k not in critic
    if "E" in terms:
        assert (
            0
            < actor["rust_e_score_rk4_rows"]
            <= actor["rust_score_admitted_rk4_rows"]
            <= actor["rust_score_rk4_rows"]
            <= actor["rust_domain_rk4_rows"]
        )
        assert (
            0
            < actor["rust_e_actor_raw_vjp_rows"]
            <= actor["rust_actor_mlp_raw_param_vjp_rows"]
            <= actor["rust_actor_mlp_vjp_rows"]
        )
        assert actor["rust_e_terminal_rows"] <= actor["rust_terminal_rows"]
    assert "diagnostic_battery" in report["python_retained_operations"]


@pytest.mark.parametrize("mode,cost_mode,terms", CASES, ids=["-".join(c) for c in CASES])
def test_rust_cov15_joint_matrix(mode, cost_mode, terms):
    if cost_mode in ("unit-quadratic", "symbolic-quadratic"):
        for engine in ("python", "rust_wasm"):
            with pytest.raises(ValidationError, match="quadrático"):
                training.train_harmonic_vi(
                    problem(mode, cost_mode, terms),
                    engine=engine,
                    rust_kernels=kernels(mode, terms) if engine == "rust_wasm" else None,
                )
        return
    p = problem(mode, cost_mode, terms)
    if cost_mode == "symbolic-zero":
        assert hasattr(p.cost, "ast") and not hasattr(p.cost, "state_reference")
    opts = {}
    if mode == "refit-enum":
        opts["critic_weights"] = training.train_harmonic_vi(p, critic_only=True)["critic"]
    expected = training.train_harmonic_vi(p, **opts)
    got = train(p, mode, terms, **opts)
    assert got["status"] == expected["status"] == "completed"
    check_hashes(expected, mode)
    check_hashes(got, mode)
    if opts:
        assert expected["critic"] == opts["critic_weights"] == got["critic"]
    compare(comparable(expected), comparable(got))
    check_stages(got, mode, terms)
    for result in (expected, got):
        diagnostic = result["diagnostic"]
        assert diagnostic["decisions"] > 0
        if mode.endswith("enum"):
            assert diagnostic["action_selection"] == "enumeration"
            assert diagnostic["candidate_evaluations"] > 0
        else:
            assert "candidate_evaluations" not in diagnostic
        assert all(row["control_modes"][0] == "external" for row in diagnostic["rows"])


def test_rust_cov15_joint_critic_only():
    p = problem("joint-actor", "unit-zero", "R")
    base = training.train_harmonic_vi(p, critic_only=True)
    current = kernels("refit-enum", "R")
    got = training.train_harmonic_vi(p, critic_only=True, engine="rust_wasm", rust_kernels=current)
    assert "actor" not in got and set(got["engine_report"]["stages"]) == {"critic_vi"}
    assert got["engine_report"]["stages"]["critic_vi"]["rust_terminal_rows"] > 0
    compare(comparable(base), comparable(got))


def test_rust_cov15_joint_joint_cancel_vi():
    p = problem("joint-actor", "unit-zero", "R")
    seen = []
    r = train(p, "joint-actor", "R", progress=seen.append, cancelled=lambda: bool(seen))
    assert seen[0]["phase"] == "vi" and r["status"] == "cancelled"
    assert r["diagnostic"]["executed"] == 0 and not r["history"]


def test_rust_cov15_joint_joint_cancel_actor():
    p = problem("joint-actor", "unit-zero", "RBCDE")
    seen = []

    def stopped():
        return any(s["phase"] == "refinement" for s in seen)

    r = train(p, "joint-actor", "RBCDE", progress=seen.append, cancelled=stopped)
    assert stopped() and r["status"] == "cancelled" and r["diagnostic"]["executed"] == 0


def test_rust_cov15_joint_missing_marker():
    p = problem("joint-actor", "unit-zero", "R")
    legacy = kernels("refit-enum", "R")
    got = training.train_harmonic_vi(p, engine="rust_wasm", rust_kernels=legacy)
    assert got["status"] == "completed" and not got["engine_report"]["executed_in_rust"]
    for malformed in (None, False, 1, "true"):
        with pytest.raises(ValidationError, match="capacidade interna"):
            training.train_harmonic_vi(
                p, engine="rust_wasm", rust_kernels={**legacy, "ellipsoid_joint_vi": malformed}
            )


def test_rust_cov15_joint_wrong_phase():
    p = problem("joint-actor", "unit-zero", "R")
    frozen = training.train_harmonic_vi(p, critic_only=True)["critic"]
    for opts in ({"critic_weights": frozen}, {"critic_only": True}):
        with pytest.raises(ValidationError, match="capacidade interna"):
            train(p, "joint-actor", "R", **opts)
    for mode in ("auto", "python"):
        with pytest.raises(ValidationError, match="capacidade interna"):
            training.train_harmonic_vi(p, engine=mode, rust_kernels=kernels("joint-actor", "R"))
    for terms in ("DE", "CDE"):
        with pytest.raises(ValidationError, match="Perdas não qualificadas"):
            train(problem("joint-actor", "unit-zero", terms), "joint-actor", terms)


def test_rust_cov15_joint_native_partial():
    p = problem("joint-actor", "unit-zero", "R")
    for key in (
        "terminal_fn",
        "domain_vi_fn",
        "vjp_fn",
        "network_forward",
        "network_vjp",
        "retained_rk4",
    ):
        k = kernels("joint-actor", "R")
        k[key] = None
        with pytest.raises(ValidationError, match="capacidade interna"):
            training.train_harmonic_vi(p, engine="rust_wasm", rust_kernels=k)


def test_rust_cov15_joint_original_teacher_oracle(monkeypatch):
    p = problem("joint-actor", "quadratic-zero", "RBC")
    original = training.train_vi_critic
    observed = []

    def record(x, val, params, teach, regress, **opts):
        calls = []

        def spy(states, parameters):
            out = teach(states, parameters)
            assert out.critic_hash == frozen_critic(parameters)[1]
            calls.append((states.copy(), out))
            return out

        result = original(x, val, params, spy, regress, **opts)
        assert len(calls) == 5 and calls[-1][1] is result[2]
        assert result[2].critic_hash == frozen_critic(result[0])[1]
        observed.append((result, calls))
        return result

    monkeypatch.setattr(training, "train_vi_critic", record)
    a = training.train_harmonic_vi(p)
    b = train(p, "joint-actor", "RBC")
    assert len(observed) == 2
    for (x, aa), (y, bb) in zip(observed[0][1], observed[1][1], strict=True):
        np.testing.assert_array_equal(x, y)
        np.testing.assert_array_equal(aa.admissible, bb.admissible)
        np.testing.assert_allclose(aa.actions, bb.actions, atol=1e-8, rtol=1e-8)
        np.testing.assert_allclose(aa.scores, bb.scores, atol=1e-8, rtol=1e-8)
        assert aa.evaluations == bb.evaluations
    for result, (vi, _) in zip((a, b), observed, strict=True):
        assert hash_weights(result["critic"]) == vi[2].critic_hash
        assert result["history"][0]["critic_hash"] == vi[2].critic_hash


def test_rust_cov15_joint_state_action_rng_adam(monkeypatch):
    from control_lab.optimization.optimal_control import harmonic_score_batch

    p = problem("joint-actor", "symbolic-zero", "RBCDE")
    updates, visits, scores, events = [], [], [], []
    original = Network.apply_gradients
    one_step = training.one_step_terms
    scalar_score = training.reinforce_rollout
    point_score = harmonic_score_batch.reinforce_point_rollout

    def record(net, grads):
        old = [a.copy() for a in net.params]
        original(net, grads)
        updates.append(
            (net.actor, net.t, old, [a.copy() for a in grads + net.params + net.m + net.v])
        )

    def record_visit(actor, model, objective, states, u_g, q_g, names):
        visits.append(
            (
                states.copy(),
                None if u_g is None else u_g.copy(),
                None if q_g is None else q_g.copy(),
                set(names),
            )
        )
        return one_step(actor, model, objective, states, u_g, q_g, names)

    def record_score(fn):
        def call(states, *args, **kwargs):
            out = fn(states, *args, **kwargs)
            scores.append(
                (
                    states.copy(),
                    kwargs["seed"],
                    kwargs["stream"],
                    kwargs["horizon"],
                    kwargs["sigma"],
                    kwargs["evaluation_budget"],
                    out.returns.copy(),
                )
            )
            return out

        return call

    monkeypatch.setattr(Network, "apply_gradients", record)
    monkeypatch.setattr(training, "one_step_terms", record_visit)
    monkeypatch.setattr(training, "reinforce_rollout", record_score(scalar_score))
    monkeypatch.setattr(harmonic_score_batch, "reinforce_point_rollout", record_score(point_score))
    base = training.train_harmonic_vi(p, progress=events.append)
    expected, expected_visits, expected_scores, expected_events = (
        list(updates),
        list(visits),
        list(scores),
        list(events),
    )
    updates.clear()
    visits.clear()
    scores.clear()
    events.clear()
    native = train(p, "joint-actor", "RBCDE", progress=events.append)
    assert (
        len(updates) == len(expected)
        and any(u[0] for u in updates)
        and any(not u[0] for u in updates)
    )
    for (actor, t, old, rest), (actor0, t0, old0, rest0) in zip(updates, expected, strict=True):
        assert actor == actor0 and t == t0
        for a, b in zip(old + rest, old0 + rest0, strict=True):
            np.testing.assert_allclose(a, b, atol=1e-9, rtol=1e-7)
    assert visits and scores
    for (x, u, q, names), (x0, u0, q0, names0) in zip(visits, expected_visits, strict=True):
        assert names == names0
        np.testing.assert_allclose(x, x0, atol=1e-8, rtol=1e-8)
        if u is None:
            assert u0 is None and q is None and q0 is None
        else:
            np.testing.assert_allclose(u, u0, atol=1e-8, rtol=1e-8)
            np.testing.assert_allclose(q, q0, atol=1e-8, rtol=1e-8)
    for (x, *spec, ret), (x0, *spec0, ret0) in zip(scores, expected_scores, strict=True):
        np.testing.assert_array_equal(x, x0)
        assert spec == spec0
        np.testing.assert_allclose(ret, ret0, atol=1e-8, rtol=1e-8)
    compare(comparable(events), comparable(expected_events))
    compare(comparable(base), comparable(native))


def test_rust_cov15_joint_refit_snapshot(monkeypatch):
    p = problem("refit-enum", "quadratic-quadratic", "RBCDE")
    frozen = training.train_harmonic_vi(p, critic_only=True)["critic"]

    def forbid(*_a, **_kw):
        pytest.fail("external refit cannot retrain VI critic")

    monkeypatch.setattr(training, "train_vi_critic", forbid)
    out = train(p, "refit-enum", "RBCDE", critic_weights=frozen)
    assert out["critic"] == frozen
    check_hashes(out, "refit-enum")
    check_stages(out, "refit-enum", "RBCDE")


def test_rust_cov15_joint_enum_diagnostic():
    actor = train(problem("joint-actor", "unit-zero", "RBCDE"), "joint-actor", "RBCDE")
    enum = train(problem("joint-enum", "unit-zero", "RBCDE"), "joint-enum", "RBCDE")
    assert actor["actor"] == enum["actor"] and actor["critic"] == enum["critic"]
    assert actor["history"] == enum["history"] and actor["vi_history"] == enum["vi_history"]
    assert actor["engine_report"] == enum["engine_report"]
    actor_diag, enum_diag = actor["diagnostic"], enum["diagnostic"]
    assert "candidate_evaluations" not in actor_diag and "action_selection" not in actor_diag
    assert enum_diag["action_selection"] == "enumeration" and enum_diag["candidate_evaluations"] > 0
    assert enum_diag["mean_actor_latency_seconds"] is None
    assert any(
        a["actions"] != e["actions"]
        for a, e in zip(actor_diag["rows"], enum_diag["rows"], strict=True)
    )
