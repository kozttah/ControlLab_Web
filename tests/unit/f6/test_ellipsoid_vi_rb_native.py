"""Actor-refit LQR composition with a frozen critic and independent RK4/LQR diagnostics."""

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import ValidationError
from control_lab.optimization.optimal_control.actor_loss_terms import one_step_terms
from control_lab.optimization.optimal_control.actor_loss_train import (
    _build_training_rust_contexts,
    train_harmonic_vi,
)
from control_lab.optimization.optimal_control.meshless_gpi import Network
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.reverse_objective import adjoint_problem_score
from control_lab.optimization.optimal_control.rust_bridge import terminal_lqr_native

from tests.unit.f6.test_ellipsoid_vi_native import KERNELS, fixture, resolve_meshless_terminal
from tests.unit.f6.test_rust_cov_gpi import KERNELS as MLP
from tests.unit.f6.test_rust_cov_gpi import compare

RB = {**MLP, **KERNELS, "ellipsoid_refit_rb": True}


def refit_problem(mode, terms, *, gn=False):
    p, _ = fixture(mode, gn=gn)
    dto = p.to_dict()
    dto["actor_loss"] = {
        "horizon": 2,
        "sigma": 0.12,
        "pretrain": {"epochs": 0, "weights": {"e": 1}},
        "refinement": {"epochs": 1, "weights": {t.lower(): 0.8 for t in terms}},
    }
    return MeshlessProblem.from_dict(dto)


@pytest.mark.parametrize("mode", ("zero", "quadratic"))
@pytest.mark.parametrize("terms", ("R", "B", "RB"))
def test_refit_isolates_teacher_and_actor_while_preserving_the_frozen_critic(mode, terms):
    p = refit_problem(mode, terms, gn=terms == "RB")
    frozen = train_harmonic_vi(p, critic_only=True)["critic"]
    expected = train_harmonic_vi(p, critic_weights=frozen)
    got = train_harmonic_vi(p, critic_weights=frozen, engine="rust_wasm", rust_kernels=RB)
    omit = {"engine_report", "target_lqr"}
    compare(
        {k: v for k, v in expected.items() if k not in omit},
        {k: v for k, v in got.items() if k not in omit},
    )
    assert got["critic"] == frozen
    assert got["vi_history"][0]["stop_reason"] == "reused_critic"
    assert got["target_lqr"]["active"] == [0, 1]
    stages = got["engine_report"]["stages"]
    teacher, actor = stages["teacher_refit"], stages["actor_refine"]
    assert "critic_vi" not in stages
    assert teacher["rust_domain_rk4_rows"] > 0 and teacher["rust_terminal_rows"] > 0
    assert "rust_actor_mlp_vjp_rows" not in teacher and actor["rust_actor_mlp_vjp_rows"] > 0
    assert bool(teacher.get("python_scalar_gn_rows")) == (terms == "RB")
    assert not teacher.get("rust_gn_proposal_calls")
    for key in ("rust_domain_rk4_rows", "rust_saved_rk4_rows", "rust_terminal_rows"):
        assert bool(actor.get(key)) == ("B" in terms)


@pytest.mark.parametrize("mode", ("zero", "quadratic"))
def test_b_gradient_at_true_endpoint_contact_matches_scalar_fd(mode):
    p, terminal = fixture(mode)
    plain = resolve_meshless_terminal(p, controller=terminal)
    hybrid = resolve_meshless_terminal(p, controller=terminal, terminal_kernel=terminal_lqr_native)
    model = MeshlessModel.from_problem(hybrid)
    ctx = _build_training_rust_contexts(hybrid, "rust_wasm", RB)[2]
    critic = Network(6, 1, np.random.default_rng(8), hidden_layers=(4,))
    actor = Network(6, 2, np.random.default_rng(9), True, hidden_layers=(4,))
    for w in actor.params:
        w[:] = 0
    actor.params[-1][:] = [-1.4, -0.25]
    pure = adjoint_problem_score(plain, MeshlessModel.from_problem(plain), critic)
    batched = adjoint_problem_score(hybrid, model, critic, batched=True, rust_context=ctx)
    x = np.array([[0.22, 0.06, 0, 0, 0, 0]])
    assert not hybrid.contains_target(x[0])

    def objective():
        y = actor.forward(model.normalize_state(x))[0][0]
        r = pure(x[0], model.denormalize_action(y))
        assert r.valid and r.terminal
        return r.value

    actual = one_step_terms(actor, model, batched, x, None, np.zeros(1), {"B"})["B"]
    assert actual.value == pytest.approx(objective())
    fd = []
    eps = 1e-6
    for j in range(2):
        theta = actor.params[-1]
        theta[j] += eps
        plus = objective()
        theta[j] -= 2 * eps
        minus = objective()
        theta[j] += eps
        fd.append((plus - minus) / (2 * eps))
    np.testing.assert_allclose(actual.gradients[-1], fd, atol=1e-10)
    assert ctx["counters"]["rust_saved_rk4_rows"] == 1


def test_refit_rejects_unqualified_losses_without_changing_legacy_actor():
    p = refit_problem("zero", "C")
    frozen = train_harmonic_vi(p, critic_only=True)["critic"]
    with pytest.raises(ValidationError, match="R e B"):
        train_harmonic_vi(p, critic_weights=frozen, engine="rust_wasm", rust_kernels=RB)
    legacy = train_harmonic_vi(p, critic_weights=frozen, engine="rust_wasm", rust_kernels=KERNELS)
    assert not legacy["engine_report"]["executed_in_rust"]
    assert legacy["critic"] == frozen and legacy["status"] == "completed"
