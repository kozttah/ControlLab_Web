"""Independent scalar C sampling/objective/backpropagation vs native point refit."""

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import ValidationError
from control_lab.optimization.optimal_control.actor_loss_terms import (
    combine,
    one_step_terms,
    visited_states,
)
from control_lab.optimization.optimal_control.actor_loss_train import (
    _build_training_rust_contexts,
    train_harmonic_vi,
)
from control_lab.optimization.optimal_control.actor_network import AcceleratedActor
from control_lab.optimization.optimal_control.meshless_gpi import Network
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.reverse_objective import adjoint_problem_score
from control_lab.optimization.optimal_control.rust_bridge import terminal_lqr_native
from tests.unit.f6.test_ellipsoid_vi_native import fixture, resolve_meshless_terminal
from tests.unit.f6.test_ellipsoid_vi_rb_native import RB, refit_problem
from tests.unit.f6.test_rust_cov_gpi import compare

C = {**RB, "ellipsoid_refit_rb": False, "ellipsoid_refit_c": True}


@pytest.mark.parametrize("mode", ["zero", "quadratic"])
@pytest.mark.parametrize("names", ["C", "RBC"])
def test_rust_max_point_c_frozen_refit(mode, names):
    p = refit_problem(mode, names)
    dto = p.to_dict()
    dto["actor_loss"]["refinement"]["weights"] = {
        k.lower(): {"R": 0.3, "B": 0.7, "C": 1.1}[k] for k in names
    }
    p = MeshlessProblem.from_dict(dto)
    frozen = train_harmonic_vi(p, critic_only=True)["critic"]
    expected = train_harmonic_vi(p, critic_weights=frozen)
    got = train_harmonic_vi(p, critic_weights=frozen, engine="rust_wasm", rust_kernels=C)
    omit = {"engine_report", "target_lqr"}
    compare(
        {k: v for k, v in expected.items() if k not in omit},
        {k: v for k, v in got.items() if k not in omit},
    )
    assert got["critic"] == frozen
    assert got["history"][0]["critic_hash"] == got["vi_history"][0]["critic_hash"]
    stages = got["engine_report"]["stages"]
    actor = stages["actor_refine"]
    for key in (
        "rust_c_visited_domain_rk4_rows",
        "rust_c_objective_saved_rk4_rows",
        "rust_c_actor_mlp_vjp_rows",
        "rust_c_terminal_rows",
        "rust_c_objective_terminal_rows",
    ):
        assert actor[key] > 0 and key not in stages["teacher_refit"]


@pytest.mark.parametrize("mode", ["zero", "quadratic"])
def test_rust_max_point_c_detached_scalar_fd_adam(mode):
    p, ref = fixture(mode)
    dto = p.to_dict()
    dto["actions"] = [
        {"name": "u0", "lower": -1.4, "upper": 0.7},
        {"name": "u1", "lower": -0.6, "upper": 1.1},
    ]
    p = MeshlessProblem.from_dict(dto)
    plain = resolve_meshless_terminal(p, controller=ref)
    hybrid = resolve_meshless_terminal(p, controller=ref, terminal_kernel=terminal_lqr_native)
    pm, hm = MeshlessModel.from_problem(plain), MeshlessModel.from_problem(hybrid)
    ctx = _build_training_rust_contexts(hybrid, "rust_wasm", C)[2]
    critic = Network(6, 1, np.random.default_rng(8), hidden_layers=(4,))
    scalar = adjoint_problem_score(plain, pm, critic)
    batch = adjoint_problem_score(hybrid, hm, critic, batched=True, rust_context=ctx)
    actor = Network(6, 2, np.random.default_rng(9), True, hidden_layers=(4,))
    rust_actor = AcceleratedActor(6, 2, np.random.default_rng(9), (4,), ctx, lambda: False)
    for a, b in zip(actor.params, rust_actor.params, strict=True):
        a[:] = 0.15
        b[:] = a
    actor.params[-1][:] = rust_actor.params[-1][:] = [-1.4, -0.25]
    origins = np.array(
        [
            [0.22, 0.06, 0, 0, 0, 0],
            [0.7, 0.4, 0, 0, 0, 0],
            [-0.97, 0, 0, 0, 0, 0],
            [0.05, 0, 0, 0, 0, 0],
        ]
    )
    # Independent scalar enumeration in origin/time order, not BatchObjective.rollout.
    detached = []
    contact = []
    invalid = []
    for origin in origins:
        x = origin
        for _ in range(4):
            if pm.contains_target(x):
                break
            detached.append(x.copy())
            y = actor.forward(pm.normalize_state(x)[None])[0][0]
            t = pm.transition(x, pm.denormalize_action(y))
            if t.status != "ok":
                invalid.append(t.status)
                break
            contact.append(t.terminal)
            x = t.x_next
    detached = np.asarray(detached)
    assert any(contact) and not all(contact) and "domain_exit" in invalid
    got = visited_states(hybrid, hm, rust_actor, origins, 4, batch=batch.batch)
    np.testing.assert_allclose(got, detached, atol=1e-12, rtol=1e-12)

    # Independent scalar score and finite differences on the frozen distribution.
    def objective():
        y = actor.forward(pm.normalize_state(detached))[0]
        return np.mean(
            [scalar(x, u).value for x, u in zip(detached, pm.denormalize_action(y), strict=True)]
        )

    expected = one_step_terms(actor, pm, scalar, detached, None, None, {"C"})["C"]
    result = one_step_terms(rust_actor, hm, batch, got, None, None, {"C"})["C"]
    assert result.value == pytest.approx(objective())
    # Check physical derivatives before the normalization pullback, not
    # simply the parameter gradients. Invalid rows are reference-masked.
    physical = pm.denormalize_action(actor.forward(pm.normalize_state(detached))[0])
    rows = [scalar(x, u) for x, u in zip(detached, physical, strict=True)]
    native = batch.batch.evaluate(batch, got, physical)
    np.testing.assert_allclose(native.du, [row.du for row in rows], atol=1e-10)
    np.testing.assert_array_equal(native.valid, [row.valid for row in rows])
    assert any(row.terminal for row in rows) and any(not row.valid for row in rows)
    # In active B rows, C has the same physical cotangent; inactive hinge
    # rows must not mask C. Deliberately nonzero gaps, no derivative at tie.
    q = np.asarray([row.value for row in rows])
    goals = q + np.where(np.arange(len(q)) % 2, 0.02, -0.02)
    pure_rb = one_step_terms(
        actor, pm, scalar, detached, np.zeros_like(physical), goals, {"R", "B"}
    )
    native_rb = one_step_terms(
        rust_actor, hm, batch, got, np.zeros_like(physical), goals, {"R", "B"}
    )
    assert pure_rb["B"].value == pytest.approx(np.mean(np.maximum(q - goals, 0)))
    for key in ("R", "B"):
        for a, b in zip(pure_rb[key].gradients, native_rb[key].gradients, strict=True):
            np.testing.assert_allclose(a, b, atol=1e-10, rtol=1e-8)
    only_inactive = one_step_terms(rust_actor, hm, batch, got, None, q + 0.02, {"B", "C"})
    assert only_inactive["B"].value == 0 and all(
        not np.any(g) for g in only_inactive["B"].gradients
    )
    assert any(np.any(g) for g in only_inactive["C"].gradients)

    for a, b in zip(expected.gradients, result.gradients, strict=True):
        np.testing.assert_allclose(a, b, atol=1e-10, rtol=1e-8)
    for theta, grad in zip(actor.params, expected.gradients, strict=True):
        for index in np.ndindex(theta.shape):
            original = theta[index]
            eps = 1e-6
            theta[index] = original + eps
            plus = objective()
            theta[index] = original - eps
            minus = objective()
            theta[index] = original
            assert grad[index] == pytest.approx((plus - minus) / (2 * eps), abs=1e-7)
    assert sum(np.linalg.norm(g) for g in result.gradients) > 0
    weights = {"R": 0.3, "B": 0.7, "C": 1.3}
    # Independent weighted reference: preserve absolute weights and Adam
    # first-step bias corrections (not a normalization by sum(weights)).
    combined = [
        0.3 * r + 0.7 * b + 1.3 * c
        for r, b, c in zip(
            pure_rb["R"].gradients, pure_rb["B"].gradients, expected.gradients, strict=True
        )
    ]
    native_combined, report = combine({**native_rb, "C": result}, weights, rust_actor)
    assert report["C"]["weighted"] == pytest.approx(1.3 * objective())
    before = [a.copy() for a in actor.params]
    for a, b in zip(combined, native_combined, strict=True):
        np.testing.assert_allclose(a, b, atol=1e-10, rtol=1e-8)
    actor.apply_gradients(combined)
    rust_actor.apply_gradients(native_combined)
    for a, old, g in zip(rust_actor.params, before, combined, strict=True):
        expected_parameter = old - 0.001 * g / (abs(g) + 1e-8)
        np.testing.assert_allclose(a, expected_parameter, atol=1e-10, rtol=1e-8)
    assert actor.t == rust_actor.t == 1
    for a, b in zip(actor.m + actor.v, rust_actor.m + rust_actor.v, strict=True):
        np.testing.assert_allclose(a, b, atol=1e-10, rtol=1e-8)
    for a, b in zip(actor.params, rust_actor.params, strict=True):
        np.testing.assert_allclose(a, b, atol=1e-10, rtol=1e-8)
    assert ctx["counters"]["rust_saved_rk4_rows"] > 0
    assert ctx["counters"]["rust_actor_mlp_vjp_rows"] > 0


def test_rust_max_point_c_rejects_other_losses_and_missing_retained():
    p = refit_problem("zero", "CD")
    frozen = train_harmonic_vi(p, critic_only=True)["critic"]
    with pytest.raises(ValidationError, match="C ou R"):
        train_harmonic_vi(p, critic_weights=frozen, engine="rust_wasm", rust_kernels=C)
    p = refit_problem("zero", "C")
    with pytest.raises(ValidationError, match="retido"):
        train_harmonic_vi(
            p, critic_weights=frozen, engine="rust_wasm", rust_kernels={**C, "retained_rk4": False}
        )


def test_rust_max_point_c_cancel_after_vjp_before_adam(monkeypatch):
    p = refit_problem("zero", "C")
    frozen = train_harmonic_vi(p, critic_only=True)["critic"]
    stopped = False
    changes = []
    real = C["network_vjp"]

    def vjp(*args, **kw):
        nonlocal stopped
        out = real(*args, **kw)
        stopped = True
        return out

    def forbidden(*args):
        changes.append(args)
        pytest.fail("Adam ran after cancellation")

    monkeypatch.setattr(AcceleratedActor, "apply_gradients", forbidden)
    result = train_harmonic_vi(
        p,
        critic_weights=frozen,
        engine="rust_wasm",
        rust_kernels={**C, "network_vjp": vjp},
        cancelled=lambda: stopped,
    )
    assert stopped and result["status"] == "cancelled" and not changes
    assert result["critic"] == frozen and not result["history"]
    assert not result["engine_report"]["stages"]["actor_refine"].get("rust_c_actor_mlp_vjp_rows")


def test_rust_max_point_c_sampling_invalid_cost_and_domain():
    p, ref = fixture("zero", cost="1-2*u0")
    plain = resolve_meshless_terminal(p, controller=ref)
    hybrid = resolve_meshless_terminal(p, controller=ref, terminal_kernel=terminal_lqr_native)
    pm, hm = MeshlessModel.from_problem(plain), MeshlessModel.from_problem(hybrid)
    ctx = _build_training_rust_contexts(hybrid, "rust_wasm", C)[2]
    critic = Network(6, 1, np.random.default_rng(0), hidden_layers=(4,))
    actor = Network(6, 2, np.random.default_rng(1), True, hidden_layers=(4,))
    score = adjoint_problem_score(hybrid, hm, critic, batched=True, rust_context=ctx)
    x = np.array([[0.5, 0, 0, 0, 0, 0], [-0.97, 0, 0, 0, 0, 0]])
    u = np.array([[1.0, 0], [-1.0, 0]])
    results = [pm.transition(a, b) for a, b in zip(x, u, strict=True)]
    assert [r.status for r in results] == ["invalid_cost", "domain_exit"]
    _, _, ok, _ = score.batch.hold(x, u)
    assert not ok.any()
    assert ctx["counters"]["python_c_visited_rechecks"] == 2
    assert ctx["counters"]["rust_domain_rk4_rows"] == 2

    # If every native block is rejected, scalar sampling may still recover,
    # but no completed native distribution is credited.
    def fail(*args, **kw):
        raise ValidationError("mock rejected native sampling")

    score.batch.rust_context = {**ctx, "vi_fn": fail}
    scalar = visited_states(plain, pm, actor, x, 3)
    fallback = visited_states(hybrid, hm, actor, x, 3, batch=score.batch)
    np.testing.assert_allclose(fallback, scalar)
    assert not ctx["counters"].get("c_visited_completed_rk4_rows")
    assert ctx["counters"]["python_c_visited_fallback_origins"] == len(x)
