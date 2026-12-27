"""Parser and rejection tests with synthetic CPU-generated packet, not native evidence."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest

spec = importlib.util.spec_from_file_location("rva_numeric", Path(__file__).with_name("numeric.py"))
assert spec and spec.loader
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)


@pytest.fixture(scope="module")
def packet():
    rng = np.random.default_rng(20261227)
    x = rng.uniform(-0.8, 0.8, (v.N, 6)).astype("<f8")
    u = rng.uniform(-0.8, 0.8, (v.N, 2)).astype("<f8")
    q = rng.uniform(0.1, 0.9, v.N).astype("<f8")
    p = rng.normal(0, 0.25, v.P).astype("<f4")
    start = np.concatenate((p, np.zeros(2 * v.P, dtype="<f4"))).astype("<f4")
    prior = start.copy()
    order = rng.permutation(v.N).astype("<u4")
    witness = np.zeros(v.AUDIT_WORDS, dtype="<u4")
    row = witness[: v.N * v.ROW].reshape(v.N, v.ROW)
    fs = row.view("<f4")
    row[:, 0] = order
    row[:, 7] = v.bits(q[order])
    loss = norm = 0.0
    clock = 0
    for j in range(v.K):
        a, b = j * v.B, min((j + 1) * v.B, v.N)
        ref = v.direct(x[order[a:b]], u[order[a:b]], prior, clock, dtype=np.dtype("<f4"))
        assert ref["nonzero"] == 1
        fs[a:b, 1:3] = ref["y"]
        fs[a:b, 8:22] = ref["h"]
        fs[a:b, 22:36] = ref["z"]
        row[a:b, 3] = v._flags(ref["h"])
        row[a:b, 4] = v._flags(ref["z"])
        fs[a:b, 5] = np.minimum(np.min(abs(ref["h"]), axis=1), np.min(abs(ref["z"]), axis=1))
        fs[a:b, 6] = ref["row_loss"]
        cell = witness[v.N * v.ROW + j * v.CELL : v.N * v.ROW + (j + 1) * v.CELL]
        cell[:5] = [clock, clock + 1, b - a, a, 1]
        f = cell.view("<f4")
        f[5] = ref["loss"]
        f[6] = np.linalg.norm(ref["gradient"].astype("<f8"))
        cell[8 : 8 + 3 * v.P] = v.bits(prior)
        cell[8 + 3 * v.P : 8 + 6 * v.P] = v.bits(ref["post"])
        cell[8 + 6 * v.P :] = v.bits(ref["gradient"])
        prior = ref["post"]
        clock += 1
        loss += float(f[5]) * (b - a) / v.N
        norm += float(f[6]) * (b - a) / v.N
    pack = np.zeros(v.PACK_WORDS, dtype="<u4")
    pack[: 3 * v.P] = v.bits(prior)
    pack[3 * v.P : 4 * v.P] = v.bits(ref["gradient"])
    progress = pack[4 * v.P :]
    progress[:8] = [v.N, v.N, 24, 0, 0, 24, 24, 0]
    f = progress.view("<f4")
    f[8] = loss
    f[9] = norm
    f[10] = np.min(fs[:, 5])
    f[13] = ref["loss"]
    f[14] = np.linalg.norm(ref["gradient"].astype("<f8"))
    progress[11] = np.count_nonzero(abs(fs[:, 8:36]) <= np.float32(1e-4))
    return [x, u, q, order, start.tobytes(), pack.tobytes(), witness.tobytes()]


def test_synthetic_parser(packet):
    result = v.verify_epoch(*packet, epoch=1)
    assert result["clock"] == 24 and result["batches"] == 24
    assert set(result["reference_masks"]) == {"raw64", "represented64", "ordered32"}


@pytest.mark.parametrize(
    "word,kind",
    [
        (0, "native_row_order"),
        (7, "teacher_score_bits"),
        (3, "native_masks"),
        (v.N * v.ROW + 1, "batch_clock_count_status"),
        (v.N * v.ROW + 8, "batch_pre_state"),
    ],
)
def test_rejections(packet, word, kind):
    a = packet.copy()
    bad = np.frombuffer(a[-1], dtype="<u4").copy()
    bad[word] ^= 1
    a[-1] = bad.tobytes()
    with pytest.raises(v.GateError, match=kind):
        v.verify_epoch(*a, epoch=1)


def test_bad_packet(packet):
    a = packet.copy()
    bad = np.frombuffer(a[-2], dtype="<u4").copy()
    bad[4 * v.P + 4] = 7
    a[-2] = bad.tobytes()
    with pytest.raises(v.GateError, match="pack_progress"):
        v.verify_epoch(*a, epoch=1)


@pytest.mark.parametrize("word", [13, 14])
def test_final_batch_stats_bits(packet, word):
    a = packet.copy()
    bad = np.frombuffer(a[-2], dtype="<u4").copy()
    bad[4 * v.P + word] ^= 1
    a[-2] = bad.tobytes()
    with pytest.raises(v.GateError, match="epoch_last_loss_norm_bits"):
        v.verify_epoch(*a, epoch=1)
