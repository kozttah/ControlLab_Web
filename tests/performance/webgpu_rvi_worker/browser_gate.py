"""RVI03A: independent real dedicated Worker software diagnostic, no physical claim."""

from __future__ import annotations

import functools
import hashlib
import importlib.util
import json
import math
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
FROZEN = ROOT / "tests/performance/webgpu_resident_modular"
DIST = ROOT / "web/dist"
OUTPUT = Path(os.environ["RVI03_RECEIPT"])
BROWSER = "151.0.7922.34"
CAPACITY = 256
PINS = {
    "wgsl-ring-initial.json": "860fa2402e44e389b1b5d9853247e0da8259e4acd5888dce0d750b9b1864b74e",
    "wgsl-ring-descent.json": "e84c3760cc8644bf22c0d921da4f7af84351d25d5a9d2f51abd2398a87cfb692",
    "wgsl-vant-initial.json": "fc62745b784cda848d508fa77823e896d887b2a9e8fa2a7d1bc78fcfc2b0c3fd",
    "wgsl-vant-descent.json": "73278733bac2abe7c2c2e52c9a208c6f9cae4dab54568644ce97c592fbdba37a",
}
PROBE = "a0e16c17384ad0f47efef7c96730ca851d41c52ee7c4f5ea6f0bb0e1940e0de3"
SOURCE_FILES = {
    "web/worker/optimal_webgpu_rvi_kernel.ts",
    "web/worker/optimal_webgpu_rvi_session.ts",
    "tests/unit/f7/webgpu_rvi_kernel_async.test.ts",
    "web/worker/pyproxy_guard.ts",
    "web/bridge/protocol.ts",
    "control_lab/core/optimal_webgpu_rvi_session.py",
    "control_lab/optimization/optimal_control/webgpu_rvi_reference.py",
    "tests/unit/f6/test_webgpu_rvi_reference.py",
    "scripts/pyodide-assets.lock.json",
    "scripts/requirements-ci.lock",
    "scripts/requirements-browser.lock",
    "web/package-lock.json",
    "tests/performance/webgpu_rvi_worker/browser_gate.py",
    "tests/performance/webgpu_rvi_worker/worker.mjs",
    ".github/workflows/wg-rvi03-worker-functional.yml",
    "tests/performance/webgpu_resident_modular/probe.mjs",
    *("tests/performance/webgpu_resident_modular/fixtures/" + k for k in PINS),
}
STAGES = {
    "bootstrap",
    "fixture_adapter",
    "fixture_init",
    "fixture_update_model",
    "fixture_math",
    "pyodide_boot",
    "session_refusals",
    "session_positive",
    "session_close",
    "session_cancel",
    "session_timeout",
    "session_loss",
    "session_corrupt",
    "session_command",
    "session_init_cancel_inflight",
    "session_recovery",
    "complete",
}
REASONS = {
    "gate_failure",
    "unsupported_profile",
    "resource_limit",
    "adapter_unavailable",
    "software_refused",
    "timeout",
    "cancelled",
    "device_lost",
    "invalid_readback",
    "closed",
    "compute_failed",
}


def check(condition: bool, label: str) -> None:
    if not condition:
        raise RuntimeError(label)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bounded(value: object, maximum: float) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value <= maximum


def integer(value: object, lo: int, hi: int) -> bool:
    return type(value) is int and lo <= value <= hi


def receipt(stage: str, **data: object) -> None:
    text = (
        json.dumps(
            dict(stage=stage, scope="dedicated_worker_software_functional_only", **data),
            allow_nan=False,
            separators=(",", ":"),
        )
        + "\n"
    )
    check(len(text.encode()) <= 48 * 1024, "receipt bound")
    OUTPUT.write_text(text, encoding="utf-8")


def verify_sources() -> str:
    manifest = HERE / "SOURCE_SHA256.txt"
    names = set()
    for line in manifest.read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        check(name in SOURCE_FILES and name not in names and len(digest) == 64, "source roster")
        check(sha(ROOT / name) == digest, "source hash")
        names.add(name)
    check(names == SOURCE_FILES, "source manifest count")
    pin = sha(manifest)
    if os.getenv("RVI03_SOURCE_MANIFEST"):
        check(pin == os.environ["RVI03_SOURCE_MANIFEST"], "source manifest identity")
    for name, digest in PINS.items():
        check(sha(FROZEN / "fixtures" / name) == digest, "frozen fixture hash")
    check(sha(FROZEN / "probe.mjs") == PROBE, "frozen comparator hash")
    return pin


def verify_dist() -> dict[str, object]:
    mf = DIST / "release-manifest.json"
    m = json.loads(mf.read_text(encoding="utf-8"))
    assets = m["assets"]
    check(len(assets) == len({a["path"] for a in assets}), "manifest duplicates")
    needed = {
        "worker/pyodide_worker.js",
        "pyodide/pyodide.mjs",
        "wheels/control_lab-1.0.0-py3-none-any.whl",
    }
    check(needed <= {a["path"] for a in assets}, "release assets")
    for a in assets:
        p = (DIST / a["path"]).resolve()
        check(
            p.is_relative_to(DIST.resolve())
            and p.stat().st_size == a["size"]
            and sha(p) == a["sha256"],
            "release manifest",
        )
    return {
        "manifest": sha(mf),
        "assets": len(assets),
        "wheel": sha(DIST / "wheels/control_lab-1.0.0-py3-none-any.whl"),
        "production_worker": sha(DIST / "worker/pyodide_worker.js"),
        "pyodide": m["pyodide_version"],
    }


def make_site(site: Path) -> dict[str, str]:
    sys.path.insert(0, str(ROOT))
    from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
    from control_lab.optimization.optimal_control.webgpu_rvi_reference import (
        greedy_reference,
        initial_parameters,
        reference_model,
    )

    (site / "dist").symlink_to(DIST, target_is_directory=True)
    (site / "fixtures").symlink_to(FROZEN / "fixtures", target_is_directory=True)
    (site / "gate").mkdir()
    (site / "index.html").write_text(
        "<!doctype html><title>RVI03A dedicated Worker software gate</title>"
    )
    # Extract unchanged F9 comparator functions from pinned audited RVS00 source.
    p = (FROZEN / "probe.mjs").read_text(encoding="utf-8")
    beginning = "const F=Math.fround;"
    end = "// Bounded, allowlisted failure receipt"
    check(p.count(beginning) == 1 and p.count(end) == 1, "comparator boundaries")
    section = p[p.index(beginning) : p.index(end)]
    comparator = site / "gate/comparators.mjs"
    comparator.write_text(
        "const STRIDE=24;\n" + section + "\nexport {compareFixture,compareGreedy};\n",
        encoding="utf-8",
    )
    exact = {
        "kernel": ROOT / "web/worker/optimal_webgpu_rvi_kernel.ts",
        "session": ROOT / "web/worker/optimal_webgpu_rvi_session.ts",
        "registry": ROOT / "web/worker/pyproxy_guard.ts",
    }
    builds = {"comparators": sha(comparator)}
    for name, source in exact.items():
        target = site / "gate" / f"{name}.js"
        subprocess.run(
            [
                str(ROOT / "web/node_modules/.bin/esbuild"),
                str(source),
                "--bundle",
                "--format=esm",
                "--platform=browser",
                "--target=es2022",
                "--legal-comments=none",
                f"--outfile={target}",
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
        )
        builds[name] = sha(target)
    worker = site / "gate/worker.mjs"
    worker.write_bytes((HERE / "worker.mjs").read_bytes())
    builds["worker"] = sha(worker)
    # Independent accepted RVI01 CPU oracle, not generated from F7 candidate.
    source = ROOT / "tests/unit/f6/test_webgpu_rvi_reference.py"
    spec = importlib.util.spec_from_file_location("rvi03_fixture_source", source)
    check(spec is not None and spec.loader is not None, "fixture source")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    problem = mod.fixture("ring", 0)
    model = MeshlessModel.from_problem(problem)
    x = model.sample_splits(1536, 96, 1, 0)["train"][:64].astype("f4")
    rng = np.random.default_rng(np.random.SeedSequence(0).spawn(2)[0])
    params = initial_parameters(rng, np.float32)
    reference = greedy_reference(
        reference_model(problem, params, np.float32), x, np.zeros(2, dtype="f4")
    )
    fixture = site / "session_fixture.json"
    fixture.write_text(
        json.dumps(
            {
                "raw": problem.to_dict(),
                "reference": {
                    "valid": reference["admissible"].tolist(),
                    "terminal": reference["terminal"].tolist(),
                    "score": reference["scores"].tolist(),
                },
            },
            allow_nan=False,
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )
    builds["session_fixture"] = sha(fixture)
    return builds


class Quiet(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        super().do_GET()

    def log_message(self, *_args):
        pass


COUNTER_KEYS = {
    "modelUploads",
    "dispatches",
    "readbacks",
    "submits",
    "copies",
    "uploadBytes",
    "downloadBytes",
    "allocatedBytes",
    "pipelineCreates",
    "greedyCalls",
    "greedyInitialScored",
    "greedyDescentScored",
    "greedyInitialVjps",
    "greedyFinalVjps",
    "score_initialDispatches",
    "reduce_initialDispatches",
    "vjp_initialDispatches",
    "score_descentDispatches",
    "reduce_finalDispatches",
    "vjp_finalDispatches",
    "all_vjpDispatches",
    "score_initialLanes",
    "score_descentLanes",
    "all_vjpLanes",
}


def valid_counters(c: dict) -> bool:
    return (
        isinstance(c, dict)
        and set(c) == COUNTER_KEYS
        and all(integer(v, 0, 32 * 1024 * 1024) for v in c.values())
    )


def validate(report: dict) -> dict:
    check(
        report.get("success") is True
        and report.get("software") is True
        and report.get("stage") == "complete",
        "worker complete",
    )
    check(
        set(report) == {"success", "software", "fixtures", "sessions", "errors", "stage"},
        "worker schema",
    )
    f = report["fixtures"]
    check(set(f) == {"reports", "totals", "allocations", "calls"}, "fixture schema")
    reports = f["reports"]
    check(len(reports) == 4, "four reports")
    for i, (label, index, rows, valid, origins, excluded, g) in enumerate(
        (
            ("ring", 0, 405, 405, 81, 139, True),
            ("ring", 1, 162, 162, 54, 82, False),
            ("vant", 0, 655, 257, 69, 26, True),
            ("vant", 1, 150, 114, 48, 18, False),
        )
    ):
        r = reports[i]
        check(
            set(r) == {"label", "index", "all", "greedy", "counters", "compiler"}
            and valid_counters(r["counters"]),
            "report counters schema",
        )
        compiler = r["compiler"]
        check(
            set(compiler) == {"error", "warning", "info"}
            and compiler["error"] == 0
            and all(integer(v, 0, 1000) for v in compiler.values()),
            "compiler diagnostics",
        )
        check(r["label"] == label and r["index"] == index, "fixture identity")
        a = r["all"]
        check(
            set(a)
            == {
                "rows",
                "validCandidates",
                "validOrigins",
                "gradientExcluded",
                "regretScope",
                "maxScore",
                "maxEndpoint",
                "maxGradient",
                "rel95",
                "regretMax",
                "regret95",
            },
            "all schema",
        )
        check(
            a["rows"] == rows
            and a["validCandidates"] == valid
            and a["validOrigins"] == origins
            and a["gradientExcluded"] == excluded
            and a["regretScope"] == "stage_local_no_incumbent",
            "fixture mask/counts",
        )
        check(
            all(
                bounded(a[k], limit)
                for k, limit in (
                    ("maxScore", 1e-4),
                    ("maxEndpoint", 1e-4),
                    ("maxGradient", 1e-4),
                    ("rel95", 1e-4),
                    ("regretMax", 1e-4),
                    ("regret95", 1e-5),
                )
            ),
            "fixture metrics",
        )
        if g:
            gg = r["greedy"]
            check(
                set(gg)
                == {
                    "origins",
                    "initialCandidates",
                    "descentCandidates",
                    "validOrigins",
                    "initialScored",
                    "descentScored",
                    "initialVjpAttempts",
                    "finalVjpAttempts",
                    "initialTieOrigins",
                    "tieOrigins",
                    "actionErr",
                    "scoreErr",
                    "gradientErr",
                },
                "greedy schema",
            )
            expected = (
                (81, 405, 162, 81, 17, 17) if label == "ring" else (131, 655, 150, 69, 11, 12)
            )
            check(
                tuple(
                    gg[k]
                    for k in (
                        "origins",
                        "initialCandidates",
                        "descentCandidates",
                        "validOrigins",
                        "initialTieOrigins",
                        "tieOrigins",
                    )
                )
                == expected,
                "strict greedy roster",
            )
            check(
                gg["initialScored"] == expected[1]
                and gg["descentScored"] == expected[2]
                and gg["initialVjpAttempts"] == gg["finalVjpAttempts"] == expected[3],
                "actual telemetry",
            )
            check(
                all(
                    bounded(gg[k], limit)
                    for k, limit in (("actionErr", 2e-6), ("scoreErr", 1e-6), ("gradientErr", 1e-4))
                ),
                "greedy metrics",
            )
        else:
            check(r["greedy"] is None, "descent fixture")
    calls = f["calls"]
    expected_calls = [
        (0, 256, False),
        (0, 149, False),
        (0, 81, True),
        (0, 256, False),
        (0, 149, False),
        (0, 162, False),
        (0, 162, False),
        (1, 256, False),
        (1, 256, False),
        (1, 143, False),
        (1, 131, True),
        (1, 256, False),
        (1, 256, False),
        (1, 143, False),
        (1, 150, False),
        (1, 150, False),
    ]
    check(len(calls) == len(expected_calls), "chunk count")
    upload = download = dispatch = 0
    for c, (profile, n, greedy) in zip(calls, expected_calls, strict=True):
        b = (1 + (6 if greedy else 8) * n) * 4
        d = (28 if greedy else 24) * n * 4
        count = 6 if greedy else 1
        check(
            c
            == {
                "profile": profile,
                "n": n,
                "mode": "greedy" if greedy else "all_vjp",
                "upload": b,
                "download": d,
                "dispatch": count,
                "submit": 1,
            },
            "native chunk",
        )
        upload += b
        download += d
        dispatch += count
    totals = f["totals"]
    check(
        totals
        == {
            "dispatch": 26,
            "submit": 16,
            "map": 16,
            "upload": upload + 2 * (1780 + 1744),
            "download": download,
            "allocations": 10,
            "destroys": 10,
            "pipelines": 10,
        }
        and dispatch == 26,
        "native totals",
    )
    check(
        f["allocations"]
        == [
            {
                "profile": 0,
                "label": "ring",
                "bytes": 1780 + 4 + 436 * CAPACITY,
                "modelBytes": 1780,
                "count": 5,
            },
            {
                "profile": 1,
                "label": "vant",
                "bytes": 1744 + 4 + 436 * CAPACITY,
                "modelBytes": 1744,
                "count": 5,
            },
        ],
        "allocation plans",
    )
    for i, r in enumerate(reports):
        profile = i // 2
        upto = 6 if i == 0 else 7 if i == 1 else 8 if i == 2 else 9
        cc = [c for c in calls if c["profile"] == profile][:upto]
        counters = r["counters"]
        model_bytes = (1780, 1744)[profile]
        check(
            counters["submits"] == counters["copies"] == counters["readbacks"] == len(cc),
            "counter calls",
        )
        check(
            counters["dispatches"] == sum(c["dispatch"] for c in cc)
            and counters["modelUploads"] == (1 if i % 2 == 0 else 2),
            "counter dispatch",
        )
        check(
            counters["uploadBytes"]
            == sum(c["upload"] for c in cc) + (1 if i % 2 == 0 else 2) * model_bytes
            and counters["downloadBytes"] == sum(c["download"] for c in cc),
            "counter bytes",
        )
        check(
            counters["allocatedBytes"] == model_bytes + 4 + 436 * CAPACITY
            and counters["pipelineCreates"] == 5
            and counters["greedyCalls"] == 1,
            "counter resources",
        )
    s = report["sessions"]
    check(
        set(s) == {"positive", "neg", "liveProxyAtNative", "finalActive", "remainingPython"},
        "session schema",
    )
    p = s["positive"]
    check(
        set(p)
        == {
            "validCount",
            "scoreMax",
            "rows",
            "bytes",
            "counters",
            "scope",
            "reservationBytes",
            "proxy",
        }
        and valid_counters(p["counters"]),
        "session counters schema",
    )
    check(
        integer(p["validCount"], 1, 64)
        and p["rows"] == 64
        and bounded(p["scoreMax"], 1e-4)
        and p["scope"] == "private_structural_unverified",
        "real F1 session",
    )
    check(
        p["reservationBytes"] == 32208112
        and p["bytes"] == 1780 + 4 + 436 * 64
        and p["proxy"] == {"active": 0},
        "session allocation/proxy",
    )
    check(
        p["counters"]["dispatches"] == 6
        and p["counters"]["readbacks"] == 1
        and p["counters"]["submits"] == 1
        and p["counters"]["copies"] == 1,
        "session native",
    )
    expected_neg = {
        "softwareRefused",
        "capZero",
        "profileCap",
        "initCancelled",
        "stale",
        "foreign",
        "offset",
        "parallel",
        "closed",
        "cancel",
        "timeout",
        "loss",
        "corrupt",
        "command",
        "initCancelledInflight",
        "recovery",
    }
    check(
        set(s["neg"]) == expected_neg and all(x is True for x in s["neg"].values()),
        "real negatives",
    )
    check(s["finalActive"] == s["remainingPython"] == s["liveProxyAtNative"] == 0, "proxy cleanup")
    check(integer(report["errors"], 0, 64), "negative error bound")
    # Return only allowlisted aggregate numerical metrics and counts. No raw arrays, tokens,
    # adapter strings, paths, or private browser messages are serialized.
    return {
        "reports": reports,
        "native": totals,
        "allocations": f["allocations"],
        "session": s,
        "worker_errors": report["errors"],
    }


def main() -> None:
    receipt("source", success=False)
    pin = verify_sources()
    release = verify_dist()
    receipt("site", success=False)
    with tempfile.TemporaryDirectory(prefix="rvi03-f9-") as temp:
        site = Path(temp)
        builds = make_site(site)
        server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=site))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            receipt("browser", success=False)
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(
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
                    result = page.evaluate("""() => new Promise((resolve) => {
                      const worker=new Worker('/gate/worker.mjs',{type:'module'});
                      const timer=setTimeout(()=>{worker.terminate();resolve({success:false,stage:"browser_timeout"});},285000);
                      const done=value=>{clearTimeout(timer);worker.terminate();resolve(value);};
                      worker.onmessage=e=>done(e.data);
                      worker.onerror=()=>done({success:false,stage:"worker_event"});
                      worker.postMessage("rvi03-gate");
                    })""")
                    if not isinstance(result, dict) or result.get("success") is not True:
                        stage = result.get("stage") if isinstance(result, dict) else None
                        reason = result.get("reason") if isinstance(result, dict) else None
                        receipt(
                            "worker_failure",
                            success=False,
                            worker_stage=stage
                            if stage in STAGES | {"browser_timeout", "worker_event"}
                            else "other",
                            reason=reason if reason in REASONS else "other",
                            check_label=result.get("check")
                            if isinstance(result, dict)
                            and isinstance(result.get("check"), str)
                            and re.fullmatch(r"[A-Za-z0-9 _/-]{1,64}", result["check"])
                            else None,
                        )
                        raise RuntimeError("worker gate failed")
                    receipt("validate", success=False)
                    try:
                        summary = validate(result)
                    except RuntimeError as error:
                        label = str(error)
                        receipt(
                            "validation_failure",
                            success=False,
                            check_label=label
                            if re.fullmatch(r"[A-Za-z0-9 _/-]{1,64}", label)
                            else None,
                        )
                        raise
                    check(not errors, "page errors")
                    receipt(
                        "complete",
                        success=True,
                        software=True,
                        browser=BROWSER,
                        source_manifest=pin,
                        release=release,
                        builds=builds,
                        **summary,
                    )
                finally:
                    browser.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    main()
