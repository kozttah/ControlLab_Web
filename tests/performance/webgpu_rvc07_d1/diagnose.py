"""Single-profile RVC07 A2 diagnostic. No acceptance or raw-data publication."""

from __future__ import annotations

import ast
import builtins
import importlib
import json
import os
import re
from pathlib import Path
import sys
import tempfile

PHASES = (
    "source",
    "prepare",
    "lane",
    "source_verify",
    "dist",
    "bundle",
    "store",
    "browser_launch",
    "browser_version",
    "browser_page",
    "worker",
    "source_identity",
    "actor_verification",
    "source_verification",
    "source_quality",
    "independent_checker",
    "complete",
)
ANCHORS = {
    "pin = gate.verify_sources()": "source_verify",
    "release = gate.load_module(": "dist",
    "builds, uploads, identity = create_site(": "bundle",
    "source = gate.Store(": "store",
    "browser = pw.chromium.launch(": "browser_launch",
    'need(browser.version == BROWSER, "browser_version")': "browser_version",
    "page = browser.new_page()": "browser_page",
    "result = page.evaluate(": "worker",
    'result["software"] is True': "source_identity",
    "ref = store.verify_epochs()": "actor_verification",
    "validator, derivative = old.derivative_validation(": "source_verification",
    "quality.main()": "source_quality",
}
EXCEPTION_TYPES = frozenset(
    (
        "ValueError",
        "AssertionError",
        "KeyError",
        "TypeError",
        "RuntimeError",
        "GateError",
        "ReferenceND",
        "TimeoutError",
        "Error",
        "CalledProcessError",
        "FileNotFoundError",
        "ImportError",
    )
)


def anchor_map(source):
    lines = source.splitlines()
    found = {}
    for anchor, label in ANCHORS.items():
        matches = [i for i, line in enumerate(lines, 1) if anchor in line]
        if len(matches) != 1:
            raise ValueError("diagnostic_anchor")
        found[matches[0]] = label
    return found


class Reporter:
    def __init__(self, path):
        self.path = path
        self.labels = set()
        self.data = {
            "schema": "rvc07-d1/1",
            "profile": "0-C-lean",
            "diagnostic_only": True,
            "accepted": False,
            "hardware": False,
            "phase": "source",
            "markers": ["source"],
            "success": False,
        }
        self.emit()

    def emit(self):
        b = json.dumps(self.data, allow_nan=False, sort_keys=True).encode() + b"\n"
        if len(b) > 65536:
            raise ValueError("diagnostic_bound")
        tmp = self.path.with_suffix(".tmp")
        tmp.write_bytes(b)
        tmp.chmod(0o600)
        tmp.replace(self.path)

    def phase(self, name):
        if PHASES.index(name) > PHASES.index(self.data["phase"]):
            self.data["phase"] = name
            self.data["markers"].append(name)
            self.emit()


def literal_labels(source):
    # Checked-in static literal labels only; no arbitrary exception text.
    labels = {"diagnostic_anchor", "worker_result"}
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in {"need", "check"} and len(node.args) >= 2:
                label = node.args[1]
            elif node.func.id in {"ValueError", "GateError", "ReferenceND"} and node.args:
                label = node.args[0]
            else:
                continue
            if isinstance(label, ast.Constant) and isinstance(label.value, str):
                labels.add(label.value)
    return labels


def bounded_exception(exc, labels):
    typ = type(exc).__name__
    value = exc.args[0] if len(exc.args) == 1 else None
    return {
        "exception": typ if typ in EXCEPTION_TYPES else "other",
        "label": value if type(value) is str and value in labels else "other",
    }


def bounded_worker(result, rb, labels):
    if not isinstance(result, dict):
        return None
    out = {}
    for k, choices in (
        ("stage", rb.WORKER_STAGES),
        ("reason", rb.COMPOSE_REASONS),
        ("check", labels),
    ):
        if k in result:
            out[k] = rb.enum_value(result[k], choices)
    for name, fn in (
        ("rbDiagnostic", rb.safe_compose_diagnostic),
        ("rbCallback", rb.safe_callback),
    ):
        val = fn(result.get(name))
        if val is not None:
            out[name] = val
    callback = result.get("rbCallback")
    if isinstance(callback, dict) and "rbCallback" in out:
        out["rbCallback"]["label"] = rb.enum_value(callback.get("label"), labels)
    return out


def run(root, rep):
    here = root / "tests/performance/webgpu_rva_c_short"
    labels = set().union(
        *(
            literal_labels(p.read_text())
            for p in (
                here / "browser_gate.py",
                here / "c_numeric.py",
                here / "source_gate.py",
                here / "check_receipt.py",
                root / "tests/performance/webgpu_rva_actor_quality/browser_gate.py",
            )
        )
    )
    rep.labels = labels
    sys.path.insert(0, str(here))
    bg = importlib.import_module("browser_gate")
    checker = importlib.import_module("check_receipt")
    rb = bg.derive_c.ancestor()
    labels |= set(rb.COMPOSE_CHECKS)
    capture = {}

    def capture_compile(source, filename, mode):
        if source.startswith("def run_lane("):
            capture["lines"] = anchor_map(source)
            labels.update(literal_labels(source))
        return builtins.compile(source, filename, mode)

    bg.compile = capture_compile
    v = bg.verify()
    rep.data["source"] = v["source"]
    rep.phase("prepare")
    pins = json.loads((here / "BUNDLE_PINS.json").read_text())
    with tempfile.TemporaryDirectory(prefix="rvc07-d1-") as tmp:
        folder = Path(tmp)
        a, legacy, old = bg.prepare_base(v, folder, pins)
        del bg.compile
        a.loss_profile = "C"
        p = folder / "seed0-C-lean"
        p.mkdir()
        lane_code = a.run_lane.__code__
        first = lane_code.co_firstlineno
        lines = {first + i - 1: label for i, label in capture["lines"].items()}
        observations = {"source_packets": 0, "actor_packets": 0}

        def trace(frame, event, arg):
            if event == "call":
                return (
                    trace
                    if frame.f_code is lane_code
                    or (
                        frame.f_code.co_name == "persist"
                        and frame.f_code.co_filename == str(here / "browser_gate.py")
                    )
                    else None
                )
            if frame.f_code is lane_code:
                if event == "line" and frame.f_lineno in lines:
                    rep.phase(lines[frame.f_lineno])
                if event == "exception":
                    _, exc, _ = arg
                    rep.data.update(bounded_exception(exc, labels))
                    diag = bounded_worker(frame.f_locals.get("result"), rb, labels)
                    if diag is not None:
                        rep.data["worker"] = diag
                    rep.data["transport"] = dict(observations)
                    rep.emit()
            elif event == "return" and arg is True:
                meta = frame.f_locals.get("meta")
                if isinstance(meta, dict):
                    key = "actor_packets" if meta.get("kind") == "actor" else "source_packets"
                    observations[key] = min(
                        41 if key == "source_packets" else 2, observations[key] + 1
                    )
                    rep.data["transport"] = dict(observations)
                    rep.emit()
            elif event == "exception":
                _, exc, _ = arg
                meta = frame.f_locals.get("meta")
                kind = meta.get("kind") if isinstance(meta, dict) else None
                value = exc.args[0] if len(exc.args) == 1 else None
                rep.data["transport_failure"] = {
                    "kind": kind
                    if type(kind) is str and kind in ("actor", "update", "final")
                    else "other",
                    "label": value if type(value) is str and value in labels else "other",
                }
                rep.emit()
            return trace

        rep.phase("lane")
        sys.settrace(trace)
        try:
            lane = a.run_lane(v, legacy, old, p, 0, "lean")
        finally:
            sys.settrace(None)
        rep.phase("independent_checker")
        checker.check_lane(lane)
        rep.phase("complete")
        for key in ("exception", "label", "worker", "transport_failure"):
            rep.data.pop(key, None)
        rep.data["success"] = True
        rep.emit()


def main():
    root = Path.cwd().resolve()
    rep = Reporter(Path(os.environ["D1_RECEIPT"]))
    try:
        commit = os.environ.get("GITHUB_SHA")
        if type(commit) is not str or re.fullmatch("[0-9a-f]{40}", commit) is None:
            raise ValueError("diagnostic_commit")
        rep.data["diagnostic_commit"] = commit
        rep.emit()
        run(root, rep)
    except Exception as exc:
        rep.data.update(bounded_exception(exc, rep.labels))
        rep.emit()
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
