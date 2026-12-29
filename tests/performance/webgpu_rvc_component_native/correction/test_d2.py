"""Offline independent source, numerical witness and receipt adversaries."""

from __future__ import annotations

import copy
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(1, str(HERE.parent))
from source_gate_d2 import verify, reverse, ROOT, ROLL, TERM, git_bytes, D1  # noqa: E402
from derive import derive, NEW, OLD  # noqa: E402
from browser import pack  # noqa: E402
from check import fixture, pins, check, SCOPE, stock  # noqa: E402
from check_receipt import roster, expected_native, BROWSER, pins as a1_pins  # noqa: E402
from fixtures import refs, discrete  # noqa: E402


def test_exact_source_and_one_cell_worker():
    s = verify(environment=False)
    assert s["history"] == [18, 8, 10, 11, 7]
    for name in (ROLL, TERM):
        raw = (ROOT / name).read_bytes()
        assert reverse(name, raw) == git_bytes("show", D1 + ":" + name)
        assert reverse(name, raw + b"\n") != git_bytes("show", D1 + ":" + name)
        with pytest.raises(ValueError, match="reverse_seam"):
            reverse(name, raw.replace(b"ACTOR_C_TANH_WGSL", b"wrong"))
    raw = (HERE.parent / "worker.mjs").read_bytes()
    derived = derive(raw)
    assert derived.count(NEW) == 1 and derived.replace(NEW, OLD) == raw
    with pytest.raises(ValueError, match="parent_worker_pin"):
        derive(raw + b" ")
    with tempfile.TemporaryDirectory() as t:
        p = Path(t)
        assert pack(p, roster()) == pins()
        subprocess.run(["node", "--check", str(p / "worker.mjs")], check=True)
    current, old = pins()["shaders"], a1_pins()["shaders"]
    assert len(current) == len(old) == 15
    for name in current:
        assert set(current[name]) == set(old[name])
        assert {k for k in current[name] if current[name][k] != old[name][k]} == {
            "actor_c_rollout",
            "actor_c_forward",
        }


def test_independent_stationary_reference_and_cutoff():
    c = fixture()
    for label, _, _, v in refs(c):
        assert label in ("raw64", "represented64", "ordered32")
        np.testing.assert_array_equal(discrete(v, 1), [1040])
        np.testing.assert_array_equal(v["states"], np.tile([0.5, 0.5, 0.5, 0, 0, 0], (16, 1)))
        np.testing.assert_array_equal(v["successor"], v["states"])
        np.testing.assert_array_equal(v["commands"], np.tile([-1.0, 0.0], (16, 1)))
        np.testing.assert_array_equal(v["kink"], np.zeros(16))
    assert 2 / (np.exp(20) + 1) < 2**-25
    q = np.float32(10.0)
    points = np.array(
        [
            0.0,
            -0.0,
            9.0,
            np.nextafter(q, np.float32(0.0)),
            q,
            np.nextafter(q, np.float32(11.0)),
            100.0,
            np.finfo(np.float32).max,
        ],
        dtype="<f4",
    )
    both = np.r_[points, -points]
    y_ref = np.tanh(both.astype("<f8")).astype("<f4")
    branch = y_ref.copy()
    saturated = abs(both) >= 10
    branch[saturated] = np.sign(both[saturated])
    np.testing.assert_array_equal(branch.view("<u4"), y_ref.view("<u4"))
    assert np.all((np.float32(1.0) - branch[saturated] ** 2) == 0)


def example_receipt():
    # A bounded synthetic schema exemplar, explicitly not proof of native work.
    c = fixture()
    native = expected_native(c)
    native["shader_hashes"] = pins()["shaders"][c["name"]]
    source = {"dummy": True}
    return {
        "schema": "rvc-component-d2/1",
        "source": source,
        "stage": "correction_complete",
        "success": True,
        "scope": SCOPE,
        "hardware": False,
        "training": False,
        "qualified": False,
        "browser": BROWSER,
        "fixture": a1_pins()["fixture"],
        "bundles": pins()["bundles"],
        "record": {
            "name": c["name"],
            "summary": {
                "name": c["name"],
                "visits": 16,
                "errors": {"raw64": 0.0, "represented64": 0.0, "ordered32": 0.0},
                "reason": None,
                "guard": 16,
                "ds_error": 0.0,
                "gradient_error": 0.0,
            },
            "native": native,
            "faults": {},
            "readback_sha256": "0" * 64,
            "stock": stock(c),
            "saturation": dict(commands=16, reevaluations=16, ctl0=1040, sticky=0),
        },
    }


def test_receipt_refuses_wrong_cell_raw_counts_and_tolerance():
    r = example_receipt()
    assert check(r, r["source"])
    for keys, val in [
        (("record", "raw"), [0, 1]),
        (("record", "name"), "guard_h_-1"),
        (("record", "summary", "visits"), 0),
        (("record", "summary", "guard"), 15),
        (("record", "summary", "ds_error"), 1.00001e-9),
        (("record", "summary", "gradient_error"), 0.000200001),
        (("record", "summary", "errors", "raw64"), float("nan")),
        (("record", "saturation", "reevaluations"), 15),
        (("record", "saturation", "sticky"), True),
        (("record", "native", "dispatches"), 85),
        (
            ("record", "native", "shader_hashes", "actor_c_forward"),
            a1_pins()["shaders"]["guard_h_+1"]["actor_c_forward"],
        ),
        (("record", "native", "device_destroy"), 0),
        (("scope",), "accepted"),
        (("qualified",), True),
    ]:
        q = copy.deepcopy(r)
        parent = q
        for k in keys[:-1]:
            parent = parent[k]
        parent[keys[-1]] = val
        with pytest.raises(ValueError):
            check(q, r["source"])
