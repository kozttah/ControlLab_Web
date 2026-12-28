"""Detached C: analytical oracles versus stock fixed-set gradient and visits."""

import importlib.util
from pathlib import Path

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import ValidationError
from control_lab.optimization.optimal_control.actor_loss_terms import (
    one_step_terms,
    combine,
    visited_states,
)
from control_lab.optimization.optimal_control.meshless_gpi import Network, _network_from_weights
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.reverse_objective import adjoint_problem_score
from control_lab.optimization.optimal_control.webgpu_rva_c_reference import (
    c_batch,
    c_detached_term,
    c_diagnostic_problem,
    c_snapshot_oracles,
    c_visits,
    transition_reference,
    HORIZON,
    MAX_VISITS,
)
from control_lab.optimization.optimal_control.webgpu_rva_reference import (
    ACTOR_SHAPES,
    CRITIC_SHAPES,
    actor_r_adam,
)
from control_lab.optimization.optimal_control.webgpu_rvi_reference import reference_model
from control_lab.optimization.optimal_control.webgpu_rvi_selective_train_reference import (
    TOL64,
    TOL32,
)


@pytest.fixture(scope="module")
def setup():
    path = Path(__file__).resolve().parents[1] / "f1" / "rva_historical_fixture.py"
    spec = importlib.util.spec_from_file_location("c_hist", path)
    assert spec and spec.loader
    ref = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ref)
    dto, critic_le, prepared = ref.historical()
    problem = MeshlessProblem.from_dict(dto)
    flat = np.frombuffer(critic_le, "<f8")
    cp = []
    at = 0
    for shape in CRITIC_SHAPES:
        size = int(np.prod(shape))
        cp.append(flat[at : at + size].reshape(shape))
        at += size
    assert at == 323
    export = dict(weights=[a.tolist() for a in cp[::2]], biases=[a.tolist() for a in cp[1::2]])
    return problem, tuple(cp), export, prepared["raw"]


def zeros(dtype):
    return tuple(np.zeros(s, dtype=dtype) for s in ACTOR_SHAPES)


def stock(problem, export, p, batched):
    model = MeshlessModel.from_problem(problem)
    actor = Network(6, 2, np.random.default_rng(0), True, hidden_layers=(14, 14))
    actor.params = [a.copy() for a in p]
    net = _network_from_weights(problem, model, "critic", export)
    return model, actor, adjoint_problem_score(problem, model, net, batched=batched)


@pytest.mark.parametrize("profile", ["C", "RBC"])
@pytest.mark.parametrize("n", [1, 62, 63, 64])
def test_stock_visits_and_fixed_gradient(setup, profile, n):
    problem, cp, export, raw = setup
    x, u, q = (raw[k][:n] for k in ("states", "actions", "scores"))
    p = raw["params"]
    mdl = reference_model(problem, cp, np.float64)
    got = c_batch(mdl, x, u, q, p, profile)
    visit = got["visits"]
    assert 1 <= len(visit["states"]) <= n * HORIZON
    assert np.all(np.diff(visit["origin"].astype(int)) >= 0)
    for i in range(n):
        steps = visit["step"][visit["origin"] == i]
        np.testing.assert_array_equal(steps, np.arange(len(steps)))
    for batched in (False, True):
        model, actor, objective = stock(problem, export, p, batched)
        expected = visited_states(
            problem, model, actor, x, HORIZON, batch=getattr(objective, "batch", None)
        )
        np.testing.assert_allclose(visit["states"], expected, **TOL64)
        terms = (
            {} if profile == "C" else one_step_terms(actor, model, objective, x, u, q, {"R", "B"})
        )
        terms.update(one_step_terms(actor, model, objective, expected, None, None, {"C"}))
        grad, report = combine(terms, dict.fromkeys(profile, 1.0), actor)
        for k, t in got["terms"].items():
            np.testing.assert_allclose(t["value"], report[k]["value"], **TOL64)
            assert t["invalid"] == report[k]["invalid"]
            for a, b in zip(t["grads"], terms[k].gradients, strict=True):
                np.testing.assert_allclose(a, b, **TOL64)
        for a, b in zip(got["grads"], grad, strict=True):
            np.testing.assert_allclose(a, b, **TOL64)


def test_terminal_invalid_and_horizon(setup):
    problem, cp, export, _ = setup
    model = reference_model(problem, cp, np.float64)
    states = np.stack(
        [
            np.zeros(6),
            np.ones(6),
            np.array([0.31, 0, 0, 0, 0, 0]),
            np.array([0.4, -0.4, 0.4, -0.4, 0.4, -0.4]),
        ]
    )
    # constant output, independent of state (first negative action)
    p = zeros(np.float64)
    p[-1][0] = np.arctanh(-0.5)
    visit = c_visits(model, states, p)
    assert 0 not in visit["origin"]
    assert np.sum(visit["origin"] == 1) == 1 and not visit["valid"][visit["origin"] == 1][0]
    assert np.sum(visit["origin"] == 2) == 1 and visit["terminal"][visit["origin"] == 2][0]
    physical, actor, objective = stock(problem, export, p, False)
    np.testing.assert_allclose(
        visit["states"], visited_states(problem, physical, actor, states, HORIZON), **TOL64
    )
    # Full horizon for constant zero policy, mixed-sign state grows in Q01.
    p = zeros(np.float64)
    visit = c_visits(model, np.array([[0.31, -0.31, 0.31, -0.31, 0.31, -0.31]]), p)
    assert len(visit["states"]) == HORIZON
    np.testing.assert_array_equal(visit["step"], np.arange(HORIZON))
    empty = c_visits(model, np.zeros((1, 6)), p)
    assert empty["states"].shape == (0, 6)
    with pytest.raises(ValidationError):
        c_detached_term(model, empty["states"], p)


def test_zero_gradient_nonempty_old_moments(setup):
    problem, cp, _, _ = setup
    model = reference_model(problem, cp, np.float64)
    x = np.zeros((1, 6))
    x[0, 0] = 0.31
    p = zeros(np.float64)
    p[-1][0] = np.arctanh(-0.5)
    got = c_batch(model, x, np.zeros((1, 2)), np.zeros(1), p, "C")
    assert got["terms"]["C"]["count"] == 1
    assert got["terms"]["C"]["value"] == pytest.approx(problem.dt / (1 + problem.dt))
    assert all(not np.any(g) for g in got["grads"])
    m = tuple(np.full_like(a, 0.1) for a in p)
    v = tuple(np.full_like(a, 0.2) for a in p)
    after = actor_r_adam(p, m, v, got["grads"], 3)
    assert after[-1] == 3
    for old, new in zip((p, m, v), after[:3], strict=True):
        for a, b in zip(old, new, strict=True):
            np.testing.assert_array_equal(a, b)


def test_detached_fd_and_actual_native_local_snapshot(setup):
    problem, cp, _, raw = setup
    x, u, q = (raw[k][:5] for k in ("states", "actions", "scores"))
    p = tuple(a.copy() for a in raw["params"])
    model = reference_model(problem, cp, np.float64)
    fixed = c_visits(model, x, p)["states"]
    g = c_detached_term(model, fixed, p)
    for k, i in ((0, (0, 0)), (3, (0,)), (5, (0,)), (5, (1,))):
        eps = 1e-6
        old = p[k][i]
        p[k][i] = old + eps
        hi = c_detached_term(model, fixed, p)
        p[k][i] = old - eps
        lo = c_detached_term(model, fixed, p)
        p[k][i] = old
        for key in ("h", "z"):
            np.testing.assert_array_equal(hi[key] > 0, lo[key] > 0)
        np.testing.assert_array_equal(hi["hold"]["valid"], lo["hold"]["valid"])
        np.testing.assert_array_equal(hi["hold"]["terminal"], lo["hold"]["terminal"])
        assert (hi["value"] - lo["value"]) / (2 * eps) == pytest.approx(
            g["grads"][k][i], abs=1e-8, rel=1e-5
        )
    p32 = tuple(a.astype("<f4") for a in p)
    c32 = tuple(a.astype("<f4") for a in cp)
    z = zeros(np.float32)
    m32 = reference_model(problem, c32, np.float32)
    v = c_visits(m32, x.astype("<f4"), p32)["states"]
    result = c_snapshot_oracles(
        problem,
        c32,
        x,
        x.astype("<f4"),
        u.astype("<f4"),
        q.astype("<f4"),
        p32,
        z,
        z,
        0,
        "RBC",
        actual_visits=v,
    )
    assert set(result) == {"raw64", "represented64", "ordered32"}
    for r in result.values():
        assert r["clock"] == 1 and r["actual_detached"]["clock"] == 1
    for a, b in zip(
        result["ordered32"]["actual_detached"]["grads"],
        result["represented64"]["actual_detached"]["grads"],
        strict=True,
    ):
        np.testing.assert_allclose(a, b, **TOL32)
    for a, b in zip(
        result["ordered32"]["actual_detached"]["grads"], result["ordered32"]["grads"], strict=True
    ):
        np.testing.assert_array_equal(a, b)


def test_schedule_bounds_and_input_snapshot(setup):
    problem, cp, _, raw = setup
    source = problem.to_dict()
    for profile in ("C", "RBC"):
        d = c_diagnostic_problem(problem, profile)
        assert (
            d.actor_loss.horizon == 16
            and d.actor_loss.pretrain.epochs == 2
            and d.actor_loss.refinement.epochs == 0
        )
        w = d.actor_loss.pretrain.weights
        assert w.c == 1 and w.r == w.b == float(profile == "RBC") and w.d == w.e == 0
    assert problem.to_dict() == source
    model = reference_model(problem, cp, np.float64)
    p = raw["params"]
    with pytest.raises(ValidationError):
        c_detached_term(model, np.zeros((MAX_VISITS + 1, 6)), p)
    with pytest.raises(ValidationError):
        c_visits(model, np.zeros((65, 6)), p)
    # Max count itself can be evaluated, all terminal-origin score zero.
    term = c_detached_term(model, np.zeros((MAX_VISITS, 6)), p)
    assert term["count"] == MAX_VISITS and term["value"] == 0


def test_physical_transition_no_critic_dependence(setup):
    problem, cp, _, _ = setup
    m = reference_model(problem, cp, np.float64)
    x = np.array([[0.31, 0, 0, 0, 0, 0], [1, 1, 1, 1, 1, 1], [0, 0, 0, 0, 0, 0]])
    u = np.array([[-0.5, 0], [1, 1], [0, 0]])
    got = transition_reference(m, x, u)
    np.testing.assert_array_equal(got["valid"], [True, False, True])
    np.testing.assert_array_equal(got["terminal"], [True, False, True])
    bad = dict(m, params=tuple(np.full_like(a, np.nan) for a in cp))
    other = transition_reference(bad, x, u)
    for k in got:
        np.testing.assert_array_equal(got[k], other[k])


def test_combined_single_stock_adam_and_detached_bound(setup):
    problem, cp, export, raw = setup
    x, u, q = (raw[k][:8] for k in ("states", "actions", "scores"))
    p = raw["params"]
    mdl = reference_model(problem, cp, np.float64)
    got = c_batch(mdl, x, u, q, p, "RBC")
    model, actor, obj = stock(problem, export, p, True)
    visits = visited_states(problem, model, actor, x, HORIZON, batch=obj.batch)
    terms = one_step_terms(actor, model, obj, x, u, q, {"R", "B"})
    terms.update(one_step_terms(actor, model, obj, visits, None, None, {"C"}))
    gradients, _ = combine(terms, dict.fromkeys("RBC", 1.0), actor)
    m = tuple(np.full_like(a, 0.1) for a in p)
    v = tuple(np.full_like(a, 0.2) for a in p)
    actor.m = [a.copy() for a in m]
    actor.v = [a.copy() for a in v]
    actor.t = 3
    if any(np.any(g) for g in gradients):
        actor.apply_gradients(gradients)
    after = actor_r_adam(p, m, v, got["grads"], 3)
    assert after[-1] == actor.t == 4
    for actual, expected in zip(after[:3], (actor.params, actor.m, actor.v), strict=True):
        for a, b in zip(actual, expected, strict=True):
            np.testing.assert_allclose(a, b, **TOL64)
    with pytest.raises(ValidationError):
        c_batch(mdl, x[:1], u[:1], q[:1], p, "C", visits={"states": np.zeros((17, 6))})
