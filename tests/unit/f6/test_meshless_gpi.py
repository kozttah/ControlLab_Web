from types import SimpleNamespace

import numpy as np
import pytest

from control_lab.diagnostics import ValidationError

from control_lab.optimization.optimal_control import meshless_gpi as g


def test_diagnose_continues_same_actor_after_contact(monkeypatch):
    class Model:
        action_lower = np.array([-1.0])
        action_upper = np.array([1.0])

        def transition(self, x, u, **kw):
            assert not kw["stop_at_target"]
            return SimpleNamespace(
                status="ok",
                x_next=x + u * kw["duration"],
                cost=kw["duration"] if kw["accumulate_cost"] else 0.0,
            )

    monkeypatch.setattr(g.MeshlessModel, "from_problem", lambda problem: Model())
    specification = SimpleNamespace(
        initial_states=[[-1.0]], arrival_timeout=2.0, post_contact_window=1.25, seed=1, substeps=2
    )
    problem = SimpleNamespace(
        dt=1.0, target_lower=[-0.1], target_upper=[0.1], test_battery=specification
    )
    calls = []

    def actor(x):
        calls.append(x.copy())
        return np.array([1.0])

    result = g.diagnose_meshless_actor(problem, actor)
    trial = result["runs"][0]
    assert result["status"] == "completed_with_issues"
    assert trial["arrival_time"] == trial["arrival_cost"] == 1.0
    assert trial["times"][-1] == 2.25
    assert trial["exits"] == 1 and trial["window_completed"]
    assert len(calls) == 3


@pytest.mark.parametrize("hidden", [(32, 32), (9,), (5, 7, 3)])
@pytest.mark.parametrize("actor", [False, True])
def test_frozen_targets_compatible_with_dense_training(hidden, actor):
    rng = np.random.default_rng(4)
    net = g.Network(6, 1, rng, actor, hidden_layers=hidden)
    x = rng.normal(size=(120, 6))
    y = np.full((120, 1), 0.2)
    before = np.mean((net.forward(x)[0] - y) ** 2)
    for _ in range(10):
        assert net.epoch(x, y, 20, rng, lambda: False)
    assert np.mean((net.forward(x)[0] - y) ** 2) < before
    shapes = [np.shape(w) for w in net.export()["weights"]]
    widths = (6, *hidden, 1)
    assert shapes == list(zip(widths[:-1], widths[1:], strict=True))
    pred, _, raw = net.forward(x)
    np.testing.assert_array_equal(pred, np.tanh(raw) if actor else g.expit(raw))


@pytest.mark.parametrize("actor", [False, True])
def test_custom_backprop_matches_finite_difference(actor):
    rng = np.random.default_rng(81)
    net = g.Network(2, 2 if actor else 1, rng, actor, hidden_layers=(3, 2, 4))
    # Avoid ReLU kinks for the central finite-difference oracle.
    for w, b in zip(net.params[::2], net.params[1::2], strict=True):
        w *= 0.1
        b[:] = 0.2
    x = rng.normal(size=(4, 2))
    target = rng.uniform(size=(4, 2 if actor else 1))

    def loss():
        return np.mean((net.forward(x)[0] - target) ** 2)

    oracle = []
    h = 1e-6
    for layer in net.params:
        expected = np.zeros_like(layer)
        for i in np.ndindex(layer.shape):
            saved = layer[i]
            layer[i] = saved + h
            plus = loss()
            layer[i] = saved - h
            minus = loss()
            layer[i] = saved
            expected[i] = (plus - minus) / (2 * h)
        oracle.append(expected)
    assert net.epoch(x, target, len(x), rng, lambda: False)
    for m, expected in zip(net.m, oracle, strict=True):
        # First Adam update has m = (1 - beta_1) times the initial gradient.
        np.testing.assert_allclose(m / 0.1, expected, rtol=1e-5, atol=2e-9)


@pytest.mark.parametrize("topologies", [None, ((9,), (17, 7, 9))])
def test_paired_modes_and_replay_without_online_teacher(monkeypatch, topologies):
    opts = SimpleNamespace(
        points=1400, validation_points=9, updates=2, warmup=1, block_size=2, batch_size=128, seed=42
    )
    diag = SimpleNamespace(
        initial_states=[[-1.0] * 6],
        arrival_timeout=0.1,
        post_contact_window=0.2,
        seed=10,
        substeps=2,
    )
    variable = SimpleNamespace(lower=-2.0, upper=2.0)
    action = SimpleNamespace(lower=-1.0, upper=1.0)
    problem = SimpleNamespace(
        states=[variable] * 6,
        actions=[action],
        dt=0.1,
        substeps=1,
        target_lower=[-0.25] * 6,
        target_upper=[0.25] * 6,
        nominal_action=(0.0,),
        cost=None,
        model_revision=1,
        training=opts,
        test_battery=diag,
        dynamics_at=lambda x, u: 0.2 * (-x + u[0]),
        cost_at=lambda x, u: 1.0,
    )
    if topologies is not None:
        problem.actor_hidden_layers, problem.critic_hidden_layers = topologies
    actual = g.greedy_action
    flags = []

    def traced(*args, **kw):
        flags.append(kw["use_gauss_newton"])
        # Real proposal scoring, with cheap locked GN here. Dedicated F6 tests
        # verify Gauss–Newton; this test verifies routing and reproducibility.
        return actual(*args, **dict(kw, use_gauss_newton=False))

    monkeypatch.setattr(g, "greedy_action", traced)
    results = []
    failures = []
    transition = g.MeshlessModel.transition

    def inject(model, x, u, **kw):
        if failures:
            kind = failures.pop(0)
            if kind == "numeric_exception":
                raise FloatingPointError("injected")
            return SimpleNamespace(status=kind)
        return transition(model, x, u, **kw)

    monkeypatch.setattr(g.MeshlessModel, "transition", inject)
    for gn in (False, True):
        flags.clear()
        problem.use_gauss_newton = gn
        progress = []
        failures[:] = ["invalid_cost", "numeric_exception"]

        def collect(row):
            progress.append(row)
            if row["phase"] == "warmup":
                failures.append("numerical_failure")

        result = g.train_meshless_gpi(problem, progress=collect)
        counts = result["transition_failures"]
        assert counts["proposal"]["invalid_cost"] == 1
        assert counts["greedy"]["numerical_failure"] == 1
        assert counts["fixed"]["numerical_failure"] == 1
        assert result["teacher_no_candidate"] == 0
        assert [row["iteration"] for row in result["history"]] == [1, 2]
        assert [(row["completed"], row["total"]) for row in progress if row["phase"] != "test"] == [
            (1, 2),
            (2, 2),
        ]
        assert flags and all(f is gn for f in flags)
        assert result["status"] == "completed"
        for role, p in [("actor", 1), ("critic", 1)]:
            widths = (6, *getattr(problem, f"{role}_hidden_layers", (32, 32)), p)
            pairs = list(zip(widths[:-1], widths[1:], strict=True))
            assert [np.shape(w) for w in result[role]["weights"]] == pairs
            assert result["resources"][f"{role}_parameters"] == sum((a + 1) * b for a, b in pairs)
        if topologies is not None:
            problem.actor_hidden_layers = (32, 32)
            with pytest.raises(ValueError, match="invalid meshless actor weights"):
                g.meshless_actor(problem, result["actor"])
            problem.actor_hidden_layers = topologies[0]
        calls_before = len(flags)
        replay = g.diagnose_meshless_actor(problem, g.meshless_actor(problem, result["actor"]))
        assert replay["runs"] == result["diagnostic"]["runs"]
        assert len(flags) == calls_before
        results.append(result)
    assert results[0]["actor"] == results[1]["actor"]
    assert results[0]["diagnostic"]["runs"][0]["initial_state"] == list(diag.initial_states[0])


def test_positive_tiny_post_contact_window_requires_an_integrated_hold(monkeypatch):
    calls = []

    class Model:
        action_lower = np.array([-1.0])
        action_upper = np.array([1.0])

        def transition(self, x, u, **kw):
            calls.append(kw["duration"])
            return SimpleNamespace(
                status="ok",
                x_next=x + u * kw["duration"],
                cost=kw["duration"] if kw["accumulate_cost"] else 0.0,
            )

    monkeypatch.setattr(g.MeshlessModel, "from_problem", lambda problem: Model())
    spec = SimpleNamespace(
        initial_states=[[-1.0]], arrival_timeout=2.0, post_contact_window=1e-13, seed=1, substeps=2
    )
    problem = SimpleNamespace(dt=1.0, target_lower=[-0.1], target_upper=[0.1], test_battery=spec)

    def policy(x):
        return np.array([1.0])

    result = g.diagnose_meshless_actor(problem, policy)
    run = result["runs"][0]
    assert calls == [1.0, 1e-13]
    assert run["window_completed"] and run["times"][-1] > run["arrival_time"] == 1.0
    assert run["arrival_cost"] == 1.0

    calls.clear()
    spec.post_contact_window = 1e-20
    result = g.diagnose_meshless_actor(problem, policy)
    run = result["runs"][0]
    assert calls == [1.0]
    assert not run["window_completed"] and run["reason"] == "numerical_failure"
    assert result["status"] == "completed_with_issues"


def test_oversized_architecture_rejected_before_allocation(monkeypatch):
    problem = SimpleNamespace(
        states=[None] * 6,
        actions=[None],
        dt=0.1,
        actor_hidden_layers=(128, 128, 128),
        critic_hidden_layers=(32, 32),
        training=SimpleNamespace(
            points=3072, validation_points=512, updates=64, warmup=8, batch_size=128
        ),
        test_battery=SimpleNamespace(
            initial_states=[None, None], arrival_timeout=1, post_contact_window=1
        ),
    )
    wide_resources = g.estimate_meshless_gpi_resources(problem)
    assert wide_resources["actor_parameters"] == 7 * 128 + 2 * 129 * 128 + 129
    problem.actor_hidden_layers = (32, 32)
    default_resources = g.estimate_meshless_gpi_resources(problem)
    assert wide_resources["estimated_peak_bytes"] > default_resources["estimated_peak_bytes"]
    problem.actor_hidden_layers = (128, 128, 128)

    def unexpected(*args, **kwargs):
        pytest.fail("training tried to construct the model before rejecting infeasible coverage")

    monkeypatch.setattr(g.MeshlessModel, "from_problem", unexpected)
    with pytest.raises(ValidationError, match="effective training sample count"):
        g.train_meshless_gpi(problem)


def test_enumeration_reselects_after_contact_and_accounts_for_fractional_hold(monkeypatch):
    class Model:
        action_lower = np.array([-1.0])
        action_upper = np.array([1.0])
        state_lower = np.array([-2.0])

        def normalize_action(self, u):
            return u

        def denormalize_action(self, u):
            return u

        def normalize_state(self, x):
            return x

        def transition(self, x, u, **kw):
            assert kw["accumulate_cost"] and not kw["stop_at_target"] and kw["substeps"] == 3
            seen.append(kw["duration"])
            y = x + kw["duration"] * u
            return SimpleNamespace(
                status="ok",
                x_next=y,
                terminal=bool(abs(y[0]) <= 0.1),
                cost=kw["duration"],
            )

    seen = []
    monkeypatch.setattr(g.MeshlessModel, "from_problem", lambda problem: Model())
    spec = SimpleNamespace(
        initial_states=[[-1.0]],
        arrival_timeout=2,
        post_contact_window=0.3,
        seed=1,
        substeps=3,
        action_selection="enumeration",
        action_points=3,
    )
    problem = SimpleNamespace(
        dt=1.0,
        target_lower=[-0.1],
        target_upper=[0.1],
        test_battery=spec,
        critic_hidden_layers=(1,),
        nominal_action=(0.0,),
    )
    weights = dict(weights=[[[0.0]], [[0.0]]], biases=[[0.0], [0.0]])

    def actor(_):
        pytest.fail("enumeration must not call the actor")

    diag = g.diagnose_meshless_policy(problem, actor, weights)
    row = diag["runs"][0]
    assert row["actions"] == [[1.0], [0.0]]
    assert row["arrival_cost"] == 1.0
    assert row["window_completed"] and row["stayed"]
    assert diag["candidate_evaluations"] == 6
    assert diag["mean_actor_latency_seconds"] is None
    assert seen == [1.0] * 3 + [0.3] * 3

    calls = 0

    def reject(*args, **kwargs):
        nonlocal calls
        calls += 1
        return SimpleNamespace(status="domain_exit")

    monkeypatch.setattr(Model, "transition", reject)
    none = g.diagnose_meshless_policy(problem, actor, weights)
    assert none["runs"][0]["reason"] == "no_admissible_action" and calls == 3
    calls = 0
    stopped = g.diagnose_meshless_policy(problem, actor, weights, cancelled=lambda: calls == 1)
    assert stopped["runs"][0]["reason"] == "cancelled"
    assert stopped["status"] == "incomplete" and calls == 1
