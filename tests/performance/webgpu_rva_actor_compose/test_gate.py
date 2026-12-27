"""F9 offline fixture/observer tests. No native output or release qualification."""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from source_gate import HERE, ROOT, RVA, BASE, blob, sha, reverse_exact, verify  # noqa: E402
from compose_numeric import compact_reference, compact_validate, initial, replay, r2  # noqa: E402


def sample():
    rng = np.random.default_rng(4)
    x = rng.uniform(-0.9, 0.9, (1536, 6)).astype("<f8")
    rows = np.zeros((1536, 24), dtype="<f4")
    rows[:, 0] = 0.4
    rows[:, 1] = 1
    rows[[7, 99], 0] = 1
    rows[[7, 99], 1] = 0
    rows[:, 21:23] = rng.uniform(-1, 1, (1536, 2)).astype("<f4")
    p = np.linspace(-0.1, 0.1, 323, dtype="<f4")
    m = p * 0.1
    v = p * p
    return compact_reference(x, rows, [p], [m], [v])


def test_exact_reverse_sidecar():
    value = json.loads((HERE / "SEAM_DELTA.json").read_text())
    assert set(value["files"]) == set(BASE)
    for path, e in value["files"].items():
        b = (ROOT / path).read_bytes()
        assert reverse_exact(b, e, BASE[path])
        bad = bytearray(b)
        bad[0] ^= 1
        with pytest.raises(ValueError):
            reverse_exact(bytes(bad), e, BASE[path])


def test_reverse_zero_length_exact():
    old = b"aXXbc"
    new = b"abc"
    entry = dict(
        old_sha256=sha(old),
        old_blob=blob(old),
        new_sha256=sha(new),
        new_blob=blob(new),
        blocks=[dict(offset=1, new="", old=base64.b64encode(b"XX").decode())],
    )
    assert reverse_exact(new, entry, (sha(old), blob(old))) == old
    entry["blocks"][0]["offset"] = 2
    with pytest.raises(ValueError):
        reverse_exact(new, entry, (sha(old), blob(old)))


@pytest.mark.parametrize("off", [0, 55224, 61360, 65236, 66528])
def test_witness_tamper(off):
    r = sample()
    b = r["witness"]
    good = compact_validate(r, b, b)
    assert good["rows"] == 1534 and good["witness_sha256"] == sha(b)
    bad = bytearray(b)
    bad[off] ^= 1
    with pytest.raises(r2.GateError):
        compact_validate(r, bytes(bad), b)
    with pytest.raises(r2.GateError):
        compact_validate(r, b, bytes(bad))


def test_actor_lean_structural_replay():
    r = sample()
    _, net, orders = initial()
    packets = []
    for i in range(2):
        p = np.zeros(5472 // 4, dtype="<u4")
        p[: 3 * 338] = np.frombuffer(net, "<u4")
        p[4 * 338 : 4 * 338 + 8] = [1534, 1534, 24 * (i + 1), 24 * i, 0, 24, 24, 0]
        packets.append((orders[i].tobytes(), p.tobytes(), None))
    q = replay(r, packets, False)
    assert [v["clock"] for v in q] == [24, 48] and all(v["science"] is None for v in q)
    with pytest.raises(r2.GateError):
        replay(r, [(packets[1][0], packets[0][1], None), packets[1]], False)


def test_synthetic_native_observer(tmp_path):
    _, init, orders = initial()
    for name in ("compose_native.mjs", "test_native.mjs", "COMPOSE_LAYOUT.json"):
        shutil.copyfile(HERE / name, tmp_path / name)
    shutil.copyfile(ROOT / RVA / "native.mjs", tmp_path / "r2_native.mjs")

    def b(x):
        return base64.b64encode(x).decode("ascii")

    fx = json.dumps({"initial": b(init), "orders": [b(x.tobytes()) for x in orders]})
    r = subprocess.run(
        ["node", str(tmp_path / "test_native.mjs")],
        input=fx,
        text=True,
        capture_output=True,
        check=True,
    )
    assert "positive2/2 tamper10/10" in r.stdout


def test_exact_current_and_historical_manifest():
    # CI runs at actual pinned source; local synthetic unit tests may not
    # have dispatch variables but still validate all current bytes.
    env = all(
        k in os.environ
        for k in ("CANDIDATE_SHA", "CANDIDATE_TREE", "RVA_COMPOSE_SOURCE_MANIFEST")
    )
    v = verify(environment=env)
    assert len(v["reverse"]) == 4 and v["paths"] >= 100


def test_legacy_and_compose_exact_derivative_anchors(monkeypatch):
    monkeypatch.setenv("RVA_COMPOSE_RECEIPT", "/tmp/not-used")
    monkeypatch.setenv("RVA_LEGACY_RECEIPT", "/tmp/not-used")
    monkeypatch.setenv("RVT_RECEIPT", "/tmp/not-used")
    monkeypatch.setenv("RVT_PRIVATE", "/tmp/not-used")
    monkeypatch.setenv("RVT_STAGE", "u40")
    monkeypatch.setenv("RVT_PROFILE", "q01")
    monkeypatch.setenv("RVT_SEED", "0")
    sys.path.insert(0, str(HERE))
    import browser_gate as c
    from legacy_regression import derive_browser, derive_ph

    v = {"reverse": {}, "bundle": "a" * 64}
    g, h = derive_browser(v)
    assert len(h) == 64 and g.U == 40
    assert len(derive_ph(v)[1]) == 64
    assert len(c.derivative_validation(g)[1]) == 64
    assert len(c.derivative_quality()[1]) == 64
