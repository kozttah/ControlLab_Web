"""Offline checks; no full R80 train or policy rollout."""

from __future__ import annotations

import sys
from pathlib import Path
import hashlib
import json

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import derive  # noqa:E402
import r80_numeric as m  # noqa:E402
from source_gate import verify, reverse_exact  # noqa:E402


@pytest.mark.parametrize("rows", [1534, 1535])
def test_layout_and_zero_epoch_witness(rows):
    # Pure synthetic all-zero batch, including last tail62/63. No policy rollout.
    ref = dict(
        x=np.zeros((rows, 6), dtype="<f8"),
        u=np.zeros((rows, 2), dtype="<f8"),
        q=np.zeros(rows, dtype="<f8"),
    )
    idx = np.arange(rows, dtype="<u4")
    prior = bytes(4056)
    a = np.zeros(rows * m.ROW + m.K * m.CELL, dtype="<u4")
    a[: rows * m.ROW].reshape(rows, m.ROW)[:, 0] = idx
    for b in range(m.K):
        at = b * m.B
        end = min((b + 1) * m.B, rows)
        c = a[rows * m.ROW + b * m.CELL : rows * m.ROW + (b + 1) * m.CELL]
        c[:8] = [0, 0, end - at, at, 0, 0, 0, 0]
    p = np.zeros(m.PACK_WORDS, dtype="<u4")
    p[4 * m.P : 4 * m.P + 8] = [rows, rows, 0, 0, 0, 24, 0, 24]
    p[4 * m.P + 11] = rows * 28
    r = m.verify_epoch(ref, idx, prior, p.tobytes(), a.tobytes(), epoch=80, prior_clock=0)
    assert r["clock"] == 0 and r["skipped"] == 24 and r["science"]["near_kinks"] == rows * 28
    a[rows * m.ROW + 1] = 1
    with pytest.raises(m.r2.GateError):
        m.verify_epoch(ref, idx, prior, p.tobytes(), a.tobytes(), epoch=80, prior_clock=0)
    layout = derive.dynamic_layout(rows)
    assert (
        layout["allocations"][0][1] == 36 * rows and layout["allocations"][3][1] == 40 * rows + 5200
    )


def test_derivatives_exact_and_bounded_stream():
    s = derive.worker_body()
    assert (
        "await transferBoundary(meta.ordinal,meta,raw)" in s
        and "events.length=actualWrites.length=actualReads.length=0" in s
    )
    assert "epochPackets.push({epoch:" in s and "audit:packet.audit" not in s
    assert "createR80Observer" in derive.compose_native()
    assert "result.updates+result.skipped===BATCHES" in derive.r2_native()


def test_source_manifest_and_reverse():
    v = verify(environment=False)
    assert len(v["a3_reverse"]) == 8 and len(v["reverse"]) == 13 and v["paths"] >= 176
    data = json.loads((derive.HERE / "SEAM_DELTA.json").read_text())
    for n, e in data["files"].items():
        b = (derive.ROOT / n).read_bytes()
        old = reverse_exact(b, e)
        assert hashlib.sha256(old).hexdigest() == e["old_sha256"]
        with pytest.raises(ValueError):
            reverse_exact(b + b"x", e)


def test_quality_disposition_receipt_only():
    from quality_check import quality_disposition

    def row(i):
        return dict(
            index=i,
            finite=True,
            complete=True,
            reached=True,
            stayed=True,
            window_completed=True,
            admissible=True,
            exits=0,
            outside=0,
            cost=0.54,
            arrival=0.36,
            state_max=0.9,
            action_max=1.0,
            reason="observation_complete",
        )

    for seed, n in [(0, 4), (7, 8)]:
        q = dict(
            arms={k: [row(i) for i in range(n)] for k in ("fp64", "candidate", "zero")},
            disjoint=True,
            eligible=True,
        )
        q["arms"]["zero"][-1].update(reason="arrival_timeout", reached=False, arrival=None)
        assert quality_disposition(q, seed) == "accepted"
        q["arms"]["candidate"][-1]["cost"] = 0.76
        assert quality_disposition(q, seed) == "rejected"
        q["arms"]["candidate"][-1]["cost"] = 0.54
        q["arms"]["candidate"][-1]["stayed"] = False
        assert quality_disposition(q, seed) == "rejected"
        q["arms"]["candidate"][-1]["stayed"] = True
        q["arms"]["zero"][-1] = row(n - 1)
        q["eligible"] = False
        assert quality_disposition(q, seed) == "ND"
        q["eligible"] = True
        with pytest.raises(ValueError, match="actor_reference_eligibility"):
            quality_disposition(q, seed)
        q["arms"]["zero"].pop()
        with pytest.raises(ValueError, match="actor_start_roster"):
            quality_disposition(q, seed)
