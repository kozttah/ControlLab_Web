"""A3 portability witness parser tests, not actual CPU/GPU training evidence."""

from __future__ import annotations

import copy
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from runtime_reference import CANONICAL, data, runtime_stock, runtime_quality, derive_quality  # noqa:E402


def check(ok, label, observed=None):
    if not ok:
        raise ValueError(label)


def stock():
    from control_lab.optimization.optimal_control.harmonic_vi import frozen_critic

    p, roster, _ = data()
    # Structurally synthetic packet, not a fresh training receipt.
    params = tuple(np.nextafter(x, np.inf) for x in p)
    return dict(
        params=params,
        checkpoint_sha=frozen_critic(params)[1],
        audit=True,
        actual_updates=40,
        clock=960,
        evaluations=469422,
        stop_reason="epoch_limit",
        teacher_rows=copy.deepcopy(roster["teachers"]),
        checkpoints=[{} for _ in range(40)],
        inputs=copy.deepcopy(roster["inputs"]),
    )


def test_canonical_fixture_exact_and_current_numeric_equivalence():
    p, roster, _ = data()
    assert roster["critic_sha"] == CANONICAL and len(roster["teachers"]) == 81
    assert sum(x.size for x in p) == 323 and not any(x.flags.writeable for x in p)
    alt = stock()
    canonical, r = runtime_stock(alt, CANONICAL, check)
    assert r["actual_checkpoint_sha"] != CANONICAL and r["bitwise_checkpoint"] is False
    assert r["canonical_checkpoint_sha"] == CANONICAL and r["exact_teacher_records"] == 81
    assert r["max_tol_fraction"] < 1 and all(
        np.array_equal(a, b) for a, b in zip(p, canonical, strict=True)
    )


@pytest.mark.parametrize("kind", ["params", "mask", "evaluation", "work", "hash", "identity"])
def test_reject_bad_fresh_reference(kind):
    from control_lab.optimization.optimal_control.harmonic_vi import frozen_critic

    s = stock()
    if kind == "params":
        p = list(s["params"])
        p[0] = p[0].copy()
        p[0][0, 0] += 0.01
        s["params"] = tuple(p)
        s["checkpoint_sha"] = frozen_critic(s["params"])[1]
    elif kind == "mask":
        s["teacher_rows"][5]["mask_hash"] = "0" * 64
    elif kind == "evaluation":
        s["teacher_rows"][5]["evaluations"] += 1
    elif kind == "work":
        s["clock"] = 959
    elif kind == "hash":
        s["checkpoint_sha"] = "0" * 64
    else:
        s["inputs"] = {}
    with pytest.raises(ValueError):
        runtime_stock(s, CANONICAL, check)


def test_all_three_quality_requirements_not_hidden():
    calls = []

    def comparator(problem, points, a, b, seed):
        calls.append((a, b))
        return dict(
            status="rejected" if len(calls) == 3 else "accepted",
            arms={"fp64": [], "gpu_fp32": [], "zero": []},
        )

    r = {}
    primary = runtime_quality(None, None, "gpu", "actual", "canonical", 0, comparator, check, r)
    assert calls == [("actual", "canonical"), ("gpu", "canonical"), ("gpu", "actual")]
    assert primary["status"] == "accepted" and r["all_quality_accepted"] is False
    assert r["gpu_quality_same_runtime"]["status"] == "rejected"
    assert set(r["cpu_quality_comparison"]["arms"]) == {
        "canonical_cpu_fp64",
        "fresh_cpu_fp64",
        "zero",
    }


def test_exact_quality_derivation_anchors():
    assert len(derive_quality(composed=False)[1]) == 64
    assert len(derive_quality(composed=True)[1]) == 64
