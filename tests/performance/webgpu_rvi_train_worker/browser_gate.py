"""RVI04A F9 dedicated software Worker training gate; separate CPU science follows."""

from __future__ import annotations

import functools
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
DIST = ROOT / "web/dist"
OLD = ROOT / "tests/performance/webgpu_rvi_worker"
OUTPUT = Path(os.environ["RVI04_RECEIPT"])
PRIVATE = Path(os.environ["RVI04_PRIVATE"])
PROFILE = os.environ["RVI04_PROFILE"]
SEED = int(os.environ["RVI04_SEED"])
BROWSER = "151.0.7922.34"
SOURCE_FILES = {
    "web/worker/optimal_webgpu_rvi_kernel.ts",
    "web/worker/optimal_webgpu_rvi_session.ts",
    "web/worker/optimal_webgpu_rvi_train.ts",
    "tests/unit/f7/webgpu_rvi_kernel_async.test.ts",
    "tests/unit/f7/webgpu_rvi_critic.test.ts",
    "web/worker/pyproxy_guard.ts",
    "web/bridge/protocol.ts",
    "control_lab/core/optimal_webgpu_rvi_session.py",
    "control_lab/optimization/optimal_control/webgpu_rvi_reference.py",
    "control_lab/optimization/optimal_control/meshless_gpi.py",
    "control_lab/optimization/optimal_control/meshless_model.py",
    "control_lab/optimization/optimal_control/harmonic_vi.py",
    "control_lab/optimization/optimal_control/reverse_objective.py",
    "tests/unit/f6/test_webgpu_rvi_reference.py",
    "scripts/pyodide-assets.lock.json",
    "scripts/requirements-ci.lock",
    "scripts/requirements-browser.lock",
    "web/package-lock.json",
    "tests/performance/webgpu_rvi_worker/browser_gate.py",
    "tests/performance/webgpu_rvi_worker/worker.mjs",
    "tests/performance/webgpu_rvi_train_worker/browser_gate.py",
    "tests/performance/webgpu_rvi_train_worker/worker.mjs",
    "tests/performance/webgpu_rvi_train_worker/quality_check.py",
    "tests/performance/webgpu_rvi_train_worker/PREREG.md",
    ".github/workflows/wg-rvi04-train-worker.yml",
}
NEG = {
    ("ring", 0): {"nan_second_pack"},
    ("ring", 9): {"timeout_progress"},
    ("ring", 17): {"loss_commit"},
    ("vant", 0): {"cancel_chunks", "progress_corrupt"},
    ("vant", 9): {"cap0", "capInsufficient", "softwareRefused", "stale", "foreign", "parallel"},
    ("vant", 17): {"teacher_command", "teacher_mask"},
}
FAULT_REASONS = {
    "nan_second_pack": "invalid_readback",
    "timeout_progress": "timeout",
    "loss_commit": "device_lost",
    "cancel_chunks": "cancelled",
    "progress_corrupt": "invalid_readback",
    "teacher_command": "invalid_readback",
    "teacher_mask": "invalid_readback",
}
STAGES = {
    "bootstrap",
    "adapter",
    "pyodide",
    "resident_training",
    "refusals",
    "stale_foreign_parallel",
    "isolated_minibatch_recovery",
    "complete",
    "browser_timeout",
    "worker_event",
    *("fault_" + k for k in FAULT_REASONS),
}
REASONS = {
    "gate_failure",
    "unsupported_profile",
    "resource_limit",
    "RESOURCE_LIMIT",
    "adapter_unavailable",
    "software_refused",
    "timeout",
    "cancelled",
    "device_lost",
    "invalid_readback",
    "closed",
    "compute_failed",
}


def check(cond, label):
    if not cond:
        raise RuntimeError(label)


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def json_bytes(value):
    return json.dumps(value, allow_nan=False, separators=(",", ":")).encode() + b"\n"


def receipt(stage, **data):
    body = json_bytes(
        dict(
            stage=stage,
            scope="dedicated_worker_software_functional_only",
            profile=PROFILE,
            seed=SEED,
            **data,
        )
    )
    check(len(body) <= 48 * 1024, "public receipt bound")
    OUTPUT.write_bytes(body)


def verify_sources():
    manifest = HERE / "SOURCE_SHA256.txt"
    names = set()
    for line in manifest.read_text().splitlines():
        hash_, name = line.split("  ", 1)
        check(name in SOURCE_FILES and name not in names and len(hash_) == 64, "source roster")
        check(sha(ROOT / name) == hash_, "source hash")
        names.add(name)
    check(names == SOURCE_FILES, "source manifest count")
    pin = sha(manifest)
    check(pin == os.environ["RVI04_SOURCE_MANIFEST"], "source manifest identity")
    # Prior independent RVI03A instrumentation unchanged byte for byte.
    check(
        sha(OLD / "worker.mjs")
        == "28cf9272006d1aa134cc38a07053488eac8e35f6f0e55a416008209be15b7992",
        "native instrumentation pin",
    )
    check(
        sha(OLD / "browser_gate.py")
        == "f653d02bc6ad2e8465939e7b7066f11b4ae3b285241f82778909dfdc0210f75a",
        "prior release verifier pin",
    )
    return pin


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    check(spec is not None and spec.loader is not None, "source import")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def make_site(site):
    sys.path.insert(0, str(ROOT))
    from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
    from control_lab.optimization.optimal_control.webgpu_rvi_reference import (
        greedy_reference,
        initial_parameters,
        reference_model,
    )

    (site / "dist").symlink_to(DIST, target_is_directory=True)
    (site / "gate").mkdir()
    (site / "index.html").write_text("<!doctype html><title>RVI04A resident critic gate</title>")
    old = (OLD / "worker.mjs").read_text()
    start = "class GateError extends Error"
    end = "function verifyCall("
    check(old.count(start) == old.count(end) == 1, "instrumentation boundaries")
    prefix = old[old.index(start) : old.index(end)]
    built = site / "gate/worker.mjs"
    built.write_text(prefix + (HERE / "worker.mjs").read_text())
    builds = {
        "worker": sha(built),
        "worker_body": sha(HERE / "worker.mjs"),
        "native_prelude": hashlib.sha256(prefix.encode()).hexdigest(),
    }
    for name, src in (
        ("session", "optimal_webgpu_rvi_session.ts"),
        ("registry", "pyproxy_guard.ts"),
    ):
        dest = site / "gate" / f"{name}.js"
        subprocess.run(
            [
                str(ROOT / "web/node_modules/.bin/esbuild"),
                str(ROOT / "web/worker" / src),
                "--bundle",
                "--format=esm",
                "--platform=browser",
                "--target=es2022",
                "--legal-comments=none",
                f"--outfile={dest}",
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
        )
        builds[name] = sha(dest)
    fixture = load_module(
        ROOT / "tests/unit/f6/test_webgpu_rvi_reference.py", "rvi04_fixture_source"
    )
    problem = fixture.fixture(PROFILE, SEED)
    model = MeshlessModel.from_problem(problem)
    points = model.sample_splits(1536, 96, 1, SEED)["train"].astype("f4")
    rng = np.random.default_rng(np.random.SeedSequence(SEED).spawn(2)[0])
    p = initial_parameters(rng, np.float32)
    t = greedy_reference(reference_model(problem, p, np.float32), points, np.zeros(2, np.float32))
    active = np.flatnonzero(t["admissible"])
    idx = rng.permutation(len(active))[:64]
    check(len(idx) == 64, "independent diagnostic batch")
    rows = active[idx]
    fixture_path = site / "session_fixture.json"
    fixture_path.write_bytes(
        json_bytes(
            dict(
                profile=PROFILE,
                seed=SEED,
                raw=problem.to_dict(),
                diagnostic=dict(rows=rows.tolist(), scores=t["scores"][rows].tolist()),
            )
        )
    )
    builds["session_fixture"] = sha(fixture_path)
    return builds


class Quiet(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
        else:
            super().do_GET()

    def log_message(self, *_args):
        pass


def validated(r):
    check(
        set(r)
        == {
            "success",
            "software",
            "stage",
            "profile",
            "seed",
            "native",
            "neg",
            "progress",
            "counters",
            "diagCounters",
            "actualDiag",
            "proxies",
            "remaining_python",
            "errors",
            "privateData",
        },
        "worker schema",
    )
    check(
        r["success"] is True
        and r["software"] is True
        and r["stage"] == "complete"
        and (r["profile"], r["seed"]) == (PROFILE, SEED),
        "worker identity",
    )
    check(r["proxies"] == r["remaining_python"] == r["errors"] == 0, "worker cleanup")
    n = r["native"]
    check(
        set(n)
        == {
            "buffers",
            "allocatedBytes",
            "pipelines",
            "submits",
            "dispatch",
            "copies",
            "copyBytes",
            "maps",
            "downloadBytes",
            "writes",
            "uploadBytes",
            "teacherChunks",
            "teacherDispatches",
            "minibatches",
            "progressPackets",
            "progressBytes",
            "checkpointReads",
            "checkpointBytes",
            "diagnosticReads",
            "diagnosticBytes",
            "transactions",
            "reservationBytes",
        },
        "native schema",
    )
    check(
        all(type(v) is int and 0 < v <= 64 * 1024**2 for k, v in n.items() if k != "transactions"),
        "native bounded",
    )
    check(
        n["reservationBytes"] == (56008432 if PROFILE == "ring" else 52486872), "actual F1 reserve"
    )
    check(
        n["buffers"] == 17
        and n["pipelines"] == 9
        and n["teacherChunks"] == 20
        and n["teacherDispatches"] == 120
        and n["checkpointReads"] == 2
        and n["checkpointBytes"] == 33872
        and n["diagnosticReads"] == 20
        and n["diagnosticBytes"] == 537600,
        "resident numerical work",
    )
    check(
        n["dispatch"] == 120 + 6 + 2 * n["minibatches"] + 2
        and n["maps"] == n["progressPackets"] + 22
        and n["progressBytes"] == 128 * n["progressPackets"],
        "dispatch map totals",
    )
    check(
        n["downloadBytes"] == n["progressBytes"] + n["checkpointBytes"] + n["diagnosticBytes"],
        "readback bytes",
    )
    check(n["minibatches"] == (48 if PROFILE == "ring" else 26), "expected original clocks")
    check(
        len(n["transactions"]) == n["submits"]
        and set(n["transactions"])
        == {
            "freeze",
            "teacher",
            "teacher_progress",
            "minibatch",
            "reg_progress",
            "checkpoint",
            "retain",
            "boundary",
        },
        "transaction labels",
    )
    check(
        n["transactions"].count("freeze") == 3
        and n["transactions"].count("teacher") == 20
        and n["transactions"].count("teacher_progress") == 6
        and n["transactions"].count("minibatch") == n["minibatches"]
        and n["transactions"].count("reg_progress") == n["progressPackets"] - 6
        and n["transactions"].count("checkpoint") == 2
        and n["transactions"].count("retain") == 2
        and n["transactions"].count("boundary") == 20,
        "transaction counts",
    )
    neg = r["neg"]
    check(set(neg) == NEG[(PROFILE, SEED)], "fault roster")
    for k, v in neg.items():
        if k in FAULT_REASONS:
            check(
                v
                == {
                    "reason": FAULT_REASONS[k],
                    "last_update": int(k == "nan_second_pack"),
                    "hit": True,
                },
                "typed native fault",
            )
        else:
            check(v is True, "typed refusal")
    check(
        r["actualDiag"] == {"dispatch": ["regression", "adam"], "maps": 3, "bytes": 5296},
        "actual diagnostic",
    )
    prog = r["progress"]
    check(len(prog) == n["progressPackets"], "progress count")
    keys = {
        "processed",
        "active",
        "validation",
        "unchanged",
        "error",
        "initial",
        "descent",
        "initialVjp",
        "finalVjp",
        "batches",
        "updates",
        "clock",
        "loss",
    }
    check(
        all(
            set(p) == keys
            and p["error"] == 0
            and type(p["unchanged"]) is bool
            and np.isfinite(p["loss"])
            for p in prog
        ),
        "progress schema",
    )
    # All progress packets are reduced scalar fields, actual checkpoint arrays separately bounded.
    for p in prog:
        check(
            all(type(p[k]) is int and 0 <= p[k] <= 1632 * 9 for k in keys - {"loss", "unchanged"}),
            "progress scalar bounds",
        )
    for counter_key in ("counters", "diagCounters"):
        counters = r[counter_key]
        check(
            isinstance(counters, dict)
            and len(counters) <= 32
            and all(type(v) is int and 0 <= v < 32 * 1024**2 for v in counters.values()),
            "counter bounded",
        )
    d = r["privateData"]
    check(
        set(d) == {"profile", "seed", "status", "updates", "final", "diagnostic"}
        and d["profile"] == PROFILE
        and d["seed"] == SEED
        and d["status"] == "epoch_limit",
        "private cell identity",
    )
    raw = json_bytes(d)
    check(len(raw) <= 8 * 1024**2, "private data bound")
    # Exclusive create; never placed in site/public directory, cleaned by CPU gate and workflow trap.
    fd = os.open(PRIVATE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(raw)
    return {
        k: v
        for k, v in r.items()
        if k not in {"privateData", "success", "software", "stage", "profile", "seed", "errors"}
    }


def main():
    check((PROFILE, SEED) in NEG, "frozen matrix")
    receipt("source", success=False)
    pin = verify_sources()
    # Use the prior exact release verifier, not its old source-manifest predicate.
    os.environ["RVI03_RECEIPT"] = "/tmp/rvi04-unused-rvi03-receipt.json"
    old = load_module(OLD / "browser_gate.py", "rvi03_release_verifier")
    release = old.verify_dist()
    receipt("site", success=False)
    with tempfile.TemporaryDirectory(prefix="rvi04-f9-") as tmp:
        site = Path(tmp)
        builds = make_site(site)
        server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=site))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            receipt("browser", success=False)
            with sync_playwright() as pw:
                browser = pw.chromium.launch(
                    args=[
                        "--enable-unsafe-webgpu",
                        "--use-angle=swiftshader",
                        "--enable-unsafe-swiftshader",
                        "--enable-dawn-features=allow_unsafe_apis",
                    ]
                )
                try:
                    check(browser.version == BROWSER, "browser version")
                    page = browser.new_page()
                    errors = []
                    page.on("pageerror", lambda _: errors.append(1))
                    page.on("console", lambda m: errors.append(1) if m.type == "error" else None)
                    page.goto(f"http://127.0.0.1:{server.server_port}/index.html")
                    r = page.evaluate("""() => new Promise(resolve=>{
                    const w=new Worker('/gate/worker.mjs',{type:'module'});
                    const timer=setTimeout(()=>{w.terminate();resolve({success:false,stage:'browser_timeout'});},285000);
                    const done=v=>{clearTimeout(timer);w.terminate();resolve(v);};
                    w.onmessage=e=>done(e.data);w.onerror=()=>done({success:false,stage:'worker_event'});
                    w.postMessage('rvi04-gate');
                    })""")
                    if not isinstance(r, dict) or r.get("success") is not True:
                        stage = r.get("stage") if isinstance(r, dict) else None
                        reason = r.get("reason") if isinstance(r, dict) else None
                        label = r.get("check") if isinstance(r, dict) else None
                        fault = r.get("fault") if isinstance(r, dict) else None
                        # A2 negative-only witness, no raw tokens/arrays/messages.
                        if not (
                            isinstance(fault, dict)
                            and set(fault)
                            == {
                                "mode",
                                "expected",
                                "observed",
                                "hit",
                                "last_update",
                                "clock",
                                "status",
                            }
                            and fault["mode"] in FAULT_REASONS
                            and fault["expected"] == FAULT_REASONS[fault["mode"]]
                            and (fault["observed"] in REASONS or fault["observed"] is None)
                            and type(fault["hit"]) is bool
                            and type(fault["last_update"]) is int
                            and 0 <= fault["last_update"] <= 2
                            and type(fault["clock"]) is int
                            and 0 <= fault["clock"] <= 48
                            and fault["status"] == "failed"
                        ):
                            fault = None
                        receipt(
                            "worker_failure",
                            success=False,
                            worker_stage=stage if stage in STAGES else "other",
                            reason=reason if reason in REASONS else "other",
                            check_label=label
                            if isinstance(label, str)
                            and re.fullmatch(r"[A-Za-z0-9 _/-]{1,64}", label)
                            else None,
                            fault=fault,
                        )
                        raise RuntimeError("worker gate failed")
                    receipt("validate", success=False)
                    try:
                        data = validated(r)
                        check(not errors, "page errors")
                    except RuntimeError as e:
                        label = str(e)
                        receipt(
                            "validation_failure",
                            success=False,
                            check_label=label
                            if re.fullmatch(r"[A-Za-z0-9 _/-]{1,64}", label)
                            else None,
                        )
                        PRIVATE.unlink(missing_ok=True)
                        raise
                    receipt(
                        "browser_complete",
                        success=False,
                        functional=True,
                        software=True,
                        browser=BROWSER,
                        source_manifest=pin,
                        release=release,
                        builds=builds,
                        **data,
                    )
                finally:
                    browser.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    main()
