"""Offline regression for cleanup/roster, no training or browser."""

from __future__ import annotations

import json
import hashlib
import os
from pathlib import Path
import tempfile
import types

import numpy as np
from unittest.mock import patch

import gate
import diagnose


def assert_raises(fn, expected, label=None):
    try:
        fn()
    except expected as exc:
        if label is not None:
            assert exc.args == (label,), exc.args
    else:
        raise AssertionError("expected refusal")


def roster_regression(bg, root):
    # Real store_cls and real derived historical quality guard. The dummy
    # parent permits reproducing a directory lifecycle without any GPU/ML.
    class ActorStore:
        def __init__(self, private, audit):
            self.private = private
            self.audit = audit
            self.pre = b"witness"
            self.rng = np.random.default_rng(0)
            self.count = 2
            self.problem = None
            self.prior = None
            self.clock = 0

        def final_reference(self):
            return {"witness": self.pre}

    original = bg.store_cls

    def fake_check(problem, ref, idx, prior, pack, paths, *, profile, epoch, prior_clock):
        assert ref == {"witness": b"witness"} and profile == "C"
        assert epoch == prior_clock // 24 + 1
        assert paths is None or len(paths) == 12
        return {"clock": prior_clock + 24, "pack_sha256": hashlib.sha256(pack).hexdigest()}

    # Only numerical report generation mocked; real spool and roster logic.
    original_check = bg.check_actor_epoch
    bg.check_actor_epoch = fake_check
    gate.install_cleanup(bg)
    corrected = bg.store_cls
    assert corrected is not original
    assert gate.corrected_source(gate.ANCHOR) == gate.REPLACEMENT
    assert_raises(lambda: gate.corrected_source(""), ValueError, "cleanup_anchor")
    assert_raises(lambda: gate.corrected_source(gate.ANCHOR * 2), ValueError, "cleanup_anchor")
    a = types.SimpleNamespace(ActorStore=ActorStore, loss_profile="C")
    with tempfile.TemporaryDirectory() as tmp:
        a_base = bg.load_base(Path(tmp))
        quality, _ = a_base.derived_quality(0, {})
        # Actual original roster predicate, stop deliberately at subsequent
        # identity guard before any numeric computation.
        scope = quality.main.__globals__
        for audit in (False, True):
            for mode in ("historical", "corrected", "foreign", "notempty", "symlink"):
                with tempfile.TemporaryDirectory() as case:
                    folder = Path(case)
                    private = folder / "private"
                    private.mkdir(mode=0o700)
                    for i in range(41):
                        for ext in ("bin", "json"):
                            f = private / f"boundary-{i:02}.{ext}"
                            f.touch(mode=0o600)
                    receipt = folder / "receipt.json"
                    receipt.write_text("{}")
                    store = (original if mode == "historical" else corrected)(a)(private, audit)
                    rng = np.random.default_rng(0)
                    pack = b"fake offline pack"
                    h = hashlib.sha256(pack).hexdigest()
                    for epoch in (1, 2):
                        blocks = []
                        if audit:
                            for b in range(12):
                                f = store.spool / f"epoch{epoch}-block{b:02}.bin"
                                with f.open("xb") as fd:
                                    fd.truncate(bg.BLOCK)
                                f.chmod(0o600)
                                blocks.append((f, hashlib.sha256(f.read_bytes()).hexdigest()))
                                store.spooled += bg.BLOCK
                        idx = rng.permutation(store.count).astype("<u4")
                        store.packets.append(
                            (
                                {
                                    "epoch": epoch,
                                    "clock": 24 * epoch,
                                    "proof": {"pack_sha": h},
                                    "checkpoint_digest": "mock",
                                },
                                idx.tobytes(),
                                pack,
                                blocks,
                            )
                        )
                    if mode == "symlink":
                        # For a symlink fixture deliberately model an empty
                        # audit session, then ensure the target is not removed.
                        for _, _, _, blocks in store.packets:
                            for f, _ in blocks:
                                f.unlink()
                        store.packets.clear()
                        store.spooled = 0
                    if mode == "notempty":
                        (store.spool / "unexpected.bin").touch()
                        assert_raises(store.verify_epochs, ValueError, "spool_cleanup")
                        assert (store.spool / "unexpected.bin").is_file()
                        continue
                    if mode == "symlink":
                        store.spool.rmdir()
                        target = folder / "outside"
                        target.mkdir()
                        store.spool.symlink_to(target, target_is_directory=True)
                        assert_raises(store.verify_epochs, OSError)
                        assert target.is_dir() and store.spool.is_symlink()
                        continue
                    assert store.verify_epochs() == {"witness": b"witness"}
                    assert store.clock == 48 and len(store.epochs) == 2
                    assert store.spool.exists() is (mode == "historical")
                    if mode == "foreign":
                        (private / "unexpected").touch()
                    with (
                        patch.dict(
                            os.environ,
                            {
                                "RVT_RECEIPT": str(receipt),
                                "RVT_PRIVATE": str(private),
                                "RVT_STAGE": "u40",
                                "RVT_PROFILE": "q01",
                                "RVT_SEED": "0",
                            },
                        ),
                        patch.dict(scope, {"problem_for": lambda *_: (None, 40)}),
                    ):
                        expected = (
                            "browser witness identity" if mode == "corrected" else "private roster"
                        )
                        assert_raises(quality.main, Exception, expected)
    bg.store_cls = original
    bg.check_actor_epoch = original_check


def observer_regression(bg, root):
    # Exercise top-level wrapper and exact roster without native calls,
    # including last completed profile and terminal checker failure.
    rb = bg.derive_c.ancestor()
    for fail in (True, False):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "observer.json"
            labels = {"terminal_checker", "cleanup_roster"}
            obs = gate.FullObserver(path, "a" * 40, labels)

            def lane():
                return 123

            assert_raises(
                lambda: obs.observe(lane, (), {}, bg.HERE, rb, gate.PROFILES[1]),
                ValueError,
                "cleanup_roster",
            )
            for ordinal, profile in enumerate(gate.PROFILES, 1):
                assert obs.observe(lane, (), {}, bg.HERE, rb, profile) == 123
                out = json.loads(path.read_text())
                assert out["profile"] == "%d-%s-%s" % profile
                assert out["returned_lanes"] == ordinal
                assert out["phase"] == "independent_checker"
            obs.rep.data.update(
                first_lane_exception={"exception": "ValueError", "label": "cleanup_roster"}
            )
            if fail:
                obs.terminal(RuntimeError("terminal_checker"))
            else:
                obs.terminal()
            result = json.loads(path.read_text())
            assert result["accepted"] is result["qualified"] is result["hardware"] is False
            if fail:
                assert result["label"] == "terminal_checker"
                assert result["first_lane_exception"]["label"] == "cleanup_roster"
            else:
                assert result["success"] is True
                assert result["returned_lanes"] == 11
                assert result["phase"] == "complete"
    # The original gate owns roster, comparisons and failure handling.
    assert list(bg.ROSTER) + list(bg.FAULTS) == gate.PROFILES
    assert len(diagnose.ANCHORS) == 16


def full_runner_regression(bg):
    # Actual historical bg.main (roster, branch, loop, pair placement,
    # failure receipt), with isolated dummy lanes and checker spies.
    rb = bg.derive_c.ancestor()
    original_main = bg.main
    original_store = bg.store_cls
    for fail in (False, True):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = folder / "observation.json"
            receipt = folder / "receipt.json"
            labels = {"terminal_checker", "cleanup_roster"}
            obs = gate.FullObserver(path, "a" * 40, labels)
            visits = []
            checked = []
            pairs = []
            validated = []

            def prepare(*_):
                a = types.SimpleNamespace(loss_profile=None)
                markers = "\n".join("    # " + marker for marker in diagnose.ANCHORS)
                src = (
                    "def run_lane(v, legacy, old, p, seed, mode):\n"
                    + markers
                    + "\n    visits.append((seed, a.loss_profile, mode))"
                    + "\n    return dict(seed=seed, profile=a.loss_profile, mode=mode)\n"
                )
                scope = {"a": a, "visits": visits}
                exec(bg.compile(src, "synthetic_lane.py", "exec"), scope)
                a.run_lane = scope["run_lane"]
                return a, None, None

            def check_lane(lane):
                checked.append(lane)
                if fail and len(checked) == 2:
                    raise ValueError("terminal_checker")

            def pair(lean, audit):
                assert lean["mode"] == "lean" and audit["mode"] == "audit"
                assert lean["seed"] == audit["seed"] and lean["profile"] == audit["profile"]
                pairs.append((lean, audit))

            def validate(state, v):
                assert state["stage"] == "complete" and state["success"] is True
                assert len(state["results"]) == 8 and len(state["faults"]) == 3
                validated.append(state)
                return "accepted"

            v = dict(
                source=diagnose.SOURCE,
                paths=397,
                a2_component={},
                historical_short={},
                finite_component={},
            )
            with (
                patch.object(bg, "prepare_base", prepare),
                patch.object(bg, "verify", lambda: v),
                patch.object(bg, "check_lane", check_lane),
                patch.object(bg, "pair", pair),
                patch.object(bg, "validate", validate),
                patch.dict(os.environ, {"RVC_SHORT_RECEIPT": str(receipt)}),
            ):
                if fail:
                    try:
                        gate.run(bg, Path.cwd(), obs, rb)
                    except ValueError as exc:
                        assert exc.args == ("terminal_checker",)
                        obs.terminal(exc)
                    else:
                        raise AssertionError("terminal checker failure swallowed")
                else:
                    gate.run(bg, Path.cwd(), obs, rb)
                    obs.terminal()
                assert bg.prepare_base is prepare
                assert bg.store_cls is original_store
                assert bg.main is original_main
            state = json.loads(receipt.read_text())
            observation = json.loads(path.read_text())
            assert state["success"] is (not fail)
            assert observation["success"] is (not fail)
            if fail:
                assert visits == gate.PROFILES[:2] and len(checked) == 2
                assert not pairs and not validated
                assert observation["label"] == "terminal_checker"
                assert observation["returned_lanes"] == 2
            else:
                assert visits == gate.PROFILES and len(checked) == 8
                assert len(pairs) == 4 and len(validated) == 1
                assert observation["returned_lanes"] == 11


def main():
    root = Path.cwd().resolve()
    bg = gate.load(root)
    roster_regression(bg, root)
    observer_regression(bg, root)
    full_runner_regression(bg)
    print("A5 cleanup offline regression OK (10 directory cases, observer success/failure)")


if __name__ == "__main__":
    main()
