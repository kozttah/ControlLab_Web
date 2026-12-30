"""Offline comparator adversaries; no native evidence."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from c_numeric import (  # noqa: E402
    BLOCK,
    MODE,
    P,
    PACK_WORDS,
    PACK_BYTES,
    check_actor_epoch,
    check_trajectory,
    pack_header,
    rb,
)


def canonical_pack():
    n = 1534
    w = np.zeros(PACK_WORDS, dtype="<u4")
    f = w.view("<f4")
    p, pf = w[7 * P :], f[7 * P :]
    p[0] = p[1] = n
    p[5] = p[7] = 24
    p[38] = MODE["C"]
    p[44] = 16 * n
    p[45], p[46], p[47] = 16 * 62, 1024, 16 * 62
    p[55] = n
    pf[8] = pf[13] = pf[40] = pf[42] = 0.25
    return w


def test_pack_and_perturbations():
    w = canonical_pack()
    prior = bytes(12 * P)
    assert len(w.tobytes()) == PACK_BYTES
    pack_header(w.tobytes(), prior, 0, 1534, "C")
    for i, v in (
        (7 * P + 44, 1),
        (7 * P + 47, 0),
        (7 * P + 55, 1533),
        (7 * P + 6, 1),
        (7 * P + 51, 1),
        (4 * P, 1),
        (3 * P, 1),
    ):
        bad = w.copy()
        bad[i] = v
        with pytest.raises(rb.r2.GateError):
            pack_header(bad.tobytes(), prior, 0, 1534, "C")
    with pytest.raises(rb.r2.GateError):
        pack_header(w.tobytes()[:-4], prior, 0, 1534, "C")


def test_trajectory_order_continuity_and_refusal():
    # Construct one synthetic terminating origin, one invalid origin, one empty.
    x = np.array([[1, 0, 0, 0, 0, 0], [2, 0, 0, 0, 0, 0]], "<f4")
    y = x.copy()
    y[0, 0] = 0
    ref = dict(
        states=x,
        successor=y,
        commands=np.zeros((2, 2), "<f4"),
        origin=np.array([0, 2], "<u4"),
        step=np.array([0, 0], "<u4"),
        valid=np.array([True, False]),
        terminal=np.array([True, False]),
        domain_margin=np.ones(2, "<f4"),
        target_margin=np.ones(2, "<f4"),
        kink=np.ones(2, "<f4"),
    )
    refs = {k: {"visits": ref} for k in ("raw64", "represented64", "ordered32")}
    w = np.zeros((2, 189), "<u4")
    f = w.view("<f4")
    f[:, :6] = x
    f[:, 6:12] = y
    f[:, 18:21] = 1
    w[:, 14:18] = [[0, 0, 3, 3], [2, 0, 2, 0]]
    assert check_trajectory(w, refs, 3, {}).tolist() == [1, 1, 1, 0]
    for j in (14, 15, 16, 17):
        bad = w.copy()
        bad[1, j] += 1
        with pytest.raises(rb.r2.GateError):
            check_trajectory(bad, refs, 3, {})
    bad = w.copy()
    bad[1, 6] ^= 1
    with pytest.raises(rb.r2.GateError):
        check_trajectory(bad, refs, 3, {})


def test_lean_receipt_and_order():
    w = canonical_pack()
    x = np.zeros((1534, 6), "<f8")
    order = np.arange(1534, dtype="<u4")
    r = check_actor_epoch(
        None, {"x": x}, order, bytes(12 * P), w.tobytes(), None, profile="C", epoch=1, prior_clock=0
    )
    assert r["visits"] == 1534 * 16 and r["science"] is None and r["skipped"] == 24
    bad = order.copy()
    bad[-1] = 0
    with pytest.raises(rb.r2.GateError):
        check_actor_epoch(
            None,
            {"x": x},
            bad,
            bytes(12 * P),
            w.tobytes(),
            None,
            profile="C",
            epoch=1,
            prior_clock=0,
        )
    assert 2 * BLOCK * 4 == 1661728
