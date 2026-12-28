"""Offline prereg/fixture, source/pins, observer expectations and adversaries."""

from __future__ import annotations
import ast
import copy
from pathlib import Path
import tempfile
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pytest  # noqa: E402
from fixtures import build, frozen_summary, canonical, wire, sha  # noqa: E402
from numeric import stock, compare, GateError, RAW  # noqa: E402
from check_receipt import pins, expected_native, verify_native, expected_faults  # noqa: E402
from source_gate import verify  # noqa: E402
from labels import LABELS, safe  # noqa: E402
from browser_gate import pack  # noqa: E402

HERE = Path(__file__).resolve().parent


@pytest.fixture(scope="module")
def cells():
    return build()


def test_exact_fixture_and_coverage(cells):
    p = pins()
    assert sha(canonical(wire(cells))) == p["fixture"]
    rows = [frozen_summary(c) for c in cells]
    assert rows == p["roster"]
    by = {r["name"]: r for r in rows}
    assert len(rows) == 15 and by["max1024"]["visits"] == 1024
    assert by["tail62"]["rows"] == 62 and by["tail63"]["rows"] == 63
    assert by["empty_C"]["visits"] == by["empty_RBC"]["visits"] == 0
    assert {q >> 8 for q in by["mixed"]["codes"]} == {1, 2, 3}
    assert by["zero_moments"]["visits"] == 1 and by["zero_moments"]["codes"] == [769]
    assert by["asymmetric_RBC"]["visits"] == by["asymmetric_flip_RBC"]["visits"] == 75
    import numpy as np

    a, b = cells[7:9]
    assert np.array_equal(a["scores"], 1.0 - b["scores"]) and not np.array_equal(
        a["scores"], b["scores"]
    )
    assert (
        np.array_equal(a["net"], b["net"])
        and np.array_equal(a["order"], b["order"])
        and np.array_equal(a["x"], b["x"])
    )


def test_stock_and_both_fd_channels(cells):
    result = [stock(c) for c in cells]
    a = result[7]
    assert a["nonhinge"] and a["rb_terms"] and a["fd_components"] == 2 and a["fd_max_error"] <= 1e-8


def test_sources_and_bundles(cells):
    s = verify(environment=False)
    assert s["paths"] >= 273 and s["history"][1:] == [8, 10, 11, 7]
    with tempfile.TemporaryDirectory() as d:
        b, w = pack(Path(d), cells)
    assert b == pins()["bundles"] and w == pins()["shaders"]
    assert all(len(q) == 9 for q in w.values())


def test_exact_observer_rejects_mutation(cells):
    for c in cells:
        n = expected_native(c)
        assert (
            n["dispatches"] == 84
            and n["maps"] == 1
            and n["map_bytes"] == RAW
            and n["modelled"] < 96 * 1024**2
        )
        row = dict(native=n, faults=expected_faults(c["name"]))
        verify_native(c, row)
        for k in ("writes", "maps", "dispatches", "destroyed", "map_bytes", "submits"):
            bad = copy.deepcopy(row)
            bad["native"][k] += 1
            with pytest.raises(GateError, match="native_exact"):
                verify_native(c, bad)


def test_readback_is_not_inferred_from_observer_counts(cells):
    with pytest.raises(GateError, match="readback_hash"):
        compare(cells[0], dict(name="empty_C", raw="", raw_sha256="0" * 64))


def test_diagnostic_vocabulary_closed():
    for name in ("numeric.py", "check_receipt.py", "browser_gate.py", "source_gate.py"):
        for n in ast.walk(ast.parse((HERE / name).read_text())):
            if (
                isinstance(n, ast.Call)
                and isinstance(n.func, ast.Name)
                and n.func.id in ("need", "equal", "close")
            ):
                idx = 1 if n.func.id == "need" else 2
                if len(n.args) <= idx:
                    continue
                v = n.args[idx]
                if isinstance(v, ast.Constant) and isinstance(v.value, str):
                    assert v.value in LABELS
                else:
                    assert ast.unparse(v) in (
                        "label",
                        "'rollout_' + lab",
                        "safe(w.get('label') if isinstance(w, dict) else None)",
                    )
    for n in ("states", "successor", "commands", "domain_margin", "target_margin", "kink"):
        assert safe("rollout_" + n) == "rollout_" + n
    assert safe("user private string") == "unknown" and safe(None) == "unknown"


def test_manual_empty_witness_and_negative(cells):
    # Hand-built structural comparator test, not a GPU receipt.
    import base64
    import numpy as np

    c = cells[0]
    w = np.zeros(RAW // 4, "<u4")
    w[21504] = 256
    pr = w[21504 + 68 : 21504 + 68 + 56]
    pr[0] = 1
    pr[4] = 256
    pr[38] = 3
    net_at = 21504 + 68 + 56 + 4 * 338
    w[net_at : net_at + 3 * 338] = c["net"].view("<u4")

    def enc(a):
        raw = a.tobytes()
        return dict(name=c["name"], raw=base64.b64encode(raw).decode(), raw_sha256=sha(raw))

    assert compare(c, enc(w))["reason"] == "empty"
    for idx, val, tag in (
        (21504, 0, "rollout_control"),
        (21504 + 68 + 4, 0, "empty_refusal"),
        (net_at + 338, 1, "network_immutable"),
    ):
        b = w.copy()
        b[idx] = val
        with pytest.raises(GateError, match=tag):
            compare(c, enc(b))


def test_manual_positive_witness_masks_and_adversaries(cells):
    """CPU-oracle constructed packet exercises decoding only, never native evidence."""
    import base64
    import numpy as np
    from fixtures import refs, flat, discrete
    from control_lab.optimization.optimal_control.webgpu_rva_c_reference import c_detached_term
    from control_lab.optimization.optimal_control.webgpu_rvi_selective_precision import (
        masked_evaluate,
    )

    c = cells[7]
    _, m, p, v = refs(c)[2]
    N = len(v["states"])
    n = len(c["x"])
    w = np.zeros(RAW // 4, "<u4")
    f = w.view("<f4")
    slots = w[:21504].reshape(64, 16, 21)
    ctl = w[21504:21572]
    pr = w[21572:21628]
    pf = pr.view("<f4")
    red = f[21628 : 21628 + 4 * 338]
    net_at = 21628 + 4 * 338
    at = net_at + 3 * 338
    audit = w[at : at + 1661728 // 4]
    ctl[:n] = discrete(v, n)
    ctl[64] = ctl[67] = N
    ctl[65] = 16
    pr[0] = n
    pr[38] = 4
    pr[44:48] = N
    pr[52:56] = [sum((ctl[:n] >> 8) == s) for s in range(1, 5)]
    w[net_at:at] = c["net"].view("<u4")
    term = c_detached_term(m, v["states"], p)
    hold = term["hold"]
    active = hold["valid"] & ~hold["terminal"]
    meta = masked_evaluate(m, v["states"][active], term["commands"][active])
    red[3 * 338 :] = flat(term["grads"])
    pf[41] = pf[43] = np.linalg.norm(red[3 * 338 :].astype("<f8"))

    def actor_masks(a):
        return int(np.sum((a > 0) * (1 << np.arange(14))))

    loss = np.float32(0)
    jmeta = 0
    nk = 0
    mm = np.float32(1e30)
    for i, (j, t) in enumerate(zip(v["origin"], v["step"], strict=True)):
        slot = slots[j, t]
        sf = slot.view("<f4")
        sf[:6] = v["states"][i]
        sf[6:12] = v["successor"][i]
        sf[12:14] = v["commands"][i]
        code = ctl[j]
        stop = int(code >> 8) if t + 1 == (code & 255) else 0
        slot[14:18] = [j, t, stop, 0 if stop == 2 else 3 if stop == 3 else 1]
        sf[18:21] = [v["domain_margin"][i], v["target_margin"][i], v["kink"][i]]
        a = audit[64 * 168 + i * 189 : 64 * 168 + (i + 1) * 189]
        a[:21] = slot
        a = a[21:]
        af = a.view("<f4")
        a[0] = i
        af[1:3] = term["y"][i]
        af[3:5] = term["raw"][i]
        a[5:7] = [actor_masks(term["h"][i]), actor_masks(term["z"][i])]
        af[7] = v["kink"][i]
        a[8] = sum(abs(np.r_[term["h"][i], term["z"][i]]) <= np.float32(1e-4))
        nk += int(a[8])
        mm = min(mm, af[7])
        af[9] = hold["value"][i]
        af[14:28] = term["h"][i]
        af[28:42] = term["z"][i]
        q = af[42:66]
        q[0:4] = [hold["value"][i], hold["valid"][i], hold["terminal"][i], hold["finite"][i]]
        q[4:10] = hold["y"][i]
        q[10:18] = np.r_[hold["dx"][i], hold["du"][i]]
        q[18:21] = [hold["dm"][i], hold["tm"][i], hold["kink"][i]]
        q[21:23] = term["commands"][i]
        if not hold["valid"][i]:
            q[4:10] = v["states"][i]
            pr[48] += 1
        elif hold["terminal"][i]:
            af[66] = 1
            pr[49] += 1
        else:
            g = af[66:166]
            h = meta["hidden_h"][jmeta]
            k = meta["hidden_k"][jmeta]
            jmeta += 1
            g[0] = 2
            g[1] = q[20] = min(np.min(abs(h)), np.min(abs(k)))
            g[2] = q[0]
            g[3:5] = q[21:23]
            g[5:7] = g[7:9] = q[16:18]
            g[9:13] = [actor_masks(h), actor_masks(k), actor_masks(h), actor_masks(k)]
            g[13:41] = np.r_[h, k]
        loss = np.float32(loss + q[0])
    ctl[66] = loss.view("<u4")
    pf[40] = pf[42] = loss / np.float32(N)
    pf[10] = mm
    pr[11] = nk

    def enc(a):
        raw = a.tobytes()
        return dict(name=c["name"], raw=base64.b64encode(raw).decode(), raw_sha256=sha(raw))

    assert compare(c, enc(w))["visits"] == N
    mask_word = at + 64 * 168 + 21 + 5
    for index, value, tag in ((mask_word, 1, "actor_mask_h"), (21504 + 66, 1, "ordered_loss_sum")):
        b = w.copy()
        b[index] = value
        with pytest.raises(GateError, match=tag):
            compare(c, enc(b))
