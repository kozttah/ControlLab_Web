"""Offline A4 diagnostic contract; no Browser/Worker/train invocation."""

import builtins
import hashlib
import importlib
import json
import os
from pathlib import Path
import sys
import tempfile
import types
from unittest.mock import patch

import diagnose

from diagnose import (
    ANCHORS,
    PHASES,
    Reporter,
    SOURCE,
    PROGRESS_PHASES,
    anchor_map,
    bounded_exception,
    bounded_worker,
    bounded_progress,
    literal_labels,
    numeric_labels,
    observe_lane,
)


def synthetic_lane(here, fail):
    # Exercise the actual observer against callback frames with the exact
    # filename/name filters, without importing or executing any native code.
    scope = {"types": types}
    exec(
        compile(
            """
def persist(self, source, meta, encoded):
    if meta.get("kind") == "actor_audit":
        raise ValueError("audit_meta")
    if meta.get("kind") == "actor":
        self.packets.append(0)
    else:
        self.source.ordinal += 1
    return True
""",
            str(here / "browser_gate.py"),
            "exec",
        ),
        scope,
    )
    exec(
        compile(
            """
def report(self, source, value):
    self.progress = value
    return True
""",
            "/fake/scan_split_a2/browser_gate.py",
            "exec",
        ),
        scope,
    )
    scope["fail"] = fail
    src = """def run_lane():
    source=types.SimpleNamespace(ordinal=0,progress=None)
    store=types.SimpleNamespace(source=source,packets=[],blocks=[],epochs=[],clock=0)
    errors=[]
    report(source,None,{"phase":"block_done","seq":1,"ordinal":0,"block":0,"committed":2,"extra":0,"events":9})
    persist(store,None,{"kind":"update"},"private encoded bytes")
    persist(store,None,{"kind":"actor"},"private encoded bytes")
    if fail:
        try:
            persist(store,None,{"kind":"actor_audit"},"private encoded bytes")
        except ValueError:
            pass
        result={"success":False,"stage":"compose","reason":"compute_failed","check":"c_block",
                "raw":"private raw","last_progress":source.progress}
        errors.append(1)
        raise ValueError("worker_result")
    result={"success":True,"stage":"complete"}
    return 123
"""
    exec(compile(src, "/fake/run_lane.py", "exec"), scope)
    return scope["run_lane"], {5: "worker"}


def sanitized_fields(rb, here):
    secret = "private payload /secret/example.bin"
    labels = numeric_labels({"good", "worker_result", "audit_meta", "c_block"})
    assert (
        bounded_exception(ValueError("raw64_local_loss_tolerance"), labels)["label"]
        == "raw64_local_loss_tolerance"
    )
    for arbitrary in (secret, [secret], {secret: secret}):
        assert bounded_exception(ValueError(arbitrary), labels) == {
            "exception": "ValueError",
            "label": "other",
        }
        result = bounded_worker(
            {
                "stage": arbitrary,
                "reason": arbitrary,
                "check": arbitrary,
                "rbCallback": {"label": arbitrary, "name": arbitrary},
                "rbDiagnostic": {
                    "stage": arbitrary,
                    "actorEpoch": arbitrary,
                    "status": arbitrary,
                    "actorState": arbitrary,
                    "reason": arbitrary,
                    "cleanupFailed": arbitrary,
                    "committed": arbitrary,
                    "trainedEpochs": arbitrary,
                    "handoffs": {"started": arbitrary, "completed": arbitrary},
                },
                "last_progress": {"phase": arbitrary, "seq": arbitrary},
                "raw": arbitrary,
                "device": arbitrary,
            },
            rb,
            labels,
        )
        assert secret not in json.dumps(result)
        assert result["check"] == "other"
        assert result["rbDiagnostic"]["stage"] == "other"
        assert result["rbDiagnostic"]["actorEpoch"] is None
        assert result["rbCallback"]["label"] == "other"
        assert result["last_progress"]["phase"] == "other"
        assert result["last_progress"]["seq"] is None
    result = bounded_progress(
        {
            "phase": "block_done",
            "seq": True,
            "ordinal": 42,
            "block": -1,
            "committed": 40,
            "extra": 8,
            "events": 4096,
        }
    )
    assert result == {
        "phase": "block_done",
        "seq": None,
        "ordinal": None,
        "block": None,
        "committed": 40,
        "extra": 8,
        "events": 4096,
    }
    for fail in (True, False):
        with tempfile.TemporaryDirectory() as tmp:
            rep = Reporter(Path(tmp) / "diagnostic.json")
            lane, anchors = synthetic_lane(here, fail)
            before = sys.gettrace()
            try:
                answer = observe_lane(lane, (), anchors, here, rep, rb, labels)
                assert not fail and answer == 123
            except ValueError as exc:
                assert fail and exc.args == ("worker_result",)
            assert sys.gettrace() is before
            out = json.loads(rep.path.read_bytes())
            assert out["transport"] == {
                "source_packets": 1,
                "actor_packets": 1,
                "audit_packets": 0,
                "progress_reports": 1,
            }
            assert out["host"]["source_ordinal"] == 1 and out["host"]["actor_packets"] == 1
            assert out["host"]["source_progress"]["committed"] == 2
            assert out["worker"]["success"] is (not fail)
            assert out["host"]["page_errors"] == int(fail)
            assert out["success"] is out["accepted"] is out["qualified"] is False
            assert "private encoded bytes" not in json.dumps(out)
            if fail:
                assert out["label"] == "worker_result"
                assert out["transport_failure"] == {
                    "operation": "persist",
                    "kind": "actor_audit",
                    "exception": "ValueError",
                    "label": "audit_meta",
                }
                assert out["worker"]["check"] == "c_block"
                assert "private raw" not in json.dumps(out)


def verify_real_anchors(root):
    # Only imports and text derivation. No setup_ancestor/prepare_base/lane call.
    sys.path.insert(0, str(root / "tests/performance/webgpu_rva_c_short_a4"))
    a4 = importlib.import_module("a4_source")
    a4.a3.verify = a4.verify
    bg = importlib.import_module("browser_gate")
    rb = bg.derive_c.ancestor()
    here = root / "tests/performance/webgpu_rva_c_short_shared"
    assert hashlib.sha256(a4.MANIFEST.read_bytes()).hexdigest() == SOURCE["source_manifest"]
    assert len(a4.a3.parse(a4.MANIFEST)) == 397
    pins = json.loads((here / "BUNDLE_PINS.json").read_bytes())
    assert pins["cells"]["0-C-lean"]
    captured = {}

    def capt(source, filename, mode):
        if source.startswith("def run_lane("):
            captured["anchors"] = anchor_map(source)
            captured["labels"] = literal_labels(source)
            captured["source"] = source
        return builtins.compile(source, filename, mode)

    with tempfile.TemporaryDirectory() as tmp:
        a = bg.load_base(Path(tmp))
        bg.compile = capt
        try:
            bg.derive_run_lane(a)
        finally:
            del bg.compile
    assert len(captured["anchors"]) == len(ANCHORS)
    assert "worker_result" in captured["labels"]
    assert "c_core_identity" in captured["labels"]
    # The observed function is exactly the unmodified derived runner code.
    code = next(
        c
        for c in compile(captured["source"], a.run_lane.__code__.co_filename, "exec").co_consts
        if isinstance(c, types.CodeType)
    )
    assert code == a.run_lane.__code__
    # Verify source progress labels independently from the frozen AST, not GPU outputs.
    path = root / "tests/performance/webgpu_rvi_selective_train/scan_split_a2/browser_gate.py"
    import ast

    mod = ast.parse(path.read_text())
    scope = {}
    for node in mod.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id in {"FAULT_REASONS", "PROGRESS_PHASES"}
            for t in node.targets
        ):
            exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), "exec"), scope)
    assert PROGRESS_PHASES == scope["PROGRESS_PHASES"]
    sanitized_fields(rb, here)


def terminal_checker_failure():
    # Model a lane exception which recovered, followed by an independent
    # checker failure. The public result must identify the terminal failure.
    def recovered_lane_then_checker(_root, rep):
        rep.labels.update({"earlier_lane", "terminal_checker"})
        rep.data.update(
            first_lane_exception={"exception": "ValueError", "label": "earlier_lane"},
            exception="ValueError",
            label="earlier_lane",
        )
        rep.phase("independent_checker")
        raise RuntimeError("terminal_checker")

    with tempfile.TemporaryDirectory() as tmp:
        receipt = Path(tmp) / "mock-terminal.json"
        with (
            patch.dict(os.environ, {"A4_DIAGNOSTIC_RECEIPT": str(receipt), "GITHUB_SHA": "a" * 40}),
            patch.object(diagnose, "run", recovered_lane_then_checker),
        ):
            assert diagnose.main() == 1
        out = json.loads(receipt.read_text())
        assert out["phase"] == "independent_checker"
        assert out["first_lane_exception"] == {"exception": "ValueError", "label": "earlier_lane"}
        assert out["exception"] == "RuntimeError" and out["label"] == "terminal_checker"
        assert out["success"] is out["accepted"] is False


def main():
    anchors = "\n".join(ANCHORS)
    assert list(anchor_map(anchors).values()) == list(ANCHORS.values())
    try:
        anchor_map(anchors + "\n" + next(iter(ANCHORS)))
    except ValueError:
        pass
    else:
        raise AssertionError("duplicate anchor accepted")
    for stop in PHASES:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "receipt.json"
            r = Reporter(path)
            for phase in PHASES[: PHASES.index(stop) + 1]:
                r.phase(phase)
            r.phase("source")
            report = json.loads(path.read_text())
            assert report["phase"] == stop
            assert report["markers"] == list(PHASES[: PHASES.index(stop) + 1])
            assert report["success"] is report["accepted"] is False
    # Refuse untrusted exceptions and unrecognized numeric fields.
    assert "private payload" not in literal_labels(
        'raise ValueError("private payload\n")'.replace("\n", "\\n")
    )
    terminal_checker_failure()
    verify_real_anchors(Path.cwd().resolve())
    assert not os.environ.get("A4_DIAGNOSTIC_RECEIPT"), (
        "offline smoke must not create native diagnostic receipt"
    )
    print("A4 isolated diagnostic offline smoke OK")


if __name__ == "__main__":
    main()
