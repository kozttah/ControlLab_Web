"""MP17 producer tests: explicit private f64 replay, no GPU evidence."""

import json
from dataclasses import replace

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import CancelledError, ResourceLimitError, ValidationError
from control_lab.optimization.optimal_control.actor_loss_train import harmonic_vi_mp_training
from control_lab.optimization.optimal_control.webgpu_mp_descent_replay import (
    _TAPE_BUDGET,
    scratch_plan,
)
from control_lab.optimization.optimal_control.webgpu_mp_stage import MPCounts, simulate_fp32

P = {
    "version": "1.0",
    "mode": "meshless",
    "training_method": "harmonic_vi",
    "use_gauss_newton": False,
    "profile": "mobile",
    "states": [{"name": s, "lower": -1, "upper": 1} for s in ("ev", "a", "q", "pitch", "eh", "rv")],
    "actions": [{"name": s, "lower": -1, "upper": 1} for s in ("de", "dp")],
    "dynamics": [
        "-0.09*ev+0.65*a-0.039*q-0.981*pitch+0.00975*de+0.5656*dp",
        "-0.64*ev-11*a+5.915*q-1.3325*de+0.2352*dp",
        "-0.24615385*ev-16.769231*a-4.1*q-9.05*de+1.5593846*dp",
        "6.5*q",
        "(18+0.5*rv+ev)*sin(0.1*(pitch-a))/8",
        "0",
    ],
    "dt": 0.18,
    "substeps": 1,
    "cost": None,
    "nominal_action": [0, 0],
    "target": {
        "lower": [-0.18, -0.27, -0.36, -0.34, -0.14, -1],
        "upper": [0.18, 0.27, 0.36, 0.34, 0.14, 1],
    },
    "critic_hidden_layers": [14, 14],
    "actor_hidden_layers": [14, 14],
    "training": {
        "points": 1536,
        "validation_points": 96,
        "batch_size": 64,
        "block_size": 5,
        "updates": 2,
        "warmup": 0,
        "seed": 0,
    },
    "test_battery": {
        "arrival_timeout": 28,
        "post_contact_window": 3,
        "substeps": 3,
        "seed": 1,
        "initial_states": [
            [0.4, 0, 0, 0, 0.3, -0.8],
            [-0.4, 0, 0, 0, -0.3, 0.8],
            [0.35, 0, 0, 0, -0.3, -0.6],
            [-0.35, 0, 0, 0, 0.3, 0.6],
        ],
    },
}


def problem(seed=0):
    raw = json.loads(json.dumps(P))
    raw["training"]["seed"] = seed
    return MeshlessProblem.from_dict(raw)


def run(cap, *, seed=0, adversarial=False):
    c = MPCounts()
    it = harmonic_vi_mp_training(problem(seed), c, descent_replay_scratch_bytes=cap)
    trace = []
    g = next(it)
    try:
        while True:
            r = simulate_fp32(g.export_descriptor())
            if adversarial and g.stage == "descent":
                r[:, 0] = np.float32(0.5)
                r[::7, 1] = 0
                r[::11, 3] = 0
            g.resume(r)
            prev = g
            try:
                g = it.send(g)
            except StopIteration as done:
                result = done.value
                break
            trace.append((prev.choices, prev.replay_indices, prev.group_replayed))
    finally:
        it.close()
    result.pop("training_seconds")
    return result, trace, c.replay_telemetry(), c.descent_replay_telemetry()


def test_scratch_cap_and_refusal():
    assert scratch_plan(0, 3) is None
    assert scratch_plan(_TAPE_BUDGET + 1, 3) is None
    assert scratch_plan(128_000 + 64_000 + 2 * 2 * 64_000, 3) is None
    assert scratch_plan(_TAPE_BUDGET, 3) == (64, 21, _TAPE_BUDGET)


def test_default_off_and_frozen_full_6d_equivalence():
    base = run(0)
    fast = run(_TAPE_BUDGET)
    assert base[:3] == fast[:3]
    m = fast[3]
    assert base[3]["attempted"] == 0
    assert m["consumed"] > 0
    assert m["precomputed"] == m["consumed_unique"] + m["discarded"]
    assert m["attempted"] == m["precomputed"] + m["invalid_or_refused"]
    assert m["max_raw_lanes"] <= 63 and m["active_modeled_bytes"] == 0
    assert m["peak_modeled_bytes"] <= _TAPE_BUDGET


def descent_group(p=None, *, cap=_TAPE_BUDGET, cancelled=None):
    c = MPCounts()
    it = harmonic_vi_mp_training(
        p or problem(), c, descent_replay_scratch_bytes=cap, cancelled=cancelled
    )
    g = next(it)
    while g.stage != "descent":
        g.resume(simulate_fp32(g.export_descriptor()))
        g = it.send(g)
    return c, it, g


def test_actual_cached_and_discarded_results_match_scalar_bits():
    from control_lab.optimization.optimal_control.webgpu_mp_descent_replay import DescentReplay

    c, it, g = descent_group()
    try:
        cache = DescentReplay(g, _TAPE_BUDGET, c._descent_metrics)
        seen = set()
        for i in range(len(g._rows)):
            got = cache.get(i)
            if cache.block not in seen:
                seen.add(cache.block)
                # Includes unused valid cache entries, independent scalar reference.
                for j, v in cache.cache.items():
                    a = g._score(g._x[j], g._u[j])
                    assert a.valid == v.valid and a.terminal == v.terminal
                    for name in ("successor", "value", "dx", "du"):
                        assert (
                            np.asarray(getattr(a, name)).tobytes()
                            == np.asarray(getattr(v, name)).tobytes()
                        )
            if got is not None:
                assert got.valid and not got.terminal
        assert c.descent_replay_telemetry()["precomputed"] > 0
        cache.close()
        assert c.descent_replay_telemetry()["active_modeled_bytes"] == 0
    finally:
        it.close()


@pytest.mark.parametrize("adversarial", [True])
def test_full_guard_replay_exact_at_ties_boundary_discrepancy(adversarial):
    base = run(0, adversarial=adversarial)
    fast = run(_TAPE_BUDGET, adversarial=adversarial)
    assert base[:3] == fast[:3]
    assert fast[3]["consumed"] > 0
    for reason in ("near_tie", "boundary", "no_proposal", "discrepancy", "unresolved_row"):
        assert (
            sum(
                fast[2][stage]["row_reasons"].get(reason, 0)
                + fast[2][stage]["group_reasons"].get(reason, 0)
                for stage in ("initial", "descent")
            )
            > 0
        )


def test_capzero_small_and_unsupported_model_refuse():
    from control_lab.optimization.optimal_control.webgpu_mp_descent_replay import DescentReplay

    for p, cap in (
        (problem(), 0),
        (problem(), 64_000),
        (replace(problem(), dt=0.19), _TAPE_BUDGET),
        (replace(problem(), training=replace(problem().training, points=100)), _TAPE_BUDGET),
    ):
        c, it, g = descent_group(p, cap=cap)
        try:
            r = DescentReplay(g, cap, c._descent_metrics)
            assert r.closed and r.get(0) is None
            assert c.descent_replay_telemetry()["attempted"] == 0
            assert c.descent_replay_telemetry()["active_modeled_bytes"] == 0
        finally:
            it.close()


def test_stale_shape_or_value_never_reuses_cached_result():
    from control_lab.optimization.optimal_control.webgpu_mp_descent_replay import DescentReplay

    for change in ("shape", "dtype", "value", "tape", "critic"):
        c, it, g = descent_group()
        try:
            r = DescentReplay(g, _TAPE_BUDGET, c._descent_metrics)
            r.get(0)
            if change == "shape":
                g._x = g._x[:, :-1]
            elif change == "dtype":
                g._u = g._u.astype(np.float32)
            elif change == "value":
                g._x[0, 0] += 0.001
            elif change == "tape":
                g._batch.tape.ops[0] = ("const", -1, -1, 0.0, False)
            else:
                g._batch.network.params[0] = g._batch.network.params[0].copy()
            assert r.get(0) is None
            assert r.closed and c.descent_replay_telemetry()["active_modeled_bytes"] == 0
        finally:
            it.close()


def test_final_cancellation_check_cannot_return_stale_cached_result():
    from control_lab.optimization.optimal_control.webgpu_mp_descent_replay import DescentReplay

    armed = False
    calls = 0

    def check():
        nonlocal calls
        if armed:
            calls += 1
            if calls == 2:
                g._x[i, 0] += 0.001
        return False

    c, it, g = descent_group(cancelled=check)
    try:
        r = DescentReplay(g, _TAPE_BUDGET, c._descent_metrics)
        for i in range(len(g._rows)):
            if r.get(i) is not None:
                break
        else:
            pytest.fail("expected a cached valid row")
        armed = True
        assert r.get(i) is None
        assert calls == 2
        assert r.closed and c.descent_replay_telemetry()["active_modeled_bytes"] == 0
    finally:
        it.close()


def test_illegal_terminal_nonfinite_and_boundary_use_scalar():
    from control_lab.optimization.optimal_control.webgpu_mp_descent_replay import _score_block

    c, it, g = descent_group()
    try:
        x = np.asarray(
            [
                [0.5, 0, 0, 0, 0, 0],
                [0, 0, 0, 0, 0, 0],
                [2, 0, 0, 0, 0, 0],
                [np.nan, 0, 0, 0, 0, 0],
                [1, 0, 0, 0, 0, 0],
                [0.6, 0, 0, 0, 0, 0],
            ],
            dtype=float,
        )
        u = np.zeros((6, 2))
        u[-1, 0] = 2
        result = _score_block(g._batch, x, u, c._descent_metrics)
        assert set(result) <= {0}
        if 0 in result:
            a = g._score(x[0], u[0])
            assert a.valid and a.value == result[0].value
    finally:
        it.close()


@pytest.mark.parametrize("stage", ["before", "during"])
def test_cancellation_releases_no_partial_decision(stage):
    cancelled = False
    calls = 0
    armed = False

    def check():
        nonlocal calls
        if armed:
            calls += 1
        return cancelled or (armed and calls > 14)

    c, it, g = descent_group(cancelled=check)
    g.resume(simulate_fp32(g.export_descriptor()))
    if stage == "before":
        cancelled = True
    else:
        armed = True
    with pytest.raises(CancelledError):
        it.send(g)
    it.close()
    assert g.choices == ()
    assert c.descent_replay_telemetry()["active_modeled_bytes"] == 0


def test_resource_error_propagates_and_cleanup(monkeypatch):
    from control_lab.optimization.optimal_control import webgpu_mp_descent_replay as replay

    c, it, g = descent_group()
    g.resume(simulate_fp32(g.export_descriptor()))

    def failure(*args):
        raise ResourceLimitError("producer injected resource failure")

    monkeypatch.setattr(replay, "_score_block", failure)
    with pytest.raises(ResourceLimitError):
        it.send(g)
    it.close()
    assert g.choices == ()
    assert c.descent_replay_telemetry()["active_modeled_bytes"] == 0


def test_malformed_observation_never_computes():
    c, it, g = descent_group()
    r = simulate_fp32(g.export_descriptor())
    g.resume(r[:-1])
    nxt = it.send(g)
    assert g.group_replayed and c.descent_replay_telemetry()["attempted"] == 0
    assert c.descent_replay_telemetry()["active_modeled_bytes"] == 0
    assert nxt is not None
    it.close()


def test_bad_cap_type_rejected_and_initial_cache_not_composed():
    c = MPCounts()
    with pytest.raises(ValidationError):
        harmonic_vi_mp_training(problem(), c, descent_replay_scratch_bytes=True)
    it = harmonic_vi_mp_training(
        problem(),
        c,
        initial_hold_cache_bytes=1024 * 1024,
        descent_replay_scratch_bytes=_TAPE_BUDGET,
    )
    next(it)
    assert c._initial_hold_cache is not None
    assert c._descent_replay_scratch_bytes == 0
    it.close()


def test_no_live_chunk_when_whole_group_replay_begins(monkeypatch):
    from control_lab.optimization.optimal_control.webgpu_batch_continuation import Group

    c, it, g = descent_group()
    g.resume(simulate_fp32(g.export_descriptor()))
    active_before = False

    def forced_group_fallback():
        nonlocal active_before
        from control_lab.optimization.optimal_control.webgpu_mp_descent_replay import DescentReplay

        g._descent_replay = DescentReplay(g, _TAPE_BUDGET, c._descent_metrics)
        g._score_at(0, True)
        active_before = c.descent_replay_telemetry()["active_modeled_bytes"] > 0
        return g._fallback_group("unresolved_row")

    monkeypatch.setattr(g, "_decisions", forced_group_fallback)
    original = Group.replay

    def checked(group, slot):
        assert c.descent_replay_telemetry()["active_modeled_bytes"] == 0
        assert group._descent_replay is None
        return original(group, slot)

    monkeypatch.setattr(Group, "replay", checked)
    it.send(g)
    it.close()
    assert active_before and g.group_replayed


def test_cancellation_inside_batch_entered_and_optional_memory_refusal(monkeypatch):
    from control_lab.optimization.optimal_control import webgpu_mp_descent_replay as replay

    cancelled = False
    c, it, g = descent_group(cancelled=lambda: cancelled)
    g.resume(simulate_fp32(g.export_descriptor()))
    original = replay._score_block

    def cancel_inside(*args):
        nonlocal cancelled
        cancelled = True
        return original(*args)

    monkeypatch.setattr(replay, "_score_block", cancel_inside)
    with pytest.raises(CancelledError):
        it.send(g)
    it.close()
    m = c.descent_replay_telemetry()
    assert m["attempted"] > 0 and m["refused_lanes"] == m["attempted"]
    assert m["active_modeled_bytes"] == 0 and g.choices == ()

    c, it, g = descent_group()
    g.resume(simulate_fp32(g.export_descriptor()))

    def out_of_memory(*args):
        raise MemoryError

    monkeypatch.setattr(replay, "_score_block", out_of_memory)
    it.send(g)
    it.close()
    m = c.descent_replay_telemetry()
    assert m["attempted"] == m["refused_lanes"] and m["consumed"] == 0
    assert m["scalar_requests"] > 0 and m["active_modeled_bytes"] == 0


@pytest.mark.parametrize("n,m", [(12, 4), (20, 8)])
def test_other_dimensions_not_eligible(n, m):
    from control_lab.optimization.optimal_control.webgpu_mp_descent_replay import DescentReplay

    raw = json.loads(json.dumps(P))
    raw.update(
        states=[{"name": f"x{i}", "lower": -1, "upper": 1} for i in range(n)],
        actions=[{"name": f"u{i}", "lower": -1, "upper": 1} for i in range(m)],
        dynamics=[f"-.1*x{i}+.3*x{(i + 1) % n}+.8*u{i % m}" for i in range(n)],
        nominal_action=[0] * m,
        target={"lower": [-0.16] * n, "upper": [0.16] * n},
    )
    raw["test_battery"]["initial_states"] = [[0.4] * n, [-0.4] * n]
    raw["training"].update(points=1536, validation_points=96)
    c, it, g = descent_group(MeshlessProblem.from_dict(raw))
    try:
        helper = DescentReplay(g, _TAPE_BUDGET, c._descent_metrics)
        assert helper.closed and helper.get(0) is None
        assert c.descent_replay_telemetry()["attempted"] == 0
    finally:
        it.close()


def test_untrusted_callback_and_stale_critic_digest_refused():
    from control_lab.optimization.optimal_control.webgpu_mp_descent_replay import DescentReplay

    for change in ("callback", "digest", "malformed_rows"):
        c, it, g = descent_group()
        try:
            if change == "callback":
                original = g._score

                def imposter(x, u):
                    return original(x, u)

                imposter.batch = original.batch
                g._score = imposter
            elif change == "digest":
                g._digest = "0" * 64
            else:
                g._rows = None
            helper = DescentReplay(g, _TAPE_BUDGET, c._descent_metrics)
            assert helper.closed and c.descent_replay_telemetry()["attempted"] == 0
        finally:
            it.close()
        assert c._descent_replay_oracle is None
