"""Physical direct-GPI adjoint and end-to-end training parity."""

from dataclasses import replace

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem, QuadraticCost
from control_lab.diagnostics import ValidationError
from control_lab.optimization.optimal_control import meshless_gpi as gpi
from control_lab.optimization.optimal_control.direct_gpi_batch import (
    DirectGPIBatch,
    direct_batch_width,
)
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.reverse_objective import adjoint_problem_score
from control_lab.optimization.optimal_control.rust_bridge import eval_actor_rk4_vjp_batch_native

from tests.unit.f6.test_rust_cov_gpi import KERNELS, compare, fixture

DIRECT = {**KERNELS, "vjp_fn": eval_actor_rk4_vjp_batch_native, "retained_rk4": True}


def problem(*, substeps=2, block=1, cost="symbolic", dim=6, selector="actor"):
    p = fixture(
        variant="direct_gpi",
        dim=dim,
        selector=selector,
        cost="1+0.2*x0^2+0.1*u^2" if cost == "symbolic" else None,
    )
    if cost == "quadratic":
        p = replace(
            p,
            cost=QuadraticCost(
                0.75,
                tuple(tuple(row) for row in np.diag(np.arange(1, dim + 1) / 10)),
                ((0.7,),),
                (0.1,) * dim,
                (0.25,),
            ),
        )
    return replace(
        p, substeps=substeps, training=replace(p.training, updates=block, block_size=block)
    )


def scores(p, kernels=DIRECT):
    model = MeshlessModel.from_problem(p)
    critic = gpi.Network(len(p.states), 1, np.random.default_rng(123), hidden_layers=(4,))
    for bias in critic.params[1:-2:2]:
        bias.fill(0.8)  # stay away from ReLU kinks for finite differences
    adapter = DirectGPIBatch(p, model, kernels, lambda: False, p.training)
    return model, adjoint_problem_score(p, model, critic), adapter.bind_score(critic), adapter


@pytest.mark.parametrize("substeps,cost", [(1, "unit"), (2, "quadratic"), (8, "symbolic")])
def test_direct_physical_and_composite_adjoint(substeps, cost):
    p = problem(substeps=substeps, cost=cost)
    dto = p.to_dict()
    dto["actions"].append({"name": "v", "lower": -12, "upper": 2})
    dto["nominal_action"] = [0.2, -1.0]
    dto["dynamics"][1] += "+0.07*v"
    if cost == "quadratic":
        dto["cost"]["r"] = [[0.7, 0.02], [0.02, 0.1]]
        dto["cost"]["action_reference"] = [0.25, -1.0]
    if cost == "symbolic":
        dto["cost"] += "+0.03*v^2"
    p = MeshlessProblem.from_dict(dto)
    model, ref, score, adapter = scores(p)
    x = np.array([[0.65, 0.36, 0.05, 0.11, -0.02, 0.13]])
    u = np.array([[0.3, -2.0]])
    actual = score(x, u)
    expected = ref(x[0], u[0])
    assert actual.valid[0] and expected.valid and not expected.terminal
    compare(
        (actual.value[0], actual.dx[0], actual.du[0]), (expected.value, expected.dx, expected.du)
    )
    eps = 2e-6
    diff_x, diff_u = np.empty_like(x), np.empty_like(u)
    for array, diff in [(x, diff_x), (u, diff_u)]:
        for i in np.ndindex(array.shape):
            v = array[i]
            array[i] = v + eps
            plus = ref(x[0], u[0])
            array[i] = v - eps
            minus = ref(x[0], u[0])
            array[i] = v
            assert plus.valid and minus.valid and not plus.terminal and not minus.terminal
            diff[i] = (plus.value - minus.value) / (2 * eps)
    np.testing.assert_allclose(actual.dx, diff_x, atol=1e-9, rtol=1e-7)
    np.testing.assert_allclose(actual.du, diff_u, atol=1e-9, rtol=1e-7)

    # Composite finite differences in dense actor parameters, independent scalar objective.
    actor = gpi.Network(6, 2, np.random.default_rng(9), True, hidden_layers=(4,))
    actor.params[1].fill(0.5)
    z = model.normalize_state(x)
    y, activations, _ = actor.forward(z)
    output = score(x, model.denormalize_action(y))
    scale = (model.action_upper - model.action_lower) / 2
    gradient = actor.parameter_gradients(y, activations, output.du * scale)

    def objective():
        a = model.denormalize_action(actor.forward(z)[0][0])
        result = ref(x[0], a)
        assert result.valid and not result.terminal
        return result.value

    for weights, predicted in zip(actor.params, gradient, strict=True):
        fd = np.empty_like(weights)
        for i in np.ndindex(weights.shape):
            v = weights[i]
            weights[i] = v + eps
            plus = objective()
            weights[i] = v - eps
            minus = objective()
            weights[i] = v
            fd[i] = (plus - minus) / (2 * eps)
        np.testing.assert_allclose(predicted, fd, atol=1e-9, rtol=1e-7)
    assert adapter.counters["rust_saved_rk4_rows"] == 2
    assert adapter.counters["rust_actor_vjp_rows"] == 2
    assert "python_direct_adjoint_rows" not in adapter.counters


def test_terminal_and_rejected_status_do_not_contribute_wrong_gradient():
    _m, ref, score, adapter = scores(problem())
    x = np.array([[0] * 6, [0.24, 0, 0, 0, 0, 0], [1] * 6, [1.1] * 6, [0.5] * 6])
    u = np.array([[0.2], [0], [1.4], [0], [1.5]])
    val, dx, du, valid = score(x, u)
    assert valid.tolist() == [True, True, False, False, False]
    for i, (xi, ui) in enumerate(zip(x, u, strict=True)):
        expected = ref(xi, ui)
        compare(
            (val[i], dx[i], du[i], bool(valid[i])),
            (expected.value, expected.dx, expected.du, expected.valid),
        )
        assert expected.terminal == (i < 2)
    assert val[0] == 0 and val[1] > 0 and du[1, 0] != 0
    np.testing.assert_array_equal(du[[0, 2, 3, 4]], 0)
    assert adapter.counters["rust_saved_rk4_rows"] == 1
    assert adapter.counters["python_direct_adjoint_rows"] == 4


@pytest.mark.parametrize("block,dim,selector", [(1, 6, "actor"), (5, 12, "enumeration")])
def test_direct_training_schedule_weights_diagnostics(block, dim, selector):
    p = problem(block=block, dim=dim, selector=selector, substeps=2 if block == 1 else 8)
    base = gpi.train_meshless_gpi(p)
    run = gpi.train_meshless_gpi(p, rust_direct_gpi_kernels=DIRECT)
    compare(base, {k: run[k] for k in base})
    assert base["history"][-1]["actor_updates"] == 2 * block
    counts = run["gpi_kernel_counts"]
    assert counts["rust_saved_rk4_rows"] == counts["rust_actor_vjp_rows"] > 137
    assert counts["rust_actor_mlp_vjp_rows"] == 2 * block * p.training.points
    assert counts["rust_rk4_batches"] > 0  # separately, fixed-policy critic RK4
    assert run["gpi_batch_workspace_bound_bytes"] > 0


def test_direct_internal_contract_memory_and_cancellation():
    p = problem()
    wide = replace(problem(dim=20, substeps=64), training=replace(p.training, batch_size=256))
    assert direct_batch_width(wide, wide.training) * 4 * 20 * 64 * 8 <= 2 * 1024**2
    with pytest.raises(ValidationError, match="exclusivos"):
        gpi.train_meshless_gpi(fixture(), rust_direct_gpi_kernels=DIRECT)
    with pytest.raises(ValidationError, match="retido"):
        gpi.train_meshless_gpi(p, rust_direct_gpi_kernels={**DIRECT, "retained_rk4": False})

    def oom(*_a, **_kw):
        raise MemoryError("synthetic test")

    with pytest.raises(MemoryError, match="synthetic"):
        gpi.train_meshless_gpi(p, rust_direct_gpi_kernels={**DIRECT, "vjp_fn": oom})

    def malformed(*_a, **_kw):
        return (np.ones(0),) * 5

    with pytest.raises(ValidationError, match="Saída inválida"):
        gpi.train_meshless_gpi(p, rust_direct_gpi_kernels={**DIRECT, "vjp_fn": malformed})

    cancelled = False

    def interrupt(*a, **kw):
        nonlocal cancelled
        ret = DIRECT["vjp_fn"](*a, **kw)
        cancelled = True
        return ret

    result = gpi.train_meshless_gpi(
        p,
        rust_direct_gpi_kernels={**DIRECT, "vjp_fn": interrupt},
        cancelled=lambda: cancelled,
    )
    assert (
        result["status"] == "cancelled" and not result["history"] and not result["battery"]["runs"]
    )
