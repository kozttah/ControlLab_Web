"""Single-profile RVC07 A4 diagnostic. No acceptance or raw-data publication."""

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
    "server",
    "browser_launch",
    "browser_version",
    "browser_page",
    "bindings",
    "navigation",
    "worker",
    "source_identity",
    "actor_verification",
    "actor_identity",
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
    "server = ThreadingHTTPServer(": "server",
    "browser = pw.chromium.launch(": "browser_launch",
    'need(browser.version == BROWSER, "browser_version")': "browser_version",
    "page = browser.new_page()": "browser_page",
    'page.expose_binding("persistBoundary"': "bindings",
    "page.goto(": "navigation",
    "result = page.evaluate(": "worker",
    'result["software"] is True': "source_identity",
    "ref = store.verify_epochs()": "actor_verification",
    'need(result["loss_profile"]==loss_profile': "actor_identity",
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
        self.labels = {
            "diagnostic_commit",
            "diagnostic_source",
            "diagnostic_anchor",
            "diagnostic_bound",
        }
        self.data = {
            "schema": "rvc07-a4-diagnostic/1",
            "profile": "0-C-lean",
            "diagnostic_only": True,
            "accepted": False,
            "hardware": False,
            "qualified": False,
            "full_r80": False,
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
    labels = {"diagnostic_anchor", "diagnostic_source", "diagnostic_commit", "worker_result"}
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            position = {
                "need": 1,
                "check": 1,
                "eligible": 1,
                "equal": 2,
                "close": 2,
                "words": 2,
            }.get(node.func.id)
            if position is not None and len(node.args) > position:
                label = node.args[position]
            elif node.func.id in {"ValueError", "GateError", "ReferenceND"} and node.args:
                label = node.args[0]
            else:
                continue
            if (
                isinstance(label, ast.Constant)
                and isinstance(label.value, str)
                and re.fullmatch(r"[A-Za-z0-9 _/-]{1,80}", label.value)
            ):
                labels.add(label.value)
    return labels


def numeric_labels(labels):
    # Finite literal grammar of the C/RBC oracle's three independent reference
    # branches. The oracle can append a comparison-specific suffix to labels.
    suffixes = {
        "_stop_reference",
        "_visit_identity",
        "_local_branch",
        "_mask_h",
        "_mask_z",
        "_local_score",
        "_local_endpoint",
        "_local_du",
        "_local_gradient",
        "_local_loss",
        "_traj_loss_C",
        "_combined",
        "_adam",
        "_clock",
        "_RB_score",
        "_RB_h",
        "_RB_z",
        "_RB_actor_h_mask",
        "_RB_actor_z_mask",
        "_RB_y",
        "_RB_raw",
        "_RB_command",
        "_RB_gap",
        "_RB_endpoint",
        "_RB_score_grad",
        "_RB_corrected_B",
        "_score_branch_far",
        "_score_branch_precision",
        "_finite_branch",
        "_gap_far",
        "_gap_precision",
    }
    suffixes |= {"_visit_reference_" + k for k in ("origin", "step", "valid", "terminal")}
    suffixes |= {
        "_visit_" + k
        for k in ("states", "successor", "commands", "domain_margin", "target_margin", "kink")
    }
    suffixes |= {"_local_actor_" + k for k in ("y", "raw", "h", "z")}
    suffixes |= {"_traj_g" + k for k in ("R", "B", "C")}
    suffixes |= {"_RB_" + k for k in ("R", "B")}
    labels = set(labels) | {
        p + s for p in ("raw64", "represented64", "ordered32") for s in suffixes
    }
    return labels | {
        label + suffix
        for label in labels
        for suffix in ("_shape", "_finite", "_tolerance", "_length", "_layout")
    }


def bounded_exception(exc, labels):
    typ = type(exc).__name__
    value = exc.args[0] if len(exc.args) == 1 else None
    return {
        "exception": typ if typ in EXCEPTION_TYPES else "other",
        "label": value if type(value) is str and value in labels else "other",
    }


def bounded_worker(result, rb, labels):
    if type(result) is not dict:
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
    if type(callback) is dict and "rbCallback" in out:
        out["rbCallback"]["label"] = rb.enum_value(callback.get("label"), labels)
    if "last_progress" in result:
        out["last_progress"] = bounded_progress(result["last_progress"])
    out["success"] = result.get("success") if type(result.get("success")) is bool else None
    return out


PROGRESS_PHASES = frozenset(
    {
        "adapter",
        "block_start",
        "block_done",
        "boundary_ack",
        "isolated_minibatch",
        "witness_start",
        "witness_case",
        "continuation_fault_start",
        "continuation_fault_block_done",
        "fault_q01_refusals",
        "complete",
        "fault_nan_second_pack",
        "fault_timeout_progress",
        "fault_unresolved",
        "fault_loss_commit",
        "fault_cancel_chunks",
        "fault_progress_corrupt",
        "fault_lane_witness",
        "fault_teacher_command",
        "fault_teacher_mask",
        "fault_guard_meta",
        "fault_unknown_status",
    }
)
PROGRESS_BOUNDS = {
    "seq": (1, 2048),
    "ordinal": (-1, 41),
    "block": (0, 19),
    "committed": (0, 40),
    "extra": (0, 8),
    "events": (0, 4096),
}
SOURCE = {
    "commit": "0971a59af8b00b4454b196cb5731b4763de4ddd2",
    "tree": "5af9891404f46babdb8f7b280c8a7bcd98e3076b",
    "source_manifest": "9f5dadd9d11c703acd3312a434b8fec617b0c639f1f39541392c4430cb209c14",
}
KIND = frozenset({"update", "final", "actor", "actor_audit"})
LIMITS = {"source_packets": 41, "actor_packets": 2, "audit_packets": 24, "progress_reports": 2048}


def bounded_int(value, low, high):
    return value if type(value) is int and low <= value <= high else None


def bounded_progress(value):
    if type(value) is not dict:
        return None
    phase = value.get("phase")
    return {
        "phase": phase if type(phase) is str and phase in PROGRESS_PHASES else "other",
        **{k: bounded_int(value.get(k), *bounds) for k, bounds in PROGRESS_BOUNDS.items()},
    }


def snapshot(store, source, errors):
    return {
        "source_ordinal": bounded_int(getattr(source, "ordinal", None), 0, 41),
        "actor_packets": bounded_int(len(store.packets), 0, 2)
        if type(getattr(store, "packets", None)) is list
        else None,
        "pending_audit_blocks": bounded_int(len(store.blocks), 0, 12)
        if type(getattr(store, "blocks", None)) is list
        else None,
        "verified_epochs": bounded_int(len(store.epochs), 0, 2)
        if type(getattr(store, "epochs", None)) is list
        else None,
        "clock": bounded_int(getattr(store, "clock", None), 0, 48),
        "source_progress": bounded_progress(getattr(source, "progress", None)),
        "page_errors": bounded_int(len(errors), 0, 4096) if type(errors) is list else None,
    }


def bounded_kind(value):
    return value if type(value) is str and value in KIND else "other"


def observe_lane(run_lane, args, anchor_lines, here, rep, rb, labels):
    lane_code = run_lane.__code__
    first = lane_code.co_firstlineno
    lines = {first + i - 1: label for i, label in anchor_lines.items()}
    observations = {name: 0 for name in LIMITS}
    rep.data["transport"] = dict(observations)
    rep.emit()
    lane_frame = None

    def collect():
        if lane_frame is not None:
            d = lane_frame.f_locals
            rep.data["host"] = snapshot(d.get("store"), d.get("source"), d.get("errors"))
        rep.data["transport"] = dict(observations)
        rep.emit()

    def trace(frame, event, arg):
        nonlocal lane_frame
        if event == "call":
            if frame.f_code is lane_code:
                lane_frame = frame
                return trace
            filename = frame.f_code.co_filename
            if frame.f_code.co_name == "persist" and filename == str(here / "browser_gate.py"):
                return trace
            if frame.f_code.co_name == "report" and filename.endswith(
                "/scan_split_a2/browser_gate.py"
            ):
                return trace
            return None
        if frame.f_code is lane_code:
            if event == "line" and frame.f_lineno in lines:
                rep.phase(lines[frame.f_lineno])
            if event == "exception":
                _, exc, _ = arg
                failure = bounded_exception(exc, labels)
                if "first_lane_exception" not in rep.data:
                    rep.data["first_lane_exception"] = failure
                rep.data.update(failure)
                diag = bounded_worker(frame.f_locals.get("result"), rb, labels)
                if diag is not None:
                    rep.data["worker"] = diag
                collect()
            if event == "return":
                diag = bounded_worker(frame.f_locals.get("result"), rb, labels)
                if diag is not None:
                    rep.data["worker"] = diag
                collect()
                lane_frame = None
        elif event == "return" and arg is True:
            if frame.f_code.co_name == "report":
                key = "progress_reports"
            else:
                meta = frame.f_locals.get("meta")
                kind = bounded_kind(meta.get("kind")) if type(meta) is dict else "other"
                key = {"actor": "actor_packets", "actor_audit": "audit_packets"}.get(
                    kind, "source_packets"
                )
            observations[key] = min(LIMITS[key], observations[key] + 1)
            collect()
        elif event == "exception":
            _, exc, _ = arg
            meta = frame.f_locals.get("meta")
            kind = meta.get("kind") if type(meta) is dict else None
            if "transport_failure" not in rep.data:
                rep.data["transport_failure"] = {
                    "operation": "progress" if frame.f_code.co_name == "report" else "persist",
                    "kind": bounded_kind(kind),
                    **bounded_exception(exc, labels),
                }
            collect()
        return trace

    rep.phase("lane")
    previous = sys.gettrace()
    sys.settrace(trace)
    try:
        lane = run_lane(*args)
    finally:
        sys.settrace(previous)
    return lane


def run(root, rep):
    here = root / "tests/performance/webgpu_rva_c_short_shared"
    a4dir = root / "tests/performance/webgpu_rva_c_short_a4"
    labels = set().union(
        *(
            literal_labels(p.read_text())
            for p in (
                here / "browser_gate.py",
                here / "c_numeric.py",
                here / "source_gate.py",
                here / "check_receipt.py",
                a4dir / "a4_source.py",
                root / "tests/performance/webgpu_rva_actor_quality/browser_gate.py",
                root / "tests/performance/webgpu_rva_rb_short/rb_numeric.py",
                root / "tests/performance/webgpu_rvi_selective_train/scan_split_a2/browser_gate.py",
                root
                / "tests/performance/webgpu_rvi_selective_train/scan_split_a2/quality_check.py",
                root / "tests/performance/webgpu_rva_actor_compose/browser_gate.py",
                root / "tests/performance/webgpu_rva_actor_compose/source_gate.py",
                root / "tests/performance/webgpu_rva_actor/numeric.py",
            )
        )
    )
    sys.path.insert(0, str(a4dir))
    a4 = importlib.import_module("a4_source")
    a4.a3.verify = a4.verify
    bg = importlib.import_module("browser_gate")
    checker = importlib.import_module("check_receipt")
    rb = bg.derive_c.ancestor()
    labels |= set(rb.COMPOSE_CHECKS)
    labels |= set(re.findall(r'"(c_[a-z_]+)"', (here / "c_native_stream.mjs").read_text()))
    rep.labels = {x for x in numeric_labels(labels) if re.fullmatch(r"[A-Za-z0-9 _/-]{1,80}", x)}
    labels = rep.labels
    capture = {}

    def capture_compile(source, filename, mode):
        if source.startswith("def run_lane("):
            capture["lines"] = anchor_map(source)
            labels.update(literal_labels(source))
        return builtins.compile(source, filename, mode)

    v = bg.verify()
    if v["source"] != SOURCE or v["paths"] != 397:
        raise ValueError("diagnostic_source")
    rep.data["source"] = v["source"]
    rep.data["paths"] = v["paths"]
    rep.phase("prepare")
    pins = json.loads((here / "BUNDLE_PINS.json").read_text())
    with tempfile.TemporaryDirectory(prefix="rvc07-a4-diagnostic-") as tmp:
        folder = Path(tmp)
        bg.compile = capture_compile
        try:
            a, legacy, old = bg.prepare_base(v, folder, pins)
        finally:
            del bg.compile
        a.loss_profile = "C"
        p = folder / "seed0-C-lean"
        p.mkdir()
        lane = observe_lane(
            a.run_lane, (v, legacy, old, p, 0, "lean"), capture["lines"], here, rep, rb, labels
        )
        rep.phase("independent_checker")
        checker.check_lane(lane)
        rep.phase("complete")
        for key in ("exception", "label", "first_lane_exception", "transport_failure"):
            rep.data.pop(key, None)
        rep.data["success"] = True
        rep.emit()


def main():
    root = Path.cwd().resolve()
    rep = Reporter(Path(os.environ["A4_DIAGNOSTIC_RECEIPT"]))
    try:
        commit = os.environ.get("GITHUB_SHA")
        if type(commit) is not str or re.fullmatch("[0-9a-f]{40}", commit) is None:
            raise ValueError("diagnostic_commit")
        rep.data["diagnostic_commit"] = commit
        rep.emit()
        run(root, rep)
    except Exception as exc:
        # The exception that terminated the gate is authoritative; a previous
        # lane exception remains separately recorded (and may have recovered).
        rep.data.update(bounded_exception(exc, rep.labels))
        rep.emit()
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
