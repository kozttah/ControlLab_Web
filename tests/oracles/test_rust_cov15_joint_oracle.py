"""Independent CPython/scalar and native JOINT04 scientific witnesses.

No expected value is derived from the native joint implementation under test.
The fixture and adapter are shared with the qualified native interface only.
"""

from collections import Counter
from copy import deepcopy
import hashlib
from itertools import product
import json
import struct

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.core.rpc import dispatch
from control_lab.diagnostics import UnsupportedModelError, ValidationError
from control_lab.io.meshless import validate_refit_critic
from control_lab.optimization.optimal_control import actor_loss_train as training
from control_lab.optimization.optimal_control.meshless_gpi import Network
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.reverse_objective import adjoint_problem_score
from control_lab.optimization.optimal_control.terminal_meshless import resolve_meshless_terminal
from control_lab.optimization.optimal_control.rust_bridge import terminal_lqr_native
from tests.unit.f1.test_rust_cov15_joint_route import private, route
from tests.unit.f1.test_rust_cov_rpc import req
from tests.unit.f6.test_ellipsoid_vi_joint_native import kernels, problem

ATOL = RTOL = 1e-8


def frozen_digest(weights):
    arrays = [
        np.asarray(a, dtype="<f8")
        for pair in zip(weights["weights"], weights["biases"], strict=True)
        for a in pair
    ]
    h = hashlib.sha256(b"ControlLab frozen harmonic critic v1\0")
    h.update(struct.pack("<Q", len(arrays)))
    for a in arrays:
        h.update(struct.pack("<Q", a.ndim))
        for d in a.shape:
            h.update(struct.pack("<Q", d))
        h.update(a.tobytes(order="C"))
    return h.hexdigest()


def portable_hash(value):
    def stable(v):
        if isinstance(v, dict):
            return {k: stable(x) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [stable(x) for x in v]
        return 0.0 if type(v) is float and v == 0 else v

    return hashlib.sha256(
        json.dumps(stable(value), sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def rpc(p, engine, *, phase=None, weights=None, **opts):
    args = {"problem": p.to_dict() if isinstance(p, MeshlessProblem) else p, "engine": engine}
    if phase is not None:
        args["phase"] = phase
    if weights is not None:
        args["weights"] = weights
    return dispatch(
        req("meshless_train", **args),
        meshless_rust_kernels=private() if engine == "rust_wasm" else None,
        **opts,
    )


def result(r):
    assert r["status"] in {"success", "warning"} and r["error"] is None and r["result"] is not None
    return r["result"]


def scalar_search(score, x, lo, hi, nominal):
    # Reimplement the specified nominal/axis/projected candidate rule, strict
    # first-candidate ties, duplicate elimination. No greedy/VI call here.
    half = (hi - lo) / 2
    mid = (hi + lo) / 2
    seen = set()
    best = None
    command = None

    def consider(u):
        nonlocal best, command
        key = tuple(float(v) for v in u)
        if key in seen:
            return
        seen.add(key)
        r = score(x, u)
        if (
            r.valid
            and 0 <= r.value <= 1
            and np.isfinite(r.dx).all()
            and np.isfinite(r.du).all()
            and (best is None or r.value < best.value)
        ):
            best, command = r, u.copy()

    consider(nominal)
    for j in range(len(lo)):
        for edge in (lo[j], hi[j]):
            u = nominal.copy()
            u[j] = edge
            consider(u)
    if best is not None:
        base = np.clip((command - mid) / half, -1, 1)
        direction = -best.du * half
        scale = np.max(np.abs(direction))
        if np.isfinite(scale) and scale > 0:
            for step in (0.25, 0.5, 1.0):
                consider(
                    np.clip(mid + half * np.clip(base + step * direction / scale, -1, 1), lo, hi)
                )
    return command, best, len(seen)


def test_rust_cov15_joint_oracle_vi_final_teacher(monkeypatch):
    p = problem("joint-actor", "quadratic-zero", "RBC")
    assert p.use_gauss_newton is False
    original = training.train_vi_critic
    observations = []

    def intercept(x, v, params, teacher, regress, **kwargs):
        calls = []

        def spy(states, parameters):
            t = teacher(states, parameters)
            w = {"weights": parameters[::2], "biases": parameters[1::2]}
            assert t.critic_hash == frozen_digest(w)
            calls.append((states.copy(), t))
            return t

        actual = original(x, v, params, spy, regress, **kwargs)
        assert len(calls) == 5 and calls[-1][1] is actual[2]
        np.testing.assert_array_equal(calls[-1][0], x)
        assert not set(map(tuple, x)) & set(map(tuple, v))
        observations.append((actual, calls))
        return actual

    monkeypatch.setattr(training, "train_vi_critic", intercept)
    pure = training.train_harmonic_vi(p)
    accelerated = training.train_harmonic_vi(
        p, engine="rust_wasm", rust_kernels=kernels("joint-actor", "RBC")
    )
    assert len(observations) == 2
    for out, (actual, calls) in zip((pure, accelerated), observations, strict=True):
        params, _, final = actual
        assert final.critic_hash == frozen_digest(out["critic"]) == out["history"][0]["critic_hash"]
        assert all(h["critic_hash"] == final.critic_hash for h in out["history"])
        assert out["vi_history"][-1]["final_teacher_evaluations"] == final.evaluations
        resolved = resolve_meshless_terminal(p)
        model = MeshlessModel.from_problem(resolved)
        net = Network(
            len(p.states), 1, np.random.default_rng(0), hidden_layers=p.critic_hidden_layers
        )
        net.params = [a.copy() for a in params]
        score = adjoint_problem_score(resolved, model, net, batched=False)
        states = calls[-1][0]
        lo = model.action_lower
        hi = model.action_upper
        nominal = np.asarray(p.nominal_action)
        # Fixed sample indices include admissibility; also explicitly compare all
        # native/reference masks and evaluation counts, not merely retained rows.
        for i in (0, 1, 3, 5, 7, 11):
            u, best, _ = scalar_search(score, states[i], lo, hi, nominal)
            assert bool(final.admissible[i]) == (best is not None)
            if best is not None:
                np.testing.assert_allclose(final.actions[i], u, atol=ATOL, rtol=RTOL)
                np.testing.assert_allclose(final.scores[i], best.value, atol=ATOL, rtol=RTOL)
                np.testing.assert_allclose(final.state_gradients[i], best.dx, atol=ATOL, rtol=RTOL)
    for (x, a), (y, b) in zip(observations[0][1], observations[1][1], strict=True):
        np.testing.assert_array_equal(x, y)
        np.testing.assert_array_equal(a.admissible, b.admissible)
        np.testing.assert_allclose(a.actions, b.actions, atol=ATOL, rtol=RTOL, equal_nan=True)
        np.testing.assert_allclose(a.scores, b.scores, atol=ATOL, rtol=RTOL)
        assert a.evaluations == b.evaluations


def independent_forward(weights, x, p, actor=False):
    lo = np.array([s.lower for s in p.states])
    hi = np.array([s.upper for s in p.states])
    v = (x - (lo + hi) / 2) / ((hi - lo) / 2)
    for i, (w, b) in enumerate(zip(weights["weights"], weights["biases"], strict=True)):
        v = v @ np.asarray(w) + np.asarray(b)
        if i < len(weights["weights"]) - 1:
            v = np.maximum(v, 0)
    if actor:
        lo = np.array([s.lower for s in p.actions])
        hi = np.array([s.upper for s in p.actions])
        return (lo + hi) / 2 + (hi - lo) / 2 * np.tanh(v)
    return float((1 / (1 + np.exp(-v)))[0])


def independent_hold(p, x, u, duration, steps):
    assert [e.source for e in p.dynamics] == ["u0", "-0.3*x1 + u1", "0", "0", "0", "0"]
    assert p.cost.source == "1+0.1*x0*x0+0.03*u0*u0"
    lo = np.array([s.lower for s in p.states])
    hi = np.array([s.upper for s in p.states])

    def f(z):
        if np.any(z < lo) or np.any(z > hi):
            raise ArithmeticError("outside domain")
        return np.array([u[0], -0.3 * z[1] + u[1], 0.0, 0.0, 0.0, 0.0])

    y = np.array(x)
    h = duration / steps
    try:
        for _ in range(steps):
            k1 = f(y)
            k2 = f(y + h * k1 / 2)
            k3 = f(y + h * k2 / 2)
            k4 = f(y + h * k3)
            y = y + h * (k1 / 6 + k2 / 3 + k3 / 3 + k4 / 6)
            f(y)
    except ArithmeticError:
        return None

    def cost(z):
        return 1 + 0.1 * z[0] ** 2 + 0.03 * u[0] ** 2

    return y, duration * (cost(x) + cost(y)) / 2


def contains(certificate, x):
    active = certificate["active"]
    x = np.asarray(x)
    center = np.asarray(certificate["x"])
    frozen = [i for i in range(len(x)) if i not in active]
    if any(x[i] != center[i] for i in frozen):
        return False
    e = x[active] - center[active]
    return float(e @ np.asarray(certificate["p"]) @ e) <= certificate["rho"]


def manual_catalog(p):
    lo = np.array([a.lower for a in p.actions])
    hi = np.array([a.upper for a in p.actions])
    midpoint = (lo + hi) / 2
    half = (hi - lo) / 2
    center = (np.asarray(p.nominal_action) - midpoint) / half
    normalized = sorted(
        product(np.linspace(-1.0, 1.0, p.test_battery.action_points), repeat=len(lo)),
        key=lambda v: (float(np.sum((np.asarray(v) - center) ** 2)), v),
    )
    return [midpoint + half * np.asarray(v) for v in normalized]


def test_rust_cov15_joint_oracle_actor_enum_replay():
    pa = problem("joint-actor", "symbolic-zero", "RBCDE")
    pe = problem("joint-enum", "symbolic-zero", "RBCDE")
    a = result(rpc(pa, "rust_wasm"))
    e = result(rpc(pe, "rust_wasm"))
    assert (
        a["weights"] == e["weights"]
        and a["history"] == e["history"]
        and a["vi_history"] == e["vi_history"]
    )
    assert (
        e["diagnostic"]["candidate_evaluations"] > 0
        and "candidate_evaluations" not in a["diagnostic"]
    )
    for p, out, is_enum in [(pa, a, False), (pe, e, True)]:
        lqr = out["target_lqr"]
        catalog = manual_catalog(p) if is_enum else []
        for row in out["diagnostic"]["runs"]:
            x = np.asarray(row["initial_state"])
            assert not contains(lqr, x)
            assert row["control_modes"][0] == "external"
            dt = row["times"][1] - row["times"][0]
            if is_enum:
                best = None
                best_q = float("inf")
                for u in catalog:
                    hold = independent_hold(p, x, u, dt, p.test_battery.substeps)
                    if hold is None:
                        continue
                    y, g = hold
                    w = (
                        0.0
                        if contains(lqr, y)
                        else independent_forward(out["weights"]["critic"], y, p)
                    )
                    q = (w + g * (1 - w)) / (1 + g * (1 - w))
                    if q < best_q:
                        best_q = q
                        best = (u, y, g)
                assert best is not None and np.isfinite(best_q)
                u, y, g = best
            else:
                u = independent_forward(out["weights"]["actor"], x, p, True)
                y, g = independent_hold(p, x, u, dt, p.test_battery.substeps)
            np.testing.assert_allclose(row["actions"][0], u, atol=ATOL, rtol=RTOL)
            np.testing.assert_allclose(row["states"][1], y, atol=ATOL, rtol=RTOL)
            assert g > 0
            if row["reached"]:
                total = 0.0
                for i, (xx, uu) in enumerate(zip(row["states"], row["actions"])):
                    if row["times"][i] >= row["arrival_time"]:
                        break
                    h = independent_hold(
                        p,
                        np.asarray(xx),
                        np.asarray(uu),
                        row["times"][i + 1] - row["times"][i],
                        p.test_battery.substeps,
                    )
                    assert h is not None
                    yy, cost = h
                    total += cost
                    np.testing.assert_allclose(yy, row["states"][i + 1], atol=ATOL, rtol=RTOL)
                assert row["arrival_cost"] == pytest.approx(total, abs=ATOL, rel=RTOL)


def test_rust_cov15_joint_oracle_terminal_symbolic_cost():
    p = problem("joint-actor", "symbolic-zero", "RBC")
    resolved = resolve_meshless_terminal(p)
    model = MeshlessModel.from_problem(resolved)
    out = result(rpc(p, "rust_wasm"))
    cert = out["target_lqr"]
    P = np.asarray(cert["p"])
    K = np.asarray(cert["k"])
    active = cert["active"]
    assert (
        np.linalg.eigvalsh(P).min() > 0
        and max(abs(np.linalg.eigvals(np.asarray(cert["a"]) - np.asarray(cert["b"]) @ K))) < 1
    )
    assert cert["rho"] > 0 and hasattr(p.cost, "ast") and p.cost.source == "1+0.1*x0*x0+0.03*u0*u0"
    x = np.array([0.8, 0.6, 0, 0, 0, 0])
    u = np.array([-0.2, 0.1])
    y, g = independent_hold(p, x, u, p.dt, p.substeps)
    tr = model.transition(x, u, stop_at_target=False)
    assert tr.status == "ok"
    np.testing.assert_allclose(tr.x_next, y, atol=ATOL, rtol=RTOL)
    assert tr.cost == pytest.approx(g, abs=1e-10)
    near = np.asarray(cert["x"]).copy()
    near[active[0]] += 0.001
    z = near[active] - np.asarray(cert["x"])[active]
    V = float(z @ P @ z)
    assert 0 < V < cert["rho"] and resolved.contains_target(near)
    assert resolved.terminal_value(near) == 0
    np.testing.assert_allclose(
        resolved.terminal_controller.action(near), np.asarray(cert["u"]) - K @ z, atol=1e-10
    )
    # Independent held dynamics and symbolic endpoint trapezoid above predict
    # one exterior Bellman score, and the near point must absorb at zero.
    hybrid = resolve_meshless_terminal(p, terminal_kernel=terminal_lqr_native, rust_report={})
    hm = MeshlessModel.from_problem(hybrid)
    ctx = training._build_training_rust_contexts(
        hybrid, "rust_wasm", kernels("joint-actor", "RBC")
    )[1]
    net = Network(len(p.states), 1, np.random.default_rng(0), hidden_layers=p.critic_hidden_layers)
    net.params = [
        np.asarray(v).copy()
        for pair in zip(
            out["weights"]["critic"]["weights"], out["weights"]["critic"]["biases"], strict=True
        )
        for v in pair
    ]
    score = adjoint_problem_score(hybrid, hm, net, batched=True, rust_context=ctx)
    observed = score.batch.evaluate(score, np.asarray([x, near]), np.asarray([u, u]))
    assert np.all(observed.valid)
    tail = 0.0 if contains(cert, y) else independent_forward(out["weights"]["critic"], y, p)
    expected = (tail + g * (1 - tail)) / (1 + g * (1 - tail))
    np.testing.assert_allclose(observed.value, [expected, 0.0], atol=ATOL, rtol=RTOL)
    assert ctx["counters"]["rust_domain_rk4_rows"] > 0
    # Quadratic terminal is admissible only for the centered quadratic cost.
    qp = problem("joint-actor", "quadratic-quadratic", "R")
    qresolved = resolve_meshless_terminal(qp)
    qcert = result(rpc(qp, "rust_wasm"))["target_lqr"]
    qactive = qcert["active"]
    qx = np.asarray(qcert["x"]).copy()
    qx[qactive[0]] += 0.001
    qe = qx[qactive] - np.asarray(qcert["x"])[qactive]
    qv = float(qe @ np.asarray(qcert["p"]) @ qe)
    assert 0 < qv < qcert["rho"]
    assert qresolved.terminal_value(qx) == pytest.approx(qv / (1 + qv), abs=1e-12)
    for cost in ("unit-zero", "symbolic-zero"):
        invalid = problem("joint-actor", cost, "R").to_dict()
        invalid["target"]["terminal_value"] = "quadratic"
        with pytest.raises(ValidationError):
            MeshlessProblem.from_dict(invalid)


# Scientific native namespaces from operation contracts, not function-returned
# allowlists. Bridge telemetry is not a scientific operation.
PHYSICAL = {
    "rust_domain_rk4_batches",
    "rust_domain_rk4_rows",
    "rust_vi_batches",
    "rust_vi_rows",
    "rust_vi_compose_rows",
    "rust_saved_rk4_rows",
    "rust_actor_vjp_batches",
    "rust_actor_vjp_rows",
    "rust_terminal_batches",
    "rust_terminal_rows",
}
MLP = {
    "rust_actor_mlp_forward_batches",
    "rust_actor_mlp_forward_rows",
    "rust_actor_mlp_vjp_batches",
    "rust_actor_mlp_vjp_rows",
}
C_PAIRS = {
    "rust_c_visited_domain_rk4_rows": "rust_domain_rk4_rows",
    "rust_c_objective_saved_rk4_rows": "rust_saved_rk4_rows",
    "rust_c_actor_mlp_vjp_rows": "rust_actor_mlp_vjp_rows",
    "rust_c_terminal_rows": "rust_terminal_rows",
    "rust_c_objective_terminal_rows": "rust_c_terminal_rows",
}
D_PAIRS = {
    "rust_d_rollout_rows": "rust_domain_rk4_rows",
    "rust_d_retained_vjp_rows": "rust_saved_rk4_rows",
    "rust_d_actor_input_vjp_rows": "rust_actor_mlp_input_vjp_rows",
    "rust_d_actor_param_vjp_rows": "rust_actor_mlp_param_vjp_rows",
    "rust_d_terminal_rows": "rust_terminal_rows",
}
D_EXTRA = {
    "rust_d_trajectory_adjoint_rows",
    "rust_actor_mlp_input_vjp_rows",
    "rust_actor_mlp_param_vjp_rows",
    "rust_actor_trajectory_batches",
    "rust_actor_trajectory_rows",
}
E_KEYS = {
    "rust_e_score_rk4_rows",
    "rust_e_actor_raw_vjp_rows",
    "rust_e_terminal_rows",
    "rust_score_rk4_batches",
    "rust_score_rk4_rows",
    "rust_score_admitted_rk4_rows",
    "rust_actor_mlp_raw_param_vjp_rows",
}
BATCH_CAPS = {
    "rust_domain_rk4": 128,
    "rust_vi": 128,
    "rust_actor_vjp": 128,
    "rust_terminal": 8192,
    "rust_actor_mlp_forward": 512,
    "rust_actor_mlp_vjp": 512,
    "rust_actor_trajectory": 128,
    "rust_score_rk4": 128,
}


def physical_bounds(counts):
    def n(k):
        return counts.get(k, 0)

    for stem, width in BATCH_CAPS.items():
        batches, rows = n(stem + "_batches"), n(stem + "_rows")
        assert batches <= rows <= batches * width
    saved, vjp, vi, domain = (
        n(k)
        for k in (
            "rust_saved_rk4_rows",
            "rust_actor_vjp_rows",
            "rust_vi_rows",
            "rust_domain_rk4_rows",
        )
    )
    assert saved <= vjp <= vi <= domain
    assert vjp + n("vjp_rejected_rows") <= vi
    assert n("rust_vi_compose_rows") <= vi
    assert n("rust_actor_vjp_batches") <= n("rust_vi_batches")
    assert n("rust_vi_batches") + n("rust_score_rk4_batches") <= n("rust_domain_rk4_batches")
    assert vi + n("rust_score_rk4_rows") + n("rust_c_visited_domain_rk4_rows") <= domain
    assert n("rust_d_rollout_rows") <= vi
    assert n("rust_actor_trajectory_batches") <= n("rust_actor_mlp_vjp_batches")


def check_stage_counts(p, terms, *, refit=False):
    teacher = "critic_teacher" if refit else "critic_vi"
    stages = p["stages"]
    assert set(stages) == {teacher, "actor_refine", "diagnose"}
    assert p["engine_requested"] == "rust_wasm" and p["engine_effective"] == "hybrid"
    assert (
        p["execution_verified"] is True
        and p["executed_in_rust"] is True
        and p["wasm_available"] is True
    )
    assert p["mixed_path"] is True and p["fallback_reason"] == "not_dispatched_to_wasm"
    allowed_actor = PHYSICAL | MLP
    if "C" in terms:
        allowed_actor |= set(C_PAIRS)
    if "D" in terms:
        allowed_actor |= set(D_PAIRS) | D_EXTRA
    if "E" in terms:
        allowed_actor |= E_KEYS
    totals = Counter()
    for key, s in stages.items():
        assert (
            s["stage"] == key
            and s["task_id"] == p["task_id"]
            and s["engine_requested"] == "rust_wasm"
        )
        counts = s["operation_counts"]
        assert all(type(v) is int and v >= 0 for v in counts.values())
        totals.update(counts)
        native_keys = {k for k in counts if k.startswith(("rust_", "wasm_"))}
        allow = PHYSICAL if key == teacher else allowed_actor if key == "actor_refine" else set()
        assert native_keys <= allow
        has_native = any(counts[k] > 0 for k in native_keys)
        host = any(k.startswith("python_") and v > 0 for k, v in counts.items())
        assert s["executed_in_rust"] is has_native and s["mixed_path"] is (has_native and host)
        assert s["engine_effective"] == (
            "hybrid" if has_native and host else "rust_wasm" if has_native else "python"
        )
        assert s["wasm_available"] is True
        assert s["fallback_reason"] == ("not_dispatched_to_wasm" if key == "diagnose" else None)
        if key == "diagnose":
            assert (
                not has_native
                and set(counts) == {"python_diagnose_runs"}
                and counts["python_diagnose_runs"] > 0
            )
        else:
            assert has_native
        physical_bounds(counts)
    assert all(type(v) is int and v >= 0 for v in p["operation_counts"].values())
    assert dict(totals) == p["operation_counts"]
    c = stages[teacher]["operation_counts"]
    a = stages["actor_refine"]["operation_counts"]
    assert (
        0
        < c["rust_saved_rk4_rows"]
        <= c["rust_actor_vjp_rows"]
        <= c["rust_vi_rows"]
        <= c["rust_domain_rk4_rows"]
    )
    assert c["rust_terminal_rows"] > 0
    assert bool(c.get("python_vi_iterations", 0)) is (not refit)
    assert a["rust_actor_mlp_forward_rows"] > 0 and a["rust_actor_mlp_vjp_rows"] > 0

    def n(k):
        return a.get(k, 0)

    assert bool(n("rust_domain_rk4_rows")) is bool(set(terms) & set("BCDE"))
    assert bool(n("rust_saved_rk4_rows")) is bool(set(terms) & set("BCD"))
    assert bool(n("rust_terminal_rows")) is bool(set(terms) & set("BCDE"))
    if terms == "R":
        assert not any(n(k) for k in PHYSICAL)
    if terms == "E":
        assert not any(
            n(k)
            for k in PHYSICAL
            - {
                "rust_domain_rk4_batches",
                "rust_domain_rk4_rows",
                "rust_terminal_batches",
                "rust_terminal_rows",
            }
        )
    for letter, pairs in (("C", C_PAIRS), ("D", D_PAIRS)):
        if letter in terms:
            for sub, total in pairs.items():
                assert 0 < n(sub) <= n(total)
        else:
            assert not any(n(k) for k in pairs)
    # Completed C, D and score rows and subsets are disjoint. The D input VJP
    # can be retried; parameter VJP must still belong to a retained reverse hold.
    assert n("rust_c_visited_domain_rk4_rows") + n("rust_d_rollout_rows") + n(
        "rust_score_rk4_rows"
    ) <= n("rust_domain_rk4_rows")
    assert n("rust_c_objective_saved_rk4_rows") + n("rust_d_retained_vjp_rows") <= n(
        "rust_saved_rk4_rows"
    )
    assert n("rust_c_terminal_rows") + n("rust_d_terminal_rows") + n("rust_e_terminal_rows") <= n(
        "rust_terminal_rows"
    )
    assert (
        n("rust_d_actor_param_vjp_rows")
        <= n("rust_d_retained_vjp_rows")
        <= n("rust_d_rollout_rows")
    )
    assert n("rust_actor_mlp_param_vjp_rows") <= n("rust_saved_rk4_rows")
    assert n("rust_actor_trajectory_rows") <= min(
        n("rust_saved_rk4_rows"), n("rust_actor_mlp_input_vjp_rows")
    )
    assert n("rust_d_trajectory_adjoint_rows") <= min(
        n("rust_d_actor_input_vjp_rows"),
        n("rust_d_retained_vjp_rows"),
        n("rust_actor_trajectory_rows"),
    )
    if "E" in terms:
        score = n("rust_e_score_rk4_rows")
        raw = n("rust_e_actor_raw_vjp_rows")
        assert 0 < score <= n("rust_score_admitted_rk4_rows") <= n("rust_score_rk4_rows")
        assert (
            0 < score <= raw <= min(n("rust_actor_mlp_raw_param_vjp_rows"), n("python_e_rng_rows"))
        )
        assert 0 < n("rust_e_terminal_rows") <= n("rust_terminal_rows")
    else:
        assert not any(n(k) for k in E_KEYS)
    assert n("rust_actor_mlp_raw_param_vjp_rows") + n("rust_actor_mlp_input_vjp_rows") + n(
        "rust_actor_mlp_param_vjp_rows"
    ) + n("rust_c_actor_mlp_vjp_rows") <= n("rust_actor_mlp_vjp_rows")


def test_rust_cov15_joint_oracle_stage_global_counts():
    for terms in ("R", "E", "RBCDE"):
        p = result(rpc(problem("joint-actor", "quadratic-zero", terms), "rust_wasm"))[
            "engine_provenance"
        ]
        check_stage_counts(p, terms)
        for mutate in (
            lambda q: q["stages"]["actor_refine"].update(executed_in_rust=1),
            lambda q: q["operation_counts"].update(
                rust_terminal_rows=q["operation_counts"]["rust_terminal_rows"] + 1
            ),
            lambda q: q["stages"].pop("critic_vi"),
        ):
            bad = deepcopy(p)
            mutate(bad)
            with pytest.raises(AssertionError):
                check_stage_counts(bad, terms)
            with pytest.raises(UnsupportedModelError):
                actual_route = route(terms)
                actual_stages = list(bad["stages"].values())
                actual_route.require_execution(actual_stages)
                actual_route.require_point_provenance(bad, actual_stages)
        # Coherent global sums deliberately rebuilt after impossible stage
        # mutations; neither total equality nor a true stage flag suffices.
        mutations = [
            ("critic_vi", "rust_actor_vjp_rows", 10**9),
            ("critic_vi", "rust_invented_rows", 1),
            ("critic_vi", "rust_terminal_rows", 10**9),
        ]
        if "E" in terms:
            mutations.extend(
                [
                    ("actor_refine", "rust_e_score_rk4_rows", 10**9),
                    ("actor_refine", "rust_e_actor_raw_vjp_rows", 10**9),
                ]
            )
        if terms == "RBCDE":
            mutations.extend(
                [
                    ("actor_refine", "rust_d_retained_vjp_rows", 10**9),
                    ("actor_refine", "rust_c_objective_saved_rk4_rows", 10**9),
                    ("actor_refine", "rust_actor_trajectory_batches", 10**9),
                ]
            )
        for stage, key, value in mutations:
            forged = deepcopy(p)
            counts = forged["stages"][stage]["operation_counts"]
            old = counts.get(key, 0)
            counts[key] = value
            forged["operation_counts"][key] = forged["operation_counts"].get(key, 0) + value - old
            with pytest.raises(AssertionError):
                check_stage_counts(forged, terms)
            with pytest.raises(UnsupportedModelError):
                actual_route = route(terms)
                actual_stages = list(forged["stages"].values())
                actual_route.require_execution(actual_stages)
                actual_route.require_point_provenance(forged, actual_stages)


def test_rust_cov15_joint_oracle_frozen_snapshot(monkeypatch):
    p = problem("refit-enum", "quadratic-quadratic", "RBCDE")
    snapshot = result(rpc(p, "python", phase="critic"))["critic_snapshot"]
    original = deepcopy(snapshot)
    cfg = p.to_dict()
    for k in ("test_battery", "actor_loss", "actor_hidden_layers"):
        cfg.pop(k, None)
    del cfg["target"]["use_local_lqr"]
    assert snapshot["critic_config_hash"] == portable_hash(cfg)
    assert snapshot["critic_weights_hash"] == portable_hash(snapshot["critic"])

    def forbid(*_a, **_k):
        pytest.fail("Frozen refit invoked VI")

    monkeypatch.setattr(training, "train_vi_critic", forbid)
    a, b = (result(rpc(p, m, phase="actor", weights=snapshot)) for m in ("python", "rust_wasm"))
    digest = frozen_digest(snapshot["critic"])
    for out in (a, b):
        assert out["weights"]["critic"] == snapshot["critic"]
        assert out["vi_history"] == [{"stop_reason": "reused_critic", "critic_hash": digest}]
        assert all(h["critic_hash"] == digest for h in out["history"])
        assert frozen_digest(out["weights"]["critic"]) == digest
    for key in ("weights", "biases"):
        for x, y in zip(a["weights"]["actor"][key], b["weights"]["actor"][key], strict=True):
            np.testing.assert_allclose(x, y, atol=ATOL, rtol=RTOL)
    assert snapshot == original
    for mutate in (
        lambda w: w.update(critic_config_hash="0" * 64),
        lambda w: w.update(critic_weights_hash="1" * 64),
        lambda w: w["critic"]["weights"][0][0].__setitem__(0, 123.0),
    ):
        bad = deepcopy(snapshot)
        mutate(bad)
        with pytest.raises(ValidationError):
            validate_refit_critic(p, bad)


def test_rust_cov15_joint_oracle_cancellation_no_policy():
    p = problem("joint-actor", "unit-zero", "RBCDE")
    ext = problem("refit-enum", "unit-zero", "RBCDE")
    snap = result(rpc(ext, "python", phase="critic"))["critic_snapshot"]
    original = deepcopy(snap)
    for problem_, phase, external in [
        (p, "vi", False),
        (p, "refinement", False),
        (ext, "refinement", True),
    ]:
        seen = []

        def cancelled():
            return any(s.get("phase") == phase for s in seen)

        r = rpc(
            problem_,
            "rust_wasm",
            phase="actor" if external else None,
            weights=snap if external else None,
            progress=seen.append,
            cancel_check=cancelled,
        )
        assert (
            cancelled()
            and r["status"] == "failure"
            and r["error"]["code"] == "CANCELLED"
            and r["result"] is None
        )
    assert snap == original
    a, b = (result(rpc(ext, m, phase="actor", weights=snap)) for m in ("python", "rust_wasm"))
    assert snap == original and a["weights"]["critic"] == b["weights"]["critic"] == snap["critic"]
    for key in ("weights", "biases"):
        for x, y in zip(a["weights"]["actor"][key], b["weights"]["actor"][key], strict=True):
            np.testing.assert_allclose(x, y, atol=ATOL, rtol=RTOL)
    for x, y in zip(a["diagnostic"]["runs"], b["diagnostic"]["runs"], strict=True):
        for k in ("control_modes", "stop_reason", "reached", "stayed", "window_completed"):
            assert x[k] == y[k]
        for k in ("times", "states", "actions"):
            np.testing.assert_allclose(x[k], y[k], atol=ATOL, rtol=RTOL)
        for k in ("arrival_time", "arrival_cost"):
            if x[k] is None:
                assert y[k] is None
            else:
                assert x[k] == pytest.approx(y[k], abs=ATOL, rel=RTOL)
