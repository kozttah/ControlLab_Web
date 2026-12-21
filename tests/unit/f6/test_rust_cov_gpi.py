"""Conventional GPI parity with real RK4 and actor kernels (no Worker dependency)."""

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import ValidationError
from control_lab.optimization.optimal_control import meshless_gpi as gpi
from control_lab.optimization.optimal_control.actor_network import (
    actor_forward_native,
    actor_vjp_native,
)
from control_lab.optimization.optimal_control.rust_bridge import eval_vi_rk4_batch_native

KERNELS = {
    "vi_fn": eval_vi_rk4_batch_native,
    "network_forward": actor_forward_native,
    "network_vjp": actor_vjp_native,
}


def fixture(gn=False, cost=None, variant="gpi", selector="actor", dim=6):
    return MeshlessProblem.from_dict(
        {
            "mode": "meshless",
            "states": [{"name": f"x{i}", "lower": -1.0, "upper": 1.0} for i in range(dim)],
            "actions": [{"name": "u", "lower": -0.7, "upper": 1.4}],
            "dynamics": ["-x0 + 0.8*u", "-x1 + 0.2*x0", *[f"-x{i}" for i in range(2, dim)]],
            "target": {"lower": [-0.23] * dim, "upper": [0.23] * dim},
            "dt": 0.125,
            "substeps": 2,
            "cost": cost,
            "training_method": variant,
            "use_gauss_newton": gn,
            "actor_hidden_layers": [4],
            "critic_hidden_layers": [4],
            "training": {
                "points": 137,
                "validation_points": 14,
                "updates": 3,
                "warmup": 0 if variant == "direct_gpi" else 1,
                "block_size": 1 if variant == "direct_gpi" else 2,
                "batch_size": 32,
                "seed": 9,
            },
            "test_battery": {
                "action_selection": selector,
                "initial_states": [
                    [-0.38, 0.1, 0.24] + [0] * (dim - 3),
                    [0.36, 0.32, 0.16] + [0] * (dim - 3),
                ],
                "arrival_timeout": 1,
                "post_contact_window": 0.25,
                "substeps": 3,
            },
        }
    )


def compare(a, b):
    if isinstance(a, (tuple, list, dict)):
        assert type(a) is type(b)
        assert len(a) == len(b)
        if isinstance(a, dict):
            assert a.keys() == b.keys()
            for k in a.keys() - {
                "training_seconds",
                "mean_decision_latency_seconds",
                "mean_actor_latency_seconds",
            }:
                compare(a[k], b[k])
        else:
            for x, y in zip(a, b, strict=True):
                compare(x, y)
    elif isinstance(a, (float, np.floating, np.ndarray)):
        np.testing.assert_allclose(a, b, atol=1e-8, rtol=1e-8)
    else:
        assert a == b


@pytest.mark.parametrize(
    "cost,gn,selector,dim",
    [
        (None, False, "actor", 6),
        ("1+0.2*x0^2+0.1*u^2", True, "enumeration", 12),
        (None, False, "enumeration", 20),
    ],
)
def test_conventional_gpi_targets_gn_weights_and_replay(monkeypatch, cost, gn, selector, dim):
    problem = fixture(gn=gn, cost=cost, selector=selector, dim=dim)
    calls = []
    greedy, epoch = gpi.greedy_action, gpi.Network.epoch

    def capture(*a, **kw):
        result = greedy(*a, **kw)
        calls.append((result.action, result.score, result.gn_reason, result.evaluations))
        return result

    def capture_epoch(self, x, target, *a, **kw):
        calls.append((self.actor, x.copy(), target.copy()))
        return epoch(self, x, target, *a, **kw)

    monkeypatch.setattr(gpi, "greedy_action", capture)
    monkeypatch.setattr(gpi.Network, "epoch", capture_epoch)
    baseline = gpi.train_meshless_gpi(problem)
    frozen = calls[:]
    calls.clear()
    accelerated = gpi.train_meshless_gpi(problem, rust_gpi_kernels=KERNELS)
    compare(frozen, calls)
    compare(baseline, {k: accelerated[k] for k in baseline})
    assert 0 < accelerated["gpi_batch_workspace_bound_bytes"] < 1_000_000
    counters = accelerated["gpi_kernel_counts"]
    assert counters["rust_rk4_batches"] > 3 and counters["rust_rk4_rows"] > 137
    assert counters["rust_actor_mlp_vjp_rows"] > 137
    assert counters.get("python_gn_rk4_rows", 0) > 0 if gn else "python_gn_rk4_rows" not in counters
    assert any(row["gn_accepted"] > 0 for row in baseline["history"]) is gn
    assert "gpi_kernel_counts" not in baseline


def test_batch_rejection_and_absorbing_origin_have_reference_semantics():
    from control_lab.optimization.optimal_control.gpi_batch import GPIBatch
    from control_lab.optimization.optimal_control.meshless_model import MeshlessModel

    problem = fixture(cost="x0^2")
    model = MeshlessModel.from_problem(problem)
    batch = GPIBatch(problem, model, KERNELS, lambda: False)
    x = np.array([[0] * 6, [0, 1, 0, 0, 0, 0], [1] * 6, [0.24, 0, 0, 0, 0, 0]])
    u = np.array([[0], [0], [1.4], [0]])
    rows = batch.transitions(x, u)
    for row, xi, ui in zip(rows, x, u, strict=True):
        expected = model.transition(xi, ui)
        compare(
            (row.x_next, row.cost, row.status, row.terminal),
            (expected.x_next, expected.cost, expected.status, expected.terminal),
        )
    assert [row.status for row in rows] == ["ok", "invalid_cost", "domain_exit", "ok"]
    assert rows[0].terminal and rows[-1].terminal
    assert batch.counters["python_rk4_classification_rows"] == 1


def test_batch_refuses_wrong_mode_absent_invalid_and_honors_cancel():
    with pytest.raises(ValidationError, match="convencional"):
        gpi.train_meshless_gpi(fixture(variant="direct_gpi"), rust_gpi_kernels=KERNELS)
    with pytest.raises(ValidationError, match="RK4"):
        gpi.train_meshless_gpi(fixture(), rust_gpi_kernels={})
    with pytest.raises(ValidationError, match="forward"):
        gpi.train_meshless_gpi(fixture(), rust_gpi_kernels={"vi_fn": KERNELS["vi_fn"]})
    with pytest.raises(ValidationError, match="Saída inválida"):
        gpi.train_meshless_gpi(
            fixture(), rust_gpi_kernels={**KERNELS, "vi_fn": lambda *_a, **_kw: (np.ones(0),) * 4}
        )

    stopped = False

    def run_then_cancel(*a, **kw):
        nonlocal stopped
        r = KERNELS["vi_fn"](*a, **kw)
        stopped = True
        return r

    out = gpi.train_meshless_gpi(
        fixture(), cancelled=lambda: stopped, rust_gpi_kernels={**KERNELS, "vi_fn": run_then_cancel}
    )
    assert out["status"] == "cancelled"
    assert out["history"] == []
    assert out["gpi_kernel_counts"]["rust_rk4_batches"] == 1
