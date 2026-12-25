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


def _run_native_full_gn_case(
    lo, hi, origins, incumbents, step_fn, value_fn, logit_fn, *, quad_stage=None, critic_mlp=None
):
    from control_lab.optimization.optimal_control.conventional_gn_batch import run_full_gpi_gn_batch
    from control_lab.optimization.optimal_control.rust_bridge import gpi_gn_propose_batch_native

    chunk = [
        (origins[i], incumbents[i], [], lambda u, i=i: step_fn(i, u)) for i in range(len(origins))
    ]

    def batch_transitions(xs, us):
        # Match row index via exact origin lookup (origins are distinct or index-tagged).
        out = []
        for x_row, u_row in zip(xs, us, strict=True):
            idx = int(np.argmin(np.linalg.norm(origins - x_row, axis=1)))
            out.append(step_fn(idx, u_row))
        return out

    return run_full_gpi_gn_batch(
        lo=lo,
        hi=hi,
        chunk=chunk,
        transitions=batch_transitions,
        value=value_fn,
        logit=logit_fn,
        gn_propose_fn=gpi_gn_propose_batch_native,
        check=lambda: None,
        quad_stage=quad_stage,
        critic_mlp=critic_mlp,
    )


def test_rust_max_gpi_gn_full_proposal_frozen_critic_edge_cases_match_scalar_oracle():
    """Independent oracle covering frozen critic/logits, singularity, non-connectivity,
    saturation, ties, terminal/domain crossing, and backtracking acceptance/rejection."""
    from control_lab.optimization.optimal_control.meshless_greedy import (
        greedy_action,
        quadratic_stage_factors,
        quadratic_stage_residual,
    )
    from control_lab.optimization.optimal_control.rust_bridge import (
        eval_critic_mlp_forward_native,
        gpi_gn_propose_batch_native,
    )

    # 1. Native critic MLP forward parity against Network.forward (expit + raw logit)
    rng = np.random.default_rng(17)
    critic = gpi.Network(4, 1, rng, hidden_layers=(5, 3))
    widths = np.array([4, 5, 3, 1], dtype=np.int32)
    params = np.concatenate([p.ravel() for p in critic.params])
    state_lo = np.array([-2.0, -1.0, -0.5, -3.0])
    state_hi = np.array([2.0, 3.0, 1.5, 1.0])
    pts = rng.uniform(state_lo, state_hi, size=(12, 4))
    xc = 0.5 * state_lo + 0.5 * state_hi
    xs = 0.5 * state_hi - 0.5 * state_lo
    py_w, _, py_raw = critic.forward((pts - xc) / xs)
    rs_w, rs_raw = eval_critic_mlp_forward_native(
        widths, params, pts, state_lo=state_lo, state_hi=state_hi
    )
    np.testing.assert_allclose(rs_raw, py_raw[:, 0], atol=1e-14, rtol=1e-14)
    np.testing.assert_allclose(rs_w, py_w[:, 0], atol=1e-14, rtol=1e-14)

    # 2. Frozen weights/logits + quadratic stage residual (central & clipped one-sided stencil)
    lo = np.array([-1.0, -2.0])
    hi = np.array([1.0, 1.5])
    origins = np.array([[0.2, -0.3, 0.1, 0.4], [-0.4, 0.5, -0.2, 0.1]])
    incumbents = np.array([[0.1, -0.5], [1.0, -2.0]])
    q_mat = np.diag([1.0, 0.5, 0.25, 0.75])
    r_mat = np.diag([0.4, 0.2])
    lx, lu = quadratic_stage_factors(q_mat, r_mat)
    x_ref = np.zeros(4)
    u_ref = np.array([0.1, -0.1])
    dt, floor = 0.2, 0.15

    def step_quad(i, u):
        x = origins[i]
        y = np.clip(
            0.85 * x + np.array([0.3 * u[0], -0.2 * u[1], 0.1 * u[0], 0.15 * u[1]]), -1.5, 1.5
        )
        ex, ey, eu = x - x_ref, y - x_ref, u - u_ref
        l0 = floor + float(ex @ q_mat @ ex + eu @ r_mat @ eu)
        l1 = floor + float(ey @ q_mat @ ey + eu @ r_mat @ eu)
        return y, 0.5 * dt * (l0 + l1), False

    def val_fn(y):
        return float(critic.forward(((y - xc) / xs)[None, :])[0][0, 0])

    def log_fn(y):
        return float(critic.forward(((y - xc) / xs)[None, :])[2][0, 0])

    scalar_quad = [
        greedy_action(
            lo,
            hi,
            incumbents[i],
            (),
            lambda u, i=i: step_quad(i, u),
            val_fn,
            use_gauss_newton=True,
            logit=log_fn,
            stage_residual=lambda u, y, _g, x=origins[i]: quadratic_stage_residual(
                x, u, y, dt=dt, floor=floor, lx=lx, lu=lu, x_ref=x_ref, u_ref=u_ref
            ),
        )
        for i in range(2)
    ]
    native_quad = _run_native_full_gn_case(
        lo,
        hi,
        origins,
        incumbents,
        step_quad,
        val_fn,
        log_fn,
        quad_stage=(dt, floor, lx, lu, x_ref, u_ref),
        critic_mlp=(widths, params, state_lo, state_hi),
    )
    for py_res, rs_res in zip(scalar_quad, native_quad, strict=True):
        assert rs_res.gn_reason == py_res.gn_reason == "accepted"
        assert rs_res.evaluations == py_res.evaluations
        assert rs_res.rejections == py_res.rejections
        np.testing.assert_allclose(rs_res.action, py_res.action, atol=1e-9, rtol=1e-9)
        assert rs_res.score == pytest.approx(py_res.score, abs=1e-12)
        assert rs_res.gn_gain == pytest.approx(py_res.gn_gain, abs=1e-12)

    # 3. Singularity / flat derivative & no_free_coordinate
    res_flat = _run_native_full_gn_case(
        np.array([-1.0]),
        np.array([1.0]),
        np.array([[0.0]]),
        np.array([[0.0]]),
        lambda _i, _u: (np.array([0.0]), 0.5, True),
        lambda _y: 0.0,
        None,
    )[0]
    assert res_flat.gn_reason == "flat_derivative" and res_flat.gn_gain == 0.0

    res_nofree = _run_native_full_gn_case(
        np.array([0.5]),
        np.array([0.5]),
        np.array([[0.0]]),
        np.array([[0.5]]),
        lambda _i, _u: (np.array([0.0]), 0.5, True),
        lambda _y: 0.0,
        None,
    )[0]
    assert res_nofree.gn_reason == "no_free_coordinate"

    # 4. Non-connectivity / inadmissible stencil & no_admissible incumbent
    res_noadm = _run_native_full_gn_case(
        np.array([-1.0]),
        np.array([1.0]),
        np.array([[0.0]]),
        np.array([[0.0]]),
        lambda _i, _u: None,
        lambda _y: 0.5,
        None,
    )[0]
    assert res_noadm.gn_reason == "no_admissible" and res_noadm.action is None

    res_stencil_inadm = _run_native_full_gn_case(
        np.array([-1.0]),
        np.array([1.0]),
        np.array([[0.0]]),
        np.array([[0.0]]),
        lambda _i, u: (np.array([0.0]), 0.5, False) if float(u[0]) == 0.0 else None,
        lambda _y: 0.4,
        None,
    )[0]
    assert res_stencil_inadm.gn_reason == "stencil_inadmissible"
    assert res_stencil_inadm.rejections["inadmissible_transition"] == 2

    # 5. Saturation: w == 1.0 without logit -> numerical_refinement_failure;
    #    with raw logit -> valid finite GN step accepted!
    def sat_step(_i, u):
        return u.copy(), 0.4 + (float(u[0]) - 0.3) ** 2, False

    res_sat_nologit = _run_native_full_gn_case(
        np.array([-1.0]),
        np.array([1.0]),
        np.array([[0.0]]),
        np.array([[0.0]]),
        sat_step,
        lambda _y: 1.0,
        None,
    )[0]
    assert res_sat_nologit.gn_reason == "numerical_refinement_failure"

    def sat_logit(y):
        return 8.0 + 0.5 * float(y[0])

    def sat_val(y):
        return float(1.0 / (1.0 + np.exp(-sat_logit(y))))

    res_sat_logit = _run_native_full_gn_case(
        np.array([-1.0]),
        np.array([1.0]),
        np.array([[0.0]]),
        np.array([[0.0]]),
        sat_step,
        sat_val,
        sat_logit,
    )[0]
    py_sat_logit = greedy_action(
        np.array([-1.0]),
        np.array([1.0]),
        np.array([0.0]),
        (),
        lambda u: sat_step(0, u),
        sat_val,
        use_gauss_newton=True,
        logit=sat_logit,
    )
    assert res_sat_logit.gn_reason == py_sat_logit.gn_reason == "accepted"
    np.testing.assert_allclose(res_sat_logit.action, py_sat_logit.action, atol=1e-11)

    # 6. Terminal crossing with logit=None skips crossing side (one-sided fallback)
    def crossing_step(_i, u):
        val = float(u[0])
        return np.array([val]), 0.5 + (val - 0.4) ** 2, val < 0.0

    py_cross = greedy_action(
        np.array([-1.0]),
        np.array([1.0]),
        np.array([0.0]),
        (),
        lambda u: crossing_step(0, u),
        lambda _y: 0.3,
        use_gauss_newton=True,
        logit=None,
    )
    rs_cross = _run_native_full_gn_case(
        np.array([-1.0]),
        np.array([1.0]),
        np.array([[0.0]]),
        np.array([[0.0]]),
        crossing_step,
        lambda _y: 0.3,
        None,
    )[0]
    assert rs_cross.gn_reason == py_cross.gn_reason == "accepted"
    assert rs_cross.evaluations == py_cross.evaluations
    np.testing.assert_allclose(rs_cross.action, py_cross.action, atol=1e-12)

    # 7. Ties & backtracking rejected vs accepted on backtracking step k > 0
    tol = 64.0 * np.finfo(float).eps

    def tie_or_reject_step(_i, u):
        # Negative slope at 0 so GN steps right, but all trial steps are strictly worse / within 0.5*tol
        val = float(u[0])
        if abs(val) <= 1e-4:
            return np.array([val]), 1.0 - 2.0 * val, True
        return np.array([val]), 1.0 - 0.1 * tol, True

    py_rej = greedy_action(
        np.array([-1.0]),
        np.array([1.0]),
        np.array([0.0]),
        (),
        lambda u: tie_or_reject_step(0, u),
        lambda _y: 0.0,
        use_gauss_newton=True,
        logit=None,
    )
    rs_rej = _run_native_full_gn_case(
        np.array([-1.0]),
        np.array([1.0]),
        np.array([[0.0]]),
        np.array([[0.0]]),
        tie_or_reject_step,
        lambda _y: 0.0,
        None,
    )[0]
    assert rs_rej.gn_reason == py_rej.gn_reason == "backtracking_rejected"
    assert rs_rej.evaluations == py_rej.evaluations
    assert rs_rej.rejections == py_rej.rejections
    assert rs_rej.rejections["no_q_improvement"] == 8

    # Line search accepted strictly after halving (k > 0)
    def halve_accept_step(_i, u):
        val = float(u[0])
        if val > 0.15:
            return np.array([val]), 5.0, True
        return np.array([val]), 1.0 + (val - 0.1) ** 2, True

    py_halve = greedy_action(
        np.array([-1.0]),
        np.array([1.0]),
        np.array([0.0]),
        (),
        lambda u: halve_accept_step(0, u),
        lambda _y: 0.0,
        use_gauss_newton=True,
        logit=None,
    )
    rs_halve = _run_native_full_gn_case(
        np.array([-1.0]),
        np.array([1.0]),
        np.array([[0.0]]),
        np.array([[0.0]]),
        halve_accept_step,
        lambda _y: 0.0,
        None,
    )[0]
    assert rs_halve.gn_reason == py_halve.gn_reason == "accepted"
    assert rs_halve.evaluations == py_halve.evaluations
    assert rs_halve.rejections == py_halve.rejections
    assert rs_halve.rejections["no_q_improvement"] >= 1
    np.testing.assert_allclose(rs_halve.action, py_halve.action, atol=1e-12)

    # 8. +inf incumbent logit -> nonfinite_residual; stencil exp overflow -> numerical_refinement_failure
    res_inf = _run_native_full_gn_case(
        np.array([-1.0]),
        np.array([1.0]),
        np.array([[0.0]]),
        np.array([[0.0]]),
        lambda _i, u: (u.copy(), 1.0, False),
        lambda _y: 0.5,
        lambda _y: float("inf"),
    )[0]
    assert res_inf.gn_reason == "nonfinite_residual"

    def overflow_logit(y):
        return 0.0 if abs(float(y[0])) < 1e-12 else 2000.0

    py_ovf = greedy_action(
        np.array([-1.0]),
        np.array([1.0]),
        np.array([0.0]),
        (),
        lambda u: (u.copy(), 1.0, False),
        lambda _y: 0.5,
        use_gauss_newton=True,
        logit=overflow_logit,
    )
    res_ovf = _run_native_full_gn_case(
        np.array([-1.0]),
        np.array([1.0]),
        np.array([[0.0]]),
        np.array([[0.0]]),
        lambda _i, u: (u.copy(), 1.0, False),
        lambda _y: 0.5,
        overflow_logit,
    )[0]
    assert res_ovf.gn_reason == py_ovf.gn_reason == "numerical_refinement_failure"
    # Verify non-zero j_solve_rows == 0 when incumbent fails before stencil
    _, tel_inf = gpi_gn_propose_batch_native(
        lo=np.array([-1.0]),
        hi=np.array([1.0]),
        origins=np.array([[0.0]]),
        inc_actions=np.array([[0.0]]),
        inc_y=np.array([[0.0]]),
        inc_g=np.array([1.0]),
        inc_w=np.array([0.5]),
        inc_logit=np.array([float("inf")]),
        inc_terminal=np.array([0], dtype=np.int32),
        inc_valid=np.array([1], dtype=np.int32),
        has_logit=True,
        eval_transitions=lambda *_a: None,
    )
    assert tel_inf["gn_full_proposal_j_solve_rows"] == 0


@pytest.mark.parametrize(
    "dim,inputs,cost", [(6, 2, None), (12, 4, "1+0.1*x0^2"), (20, 4, "quadratic")]
)
def test_rust_max_gpi_gn_full_proposal_box_training_parity_and_counters(dim, inputs, cost):
    from control_lab.optimization.optimal_control.rust_bridge import gpi_gn_propose_batch_native

    p = large_box(dim, inputs, cost)
    ref = gpi.train_meshless_gpi(p, rust_gpi_kernels={**KERNELS, "conventional_gn_batches": True})
    full = gpi.train_meshless_gpi(
        p,
        rust_gpi_kernels={
            **KERNELS,
            "conventional_gn_full_proposal": True,
            "gpi_gn_propose_fn": gpi_gn_propose_batch_native,
            "trace_breakdown": True,
        },
    )
    ignored = {"gpi_kernel_counts", "gpi_batch_workspace_bound_bytes", "gpi_trace_breakdown"}
    compare(
        {k: v for k, v in ref.items() if k not in ignored},
        {k: v for k, v in full.items() if k not in ignored},
    )
    counts = full["gpi_kernel_counts"]
    assert counts["gn_full_proposal_batches"] > 0
    assert counts["gn_full_proposal_j_solve_rows"] > 0
    assert counts["gn_full_proposal_native_critic_rows"] > 0
    assert counts["gn_full_proposal_accepted_rows"] == counts["gn_accepted_rows"] > 0
    assert counts["gn_stencil_requests"] == counts["gn_full_proposal_stencil_evals"]
    assert counts["gn_trial_requests"] == counts["gn_full_proposal_trial_evals"]
    assert not counts.get("python_gn_rk4_rows")
    bd = full["gpi_trace_breakdown"]
    assert bd["host_gn_j_solve_ns"] == 0
    assert bd["rust_kernel_ns"] > 0 and bd["diagnose_ns"] > 0
    # Per FASE_13_RUST_MAX (06-F6-TRACE), host callbacks remain until resident integration -> never sign full.
    assert bd["full_capability_signed"] is False
    if cost is None:
        assert bd["gn_proposal_mode"] == "native_j_solve_with_host_callbacks"
    else:
        assert bd["gn_proposal_mode"] == "partial_native_with_host_cost"


@pytest.mark.parametrize("mode", ["zero", "quadratic"])
def test_rust_max_gpi_gn_full_proposal_ellipsoid_and_fail_closed(mode):
    from control_lab.optimization.optimal_control.rust_bridge import gpi_gn_propose_batch_native
    from tests.unit.f6.test_ellipsoid_gpi_native import NATIVE, problem

    p, _ = problem(mode, gn=True)
    # Fail-closed if full proposal requested without gpi_gn_propose_fn
    with pytest.raises(ValidationError, match="gpi_gn_propose_fn"):
        gpi.train_meshless_gpi(
            p, rust_gpi_kernels={**NATIVE, "conventional_gn_full_proposal": True}
        )

    ref = gpi.train_meshless_gpi(p, rust_gpi_kernels={**NATIVE, "conventional_gn_batches": True})
    full = gpi.train_meshless_gpi(
        p,
        rust_gpi_kernels={
            **NATIVE,
            "conventional_gn_full_proposal": True,
            "gpi_gn_propose_fn": gpi_gn_propose_batch_native,
            "trace_breakdown": True,
        },
    )
    ignored = {"gpi_kernel_counts", "gpi_batch_workspace_bound_bytes", "gpi_trace_breakdown"}
    compare(
        {k: v for k, v in ref.items() if k not in ignored},
        {k: v for k, v in full.items() if k not in ignored},
    )
    counts = full["gpi_kernel_counts"]
    assert counts["gn_full_proposal_j_solve_rows"] > 0
    assert counts["gn_full_proposal_native_critic_rows"] > 0
    bd = full["gpi_trace_breakdown"]
    assert bd["host_gn_j_solve_ns"] == 0
    # Ellipsoid LQR terminal evaluation stays host -> partial coverage, never falsely signed full!
    assert bd["full_capability_signed"] is False
    assert "partial_native_with_host_terminal" in bd["gn_proposal_mode"] or (
        bd["gn_proposal_mode"] == "partial_native_with_host_cost_and_terminal"
    )


def test_rust_max_trace_separates_kernel_classification_callbacks_diagnose_and_host_gn():
    """Verify separate attribution across MAX-02 host J/solve vs MAX-06 full native GN."""
    from control_lab.optimization.optimal_control.rust_bridge import gpi_gn_propose_batch_native

    p = large_box(6, 2, "1+0.1*x0^2", gn=True)
    partial = gpi.train_meshless_gpi(
        p,
        rust_gpi_kernels={**KERNELS, "conventional_gn_batches": True, "trace_breakdown": True},
    )
    full = gpi.train_meshless_gpi(
        p,
        rust_gpi_kernels={
            **KERNELS,
            "conventional_gn_full_proposal": True,
            "gpi_gn_propose_fn": gpi_gn_propose_batch_native,
            "trace_breakdown": True,
        },
    )
    pb = partial["gpi_trace_breakdown"]
    fb = full["gpi_trace_breakdown"]
    required_keys = {
        "rust_kernel_ns",
        "rust_gn_proposal_ns",
        "classification_cost_ns",
        "callbacks_ns",
        "diagnose_ns",
        "host_gn_j_solve_ns",
        "gn_proposal_mode",
        "full_capability_signed",
    }
    assert set(pb) == required_keys and set(fb) == required_keys
    assert pb["gn_proposal_mode"] == "batched_rk4_host_j_solve"
    assert pb["full_capability_signed"] is False
    assert pb["host_gn_j_solve_ns"] > 0
    assert pb["rust_kernel_ns"] > 0 and pb["classification_cost_ns"] > 0
    assert pb["callbacks_ns"] > 0 and pb["diagnose_ns"] > 0

    assert fb["host_gn_j_solve_ns"] == 0
    assert fb["rust_kernel_ns"] > 0 and fb["classification_cost_ns"] > 0
    assert fb["callbacks_ns"] > 0 and fb["diagnose_ns"] > 0
    assert fb["full_capability_signed"] is False  # symbolic host cost -> partial coverage


def test_rust_max_gpi_gn_full_proposal_cancel_before_adam():
    from control_lab.optimization.optimal_control.rust_bridge import gpi_gn_propose_batch_native

    p = large_box(6, 2, None)
    stopped = False
    calls = 0

    def cancel_after_work(*a, **kw):
        nonlocal stopped, calls
        ret = KERNELS["vi_fn"](*a, **kw)
        calls += 1
        stopped = calls == 2
        return ret

    got = gpi.train_meshless_gpi(
        p,
        rust_gpi_kernels={
            **KERNELS,
            "vi_fn": cancel_after_work,
            "conventional_gn_full_proposal": True,
            "gpi_gn_propose_fn": gpi_gn_propose_batch_native,
            "trace_breakdown": True,
        },
        cancelled=lambda: stopped,
    )
    rng = np.random.default_rng(p.training.seed)
    gpi.Network(6, 1, rng, hidden_layers=p.critic_hidden_layers)
    actor = gpi.Network(6, 2, rng, True, hidden_layers=p.actor_hidden_layers)
    assert stopped and got["status"] == "cancelled" and not got["history"]
    assert not got["battery"]["runs"]
    assert strict_json_dumps(got["actor"]) == strict_json_dumps(actor.export())
    assert got["gpi_trace_breakdown"]["gn_proposal_mode"] == "incomplete_cancelled"
    assert got["gpi_trace_breakdown"]["full_capability_signed"] is False


def test_rust_max_gpi_gn_full_proposal_terminal_crossing_with_logit_box_and_ellipsoid():
    """F9 Achado #1: non-terminal incumbent with stencil probe crossing into target (has_logit=True)."""
    from control_lab.optimization.optimal_control.conventional_gn_batch import run_full_gpi_gn_batch
    from control_lab.optimization.optimal_control.meshless_greedy import greedy_action
    from control_lab.optimization.optimal_control.rust_bridge import gpi_gn_propose_batch_native

    rng = np.random.default_rng(23)
    critic = gpi.Network(2, 1, rng, hidden_layers=(4,))
    widths = np.array([2, 4, 1], dtype=np.int32)
    params = np.concatenate([p.ravel() for p in critic.params])
    slo, shi = np.array([-1.0, -1.0]), np.array([1.0, 1.0])
    lo, hi = np.array([-1.0]), np.array([1.0])

    # Non-terminal incumbent at u=0 (y=[0.0, 0.2]); left stencil u=-2e-5 crosses into target (y[0] < 0).
    def step_cross(_i, u):
        y = np.array([float(u[0]), 0.2 - 0.1 * float(u[0])])
        return y, 0.4 + (float(u[0]) - 0.25) ** 2, float(u[0]) < 0.0

    def val_box(y):
        return float(critic.forward(y[None, :])[0][0, 0])

    def log_box(y):
        return float(critic.forward(y[None, :])[2][0, 0])

    # Case A: Box target with native critic MLP
    py_box = greedy_action(
        lo,
        hi,
        np.array([0.0]),
        (),
        lambda u: step_cross(0, u),
        val_box,
        use_gauss_newton=True,
        logit=log_box,
    )
    rs_box = _run_native_full_gn_case(
        lo,
        hi,
        np.array([[0.1, 0.2]]),
        np.array([[0.0]]),
        step_cross,
        val_box,
        log_box,
        critic_mlp=(widths, params, slo, shi),
    )[0]
    assert rs_box.gn_reason == py_box.gn_reason == "accepted"
    assert rs_box.evaluations == py_box.evaluations
    np.testing.assert_allclose(rs_box.action, py_box.action, atol=1e-10)

    # Case B: Ellipsoid "zero" terminal_override (y[0] < 0 inside ellipsoid -> log(max(v, 1e-300)))
    def term_override(y):
        if float(y[0]) < 0.0:
            return 0.0, float(np.log(max(0.05 + float(y[0]) ** 2, 1e-300)))
        return None

    def log_ellipsoid(y):
        ov = term_override(y)
        return ov[1] if ov is not None else log_box(y)

    py_ell = greedy_action(
        lo,
        hi,
        np.array([0.0]),
        (),
        lambda u: step_cross(0, u),
        val_box,
        use_gauss_newton=True,
        logit=log_ellipsoid,
    )
    rs_ell = run_full_gpi_gn_batch(
        lo=lo,
        hi=hi,
        chunk=[(np.array([0.1, 0.2]), np.array([0.0]), [], lambda u: step_cross(0, u))],
        transitions=lambda _xs, us: [step_cross(0, u) for u in us],
        value=val_box,
        logit=log_ellipsoid,
        gn_propose_fn=gpi_gn_propose_batch_native,
        check=lambda: None,
        critic_mlp=(widths, params, slo, shi),
        terminal_override=term_override,
    )[0]
    assert rs_ell.gn_reason == py_ell.gn_reason == "accepted"
    assert rs_ell.evaluations == py_ell.evaluations
    np.testing.assert_allclose(rs_ell.action, py_ell.action, atol=1e-10)


def test_rust_max_gpi_gn_full_proposal_rank_deficient_2d_jacobian_and_damped_solve():
    """F9 Achado #5: f=2 rank-1 Jacobian (det(J^T J)==0, grad!=0) solved via LM damping."""
    from control_lab.optimization.optimal_control.meshless_greedy import greedy_action

    lo, hi = np.array([-1.0, -1.0]), np.array([1.0, 1.0])

    # Depends strictly on (u0 + u1) -> both columns of J are identical -> J^T J is singular!
    def rank1_step(_i, u):
        s = float(u[0] + u[1])
        return np.array([s, 0.0]), 0.3 + (s - 0.6) ** 2, True

    py_res = greedy_action(
        lo,
        hi,
        np.array([0.0, 0.0]),
        (),
        lambda u: rank1_step(0, u),
        lambda _y: 0.0,
        use_gauss_newton=True,
    )
    rs_res = _run_native_full_gn_case(
        lo,
        hi,
        np.array([[0.0, 0.0]]),
        np.array([[0.0, 0.0]]),
        rank1_step,
        lambda _y: 0.0,
        None,
    )[0]
    # Independent analytical normal equation check
    r0 = np.sqrt(0.3 + 0.36)
    h = 2e-5
    slope = (np.sqrt(0.3 + (h - 0.6) ** 2) - np.sqrt(0.3 + (-h - 0.6) ** 2)) / (2 * h)
    jac = np.array([[slope, slope], [0.0, 0.0]])
    scale = float(np.linalg.norm(jac, ord="fro") ** 2)
    d = np.linalg.solve(
        jac.T @ jac + max(1e-12, 1e-6 * scale) * np.eye(2), -(jac.T @ np.array([r0, 0.0]))
    )
    d *= min(1.0, 0.5 / max(0.5, float(np.linalg.norm(d, np.inf))))
    assert rs_res.gn_reason == py_res.gn_reason == "accepted"
    np.testing.assert_allclose(rs_res.action, d, atol=1e-11)
    np.testing.assert_allclose(rs_res.action, py_res.action, atol=1e-12)


def test_rust_max_gpi_gn_full_proposal_one_sided_domain_exit_ties_logit_errors_and_abi_fail_closed():
    """F9 Achados #2, #4, #5: one-sided domain exit, trial exit->k>0 accept, incumbent tie,
    logit error handling, 2-tuple terminal rule, and fail-closed ABI shape checks."""
    from control_lab.optimization.optimal_control.conventional_gn_batch import run_full_gpi_gn_batch
    from control_lab.optimization.optimal_control.meshless_greedy import greedy_action
    from control_lab.optimization.optimal_control.rust_bridge import (
        eval_critic_mlp_forward_native,
        gpi_gn_propose_batch_native,
    )

    lo, hi = np.array([-1.0]), np.array([1.0])

    # 1. One-sided domain exit in stencil (u < 0 inadmissible) AND domain exit on k=0 trial (> 0.2), accept k>0
    def exit_step(_i, u):
        val = float(u[0])
        if val < 0.0 or val > 0.2:
            return None
        return np.array([val]), 1.0 + (val - 0.15) ** 2, True

    py_exit = greedy_action(
        lo,
        hi,
        np.array([0.0]),
        (),
        lambda u: exit_step(0, u),
        lambda _y: 0.0,
        use_gauss_newton=True,
    )
    rs_exit = _run_native_full_gn_case(
        lo, hi, np.array([[0.0]]), np.array([[0.0]]), exit_step, lambda _y: 0.0, None
    )[0]
    assert rs_exit.gn_reason == py_exit.gn_reason == "accepted"
    assert rs_exit.evaluations == py_exit.evaluations
    assert rs_exit.rejections == py_exit.rejections
    assert rs_exit.rejections["inadmissible_transition"] >= 2  # 1 in stencil + >=1 in trial
    np.testing.assert_allclose(rs_exit.action, py_exit.action, atol=1e-12)

    # 2. Incumbent discrete tie-breaking (< best - tol)
    tol = 64.0 * np.finfo(float).eps

    def tie_step(u):
        val = float(u[0])
        if abs(val) < 1e-12:
            return np.array([0.0]), 1.0, True
        return np.array([val]), 1.0 - 0.25 * tol, True

    py_tie = greedy_action(
        lo, hi, np.array([0.0]), [np.array([0.5])], tie_step, lambda _y: 0.0, use_gauss_newton=False
    )
    rs_tie = run_full_gpi_gn_batch(
        lo=lo,
        hi=hi,
        chunk=[(np.array([0.0]), np.array([0.0]), [np.array([0.5])], tie_step)],
        transitions=lambda _xs, us: [tie_step(u) for u in us],
        value=lambda _y: 0.0,
        logit=None,
        gn_propose_fn=gpi_gn_propose_batch_native,
        check=lambda: None,
    )[0]
    assert py_tie.action[0] == 0.0
    assert rs_tie.action[0] == 0.0  # tie rejected, kept incumbent 0.0; flat derivative -> unchanged

    # 3. Logit exception on incumbent or stencil -> numerical_refinement_failure (NOT transition rejection);
    #    trial phase NEVER calls logit!
    trial_logit_calls = 0

    def failing_inc_logit(_y):
        raise ValueError("bad incumbent logit")

    rs_inc_err = _run_native_full_gn_case(
        lo,
        hi,
        np.array([[0.0]]),
        np.array([[0.0]]),
        lambda _i, u: (u.copy(), 0.5, False),
        lambda _y: 0.4,
        failing_inc_logit,
    )[0]
    assert rs_inc_err.gn_reason == "numerical_refinement_failure" and not rs_inc_err.rejections

    def failing_stencil_logit(y):
        if abs(float(y[0])) > 1e-12:
            raise ValueError("bad stencil logit")
        return 0.1

    rs_st_err = _run_native_full_gn_case(
        lo,
        hi,
        np.array([[0.0]]),
        np.array([[0.0]]),
        lambda _i, u: (u.copy(), 0.5, False),
        lambda _y: 0.4,
        failing_stencil_logit,
    )[0]
    assert rs_st_err.gn_reason == "numerical_refinement_failure"
    assert rs_st_err.rejections.get("numerical_failure", 0) == 0

    def tracking_logit(y):
        nonlocal trial_logit_calls
        if abs(float(y[0])) > 1e-3:
            trial_logit_calls += 1
        return -0.5 * float(y[0])

    rs_tr_ok = _run_native_full_gn_case(
        lo,
        hi,
        np.array([[0.0]]),
        np.array([[0.0]]),
        lambda _i, u: (u.copy(), 0.5 + (float(u[0]) - 0.3) ** 2, False),
        lambda y: float(1.0 / (1.0 + np.exp(0.5 * float(y[0])))),
        tracking_logit,
    )[0]
    assert rs_tr_ok.gn_reason == "accepted" and trial_logit_calls == 0

    # 4. 2-tuple transitions with w == 0.0 treated as terminal (matching meshless_greedy.py)
    rs_2tup = _run_native_full_gn_case(
        lo,
        hi,
        np.array([[0.0]]),
        np.array([[0.0]]),
        lambda _i, u: (u.copy(), 0.5 + (float(u[0]) - 0.2) ** 2),
        lambda _y: 0.0,
        None,
    )[0]
    py_2tup = greedy_action(
        lo,
        hi,
        np.array([0.0]),
        (),
        lambda u: (u.copy(), 0.5 + (float(u[0]) - 0.2) ** 2),
        lambda _y: 0.0,
        use_gauss_newton=True,
    )
    assert rs_2tup.gn_reason == py_2tup.gn_reason == "accepted"
    np.testing.assert_allclose(rs_2tup.action, py_2tup.action, atol=1e-12)

    # 5. Fail-closed ABI validation checks
    with pytest.raises(ValidationError):
        eval_critic_mlp_forward_native(np.array([], dtype=np.int32), np.zeros(0), np.zeros((1, 2)))
    with pytest.raises(ValidationError):
        eval_critic_mlp_forward_native(
            np.array([2, 1], dtype=np.int32),
            np.array([np.nan, 0.0, 0.0]),
            np.zeros((1, 2)),
        )
    with pytest.raises(ValidationError):
        eval_critic_mlp_forward_native(
            np.array([2, 1], dtype=np.int32),
            np.zeros(3),
            np.zeros((1, 2)),
            state_lo=np.zeros(1),
            state_hi=np.ones(2),
        )
    base_kw = dict(
        lo=np.array([-1.0]),
        hi=np.array([1.0]),
        origins=np.zeros((1, 2)),
        inc_actions=np.zeros((1, 1)),
        inc_y=np.zeros((1, 2)),
        inc_g=np.ones(1),
        inc_w=np.full(1, 0.5),
        inc_logit=np.zeros(1),
        inc_terminal=np.zeros(1, dtype=np.int32),
        inc_valid=np.ones(1, dtype=np.int32),
        has_logit=True,
        eval_transitions=lambda *_a: None,
    )
    with pytest.raises(ValidationError):
        gpi_gn_propose_batch_native(**{**base_kw, "lo": np.array([2.0]), "hi": np.array([1.0])})
    with pytest.raises(ValidationError):
        gpi_gn_propose_batch_native(**{**base_kw, "origins": np.zeros((0, 2))})
    with pytest.raises(ValidationError):
        gpi_gn_propose_batch_native(**{**base_kw, "origins": np.zeros((129, 2))})
    with pytest.raises(ValidationError):
        gpi_gn_propose_batch_native(
            **{
                **base_kw,
                "quad_stage": (0.1, 0.0, np.eye(3), np.eye(1), np.zeros(2), np.zeros(1)),
            }
        )
    with pytest.raises(ValidationError):
        gpi_gn_propose_batch_native(
            **{
                **base_kw,
                "critic_mlp": (np.array([3, 1], dtype=np.int32), np.zeros(4), None, None),
            }
        )
