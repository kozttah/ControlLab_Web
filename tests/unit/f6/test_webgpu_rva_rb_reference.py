"""Independent deterministic R/B current-snapshot checks, no quality/GPU run."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest

from control_lab.diagnostics import ValidationError
from control_lab.optimization.optimal_control.actor_loss_terms import one_step_terms, combine
from control_lab.optimization.optimal_control.meshless_gpi import Network, _network_from_weights
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.reverse_objective import adjoint_problem_score
from control_lab.optimization.optimal_control.webgpu_rva_rb_reference import (
    rb_batch,
    rb_diagnostic_problem,
    rb_snapshot_oracles,
    hold_scores,
)
from control_lab.optimization.optimal_control.webgpu_rva_reference import (
    ACTOR_SHAPES,
    actor_r_batch,
    actor_r_adam,
)
from control_lab.optimization.optimal_control.webgpu_rvi_reference import reference_model
from control_lab.optimization.optimal_control.webgpu_rvi_selective_train_reference import (
    TOL32,
    TOL64,
)

from control_lab.core.meshless import MeshlessProblem
from control_lab.optimization.optimal_control.harmonic_vi import frozen_critic
from control_lab.optimization.optimal_control.webgpu_rva_reference import CRITIC_SHAPES


def zeros(dtype):
    return tuple(np.zeros(shape, dtype=dtype) for shape in ACTOR_SHAPES)


@pytest.fixture(scope="module")
def setup():
    path = Path(__file__).resolve().parents[1] / "f1" / "rva_historical_fixture.py"
    spec = importlib.util.spec_from_file_location("rb_hist_q01", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    dto, critic_le, prepared = module.historical()
    problem = MeshlessProblem.from_dict(dto)
    flat = np.frombuffer(critic_le, dtype="<f8")
    critic = []
    at = 0
    for shape in CRITIC_SHAPES:
        n = int(np.prod(shape))
        critic.append(flat[at : at + n].reshape(shape))
        at += n
    assert at == len(flat) == 323
    assert (
        frozen_critic(critic)[1]
        == "860187f7e7baa419746c8ef5c4d186a9bea30a5c4ab69266a4beaddf27459bc6"
    )
    export = dict(
        weights=[a.tolist() for a in critic[::2]], biases=[a.tolist() for a in critic[1::2]]
    )
    return problem, export, tuple(critic), prepared["raw"]


@pytest.mark.parametrize("profile", ["B", "RB"])
@pytest.mark.parametrize("n", [1, 62, 63, 64])
def test_stock_same_snapshot(setup, profile, n):
    problem, export, critic, raw = setup
    model = MeshlessModel.from_problem(problem)
    p = raw["params"]
    actor = Network(6, 2, np.random.default_rng(0), True, hidden_layers=(14, 14))
    actor.params = [a.copy() for a in p]
    network = _network_from_weights(problem, model, "critic", export)
    x, u, q = (raw[k][:n] for k in ("states", "actions", "scores"))
    # Q01 physical/normalized state geometry is exactly identity.
    np.testing.assert_array_equal(model.normalize_state(x), x)
    result = rb_batch(reference_model(problem, critic, np.float64), x, u, q, p, profile)
    for batched in (False, True):
        objective = adjoint_problem_score(problem, model, network, batched=batched)
        terms = one_step_terms(actor, model, objective, x, u, q, set(profile))
        grad, report = combine(terms, dict.fromkeys(profile, 1.0), actor)
        assert set(result["terms"]) == set(terms)
        for k, term in result["terms"].items():
            assert term["invalid"] == report[k]["invalid"]
            assert term["value"] == pytest.approx(report[k]["value"], **{"abs": 1e-10, "rel": 1e-8})
            for observed, expected in zip(term["grads"], terms[k].gradients, strict=True):
                np.testing.assert_allclose(observed, expected, **TOL64)
        for a, b in zip(result["grads"], grad, strict=True):
            np.testing.assert_allclose(a, b, **TOL64)


def test_schedule_derived_not_mutated(setup):
    problem, *_ = setup
    raw = problem.to_dict()
    for profile in ("B", "RB"):
        derived = rb_diagnostic_problem(problem, profile)
        stage = derived.actor_loss.pretrain
        assert stage.epochs == 2 and derived.actor_loss.refinement.epochs == 0
        assert stage.weights.r == float("R" in profile)
        assert stage.weights.b == 1 and stage.weights.c == stage.weights.d == stage.weights.e == 0
    assert problem.to_dict() == raw


def test_r_reduction_unchanged(setup):
    problem, _, critic, raw = setup
    x, u, q = (raw[k][:63] for k in ("states", "actions", "scores"))
    r = actor_r_batch(x, u, raw["params"])
    got = rb_batch(reference_model(problem, critic, np.float64), x, u, q, raw["params"], "R")
    assert r["loss"] == got["terms"]["R"]["value"]
    for a, b in zip(r["grads"], got["grads"], strict=True):
        np.testing.assert_array_equal(a, b)


def test_hinge_and_zero_skip_with_old_moments(setup):
    problem, _, critic, raw = setup
    model = reference_model(problem, critic, np.float64)
    x, u, q = (raw[k][:3].copy() for k in ("states", "actions", "scores"))
    p = raw["params"]
    initial = rb_batch(model, x, u, q, p, "B")
    values = initial["hold"]["value"]
    assert initial["hold"]["valid"].all() and np.all((values > 0) & (values < 1))
    q[:] = [values[0], np.nextafter(values[1], 0), np.nextafter(values[2], 1)]
    result = rb_batch(model, x, u, q, p, "B")
    np.testing.assert_array_equal(result["hinge"], [False, True, False])
    assert result["terms"]["B"]["value"] == (values[1] - q[1]) / 3
    tie = rb_batch(model, x, u, values.copy(), p, "B")
    assert tie["terms"]["B"]["value"] == 0 and all(not np.any(g) for g in tie["grads"])
    m, v = tuple(np.full_like(a, 0.2) for a in p), tuple(np.full_like(a, 0.3) for a in p)
    after = actor_r_adam(p, m, v, tie["grads"], 3)
    assert after[3] == 3
    for group, expected in zip(after[:3], (p, m, v), strict=True):
        for a, b in zip(group, expected, strict=True):
            np.testing.assert_array_equal(a, b)


def test_terminal_and_outside_included_in_denominator(setup):
    problem, export, critic, raw = setup
    m = reference_model(problem, critic, np.float64)
    x = np.stack(
        [(m["target_lower"] + m["target_upper"]) / 2, m["state_upper"] + 1, raw["states"][0]]
    )
    u = np.zeros((3, 2))
    r = hold_scores(m, x, u)
    assert r["valid"][0] and r["terminal"][0] and r["value"][0] == 0
    assert not r["valid"][1] and r["value"][1] == 1
    np.testing.assert_array_equal(r["du"][:2], 0)
    model = MeshlessModel.from_problem(problem)
    network = _network_from_weights(problem, model, "critic", export)
    objective = adjoint_problem_score(problem, model, network)
    for i in range(3):
        a = objective(x[i], u[i])
        assert bool(r["valid"][i]) == a.valid and bool(r["terminal"][i]) == a.terminal
        np.testing.assert_allclose(r["value"][i], a.value, **TOL64)
        np.testing.assert_allclose(r["du"][i], a.du, **TOL64)
    p = zeros(np.float64)
    result = rb_batch(m, x, u, np.zeros(3), p, "B")
    assert result["terms"]["B"]["invalid"] == int((~r["valid"]).sum())
    assert result["terms"]["B"]["value"] == pytest.approx(np.mean(r["value"]))


def test_same_snapshot_and_finite_difference(setup):
    problem, _, critic, raw = setup
    x, u, q = (raw[k][:8].copy() for k in ("states", "actions", "scores"))
    p = tuple(a.astype("<f4") for a in raw["params"])
    z = zeros(np.float32)
    cp = tuple(a.astype("<f4") for a in critic)
    # Force positive hinge with q=0; detached labels fixed throughout FD.
    q.fill(0)
    snapshots = rb_snapshot_oracles(
        problem, cp, x, x.astype("<f4"), u.astype("<f4"), q.astype("<f4"), p, z, z, 0, "RB"
    )
    assert set(snapshots) == {"raw64", "represented64", "ordered32"}
    for t in snapshots.values():
        assert t["clock"] == 1
    for a, b in zip(
        snapshots["represented64"]["grads"], snapshots["ordered32"]["grads"], strict=True
    ):
        np.testing.assert_allclose(a, b, **TOL32)
    m = reference_model(problem, critic, np.float64)
    pp = tuple(a.copy() for a in raw["params"])
    g = rb_batch(m, x, u, q, pp, "RB")
    for k, i in ((0, (0, 0)), (3, (0,)), (5, (0,)), (5, (1,))):
        eps = 1e-6
        prev = pp[k][i]
        pp[k][i] = prev + eps
        hi = rb_batch(m, x, u, q, pp, "RB")
        pp[k][i] = prev - eps
        lo = rb_batch(m, x, u, q, pp, "RB")
        pp[k][i] = prev
        assert np.array_equal(hi["hinge"], lo["hinge"])
        for key in ("h", "z"):
            np.testing.assert_array_equal(hi[key] > 0, lo[key] > 0)

        def val(r):
            return sum(t["value"] for t in r["terms"].values())

        assert (val(hi) - val(lo)) / (2 * eps) == pytest.approx(
            g["grads"][k][i], abs=1e-8, rel=1e-5
        )
    with pytest.raises(ValidationError):
        bad = x.astype("<f4")
        bad[0, 0] += np.float32(0.01)
        rb_snapshot_oracles(problem, cp, x, bad, u.astype("<f4"), q.astype("<f4"), p, z, z, 0, "RB")


def test_endpoint_and_invalid_midstage_stock(setup):
    problem, export, critic, _ = setup
    m = reference_model(problem, critic, np.float64)
    x = np.zeros((2, 6))
    x[0, 0] = 0.31
    x[1] = 1
    u = np.array([[-0.5, 0], [1, 1]], dtype="<f8")
    got = hold_scores(m, x, u)
    np.testing.assert_array_equal(got["valid"], [True, False])
    np.testing.assert_array_equal(got["terminal"], [True, False])
    np.testing.assert_allclose(got["value"], [problem.dt / (1 + problem.dt), 1], **TOL64)
    np.testing.assert_array_equal(got["du"], 0)
    model = MeshlessModel.from_problem(problem)
    net = _network_from_weights(problem, model, "critic", export)
    stock = adjoint_problem_score(problem, model, net)
    for i in range(2):
        a = stock(x[i], u[i])
        assert a.valid == got["valid"][i] and a.terminal == got["terminal"][i]
        np.testing.assert_allclose(a.value, got["value"][i], **TOL64)
        np.testing.assert_allclose(a.du, got["du"][i], **TOL64)


def test_constructive_actor_kink_representation_not_hidden(setup):
    problem, _, critic, _ = setup
    p = zeros(np.float32)
    p[0][0, 0] = p[2][0, 0] = p[4][0, 0] = 1
    p[1][0] = -0.5
    x = np.zeros((3, 6), dtype="<f8")
    x[:, 0] = [0.5 - 2**-26, 0.5, 0.5 + 2**-26]
    u = np.ones((3, 2), dtype="<f4")
    q = np.ones(3, dtype="<f4")
    z = zeros(np.float32)
    cp = tuple(a.astype("<f4") for a in critic)
    got = rb_snapshot_oracles(problem, cp, x, x.astype("<f4"), u, q, p, z, z, 0, "RB")
    np.testing.assert_array_equal(got["raw64"]["h"][:, 0] > 0, [False, False, True])
    np.testing.assert_array_equal(got["represented64"]["h"][:, 0], 0)
    np.testing.assert_array_equal(got["ordered32"]["h"][:, 0], 0)
    assert got["raw64"]["grads"][1][0] != 0
    assert got["represented64"]["grads"][1][0] == got["ordered32"]["grads"][1][0] == 0


def test_nonfinite_snapshot_rejected(setup):
    problem, _, critic, raw = setup
    x, u, q = (raw[k][:2] for k in ("states", "actions", "scores"))
    p = tuple(a.astype("<f4") for a in raw["params"])
    z = zeros(np.float32)
    cp = tuple(a.astype("<f4") for a in critic)
    p[0][0, 0] = np.nan
    with pytest.raises(ValidationError):
        rb_snapshot_oracles(
            problem, cp, x, x.astype("<f4"), u.astype("<f4"), q.astype("<f4"), p, z, z, 0, "RB"
        )


def test_seed9_exact_roster_and_reject_unregistered_pilot():
    path = Path(__file__).with_name("test_webgpu_rvi_quality_reference.py")
    spec = importlib.util.spec_from_file_location("rb_q01_roster", path)
    assert spec and spec.loader
    ref = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ref)
    q9, _ = ref.quality_fixture(9, final=False)
    q17, _ = ref.quality_fixture(17, final=False)
    assert rb_diagnostic_problem(q9, "RB").training.seed == 9
    with pytest.raises(ValidationError):
        rb_diagnostic_problem(q17, "RB")


def test_synthetic_asymmetric_action_scale_and_physical_du(setup):
    """Isolate the chain-rule scale without admitting another stock DTO."""
    problem, _, critic, raw = setup
    m = reference_model(problem, critic, np.float64)
    m = dict(m, action_lower=np.array([-0.6, -0.3]), action_upper=np.array([0.2, 0.9]))
    scale = (m["action_upper"] - m["action_lower"]) / 2
    center = (m["action_upper"] + m["action_lower"]) / 2
    x = raw["states"][:3]
    u = raw["actions"][:3]
    q = np.zeros(3)
    p = tuple(a.copy() for a in raw["params"])
    result = rb_batch(m, x, u, q, p, "B")
    assert result["hold"]["valid"].all() and not result["hold"]["terminal"].any()
    assert result["hinge"].all()
    assert (np.abs(result["hold"]["du"]) > 1e-8).all()
    np.testing.assert_allclose(result["commands"], center + scale * result["y"], **TOL64)
    # Output bias gradient is the independently derived mean chain rule.
    expected = np.mean(result["hold"]["du"] * scale * (1.0 - result["y"] ** 2), axis=0)
    np.testing.assert_allclose(result["grads"][-1], expected, **TOL64)
    for j in range(2):
        eps = 1e-6
        cmd = result["commands"].copy()
        cmd[:, j] += eps
        hi = hold_scores(m, x, cmd)
        cmd[:, j] -= 2 * eps
        lo = hold_scores(m, x, cmd)
        assert hi["valid"].all() and lo["valid"].all()
        np.testing.assert_array_equal(hi["terminal"], lo["terminal"])
        np.testing.assert_allclose(
            (hi["value"] - lo["value"]) / (2 * eps),
            result["hold"]["du"][:, j],
            atol=1e-8,
            rtol=1e-5,
        )
        prev = p[-1][j]
        p[-1][j] = prev + eps
        hi = rb_batch(m, x, u, q, p, "B")
        p[-1][j] = prev - eps
        lo = rb_batch(m, x, u, q, p, "B")
        p[-1][j] = prev
        np.testing.assert_array_equal(hi["hinge"], lo["hinge"])
        assert (hi["terms"]["B"]["value"] - lo["terms"]["B"]["value"]) / (2 * eps) == pytest.approx(
            result["grads"][-1][j], abs=1e-8, rel=1e-5
        )


def test_inclusive_boundaries_and_action_outside_target(setup):
    """Target and action bounds are inclusive, with invalid command taking precedence."""
    problem, export, critic, _ = setup
    m = reference_model(problem, critic, np.float64)
    x = np.zeros((5, 6), dtype="<f8")
    x[:, 0] = [
        m["target_upper"][0],
        m["target_upper"][0],
        np.nextafter(m["target_upper"][0], np.inf),
        m["state_upper"][0],
        np.nextafter(m["state_upper"][0], np.inf),
    ]
    u = np.zeros((5, 2), dtype="<f8")
    u[0] = m["action_upper"]
    u[1, 0] = np.nextafter(m["action_upper"][0], np.inf)
    u[2:, 0] = m["action_lower"][0]
    got = hold_scores(m, x, u)
    np.testing.assert_array_equal(got["terminal_origin"], [True, False, False, False, False])
    assert got["valid"][0] and got["value"][0] == 0
    assert not got["valid"][1] and got["value"][1] == 1
    assert not got["valid"][-1] and got["value"][-1] == 1
    model = MeshlessModel.from_problem(problem)
    network = _network_from_weights(problem, model, "critic", export)
    objective = adjoint_problem_score(problem, model, network)
    for i in range(len(x)):
        a = objective(x[i], u[i])
        assert a.valid == got["valid"][i] and a.terminal == got["terminal"][i]
        np.testing.assert_allclose(a.value, got["value"][i], **TOL64)
        np.testing.assert_allclose(a.du, got["du"][i], **TOL64)
