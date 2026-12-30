"""A4 full gate with only test-side empty audit-spool removal and observation."""

from __future__ import annotations

import builtins
import hashlib
import importlib
import inspect
import os
from pathlib import Path
import re
import sys

import diagnose

HISTORICAL_GATE_SHA = "417229ea4dbba17a8f9629073786a21ef1d572aaa714153188f851721db90787"
ANCHOR = (
    '            need(not any(self.spool.iterdir()), "spool_cleanup")\n            return ref\n'
)
REPLACEMENT = ANCHOR.replace(
    "            return ref\n", "            self.spool.rmdir()\n            return ref\n"
)
PROFILES = [(s, p, m) for s in (0, 9) for p in ("C", "RBC") for m in ("lean", "audit")] + [
    (0, "C", m) for m in ("cancel", "device_loss", "bad_pack")
]


def corrected_source(src):
    if src.count(ANCHOR) != 1 or src.count("self.spool.rmdir()") != 0:
        raise ValueError("cleanup_anchor")
    return src.replace(ANCHOR, REPLACEMENT)


def install_cleanup(bg):
    path = bg.HERE / "browser_gate.py"
    if hashlib.sha256(path.read_bytes()).hexdigest() != HISTORICAL_GATE_SHA:
        raise ValueError("cleanup_source")
    original = bg.store_cls
    src = inspect.getsource(original)
    corrected = corrected_source(src)
    # Use historical filename/globals so the existing V2 observation sees the
    # exact same persist callback. Only store_cls changes in-memory.
    scope = dict(bg.__dict__)
    exec(builtins.compile(corrected, str(path), "exec"), scope)
    bg.store_cls = scope["store_cls"]
    return original


def load(root):
    a4dir = root / "tests/performance/webgpu_rva_c_short_a4"
    sys.path.insert(0, str(a4dir))
    a4 = importlib.import_module("a4_source")
    a4.a3.verify = a4.verify
    return importlib.import_module("browser_gate")


def labels_for(bg, root, rb):
    here = bg.HERE
    a4dir = root / "tests/performance/webgpu_rva_c_short_a4"
    labels = {"cleanup_anchor", "cleanup_source", "cleanup_roster", "cleanup_commit"}
    for path in (
        here / "browser_gate.py",
        here / "c_numeric.py",
        here / "source_gate.py",
        here / "check_receipt.py",
        a4dir / "a4_source.py",
        root / "tests/performance/webgpu_rva_actor_quality/browser_gate.py",
        root / "tests/performance/webgpu_rva_rb_short/rb_numeric.py",
        root / "tests/performance/webgpu_rvi_selective_train/scan_split_a2/browser_gate.py",
        root / "tests/performance/webgpu_rvi_selective_train/scan_split_a2/quality_check.py",
        root / "tests/performance/webgpu_rva_actor_compose/browser_gate.py",
        root / "tests/performance/webgpu_rva_actor_compose/source_gate.py",
        root / "tests/performance/webgpu_rva_actor/numeric.py",
    ):
        labels.update(diagnose.literal_labels(path.read_text()))
    labels |= set(rb.COMPOSE_CHECKS)
    labels |= set(re.findall(r'"(c_[a-z_]+)"', (here / "c_native_stream.mjs").read_text()))
    return {x for x in diagnose.numeric_labels(labels) if re.fullmatch(r"[A-Za-z0-9 _/-]{1,80}", x)}


class FullObserver:
    """Observe the last/current lane; original A4 receipt tracks all prior results."""

    def __init__(self, path, commit, labels):
        if type(commit) is not str or re.fullmatch("[0-9a-f]{40}", commit) is None:
            raise ValueError("cleanup_commit")
        self.path = path
        self.commit = commit
        self.labels = labels
        self.count = 0
        self.source = None
        self.rep = diagnose.Reporter(path)
        self.reset(None)

    def reset(self, profile):
        self.rep.data = dict(
            schema="rvc07-a5-observation/1",
            profile=None if profile is None else "%d-%s-%s" % profile,
            diagnostic_commit=self.commit,
            accepted=False,
            hardware=False,
            qualified=False,
            full_r80=False,
            phase="source",
            markers=["source"],
            success=False,
            returned_lanes=self.count,
        )
        if self.source is not None:
            self.rep.data.update(source=self.source, paths=397)
        self.rep.labels = self.labels
        self.rep.emit()

    def observe(self, run_lane, args, anchors, here, rb, profile):
        if self.count >= len(PROFILES) or profile != PROFILES[self.count]:
            raise ValueError("cleanup_roster")
        self.reset(profile)
        self.rep.phase("prepare")
        lane = diagnose.observe_lane(run_lane, args, anchors, here, self.rep, rb, self.labels)
        self.rep.phase("independent_checker")
        self.count += 1
        self.rep.data["returned_lanes"] = self.count
        self.rep.emit()
        return lane

    def terminal(self, exc=None):
        if exc is not None:
            self.rep.data.update(diagnose.bounded_exception(exc, self.labels))
        else:
            if self.count != len(PROFILES):
                raise ValueError("cleanup_roster")
            for key in ("exception", "label", "first_lane_exception", "transport_failure"):
                self.rep.data.pop(key, None)
            self.rep.phase("complete")
            self.rep.data.update(success=True, returned_lanes=self.count)
        self.rep.emit()


def run(bg, root, observer, rb):
    if list(bg.ROSTER) + list(bg.FAULTS) != PROFILES:
        raise ValueError("cleanup_roster")
    prepare = bg.prepare_base
    original_store = bg.store_cls
    original_verify = bg.verify

    def verify_exact():
        v = original_verify()
        if v["source"] != diagnose.SOURCE or v["paths"] != 397:
            raise ValueError("cleanup_source")
        observer.source = v["source"]
        observer.rep.data.update(source=observer.source, paths=v["paths"])
        observer.rep.phase("prepare")
        return v

    def observed_prepare(*args):
        # Historical main has already verified source before calling us.
        install_cleanup(bg)
        capture = {}

        def capture_compile(source, filename, mode):
            if source.startswith("def run_lane("):
                capture["lines"] = diagnose.anchor_map(source)
                observer.labels.update(diagnose.literal_labels(source))
            return builtins.compile(source, filename, mode)

        bg.compile = capture_compile
        try:
            a, legacy, old = prepare(*args)
        finally:
            del bg.compile
        original_lane = a.run_lane

        def lane(v, legacy, old, p, seed, mode):
            return observer.observe(
                original_lane,
                (v, legacy, old, p, seed, mode),
                capture["lines"],
                bg.HERE,
                rb,
                (seed, a.loss_profile, mode),
            )

        a.run_lane = lane
        return a, legacy, old

    bg.verify = verify_exact
    bg.prepare_base = observed_prepare
    try:
        # Original main owns the complete roster, pair, fault, receipt checks
        # and sanitized result. The observer never feeds values to the gate.
        bg.main()
    finally:
        bg.prepare_base = prepare
        bg.store_cls = original_store
        bg.verify = original_verify


def main():
    root = Path.cwd().resolve()
    bg = load(root)
    rb = bg.derive_c.ancestor()
    obs = FullObserver(
        Path(os.environ["A5_OBSERVATION_RECEIPT"]),
        os.environ.get("GITHUB_SHA"),
        labels_for(bg, root, rb),
    )
    try:
        run(bg, root, obs, rb)
        obs.terminal()
    except Exception as exc:
        obs.terminal(exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
