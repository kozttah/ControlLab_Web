"""Experimental MP-01 guard tests; CPU simulator is not GPU evidence."""

from dataclasses import replace

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import CancelledError, ValidationError
from control_lab.optimization.optimal_control.actor_loss_train import (
    harmonic_vi_mp_training,
    train_harmonic_vi,
)
from control_lab.optimization.optimal_control.webgpu_mp_stage import (
    BOUNDARY,
    GAP,
    MPCounts,
    simulate_fp32,
)


def _problem():
    n, m = 20, 8
    return MeshlessProblem.from_dict(
        {
            "version": "1.0",
            "mode": "meshless",
            "training_method": "harmonic_vi",
            "states": [{"name": f"x{i}", "lower": -1, "upper": 1} for i in range(n)],
            "actions": [{"name": f"u{i}", "lower": -1, "upper": 1} for i in range(m)],
            "dynamics": [
                f"-0.15*x{i}+0.36*x{(i - 1) % n}-0.18*x{(i + 1) % n}+0.08*sin(x{(i + 3) % n})+0.95*u{i % m}-0.24*u{(i + 1) % m}"
                for i in range(n)
            ],
            "target": {"lower": [-0.16] * n, "upper": [0.16] * n},
            "cost": None,
            "dt": 0.18,
            "substeps": 1,
            "profile": "desktop",
            "nominal_action": [0] * m,
            "actor_hidden_layers": [14, 14],
            "critic_hidden_layers": [14, 14],
            "training": {
                "points": 1536,
                "validation_points": 96,
                "batch_size": 64,
                "block_size": 5,
                "updates": 2,
                "seed": 0,
            },
            "test_battery": {
                "arrival_timeout": 28,
                "post_contact_window": 3,
                "substeps": 3,
                "seed": 1,
                "initial_states": [
                    [round(0.46 * np.sin((i + 1) * (k + 1)), 8) for i in range(n)] for k in range(4)
                ],
            },
            "use_gauss_newton": False,
        }
    )


def _first(p=None, cancelled=None):
    counts = MPCounts()
    iterator = harmonic_vi_mp_training(p or _problem(), counts, cancelled=cancelled)
    group = next(iterator)
    return counts, iterator, group


def test_simulated_actual_stage_replays_selected_and_avoids_gradients():
    counts, it, g = _first()
    try:
        desc = g.export_descriptor()
        r = simulate_fp32(desc)
        assert r.dtype == np.float32 and r.shape == (391, 28)
        assert counts.observed == 0  # computing a hint isn't evidence
        with pytest.raises(ValueError):
            desc["states"].flags.writeable = True
        states = desc["states"].copy()
        desc["states"].shape = (states.size,)
        np.testing.assert_array_equal(g.export_descriptor()["states"], states)
        reference = {}
        for slot in g.slots:
            scores = g._batch.evaluate(g._score, slot.states, slot.commands)
            for i, row in enumerate(slot.indices):
                if scores.valid[i]:
                    reference[row] = min(reference.get(row, 1.0), scores.value[i])
        g.resume(r)
        next_group = it.send(g)
        assert counts.observed == 391
        assert counts.group_replays == 0 and counts.winner_replays > 0
        assert counts.winner_replays + counts.row_replays < 391
        assert next_group.stage == "descent"
        assert g.choices
        for row, _, val in g.choices:
            assert val - reference[row] <= 1e-4
    finally:
        it.close()


@pytest.mark.parametrize(
    "field", ["near_tie", "boundary", "nonfinite", "g", "w", "score", "endpoint"]
)
def test_numerical_ambiguity_selects_row_local_all_candidates(field):
    assert GAP == 5e-4 and BOUNDARY == 1e-4
    counts, it, g = _first()
    try:
        desc = g.export_descriptor()
        r = simulate_fp32(desc)
        row = int(desc["row_ids"][0])
        at = np.flatnonzero(desc["row_ids"] == row)
        good = at[r[at, 3] == 1]
        if field == "near_tie":
            r[good, 0] = min(r[good, 0])
        elif field == "boundary":
            r[at[0], 1] = 0
        elif field == "nonfinite":
            r[good[0], 4] = 0
        elif field == "g":
            r[good, 6] += 0.1
        elif field == "w":
            r[good, 7] = np.clip(r[good, 7] + 0.001, 0, 1)
        elif field == "score":
            r[good, 0] = np.clip(r[good, 0] + 0.001, 0, 1)
        else:
            r[good, 8] += 0.01
        g.resume(r)
        it.send(g)
        assert counts.row_fallbacks > 0 and counts.row_replays >= len(at)
        assert counts.group_replays == 0
        assert (
            field if field in {"near_tie", "boundary", "nonfinite"} else "discrepancy"
        ) in counts.reasons
    finally:
        it.close()


@pytest.mark.parametrize("mode", ["wrong_marker", "wrong_dtype", "wrong_shape", "unavailable"])
def test_malformed_or_unavailable_uses_whole_original_group(mode):
    counts, it, g = _first()
    try:
        r = simulate_fp32(g.export_descriptor())
        n = len(r)
        if mode == "wrong_marker":
            r[0, 5] = -1
        elif mode == "wrong_dtype":
            r = r.astype(float)
        elif mode == "wrong_shape":
            r = r[:-1]
        else:
            r = None
        g.resume(r)
        it.send(g)
        assert counts.group_replays == n and counts.group_fallbacks == 1
        assert counts.observed == counts.winner_replays == counts.row_replays == 0
    finally:
        it.close()


def test_stale_duplicate_and_cancellation_no_partial_publish():
    cancelled = False
    counts, it, g = _first(cancelled=lambda: cancelled)
    r = simulate_fp32(g.export_descriptor())
    g.resume(r)
    with pytest.raises(ValidationError):
        g.resume(r)
    with pytest.raises(ValidationError):
        it.send(g)
    assert counts.winner_replays == 0
    counts, it, g = _first(cancelled=lambda: cancelled)
    cancelled = True
    with pytest.raises(CancelledError):
        g.resume(None)
    it.close()
    assert counts.winner_replays == 0


def test_unsupported_topology_falls_back_and_unchanged_training():
    p = _problem()
    p = replace(
        p,
        critic_hidden_layers=(3,),
        training=replace(p.training, points=96, validation_points=12, updates=1),
    )
    counts, it, g = _first(p)
    try:
        while True:
            assert g.export_descriptor() is None
            g.resume(None)
            g = it.send(g)
    except StopIteration as done:
        result = done.value
    expected = train_harmonic_vi(p, critic_only=True)
    for d in (result, expected):
        d.pop("training_seconds")
    assert result == expected
    assert counts.avoided == 0 and counts.observed == 0 and counts.group_replays == counts.proposed


def test_true_analytic_tie_ordinal_in_zero_dynamics():
    p = _problem().to_dict()
    p["dynamics"] = ["0"] * 20
    counts, it, g = _first(MeshlessProblem.from_dict(p))
    try:
        desc = g.export_descriptor()
        hint = simulate_fp32(desc)
        n = len(hint)
        g.resume(hint)
        it.send(g)
        assert counts.group_replays == 0
        assert counts.row_replays == n
        assert counts.winner_replays == 0
        for row, ordinal, _ in g.choices:
            at = np.flatnonzero(desc["row_ids"] == row)
            assert ordinal == desc["slot_ordinals"][at[0]]
    finally:
        it.close()


def test_replay_telemetry_conserves_stages_and_discrepancy_opportunity():
    counts, it, g = _first()
    try:
        desc = g.export_descriptor()
        hint = simulate_fp32(desc)
        row = int(desc["row_ids"][0])
        at = np.flatnonzero(desc["row_ids"] == row)
        good = at[hint[at, 3] == 1]
        hint[good, 6] += 0.1  # existing discrepancy guard, not a new threshold
        g.resume(hint)
        descent = it.send(g)
        initial = counts.replay_telemetry()["initial"]
        assert initial["counts"]["proposed"] == len(hint)
        assert initial["counts"]["observed"] == len(hint)
        assert initial["row_reasons"]["discrepancy"] >= 1
        assert initial["counts"]["group_replays"] == 0
        assert initial["row_reasons"]["discrepancy"] <= min(
            initial["counts"]["winner_replays"], initial["counts"]["row_replays"]
        )

        assert descent.stage == "descent"
        size = sum(len(slot.indices) for slot in descent.slots)
        descent.resume(None)
        it.send(descent)
        snap = counts.replay_telemetry()
        d = snap["descent"]
        assert d["group_reasons"]["unavailable"] == 1
        assert d["group_reason_rows"]["unavailable"] == size
        assert d["counts"]["group_replays"] == size
        for section, metrics in snap["teacher"].items():
            assert metrics == {
                field: snap["initial"][section][field] + snap["descent"][section][field]
                for field in metrics
            }
        # Sending descent may already open the next initial group. Compare
        # against a separate fresh snapshot of the same observation boundary.
        expected_initial = counts.replay_telemetry()["initial"]
        snap["initial"]["row_reasons"]["discrepancy"] = -100
        assert counts.replay_telemetry()["initial"] == expected_initial
        counts.group_replays += 1
        with pytest.raises(ValidationError, match="totais inconsistentes"):
            counts.replay_telemetry()
    finally:
        it.close()


def test_replay_telemetry_late_group_replay_keeps_row_reason_separate():
    from control_lab.optimization.optimal_control.reverse_gpi_rk4 import AdjointResult

    counts, it, g = _first()
    try:
        hint = simulate_fp32(g.export_descriptor())
        n = len(hint)
        hint[:, 3] = 0  # no proposal for the first row
        # Deliberate scalar oracle double to exercise unresolved_row, without
        # changing the production objective, thresholds, or slot batch shape.
        g._score = lambda x, u: AdjointResult(
            x, 1.0, np.zeros_like(x), np.zeros_like(u), False, False
        )
        g.resume(hint)
        assert g.decisions() is None
        first_row = g._rows[0]
        first_size = int(np.count_nonzero(g._rows == first_row))
        snap = counts.replay_telemetry()
        teacher = snap["teacher"]
        assert teacher["row_reasons"]["no_proposal"] == 1
        assert teacher["group_reasons"]["unresolved_row"] == 1
        assert teacher["group_reason_rows"]["unresolved_row"] == n
        assert teacher["counts"]["row_replays"] == first_size
        assert teacher["counts"]["group_replays"] == n
        assert teacher["counts"]["group_fallbacks"] == 1
        assert teacher["counts"]["row_fallbacks"] == 1
        assert teacher["counts"]["winner_replays"] == 0
    finally:
        it.close()


def test_replay_telemetry_cancellation_counts_requested_not_completed():
    cancelled = False
    counts, it, g = _first(cancelled=lambda: cancelled)
    try:
        hint = simulate_fp32(g.export_descriptor())
        g.resume(hint)

        def cancel_score(x, u):
            nonlocal cancelled
            cancelled = True
            raise CancelledError("Fixture interrupted scalar")

        g._score = cancel_score
        with pytest.raises(CancelledError):
            g.decisions()
        snap = counts.replay_telemetry()["teacher"]["counts"]
        assert snap["winner_replays"] + snap["row_replays"] == 1
        assert g.choices == ()
        assert snap["group_replays"] == 0
    finally:
        it.close()
