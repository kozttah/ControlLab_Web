"""Offline oracle and predicate tests. No synthetic native acceptance."""

from fractions import Fraction as Q
import inspect
from pathlib import Path
import sys

import numpy as np

import gate
import test_compare
import isolated_gate
import isolated_receipt


def refuse(f, exc_type, label=None):
    try:
        f()
    except exc_type as exc:
        assert not label or exc.args[0] == label, exc.args
    else:
        raise AssertionError("missing refusal")


def test_scalar(bounds):
    tiny = Q(1, 2**26)
    assert bounds.classify(tiny, Q(), 2 * tiny, tiny, -tiny) == 2 * tiny
    for args, label in (
        ((Q(), tiny, tiny, tiny, -tiny), "a7_exact_kink"),
        ((tiny, Q(), Q(), tiny, -tiny), "a7_inclusion"),
        ((tiny, Q(), Q(1, 1000), tiny, -tiny), "a7_wide"),
        ((Q(1), Q(), Q(2), Q(1), Q(-1)), "a7_wide"),
        ((tiny, Q(-1), 2 * tiny, tiny, -tiny), "a7_inclusion"),
    ):
        refuse(lambda: bounds.classify(*args), bounds.Ineligible, label)
    # Exact product rounded to zero must be refused as underflow.
    refuse(
        lambda: bounds.op(
            np.float32(np.finfo(np.float32).tiny), np.float32(2**-24), np.float32, "mul"
        ),
        bounds.Ineligible,
        "a7_range",
    )
    refuse(
        lambda: bounds.normal(np.float64(np.nan), np.float64),
        bounds.Ineligible,
        "a7_nonfinite",
    )
    refuse(
        lambda: bounds.normal(np.nextafter(np.float32(0), np.float32(1)), np.float32),
        bounds.Ineligible,
        "a7_subnormal",
    )


def test_real_numeric(bg, root, bounds):
    numeric = sys.modules["c_numeric"]
    _, _, _, model, p, states, actions, scores, problem = test_compare.fixture(root, numeric)
    m32 = numeric.reference_model(
        problem, tuple(a.astype(np.float32) for a in model["params"]), np.float32
    )
    rep = numeric.represented64(m32)
    models = (model, rep, m32)
    from control_lab.optimization.optimal_control.webgpu_rva_c_reference import (
        c_snapshot_oracles,
    )

    count = 0
    for start, n in ((0, 1), (0, 62), (0, 63), (0, 64), (64, 64), (128, 64)):
        x = states[start : start + n].copy()
        u, q = actions[start : start + n], scores[start : start + n]
        pp = tuple(a.astype(np.float32) for a in p)
        zero = tuple(np.zeros_like(a) for a in pp)
        refs = c_snapshot_oracles(
            problem,
            tuple(a.astype(np.float32) for a in model["params"]),
            x,
            x.astype(np.float32),
            u,
            q,
            pp,
            zero,
            zero,
            0,
            "C",
        )
        t = refs["raw64"]["visits"]
        x32 = t["states"].astype(np.float32)
        u32 = t["commands"].astype(np.float32)
        a, b, o, d = [
            numeric.masked_evaluate(m, a, b)
            for m, a, b in (
                (model, x32.astype(np.float64), u32.astype(np.float64)),
                (rep, x32.astype(np.float64), u32.astype(np.float64)),
                (m32, x32, u32),
                (model, t["states"], t["commands"]),
            )
        ]
        active = np.logical_and.reduce([v["valid"] & ~v["terminal"] for v in (a, b, o, d)])
        if not active.any():
            continue
        inputs = (
            (x32[active].astype(np.float64), u32[active].astype(np.float64)),
            (x32[active].astype(np.float64), u32[active].astype(np.float64)),
            (x32[active], u32[active]),
            (t["states"][active], t["commands"][active]),
        )
        expected = tuple(np.column_stack((v["hidden_h"], v["hidden_k"]))[active] for v in (a, b, d))
        identity = np.column_stack((t["origin"], t["step"]))[active]
        summary = bounds.new_summary()
        bounds.verify(models, inputs, expected, identity, summary, 1, 0)
        # Explicit replay on authentic Q01 row (even if smooth).
        row = np.flatnonzero(active)[0]
        ra = bounds.replay(model, a["y"][row], a["hidden_h"][row], a["hidden_k"][row])
        c = bounds.centre(model, ra[0])
        ea = bounds.envelope(model, ra, ra[0], c)
        assert all(q >= 0 for q in ea)
        assert summary["certified"]["A_B"] == summary["counts"]["A_B"]
        assert summary["certified"]["A_T"] == summary["counts"]["A_T"]
        bad = [z.copy() for z in expected]
        bad[0][0, 0] += 1
        refuse(
            lambda: bounds.verify(models, inputs, tuple(bad), identity, bounds.new_summary(), 1, 0),
            bounds.Ineligible,
            "a7_reference_replay",
        )
        count += len(identity)
    assert count > 0
    return count


def test_replay_crossing(bounds):
    # Independent affine oracle with complete 6->14->14 shapes: raw64
    # descriptor z_A=1+2^-26 vs actual perturbed descriptor z_B=1-2^-26.
    # Both correlated nodes differ; no mixed masks are selected/returned.
    def m(dtype, center):
        w0 = np.zeros((6, 14), dtype)
        w0[0, :2] = (1, -1)
        b0 = np.ones(14, dtype)
        b0[:2] = (-1, 1)
        w1 = np.zeros((14, 14), dtype)
        b1 = np.ones(14, dtype)
        return {
            "center": np.array([center, 0, 0, 0, 0, 0], dtype),
            "scale": np.ones(6, dtype),
            "params": (w0, b0, w1, b1, None, None),
        }

    delta = 2.0**-26
    a, b, o = m(np.float64, -delta), m(np.float64, delta), m(np.float32, 0)

    def r(model, dtype, h):
        return bounds.replay(
            model,
            np.array([1, 0, 0, 0, 0, 0], dtype),
            np.array([h, -h] + [1] * 12, dtype),
            np.ones(14, dtype),
        )

    ra, rb, ro = r(a, np.float64, delta), r(b, np.float64, -delta), r(o, np.float32, 0)
    c = bounds.centre(a, ra[0])
    ea = bounds.envelope(a, ra, ra[0], c)
    eb = bounds.envelope(b, rb, ra[0], c)
    eo = bounds.envelope(o, ro, ra[0], c)
    assert 0 < ea[0] < eb[0] < eo[0] < bounds.CAP
    for i in (0, 1):
        bounds.classify(c[i], ea[i], eb[i], Q(float(ra[2][i])), Q(float(rb[2][i])))
    bad = np.ones(14, np.float64)
    refuse(
        lambda: bounds.replay(a, np.array([1, 0, 0, 0, 0, 0], np.float64), bad, bad),
        bounds.Ineligible,
        "a7_dense_replay",
    )


def test_install(bg, bounds):
    numeric = sys.modules["c_numeric"]
    orig = bg.check_actor_epoch
    source = inspect.getsource(numeric.check_local)
    new = isolated_gate.change(source, isolated_gate.ANCHOR, isolated_gate.REPLACEMENT)
    assert new.replace(isolated_gate.REPLACEMENT, isolated_gate.ANCHOR) == source
    assert isolated_gate.install(bg, bounds.new_summary()) is orig
    try:
        gate.install_cleanup(bg)
        assert bg.store_cls.__globals__["check_actor_epoch"] is bg.check_actor_epoch
    finally:
        bg.check_actor_epoch = orig
    # Legacy reference-only comparison still fails at original tolerance.
    tr = isolated_gate.ReferenceTracker(numeric)
    gpu, a, b = np.array([1.0]), np.array([1.0]), np.array([2.0])
    tr.close(gpu, a, "raw64_local_gradient", {})
    refuse(
        lambda: tr.close(gpu, b, "represented64_local_gradient", {}),
        numeric.ReferenceND,
        "a7_reference_incompatibility",
    )
    tr.reset()
    refuse(
        lambda: tr.close(gpu, b, "raw64_local_gradient", {}),
        numeric.GateError,
        "raw64_local_gradient_tolerance",
    )
    tr.equal(gpu, a, "raw64_mask_h")
    refuse(
        lambda: tr.equal(gpu, b, "represented64_mask_h"),
        numeric.ReferenceND,
        "a7_reference_incompatibility",
    )
    refuse(lambda: tr.equal(gpu, b, "C_used_mask"), numeric.GateError, "C_used_mask")
    refuse(
        lambda: tr.close(gpu, b, "conditional_adam_C", {}),
        numeric.GateError,
        "conditional_adam_C_tolerance",
    )
    tr.reset()
    tr.close(gpu, a, "raw64_local_gradient", {})
    refuse(
        lambda: tr.close(gpu, b, "raw64_combined", {}),
        numeric.ReferenceND,
        "a7_reference_incompatibility",
    )
    ref = {
        "params": (np.array([1.0]),),
        "moments": (np.array([2.0]),),
        "variances": (np.array([3.0]),),
    }
    good = np.array([1.0, 2.0, 3.0])
    tr.register_adam(ref, good)
    refuse(
        lambda: tr.close(good, good + 1, "raw64_adam", {}),
        numeric.ReferenceND,
        "a7_reference_incompatibility",
    )
    tr.register_adam(ref, good + 2)
    refuse(
        lambda: tr.close(good + 2, good + 1, "raw64_adam", {}),
        numeric.GateError,
        "raw64_adam_tolerance",
    )
    # Diagnostic cannot serialize numeric exception data or unlisted labels.
    labels = {"raw64_adam_tolerance", "a7_reference_incompatibility", "raw64_adam"}
    assert isolated_gate.bounded_exception(
        numeric.GateError("raw64_adam_tolerance", {"private": "never"}), labels
    ) == {"exception": "GateError", "label": "raw64_adam_tolerance"}
    assert isolated_gate.bounded_exception(
        numeric.ReferenceND("a7_reference_incompatibility", "raw64_adam"), labels
    ) == {
        "exception": "ReferenceND",
        "label": "a7_reference_incompatibility",
        "comparison": "raw64_adam",
    }
    assert (
        isolated_gate.bounded_exception(numeric.GateError("secret/path", {"private": "x"}), labels)[
            "label"
        ]
        == "other"
    )
    refuse(
        lambda: isolated_receipt.validate({}, {}, lambda _: None),
        ValueError,
        "a7_receipt",
    )


if __name__ == "__main__":
    root = Path.cwd().resolve()
    bg = gate.load(root)
    import envelope

    test_scalar(envelope)
    test_replay_crossing(envelope)
    rows = test_real_numeric(bg, root, envelope)
    test_install(bg, envelope)
    print(
        f"A7 offline exact bound, adversaries and authentic Q01 oracle: {rows} active rows; no native evidence"
    )
