"""Point-LQR direct-GPI adjoint parity, frozen policy evaluation and diagnostics."""

from dataclasses import replace

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import ValidationError
from control_lab.optimization.optimal_control import meshless_gpi as gpi
from control_lab.optimization.optimal_control.ellipsoid_direct import EllipsoidDirect
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.reverse_objective import adjoint_problem_score
from control_lab.optimization.optimal_control.terminal_meshless import resolve_meshless_terminal

from tests.unit.f6.test_ellipsoid_gpi_native import NATIVE, problem
from tests.unit.f6.test_rust_cov_gpi import compare

DIRECT = {**NATIVE, "ellipsoid_direct_gpi": True}


def direct_problem(mode, block=1, selector="actor", seed=7):
    p, ref = problem(mode, selector=selector)
    dto = p.to_dict()
    dto["training_method"] = "direct_gpi"
    dto["training"].update(updates=block, warmup=0, block_size=block, seed=seed)
    dto["actions"][0].update(lower=-0.8, upper=1.2)
    dto["actions"][1].update(lower=-1.5, upper=1.0)
    return MeshlessProblem.from_dict(dto), ref


@pytest.mark.parametrize(
    "mode,block,selector,seed",
    [
        ("zero", 1, "actor", 7),
        ("quadratic", 5, "enumeration", 13),
    ],
)
def test_direct_weights_stage_partition_and_replay(mode, block, selector, seed):
    p, _ = direct_problem(mode, block, selector, seed)
    base = gpi.train_meshless_gpi(p)
    got = gpi.train_meshless_gpi(p, rust_direct_gpi_kernels=DIRECT)
    compare(base, {k: got[k] for k in base})
    assert got["history"][-1]["actor_updates"] == 2 * block
    assert got["target_lqr"]["active"] == [0, 1]
    critic = got["gpi_kernel_stages"]["critic_fixed"]
    actor = got["gpi_kernel_stages"]["actor_direct"]
    assert "rust_saved_rk4_rows" not in critic
    for key in ("rust_domain_rk4_rows", "rust_terminal_rows"):
        assert critic[key] > 0 and actor[key] > 0
    assert actor["rust_saved_rk4_rows"] > 0 and actor["rust_actor_mlp_vjp_rows"] > 0
    assert not actor.get("python_gn_rk4_rows") and got["status"] == "completed"


@pytest.mark.parametrize("mode", ["zero", "quadratic"])
def test_direct_contact_physical_fd_and_failed_rows(mode):
    p, ref = direct_problem(mode)
    pure = resolve_meshless_terminal(p, controller=ref)
    live = resolve_meshless_terminal(p, controller=ref, terminal_kernel=DIRECT["terminal_fn"])
    m = MeshlessModel.from_problem(live)
    critic = gpi.Network(6, 1, np.random.default_rng(12), hidden_layers=(4,))
    scalar = adjoint_problem_score(pure, MeshlessModel.from_problem(pure), critic)
    batch = EllipsoidDirect(live, m, DIRECT, lambda: False, p.training)
    score = batch.bind_score(critic)
    x = np.array(
        [
            [0.26, 0, 0, 0, 0, 0],
            [0.05, 0, 0, 0, 0, 0],
            [-0.97, 0, 0, 0, 0, 0],
            [0.4, 0.2, 0, 0, 0, 0],
        ]
    )
    u = np.array([[-0.7, -0.2], [0, 0], [-0.8, 0], [1.3, 0]])
    y = score(x, u)
    assert y.valid.tolist() == [True, True, False, False]
    for i, (xi, ui) in enumerate(zip(x, u, strict=True)):
        expected = scalar(xi, ui)
        compare(
            (y.value[i], y.dx[i], y.du[i], bool(y.valid[i])),
            (expected.value, expected.dx, expected.du, expected.valid),
        )
    assert scalar(x[0], u[0]).terminal and y.value[0] > 0
    for z, predicted in ((x[0], y.dx[0]), (u[0], y.du[0])):
        # Skip physically frozen axes: perturbing one changes the predicate,
        # which is discrete and intentionally not differentiated.
        for j in range(2):
            h = 2e-6
            z[j] += h
            plus = scalar(x[0], u[0])
            z[j] -= 2 * h
            minus = scalar(x[0], u[0])
            z[j] += h
            assert plus.terminal and minus.terminal
            assert predicted[j] == pytest.approx((plus.value - minus.value) / (2 * h), abs=1e-9)
    assert batch.actor_counters["rust_saved_rk4_rows"] == 1
    assert batch.actor_terminal["rust_terminal_rows"] > 0
    assert not batch.counters


@pytest.mark.parametrize("abort_kernel", ["vjp_fn", "network_vjp"])
def test_missing_direct_vjp_rejects_and_cancellation_discards_actor_update(abort_kernel):
    p, _ = direct_problem("zero")
    with pytest.raises(ValidationError, match="adjunto RK4"):
        gpi.train_meshless_gpi(p, rust_direct_gpi_kernels={**DIRECT, "vjp_fn": None})
    with pytest.raises(ValidationError, match="aquecimento supervisionado zero"):
        gpi.train_meshless_gpi(replace(p, use_gauss_newton=True), rust_direct_gpi_kernels=DIRECT)
    stopped = False

    def cancel_vjp(*a, **kw):
        nonlocal stopped
        result = DIRECT[abort_kernel](*a, **kw)
        stopped = True
        return result

    got = gpi.train_meshless_gpi(
        p,
        rust_direct_gpi_kernels={**DIRECT, abort_kernel: cancel_vjp},
        cancelled=lambda: stopped,
    )
    assert got["status"] == "cancelled" and not got["history"] and not got["battery"]["runs"]
    rng = np.random.default_rng(p.training.seed)
    gpi.Network(6, 1, rng, hidden_layers=p.critic_hidden_layers)
    pristine = gpi.Network(6, 2, rng, True, hidden_layers=p.actor_hidden_layers)
    from control_lab.diagnostics import strict_json_dumps

    assert strict_json_dumps(got["actor"]) == strict_json_dumps(pristine.export())
    if abort_kernel == "network_vjp":
        assert got["gpi_kernel_stages"]["actor_direct"]["rust_actor_mlp_vjp_rows"] > 0


def test_direct_symbolic_invalid_endpoint_cost_and_unqualified_marker():
    p, ref = problem(malformed_cost=True)
    dto = p.to_dict()
    dto["training_method"] = "direct_gpi"
    dto["training"].update(updates=1, warmup=0, block_size=1)
    dto["cost"] = "1-2*x0"
    p = MeshlessProblem.from_dict(dto)
    pure = resolve_meshless_terminal(p, controller=ref)
    live = resolve_meshless_terminal(p, controller=ref, terminal_kernel=DIRECT["terminal_fn"])
    m = MeshlessModel.from_problem(live)
    critic = gpi.Network(6, 1, np.random.default_rng(12), hidden_layers=(4,))
    scalar = adjoint_problem_score(pure, MeshlessModel.from_problem(pure), critic)
    batch = EllipsoidDirect(live, m, DIRECT, lambda: False, p.training)
    x = np.array([[0.45, 0.1, 0, 0, 0, 0]])
    u = np.array([[0.8, 0]])
    assert (
        m.problem.cost_at(x[0], u[0]) > 0
        and m.problem.cost_at(x[0] + [0.1, 0, 0, 0, 0, 0], u[0]) < 0
    )
    ref = scalar(x[0], u[0])
    got = batch.bind_score(critic)(x, u)
    assert not ref.valid and not got.valid[0]
    assert got.value[0] == 1 and not got.dx.any() and not got.du.any()
    assert batch.actor_counters["rust_domain_rk4_rows"] == 1
    assert not batch.actor_counters.get("rust_saved_rk4_rows")
    with pytest.raises(ValidationError, match="alvo caixa"):
        gpi.train_meshless_gpi(p, rust_direct_gpi_kernels={**DIRECT, "ellipsoid_direct_gpi": False})


def test_cancel_mlp_vjp_preserves_only_previously_committed_minibatches(monkeypatch):
    from control_lab.diagnostics import strict_json_dumps
    from control_lab.optimization.optimal_control.actor_network import AcceleratedActor

    p, _ = direct_problem("quadratic", block=5)
    stopped = False
    calls = 0
    committed = []
    apply = AcceleratedActor.apply_gradients

    def actor_step(self, grads):
        assert not stopped, "Adam must never run after the VJP signals cancellation"
        apply(self, grads)
        committed.append(strict_json_dumps(self.export()))

    def cancel_vjp(*a, **kw):
        nonlocal stopped, calls
        result = DIRECT["network_vjp"](*a, **kw)
        calls += 1
        stopped = calls == 2
        return result

    monkeypatch.setattr(AcceleratedActor, "apply_gradients", actor_step)
    got = gpi.train_meshless_gpi(
        p,
        rust_direct_gpi_kernels={**DIRECT, "network_vjp": cancel_vjp},
        cancelled=lambda: stopped,
    )
    assert stopped and calls == 2 and len(committed) == 1
    assert strict_json_dumps(got["actor"]) == committed[-1]
    assert got["status"] == "cancelled" and got["validation"] is None
    assert all("actor_updates" not in row for row in got["history"])
    assert not got["battery"]["runs"]


def test_direct_nonfinite_actor_vjp_leaves_all_adam_slots_intact(monkeypatch):
    from control_lab.optimization.optimal_control.actor_network import AcceleratedActor

    p, _ = direct_problem("zero")
    original = AcceleratedActor.__init__
    captured = []

    def capture(self, *a, **kw):
        original(self, *a, **kw)
        captured.append((self, self.export()))

    def corrupted(*a, **kw):
        flat, dx = DIRECT["network_vjp"](*a, **kw)
        flat[-1] = np.inf
        return flat, dx

    monkeypatch.setattr(AcceleratedActor, "__init__", capture)
    with pytest.raises(ValidationError, match="antes de Adam"):
        gpi.train_meshless_gpi(p, rust_direct_gpi_kernels={**DIRECT, "network_vjp": corrupted})
    actor, initial = captured[0]
    assert actor.t == 0 and actor.export() == initial
    assert all(not slot.any() for slot in (*actor.m, *actor.v))
