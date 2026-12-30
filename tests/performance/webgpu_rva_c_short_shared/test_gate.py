"""Offline preregistration guards. No native/browser test in this file."""

from __future__ import annotations
import base64
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import types

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import browser_gate as bg  # noqa:E402
import check_receipt as cr  # noqa:E402
import derive_c  # noqa:E402
import source_gate as sg  # noqa:E402
from test_c_numeric import (  # noqa:E402,F401
    test_pack_and_perturbations,
    test_trajectory_order_continuity_and_refusal,
    test_lean_receipt_and_order,
)


def test_literal_cli_import_without_pythonpath(tmp_path):
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    receipt = tmp_path / "unused.json"
    env["RVC_SHORT_RECEIPT"] = str(receipt)
    result = subprocess.run(
        [sys.executable, str(sg.HERE / "browser_gate.py"), "--import-only"],
        cwd=sg.ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert result.stdout == "rvc07-shared-import-ok\n"
    assert not receipt.exists()


def test_exact_history_and_bundle_pins(tmp_path):
    v = sg.verify(environment=False)
    need = sg.need
    need(
        v["a2_component"]["paths"] == 334 and v["a2_component"]["history"] == [18, 8, 10, 11, 7],
        "historical",
    )
    pins = json.loads((sg.HERE / "BUNDLE_PINS.json").read_text())
    need(
        set(pins["cells"]) == {f"{s}-{p}-{m}" for s, p, m in (*cr.ROSTER, *cr.FAULTS)},
        "bundle_roster",
    )
    a, legacy, _ = bg.prepare_base(v, tmp_path, pins)
    for seed, profile, mode in (*cr.ROSTER, *cr.FAULTS):
        a.loss_profile = profile
        p = tmp_path / f"{seed}-{profile}-{mode}"
        p.mkdir()
        private = p / "private"
        private.mkdir()
        os.environ.update(
            RVT_STAGE="u40",
            RVT_PROFILE="q01",
            RVT_SEED=str(seed),
            RVT_RECEIPT=str(p / "critic.json"),
            RVT_PRIVATE=str(private),
        )
        gate, _ = legacy.derive_browser(v)
        site = p / "site"
        site.mkdir()
        builds, _, _ = a.create_site(gate, site, seed, mode)
        assert builds == pins["cells"][f"{seed}-{profile}-{mode}"]
        for f in ("worker.mjs", "compose_native.mjs", "r2_native.mjs"):
            subprocess.run(["node", "--check", str(site / "gate" / f)], check=True)
    assert all(len(pins["cells"][k]["r80_bundle"]) == 64 for k in pins["cells"])


def test_bounded_spool_and_order(tmp_path):
    class Minimal:
        def __init__(self):
            self.private = tmp_path
            self.count = 1534
            self.audit = True
            self.source = types.SimpleNamespace(ordinal=41)

    a = types.SimpleNamespace(
        ActorStore=Minimal,
        loss_profile="C",
        bounded=lambda x, n: base64.b64decode(x, validate=True),
    )

    # Use real bound validator, not a permissive stand-in.
    def bounded(x, n):
        raw = base64.b64decode(x, validate=True)
        sg.need(len(raw) == n, "length")
        return raw

    a.bounded = bounded
    store = bg.store_cls(a)()
    raw = bytes(bg.BLOCK)
    encoded = base64.b64encode(raw).decode()
    valid = dict(kind="actor_audit", epoch=1, block=0, ordinal=43, sha256=sg.sha(raw))
    for key, mut in (("block", 1), ("ordinal", 42), ("epoch", 2), ("sha256", "0" * 64)):
        with pytest.raises(ValueError):
            store.persist(None, {**valid, key: mut}, encoded)
    assert store.persist(None, valid, encoded)
    assert store.spooled == bg.BLOCK and store.blocks[0][0].stat().st_size == bg.BLOCK
    with pytest.raises(ValueError):
        store.persist(None, valid, encoded)
    # A valid hash alone cannot overrun the modeled disk cap.
    store.spooled = bg.SPOOL_CAP
    with pytest.raises(ValueError):
        store.persist(None, {**valid, "ordinal": 44, "block": 1}, encoded)
    assert len(list(store.spool.iterdir())) == 1


def mock_epoch(audit):
    """Checker schema fixture only, not a measured/native receipt."""
    n = 1534
    h = "a" * 64
    words = dict(
        epoch=1,
        updates=1,
        skipped=23,
        clock=1,
        pack_sha256=h,
        network_sha256=h,
        checkpoint_digest=h,
        loss=0.5,
        terms={"R": 0.0, "B": 0.0, "C": 0.5},
        visits=16 * n,
        visit_min=992,
        visit_max=1024,
        stops=[0, 0, 0, n],
        science=None,
        native=dict(
            dispatches=2173 if audit else 2113,
            phase0Dispatches=0,
            phase1Dispatches=384,
            copies=13 if audit else 1,
            maps=13 if audit else 1,
            submits=13 if audit else 1,
            uploaded=4 * n + 416,
            downloaded=9688 + (12 * bg.BLOCK if audit else 0),
            pack_sha=h,
            audit_hashes=[h] * 12 if audit else None,
        ),
    )
    if audit:
        words["science"] = dict(
            metrics={
                k: dict(max_abs=0.0, rel95=0.0)
                for k in (
                    "raw64_visit",
                    "represented64_visit",
                    "ordered32_visit",
                    "actual_adam_replay",
                )
            },
            audit_sha256=h,
            audit_hashes=[h] * 12,
            batches=24,
            guards=0,
            rb_guards=0,
            nonzero_c=1,
            verified_updates=1,
            near_kinks=0,
            minimum_margin=1.0,
            rb_counts=[0] * 9,
            visits=16 * n,
            visit_counts=[1024] * 23 + [992],
            stops=[0, 0, 0, n],
        )
    return words


@pytest.mark.parametrize("audit", [False, True])
def test_receipt_epoch_adversaries(audit):
    e = mock_epoch(audit)
    assert cr.check_epoch(e, 1534, "C", audit, 1, 0) == 1
    for path, value in [
        (("native", "dispatches"), 1),
        (("native", "phase0Dispatches"), 1),
        (("native", "phase1Dispatches"), 383),
        (("clock",), 0),
        (("visits",), 0),
        (("terms", "R"), 0.1),
        (("native", "audit_hashes"), ["bad"]),
    ]:
        x = copy.deepcopy(e)
        y = x
        for k in path[:-1]:
            y = y[k]
        y[path[-1]] = value
        with pytest.raises(ValueError):
            cr.check_epoch(x, 1534, "C", audit, 1, 0)
    if audit:
        for key, val in (
            ("visit_counts", [1] * 24),
            ("verified_updates", 0),
            ("audit_hashes", ["b" * 64] * 12),
            ("metrics", {}),
        ):
            x = copy.deepcopy(e)
            x["science"][key] = val
            with pytest.raises(ValueError):
                cr.check_epoch(x, 1534, "C", audit, 1, 0)


def test_generated_js_shape():
    worker = derive_c.worker_body()
    native = derive_c.compose_native()
    assert "trainPrivateRVAC as diagnosedRB" in worker
    assert "actor_audit" in worker and "actor_c_finish" in native and "actor_c_combine" in native
    assert "1661728" in worker and "createCObserver" in native
    for s in (worker, native):
        subprocess.run(["node", "--input-type=module", "--check"], input=s, text=True, check=True)


def test_native_observer_mock(tmp_path):
    # Synthetic event stream only. Actual WebGPU equivalence is RVC07 pending.
    (tmp_path / "r2_native.mjs").write_text(derive_c.r2_native())
    f = tmp_path / "observer-test.mjs"
    f.write_text(derive_c.compose_native() + "\n" + (sg.HERE / "test_observer.mjs").read_text())
    subprocess.run(["node", "--test", str(f)], check=True)


def test_pair_and_roster_refusals():
    e = mock_epoch(False)
    x = dict(
        seed=0,
        profile="C",
        mode="lean",
        teacher_sha256="a" * 64,
        witness_sha256="b" * 64,
        network_sha256="c" * 64,
        clock=1,
        epochs=[e],
    )
    y = {**x, "mode": "audit"}
    cr.pair(x, y)
    for key, val in (
        ("seed", 9),
        ("clock", 2),
        ("teacher_sha256", "d" * 64),
        ("network_sha256", "d" * 64),
    ):
        with pytest.raises(ValueError):
            cr.pair(x, {**y, key: val})
    v = dict(
        source={"commit": "a" * 40},
        paths=356,
        a2_component={"history": [18, 8, 10, 11, 7]},
        historical_short={"commit": "b" * 40},
        finite_component={"run": 1},
    )
    r = dict(
        schema="rvc-short-shared/1",
        success=True,
        stage="complete",
        hardware=False,
        qualified=False,
        full_r80=False,
        source=v["source"],
        paths=v["paths"],
        component=v["a2_component"],
        historical_short=v["historical_short"],
        finite_component=v["finite_component"],
        results=[],
        faults=[],
    )
    with pytest.raises(ValueError):
        cr.validate(r, v)
    r["success"] = False
    with pytest.raises(ValueError):
        cr.validate(r, v)


def test_rbc_phase_counts():
    e = mock_epoch(False)
    e["native"]["dispatches"] = 2233
    e["native"]["phase0Dispatches"] = 24
    assert cr.check_epoch(e, 1534, "RBC", False, 1, 0) == 1
    e["native"]["phase0Dispatches"] = 0
    with pytest.raises(ValueError, match="epoch_native"):
        cr.check_epoch(e, 1534, "RBC", False, 1, 0)
