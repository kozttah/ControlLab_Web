"""Native domain-retained RK4 and ellipsoidal VI critic against the scalar oracle."""

from functools import partial

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.optimization.optimal_control.actor_loss_train import (
    _build_training_rust_contexts,
    train_harmonic_vi,
)
from control_lab.optimization.optimal_control.meshless_gpi import Network
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.reverse_objective import adjoint_problem_score
from control_lab.optimization.optimal_control.rust_bridge import (
    eval_actor_rk4_vjp_batch_native,
    eval_vi_rk4_batch_native,
    terminal_lqr_native,
)
from control_lab.optimization.optimal_control.terminal_meshless import resolve_meshless_terminal

from tests.unit.f6.test_rust_cov_lqr import terminal
from tests.unit.f6.test_rust_training_pipeline import _make_problem

KERNELS = {
    "vi_fn": eval_vi_rk4_batch_native,
    "domain_vi_fn": partial(eval_vi_rk4_batch_native, domain_only=True),
    "vjp_fn": eval_actor_rk4_vjp_batch_native,
    "retained_rk4": True,
    "terminal_fn": terminal_lqr_native,
}


def fixture(mode, cost=None, crossing=False, gn=False):
    dto = _make_problem(cost=cost, use_gauss_newton=gn).to_dict()
    dto["target"] = dict(
        kind="point_lqr",
        point=[0.0] * 6,
        constant_references=["x2", "x3", "x4", "x5"],
        terminal_value=mode,
        use_local_lqr=True,
    )
    dto["test_battery"]["initial_states"] = [[0.6, 0.1, 0, 0, 0, 0], [0.5, -0.2, 0, 0, 0, 0]]
    dto["dynamics"] = ["u0", "u1" if crossing else "-0.3*x1 + u1", "0", "0", "0", "0"]
    dto["dt"] = 0.5 if crossing else 0.125
    if mode == "quadratic":
        dto["cost"] = dict(
            constant=0.7,
            q=np.eye(6).tolist(),
            r=np.eye(2).tolist(),
            state_reference=[0.0] * 6,
            action_reference=[0.0] * 2,
        )
    p = MeshlessProblem.from_dict(dto)
    ref = terminal([0.0] * 6, (1, 0), [[2, 0.4], [0.4, 1]], [[0.2, 0.1], [0, 0.1]], 0.04, [0, 0])
    return p, ref


@pytest.mark.parametrize("mode", ("zero", "quadratic"))
def test_batch_scores_true_ellipsoid_contacts_and_bad_states(mode):
    p, ref = fixture(mode, cost="1-2*u0")
    pure = resolve_meshless_terminal(p, controller=ref)
    hybrid = resolve_meshless_terminal(p, controller=ref, terminal_kernel=terminal_lqr_native)
    ctx = _build_training_rust_contexts(hybrid, "rust_wasm", KERNELS)[1]
    critic = Network(6, 1, np.random.default_rng(4), hidden_layers=(4,))
    scalar = adjoint_problem_score(pure, MeshlessModel.from_problem(pure), critic)
    score = adjoint_problem_score(
        hybrid, MeshlessModel.from_problem(hybrid), critic, batched=True, rust_context=ctx
    )
    x = np.array(
        [
            [0.18, 0.13, 0, 0, 0, 0],  # within bounding box, outside ellipse
            [0.26, 0, 0, 0, 0, 0],  # enters ellipse
            [0.05, 0, 0, 0, 0, 0],  # absorbs at origin
            [0.05, 0, 0.01, 0, 0, 0],  # frozen coordinate mismatch
            [-0.97, 0, 0, 0, 0, 0],  # domain failure in RK4
            [0.5, 0, 0, 0, 0, 0],  # invalid stage cost
        ]
    )
    u = np.array([[0, 0], [-1, 0], [0, 0], [0, 0], [-1, 0], [1, 0.0]])
    assert np.all(x[0] >= pure.target_lower) and np.all(x[0] <= pure.target_upper)
    assert not pure.contains_target(x[0])
    expected = [scalar(xi, ui) for xi, ui in zip(x, u, strict=True)]
    assert [r.terminal for r in expected] == [False, True, True, False, False, False]
    actual = score.batch.evaluate(score, x, u)
    for name in actual._fields:
        np.testing.assert_allclose(
            getattr(actual, name), [getattr(r, name) for r in expected], atol=1e-11
        )
    assert ctx["counters"]["rust_saved_rk4_rows"] >= 3
    assert (actual.dx[2, 0] != 0) == (mode == "quadratic")
    assert actual.dx[2, 2] == actual.du[2, 0] == 0


def test_domain_rk4_does_not_stop_at_internal_substep():
    p, ref = fixture("quadratic", crossing=True)
    h = resolve_meshless_terminal(p, controller=ref, terminal_kernel=terminal_lqr_native)
    m = MeshlessModel.from_problem(h)
    ctx = _build_training_rust_contexts(h, "rust_wasm", KERNELS)[1]
    critic = Network(6, 1, np.random.default_rng(4), hidden_layers=(4,))
    score = adjoint_problem_score(h, m, critic, batched=True, rust_context=ctx)
    x = np.array([[-0.25, 0, 0, 0, 0, 0]])
    u = np.array([[1.0, 0]])
    assert h.contains_target(np.zeros(6)) and not h.contains_target(x[0])
    far = m.transition(x[0], u[0])
    assert far.x_next[0] == pytest.approx(0.25) and not far.terminal
    actual = score.batch.evaluate(score, x, u)
    expected = score(x[0], u[0])
    np.testing.assert_allclose(actual.value, [expected.value], atol=1e-11)
    np.testing.assert_allclose(actual.du, [expected.du], atol=1e-11)


@pytest.mark.parametrize("mode,gn", [("zero", False), ("quadratic", True)])
def test_critic_only_entry_composes_and_reference_gn_remains(mode, gn, monkeypatch):
    p, ref = fixture(mode, gn=gn)
    monkeypatch.setattr(
        "control_lab.optimization.optimal_control.terminal_meshless.build_terminal_lqr",
        lambda *_a, **_kw: ref,
    )
    base = train_harmonic_vi(p, critic_only=True)
    got = train_harmonic_vi(p, critic_only=True, engine="rust_wasm", rust_kernels=KERNELS)
    for key in ("weights", "biases"):
        for a, b in zip(base["critic"][key], got["critic"][key], strict=True):
            np.testing.assert_allclose(a, b, atol=1e-10, rtol=1e-9)
    counts = got["engine_report"]["stages"]["critic_vi"]
    assert counts["rust_terminal_rows"] > 0 and counts["rust_saved_rk4_rows"] > 0
    assert bool(counts.get("python_scalar_gn_rows")) == gn
    assert not counts.get("rust_gn_proposal_calls")
    assert base["validation"] == got["validation"]


def test_real_trim_and_dare_via_critic_entry():
    p, _ = fixture("quadratic")  # no mock of terminal or trim construction
    base = train_harmonic_vi(p, critic_only=True)
    got = train_harmonic_vi(p, critic_only=True, engine="rust_wasm", rust_kernels=KERNELS)
    for key in ("weights", "biases"):
        for a, b in zip(base["critic"][key], got["critic"][key], strict=True):
            np.testing.assert_allclose(a, b, atol=1e-10, rtol=1e-9)
    c = got["engine_report"]["stages"]["critic_vi"]
    assert 0 < c["rust_saved_rk4_rows"] <= c["rust_domain_rk4_rows"]
    assert got["target_lqr"]["active"] == [0, 1]
    assert c["rust_domain_rk4_rows"] == c["rust_vi_rows"] and c["rust_terminal_rows"] > 0
