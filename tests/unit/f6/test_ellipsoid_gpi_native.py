"""Conventional GPI LQR tests over an actual trim/DARE and scalar teacher."""

from dataclasses import replace

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import ValidationError
from control_lab.optimization.optimal_control import meshless_gpi as gpi
from control_lab.optimization.optimal_control.ellipsoid_gpi import EllipsoidGPI
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.terminal_meshless import resolve_meshless_terminal

from tests.unit.f6.test_ellipsoid_vi_native import fixture
from tests.unit.f6.test_ellipsoid_vi_rb_native import RB
from tests.unit.f6.test_rust_cov_gpi import compare

NATIVE = {**RB, "ellipsoid_gpi": True}


def problem(mode="zero", gn=False, selector="actor", *, malformed_cost=False):
    p, ref = fixture(mode, cost="1-2*u0" if malformed_cost else None, gn=gn)
    dto = p.to_dict()
    dto.pop("actor_loss")
    dto["training_method"] = "gpi"
    dto["training"].update(updates=3, warmup=1, block_size=2)
    dto["test_battery"]["action_selection"] = selector
    return MeshlessProblem.from_dict(dto), ref


@pytest.mark.parametrize(
    "mode,gn,selector",
    [
        ("zero", False, "actor"),
        ("quadratic", True, "enumeration"),
    ],
)
def test_same_gpi_candidates_gn_targets_weights_and_verifier(monkeypatch, mode, gn, selector):
    p, _ = problem(mode, gn, selector)
    seen = []
    greedy, epoch = gpi.greedy_action, gpi.Network.epoch

    def trace(*args, **kw):
        out = greedy(*args, **kw)
        seen.append(
            (out.action, out.score, out.gn_reason, out.evaluations, out.gn_gain, out.rejections)
        )
        return out

    def capture_epoch(self, x, target, *a, **kw):
        seen.append((self.actor, x.copy(), target.copy()))
        return epoch(self, x, target, *a, **kw)

    monkeypatch.setattr(gpi, "greedy_action", trace)
    monkeypatch.setattr(gpi.Network, "epoch", capture_epoch)
    baseline = gpi.train_meshless_gpi(p)
    frozen = list(seen)
    seen.clear()
    out = gpi.train_meshless_gpi(p, rust_gpi_kernels=NATIVE)
    compare(frozen, seen)
    compare(baseline, {key: out[key] for key in baseline})
    assert out["target_lqr"]["active"] == [0, 1]
    counts = out["gpi_kernel_counts"]
    assert counts["rust_domain_rk4_rows"] == counts["rust_rk4_rows"] > p.training.points
    assert counts["rust_terminal_rows"] > 0 and counts["rust_actor_mlp_vjp_rows"] > 0
    assert bool(counts.get("python_gn_rk4_rows")) == gn
    assert any(row["gn_accepted"] for row in out["history"]) == gn
    assert out["status"] == "completed"


def test_batch_endpoint_and_failure_use_true_lqr_and_scalar_cost():
    p, ref = problem(malformed_cost=True)
    a = resolve_meshless_terminal(p, controller=ref)
    b = resolve_meshless_terminal(p, controller=ref, terminal_kernel=NATIVE["terminal_fn"])
    pure, live = MeshlessModel.from_problem(a), MeshlessModel.from_problem(b)
    x = np.array(
        [
            [0.18, 0.135, 0, 0, 0, 0],
            [0.25, 0, 0, 0, 0, 0],
            [0.05, 0, 0, 0, 0, 0],
            [0.05, 0, 0.015, 0, 0, 0],
            [-0.97, 0, 0, 0, 0, 0],
            [0.5, 0, 0, 0, 0, 0],
        ]
    )
    u = np.array([[0, 0], [-1, 0], [0, 0], [0, 0], [-1, 0], [1, 0]])
    assert np.all(x[0] <= a.target_upper) and not a.contains_target(x[0])
    batch = EllipsoidGPI(b, live, NATIVE, lambda: False)
    rows = batch.transitions(x, u)
    expected = [pure.transition(xi, ui) for xi, ui in zip(x, u, strict=True)]
    for row, baseline in zip(rows, expected, strict=True):
        compare(
            (row.x_next, row.cost, row.status, row.terminal),
            (baseline.x_next, baseline.cost, baseline.status, baseline.terminal),
        )
    assert [r.terminal for r in rows] == [False, True, True, False, False, False]
    assert [r.status for r in rows][-2:] == ["domain_exit", "invalid_cost"]
    assert batch.counters["rust_domain_rk4_rows"] == len(x) - 1


def test_unqualified_routes_and_incomplete_kernels_fail_closed():
    p, _ = problem()
    with pytest.raises(ValidationError, match="alvo caixa"):
        gpi.train_meshless_gpi(p, rust_gpi_kernels={**NATIVE, "ellipsoid_gpi": False})
    with pytest.raises(ValidationError, match="RK4 retido"):
        gpi.train_meshless_gpi(p, rust_gpi_kernels={**NATIVE, "retained_rk4": False})
    with pytest.raises(ValidationError, match="convencional"):
        gpi.train_meshless_gpi(replace(p, training_method="direct_gpi"), rust_gpi_kernels=NATIVE)


def test_actor_vjp_cancelled_never_commits_ellipsoid_gpi():
    from control_lab.diagnostics import strict_json_dumps

    p, _ = problem()
    stopped = False

    def interrupted(*a, **kw):
        nonlocal stopped
        output = NATIVE["network_vjp"](*a, **kw)
        stopped = True
        return output

    got = gpi.train_meshless_gpi(
        p,
        rust_gpi_kernels={**NATIVE, "network_vjp": interrupted},
        cancelled=lambda: stopped,
    )
    assert stopped and got["status"] == "cancelled" and not got["history"]
    assert got["validation"] is None and not got["battery"]["runs"]
    rng = np.random.default_rng(p.training.seed)
    gpi.Network(6, 1, rng, hidden_layers=p.critic_hidden_layers)
    pristine = gpi.Network(6, 2, rng, True, hidden_layers=p.actor_hidden_layers)
    assert strict_json_dumps(got["actor"]) == strict_json_dumps(pristine.export())
    assert got["gpi_kernel_counts"]["rust_actor_mlp_vjp_rows"] > 0


def test_nonfinite_actor_vjp_fails_before_any_slot_mutation(monkeypatch):
    from control_lab.optimization.optimal_control.actor_network import AcceleratedActor

    p, _ = problem()
    original = AcceleratedActor.__init__
    captured = []

    def capture(self, *a, **kw):
        original(self, *a, **kw)
        captured.append((self, self.export()))

    def bad_vjp(*a, **kw):
        flat, dx = NATIVE["network_vjp"](*a, **kw)
        flat[-1] = np.nan  # last slot: earlier slots must still remain pristine
        return flat, dx

    monkeypatch.setattr(AcceleratedActor, "__init__", capture)
    with pytest.raises(ValidationError, match="antes de Adam"):
        gpi.train_meshless_gpi(p, rust_gpi_kernels={**NATIVE, "network_vjp": bad_vjp})
    actor, initial = captured[0]
    assert actor.t == 0 and actor.export() == initial
    assert all(not buf.any() for buf in (*actor.m, *actor.v))
