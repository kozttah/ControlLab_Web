"""Conventional GPI parity with real RK4 and actor kernels (no Worker dependency)."""

from dataclasses import replace

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import ValidationError, strict_json_dumps
from control_lab.optimization.optimal_control import meshless_gpi as gpi
from control_lab.optimization.optimal_control.conventional_gn_batch import drive_gn_requests
from control_lab.optimization.optimal_control.meshless_greedy import greedy_action_requests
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


def test_rust_max_gpi_gn_single_stage_independent_normal_equation_and_clipped_one_sided_stencil():
    lo, hi = np.array([-2.0]), np.array([1.0])
    starts = [np.array([1.0]), np.array([-2.0])]
    nominal = [(), ()]

    # Minimum of g(u)=(u−.25)^2+.2; harmonic zero tail is monotone in g.
    def step(u):
        return np.array([0.0]), (float(u[0]) - 0.25) ** 2 + 0.2, True

    recorded = []

    def transitions(x, u):
        recorded.append(u.copy())
        return [step(cmd) for cmd in u]

    sessions = [
        greedy_action_requests(lo, hi, old, cand, step, lambda _: 0.0, use_gauss_newton=True)
        for old, cand in zip(starts, nominal, strict=True)
    ]
    observed = drive_gn_requests(np.zeros((2, 1)), sessions, transitions, lambda: None)
    assert both_accept(observed)
    h = 2e-5 * 1.5
    for original, inward, result in zip([1.0, -2.0], [1.0 - h, -2.0 + h], observed, strict=True):
        r = np.sqrt((original - 0.25) ** 2 + 0.2)
        slope = (np.sqrt((inward - 0.25) ** 2 + 0.2) - r) / ((inward - original) / 1.5)
        expected = original + 1.5 * np.clip(
            -slope * r / (slope * slope + max(1e-12, 1e-6 * slope * slope)), -0.5, 0.5
        )
        assert result.evaluations == 3 and result.action[0] == pytest.approx(expected, abs=1e-11)
    np.testing.assert_allclose(recorded[0].ravel(), [1 - h, -2 + h], atol=1e-13)
    assert recording_shape(recorded) == [(2, 1), (2, 1)]


def both_accept(results):
    return all(result.gn_accepted for result in results)


def recording_shape(batches):
    return [batch.shape for batch in batches]


def large_box(dim, inputs, cost, gn=True):
    p = fixture(gn=gn, dim=dim, cost=None if cost == "quadratic" else cost)
    dto = p.to_dict()
    dto["actions"] = [
        {"name": f"u{i}", "lower": -0.9 + 0.1 * i, "upper": 1.3 + 0.1 * i} for i in range(inputs)
    ]
    dto["nominal_action"] = [0.0] * inputs
    dto["dynamics"] = [f"-0.8*x{i} + 0.16*x{(i + 1) % dim} + 0.5*u{i % inputs}" for i in range(dim)]
    if cost == "quadratic":
        dto["cost"] = dict(
            constant=0.3,
            q=np.eye(dim).tolist(),
            r=np.eye(inputs).tolist(),
            state_reference=[0.0] * dim,
            action_reference=[0.0] * inputs,
        )
    return MeshlessProblem.from_dict(dto)


@pytest.mark.parametrize(
    "dim,inputs,cost", [(6, 2, None), (12, 4, "1+0.1*x0^2"), (20, 4, "quadratic")]
)
def test_rust_max_gpi_gn_same_gpi_targets_weights_and_rollout_for_box_reference(dim, inputs, cost):
    p = large_box(dim, inputs, cost)
    scalar = gpi.train_meshless_gpi(p, rust_gpi_kernels=KERNELS)
    batched = gpi.train_meshless_gpi(
        p, rust_gpi_kernels={**KERNELS, "conventional_gn_batches": True}
    )
    ignored = {"gpi_kernel_counts", "gpi_batch_workspace_bound_bytes"}
    compare(
        {k: v for k, v in scalar.items() if k not in ignored},
        {k: v for k, v in batched.items() if k not in ignored},
    )
    src, dst = scalar["gpi_kernel_counts"], batched["gpi_kernel_counts"]
    assert not src.get("gn_batched_rk4_rows") and not dst.get("python_gn_rk4_rows")
    assert dst["gn_batched_rk4_rows"] == src["python_gn_rk4_rows"]
    assert 0 < dst["gn_batched_rk4_batches"] < dst["gn_batched_rk4_rows"]
    assert dst["gn_stencil_requests"] + dst["gn_trial_requests"] == src["python_gn_rk4_rows"]
    assert dst["gn_accepted_rows"] > 0


@pytest.mark.parametrize("mode", ["zero", "quadratic"])
def test_rust_max_gpi_gn_exact_ellipsoid_target_gn_and_off_negative_control(mode):
    from tests.unit.f6.test_ellipsoid_gpi_native import NATIVE, problem

    p, _ = problem(mode, gn=True)
    old = gpi.train_meshless_gpi(p, rust_gpi_kernels=NATIVE)
    new = gpi.train_meshless_gpi(p, rust_gpi_kernels={**NATIVE, "conventional_gn_batches": True})
    ignored = {"gpi_kernel_counts", "gpi_batch_workspace_bound_bytes"}
    compare(
        {k: v for k, v in old.items() if k not in ignored},
        {k: v for k, v in new.items() if k not in ignored},
    )
    assert new["gpi_kernel_counts"]["gn_batched_rk4_rows"] > 0
    q = replace(p, use_gauss_newton=False)
    off = gpi.train_meshless_gpi(q, rust_gpi_kernels=NATIVE)
    disabled = gpi.train_meshless_gpi(
        q, rust_gpi_kernels={**NATIVE, "conventional_gn_batches": True}
    )
    compare(off, disabled)
    assert "gn_batched_rk4_rows" not in disabled["gpi_kernel_counts"]


@pytest.mark.parametrize("where", ["rk4", "mlp"])
def test_rust_max_gpi_gn_box_gn_cancel_before_adam_or_diagnostic(where):
    p = large_box(6, 2, None)
    stopped = False
    calls = 0
    kernels = {**KERNELS, "conventional_gn_batches": True}
    key = "vi_fn" if where == "rk4" else "network_vjp"

    def cancel_after_work(*a, **kw):
        nonlocal stopped, calls
        ret = KERNELS[key](*a, **kw)
        calls += 1
        stopped = calls == (2 if where == "rk4" else 1)
        return ret

    kernels[key] = cancel_after_work
    got = gpi.train_meshless_gpi(p, rust_gpi_kernels=kernels, cancelled=lambda: stopped)
    rng = np.random.default_rng(p.training.seed)
    gpi.Network(6, 1, rng, hidden_layers=p.critic_hidden_layers)
    actor = gpi.Network(6, 2, rng, True, hidden_layers=p.actor_hidden_layers)
    assert stopped and got["status"] == "cancelled" and not got["history"]
    assert not got["battery"]["runs"]
    assert strict_json_dumps(got["actor"]) == strict_json_dumps(actor.export())


def test_rust_max_gpi_gn_boundary_rechecks_and_invalid_cost_match_scalar():
    from control_lab.optimization.optimal_control.gpi_batch import GPIBatch
    from control_lab.optimization.optimal_control.meshless_model import MeshlessModel

    p = large_box(6, 2, "1+0.1*x0^2")
    dto = p.to_dict()
    # Face samples along x0 remain exactly on the face through every RK
    # stage, while u1 causes a genuine invalid-cost subset elsewhere.
    dto["dynamics"][0] = "0"
    dto["cost"] = "1-2*u1"
    p = MeshlessProblem.from_dict(dto)
    legacy = gpi.train_meshless_gpi(p, rust_gpi_kernels=KERNELS)
    batched = gpi.train_meshless_gpi(
        p, rust_gpi_kernels={**KERNELS, "conventional_gn_batches": True}
    )
    omit = {"gpi_kernel_counts", "gpi_batch_workspace_bound_bytes"}
    compare(
        {k: v for k, v in legacy.items() if k not in omit},
        {k: v for k, v in batched.items() if k not in omit},
    )
    counts = batched["gpi_kernel_counts"]
    assert 0 < counts["gn_scalar_recheck_rows"] <= counts["python_rk4_classification_rows"]
    assert 0 < counts["gn_accepted_rows"] <= counts["gn_trial_requests"]
    assert (
        counts["gn_stencil_requests"] + counts["gn_trial_requests"]
        == (legacy["gpi_kernel_counts"]["python_gn_rk4_rows"])
    )

    m = MeshlessModel.from_problem(p)
    adapter = GPIBatch(p, m, KERNELS, lambda: False)
    x = np.zeros((2, 6))
    x[:, 0] = [np.nextafter(1.0, 0.0), np.nextafter(0.23, 1.0)]
    u = np.zeros((2, 2))
    for xi, ui, got in zip(x, u, adapter.transitions(x, u), strict=True):
        ref = m.transition(xi, ui)
        compare(
            (ref.status, ref.terminal, ref.cost, ref.x_next),
            (got.status, got.terminal, got.cost, got.x_next),
        )
    assert adapter.counters["python_rk4_classification_rows"] == 2


@pytest.mark.parametrize("gn,legacy_batch", [(True, False), (False, False), (True, True)])
def test_rust_max_trace_labels_only_gn_batches_without_changing_training(
    monkeypatch, gn, legacy_batch
):
    from control_lab.optimization.optimal_control import conventional_gn_batch, gpi_batch

    if legacy_batch:

        class FactoryBatch(gpi_batch.GPIBatch):
            def __new__(cls, *_args):
                return object.__new__(NoMarkerBatch)

        class NoMarkerBatch(FactoryBatch):
            def transitions(self, x, u):
                return super().transitions(x, u)

        # Rebinding the module symbol leaves the original __new__ slot intact.
        monkeypatch.setattr(gpi_batch, "GPIBatch", FactoryBatch)

    driver = conventional_gn_batch.drive_gn_requests
    driving_transition = False

    def checked_driver(origins, sessions, transitions, check, *, record=None):
        def scoped_transition(x, u):
            nonlocal driving_transition
            assert not driving_transition
            driving_transition = True
            try:
                return transitions(x, u)
            finally:
                driving_transition = False

        return driver(origins, sessions, scoped_transition, check, record=record)

    monkeypatch.setattr(conventional_gn_batch, "drive_gn_requests", checked_driver)
    problem = fixture(gn=gn)
    kernels = {**KERNELS, "conventional_gn_batches": True}
    trace = []
    instrumenting = False

    def base(*args, **kwargs):
        result = KERNELS["vi_fn"](*args, **kwargs)
        assert not (instrumenting and driving_transition and not legacy_batch)
        trace.append((driving_transition, len(args[2])))
        return result

    def observed(*args, **kwargs):
        result = KERNELS["vi_fn"](*args, **kwargs)
        assert driving_transition and not legacy_batch
        trace.append((driving_transition, len(args[2])))
        return result

    original = gpi.train_meshless_gpi(problem, rust_gpi_kernels={**kernels, "vi_fn": base})
    original_trace = trace.copy()
    assert any(in_driver for in_driver, _ in original_trace) is gn
    assert any(not in_driver for in_driver, _ in original_trace)
    trace.clear()
    instrumenting = True
    instrumented = gpi.train_meshless_gpi(
        problem,
        rust_gpi_kernels={**kernels, "vi_fn": base, "vi_gpi_gn_observed": observed},
    )
    compare(original, instrumented)
    assert trace == original_trace


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ("valid", "accepted"),
        ("disabled", "disabled"),
        ("nonfinite", "nonfinite_residual"),
        ("immobile", "no_free_coordinate"),
        ("overflow", "numerical_refinement_failure"),
    ],
)
def test_rust_max_trace_hoists_stock_gn_reference_exp_lazily(monkeypatch, case, expected):
    import struct

    from control_lab.optimization.optimal_control import meshless_greedy

    arg = struct.unpack("<d", bytes.fromhex("f1f737ce6c03d4bf"))[0]
    stock_exp = meshless_greedy.math.exp
    exp_arguments = []
    exp_values = []
    logit_calls = []

    def exp(x):
        exp_arguments.append(x)
        value = stock_exp(x)
        exp_values.append(value)
        return value

    def logit(_x):
        logit_calls.append(None)
        if case == "nonfinite":
            return float("inf")
        if case == "overflow" and len(logit_calls) > 1:
            return 2000.0
        return -2.0 * arg

    def step(action):
        delta = action - 0.3
        return action.copy(), 1.0 + float(delta @ delta), False

    monkeypatch.setattr(meshless_greedy.math, "exp", exp)
    limit = np.zeros(2) if case == "immobile" else np.ones(2)
    result = meshless_greedy.greedy_action(
        -limit,
        limit,
        np.zeros(4, dtype=np.float32)[::2],
        (),
        step,
        lambda _x: 0.5,
        use_gauss_newton=case != "disabled",
        logit=logit,
    )
    assert result.gn_reason == expected
    if case == "valid":
        assert exp_arguments == [0.0, arg, 0.0, 0.0, 0.0, 0.0]
        assert struct.pack("<d", exp_values[1]) == struct.pack("<d", stock_exp(arg))
        assert result.evaluations == 6
        assert result.gn_gain > 0
    elif case == "overflow":
        assert exp_arguments == [1000.0 + arg]
        assert result.evaluations == 1
    else:
        assert exp_arguments == []
        assert result.evaluations == 1


@pytest.mark.parametrize("terminal,at_bound", [(False, False), (False, True), (True, True)])
def test_rust_max_trace_gn_builds_columns_in_place(monkeypatch, terminal, at_bound):
    from control_lab.optimization.optimal_control import meshless_greedy

    trace = []
    current = []
    subtract, divide = np.subtract, np.divide

    def capture_subtract(right, left, *, out):
        assert out.dtype == np.float64 and not np.shares_memory(out, right)
        assert not np.shares_memory(out, left)
        expected = subtract(right, left)
        current.append((out, expected))
        return subtract(right, left, out=out)

    def capture_divide(column, width, *, out):
        previous, expected = current.pop()
        assert previous is column is out
        assert out.tobytes() == expected.tobytes()
        trace.append(width)
        actual = divide(column, width, out=out)
        assert actual.tobytes() == divide(expected, width).tobytes()
        return actual

    monkeypatch.setattr(meshless_greedy.np, "subtract", capture_subtract)
    monkeypatch.setattr(meshless_greedy.np, "divide", capture_divide)

    def step(u):
        delta = u - 0.3
        return u.copy(), 1.0 + float(delta @ delta), terminal

    result = meshless_greedy.greedy_action(
        -np.ones(2),
        np.ones(2),
        np.array([-1.0 if at_bound else 0.0, 0.0]),
        (),
        step,
        lambda _x: 0.5,
        use_gauss_newton=True,
        logit=lambda _x: 1.0,
    )
    assert result.gn_reason == "accepted" and not current
    np.testing.assert_allclose(trace, [2e-5 if at_bound else 4e-5, 4e-5], rtol=1e-10)
    assert result.evaluations == (5 if at_bound else 6)
