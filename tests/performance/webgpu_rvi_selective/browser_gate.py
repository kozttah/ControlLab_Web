"""P04 independent real dedicated software Worker; CPU science is separate."""

from __future__ import annotations

import functools
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from playwright.sync_api import sync_playwright

from fixtures import arithmetic, fields, inputs, physical, witnesses, sha as array_sha

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
OLD = ROOT / "tests/performance/webgpu_rvi_worker"
DIST = ROOT / "web/dist"
RECEIPT = Path(os.environ["RVSP_RECEIPT"])
PRIVATE = Path(os.environ["RVSP_PRIVATE"])
PROFILE = os.environ["RVSP_PROFILE"]
SEED = int(os.environ["RVSP_SEED"])
BROWSER = "151.0.7922.34"
# FROZEN resolved from the pinned older verifier, not guessed fixture filenames.
SOURCES = {
    "web/worker/optimal_webgpu_rvi_kernel.ts",
    "web/worker/optimal_webgpu_rvi_selective.ts",
    "web/worker/optimal_webgpu_rvi_selective_session.ts",
    "web/worker/optimal_webgpu_rvi_session.ts",
    "web/worker/pyproxy_guard.ts",
    "web/bridge/protocol.ts",
    "tests/unit/f7/webgpu_rvi_selective.test.ts",
    "tests/unit/f7/webgpu_rvi_kernel_async.test.ts",
    "control_lab/core/optimal_webgpu_rvi_selective_session.py",
    "control_lab/core/optimal_webgpu_rvi_session.py",
    "control_lab/optimization/optimal_control/webgpu_rvi_reference.py",
    "control_lab/optimization/optimal_control/webgpu_rvi_selective_precision.py",
    "control_lab/optimization/optimal_control/meshless_model.py",
    "control_lab/core/optimal_rust_contract.py",
    "control_lab/core/meshless.py",
    "tests/unit/f6/test_webgpu_rvi_reference.py",
    "tests/unit/f6/test_webgpu_rvi_selective_precision.py",
    "tests/unit/f1/test_webgpu_rvi_selective_contract.py",
    "scripts/pyodide-assets.lock.json",
    "scripts/requirements-ci.lock",
    "scripts/requirements-browser.lock",
    "web/package-lock.json",
    "tests/performance/webgpu_rvi_worker/browser_gate.py",
    "tests/performance/webgpu_rvi_worker/worker.mjs",
    "tests/performance/webgpu_rvi_selective/browser_gate.py",
    "tests/performance/webgpu_rvi_selective/cpu_check.py",
    "tests/performance/webgpu_rvi_selective/fixtures.py",
    "tests/performance/webgpu_rvi_selective/worker.mjs",
    "tests/performance/webgpu_rvi_selective/PREREG.md",
    ".github/workflows/wg-rvi-selective-functional.yml",
}


def check(c, label):
    if not c:
        raise RuntimeError(label)


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def encode(x):
    return (json.dumps(x, allow_nan=False, separators=(",", ":")) + "\n").encode()


def receipt(stage, **data):
    body = encode(
        dict(
            stage=stage,
            profile=PROFILE,
            seed=SEED,
            scope="dedicated_worker_software_selective_teacher_only",
            **data,
        )
    )
    check(len(body) <= 49152, "receipt size")
    # Atomic same-directory replacement: outer timeout cannot truncate the last complete progress receipt.
    temp = RECEIPT.with_name(RECEIPT.name + ".progress-tmp")
    temp.write_bytes(body)
    os.replace(temp, RECEIPT)


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    check(spec is not None and spec.loader is not None, "import")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def verify_source(old):
    check(
        sha(OLD / "worker.mjs")
        == "28cf9272006d1aa134cc38a07053488eac8e35f6f0e55a416008209be15b7992",
        "native observer pin",
    )
    check(
        sha(OLD / "browser_gate.py")
        == "f653d02bc6ad2e8465939e7b7066f11b4ae3b285241f82778909dfdc0210f75a",
        "release verifier pin",
    )
    check(sha(old.FROZEN / "probe.mjs") == old.PROBE, "original comparators")
    for n, h in old.PINS.items():
        check(sha(old.FROZEN / "fixtures" / n) == h, "original fixture pin")
    names = (
        SOURCES
        | {(old.FROZEN / "probe.mjs").relative_to(ROOT).as_posix()}
        | {(old.FROZEN / "fixtures" / n).relative_to(ROOT).as_posix() for n in old.PINS}
    )
    mf = HERE / "SOURCE_SHA256.txt"
    seen = set()
    for line in mf.read_text().splitlines():
        h, n = line.split("  ", 1)
        check(n in names and n not in seen and sha(ROOT / n) == h, "source hash")
        seen.add(n)
    check(seen == names and sha(mf) == os.environ["RVSP_SOURCE_MANIFEST"], "source manifest")
    return sha(mf)


def site_setup(site, old):
    from control_lab.core.optimal_webgpu_rvi_session import _digest, _canonical

    (site / "dist").symlink_to(DIST, target_is_directory=True)
    (site / "fixtures").symlink_to(old.FROZEN / "fixtures", target_is_directory=True)
    (site / "gate").mkdir()
    (site / "index.html").write_text(
        "<!doctype html><title>F9 selective teacher software gate</title>"
    )
    native = (OLD / "worker.mjs").read_text()
    start = "class GateError extends Error"
    end = "async function rejectAs("
    check(native.count(start) == native.count(end) == 1, "observer extraction")
    pre = native[native.index(start) : native.index(end)]
    wp = site / "gate/worker.mjs"
    wp.write_text(pre + (HERE / "worker.mjs").read_text())
    probe = (old.FROZEN / "probe.mjs").read_text()
    a = "const F=Math.fround;"
    b = "// Bounded, allowlisted failure receipt"
    check(probe.count(a) == probe.count(b) == 1, "comparator extraction")
    comp = site / "gate/comparators.mjs"
    comp.write_text(
        "const STRIDE=24;\n"
        + probe[probe.index(a) : probe.index(b)]
        + "\nexport {compareFixture,compareGreedy};\n"
    )
    builds = dict(
        worker=sha(wp),
        worker_body=sha(HERE / "worker.mjs"),
        native_prelude=hashlib.sha256(pre.encode()).hexdigest(),
        comparators=sha(comp),
    )
    for label, file in (
        ("kernel", "optimal_webgpu_rvi_kernel.ts"),
        ("selective", "optimal_webgpu_rvi_selective.ts"),
        ("selective_session", "optimal_webgpu_rvi_selective_session.ts"),
        ("registry", "pyproxy_guard.ts"),
    ):
        dest = site / "gate" / (label + ".js")
        subprocess.run(
            [
                str(ROOT / "web/node_modules/.bin/esbuild"),
                str(ROOT / "web/worker" / file),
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
        builds[label] = sha(dest)
    p, split, params = inputs(PROFILE, SEED)
    snapshots = []
    for i, a in enumerate(params):
        m, raw, vec, pair = physical(p, a)
        del raw
        rep = pair[0].astype("<f8")
        residual = vec - (rep + pair[1].astype("<f8"))
        identity = dict(
            profile=PROFILE,
            seed=SEED,
            snapshot_ordinal=i,
            typed_hash=hashlib.sha256(_canonical(p.to_dict())).hexdigest(),
            split_hash=_digest(split),
            snapshot_hash=_digest(a),
            physical_hash=array_sha(vec),
            represented_hash=array_sha(rep),
            residual_hash=array_sha(residual),
            hi_lo_hash=_digest(pair),
            legacy_model_hash=_digest(m),
        )
        snapshots.append(dict(model=fields(m), params=[v.tolist() for v in a], identity=identity))
    data = dict(
        profile=PROFILE,
        seed=SEED,
        raw=p.to_dict(),
        splits={k: v.tolist() for k, v in split.items()},
        snapshots=snapshots,
        reserve=62733872 if PROFILE == "ring" else 59064280,
    )
    if (PROFILE, SEED) == ("vant", 0):
        signed = tuple(a.copy() for a in params[0])
        signed[0][0, 0] = -0.0
        data["signed_zero_hash"] = _digest(signed)
    if (PROFILE, SEED) == ("ring", 9):
        data["arithmetic"] = [
            dict(label=label, packed=x.tolist()) for label, x, _, _ in arithmetic()
        ]
    if (PROFILE, SEED) == ("ring", 17):
        data["witnesses"] = []
        for layer, s, p, a, x in witnesses():
            m, _, _, pair = physical(p, a)
            data["witnesses"].append(
                dict(layer=layer, side=s, model=fields(m), physics=pair.tolist(), states=x.tolist())
            )
    path = site / "session_fixture.json"
    path.write_bytes(encode(data))
    builds["fixture"] = sha(path)
    return builds, data


class Quiet(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
        else:
            super().do_GET()

    def log_message(self, *_args):
        pass


def validate(r, d):
    check(
        r["profile"] == PROFILE and r["seed"] == SEED and r["software"] is True, "matrix identity"
    )
    check(
        r["proxies"] == r["remaining_python"] == r["native_errors"] == r["liveProxyAtNative"] == 0,
        "native cleanup",
    )
    check(
        r["allOpt"] == 20
        and 0 < r["allDiag"] <= 150
        and 0 < r["events"] <= 4096
        and len(r["reports"]) == 3,
        "native totals",
    )
    reports = []
    all_diag = 0
    for o, report in enumerate(r["reports"]):
        check(
            report["ordinal"] == o and report["identity"] == d["snapshots"][o]["identity"],
            "snapshot identity",
        )
        opt = report["optimized"]
        diag = report["diagnostic"]
        c = opt["counters"]
        dc = diag["counters"]
        sizes = [256] * 6 + ([96] if o < 2 else [])
        check(
            opt["rows"] == sizes
            and c["modelUploads"] == c["physicsUploads"] == 1
            and c["dispatches"] == 6 * len(sizes)
            and c["copies"] == 2 * len(sizes)
            and c["readbacks"] == c["submits"] == len(sizes),
            "optimized native counts",
        )
        k = 79 if PROFILE == "ring" else 70
        check(
            opt["model"] == 4 * (k + 366)
            and opt["physics"] == 8 * (k + 46)
            and c["allocatedBytes"]
            == opt["allocated"]
            == sum(
                [
                    4 + 32 * 256,
                    opt["model"],
                    112 * 256,
                    512 * 256,
                    180 * 256,
                    opt["physics"],
                    400 * 256,
                ]
            ),
            "optimized buffers",
        )
        check(
            c["allocatedBytes"] <= d["reserve"]
            and c["unresolved"] == 0
            and c["guarded"] == c["resolved"]
            and c["resolved"] + c["unguarded"] + c["terminal"] + c["noProposal"] == sum(sizes),
            "metadata counts",
        )
        check(
            c["greedyCalls"] == len(sizes)
            and c["greedyInitialScored"] == 5 * sum(sizes)
            and c["uploadBytes"] == opt["model"] + opt["physics"] + sum(4 + 24 * n for n in sizes)
            and c["downloadBytes"] == 512 * sum(sizes),
            "optimized bytes",
        )
        s = diag["chunks"]
        check(len(s) > 0 and all(type(n) is int and 1 <= n <= 256 for n in s), "diagnostic chunks")
        n = len(s)
        all_diag += n
        check(
            sum(s) == c["greedyInitialScored"] + c["greedyDescentScored"], "diagnostic full groups"
        )
        check(
            dc["modelUploads"] == 1
            and dc["readbacks"] == dc["dispatches"] == dc["submits"] == dc["copies"] == n
            and dc["uploadBytes"] == opt["model"] + sum(4 + 32 * j for j in s)
            and dc["downloadBytes"] == 96 * sum(s),
            "diagnostic counters",
        )
        lim = diag["limits"]
        check(
            len(lim) == 6
            and all(type(x) is int and x > 0 for x in lim)
            and lim[2] >= 26
            and lim[3] >= 64
            and lim[4] >= 64
            and lim[5] >= 6,
            "actual limits",
        )
        # Allowlisted fields only. Exact hashes are public model provenance, not raw data or tokens.
        reports.append(
            dict(
                ordinal=o,
                identity=report["identity"],
                optimized=dict(
                    rows=sizes,
                    allocated=opt["allocated"],
                    model=opt["model"],
                    physics=opt["physics"],
                    counters={
                        k: c[k]
                        for k in [
                            "modelUploads",
                            "physicsUploads",
                            "dispatches",
                            "submits",
                            "copies",
                            "readbacks",
                            "allocatedBytes",
                            "uploadBytes",
                            "downloadBytes",
                            "guarded",
                            "resolved",
                            "unguarded",
                            "terminal",
                            "noProposal",
                            "unresolved",
                            "greedyCalls",
                            "greedyInitialScored",
                            "greedyDescentScored",
                            "greedyInitialVjps",
                            "greedyFinalVjps",
                        ]
                    },
                ),
                diagnostic=dict(
                    chunks=s,
                    counters={
                        k: dc[k]
                        for k in [
                            "modelUploads",
                            "dispatches",
                            "submits",
                            "copies",
                            "readbacks",
                            "allocatedBytes",
                            "uploadBytes",
                            "downloadBytes",
                        ]
                    },
                    limits=lim,
                ),
            )
        )
    check(all_diag == r["allDiag"], "diagnostic total")
    extra = r["extra"]
    clean = {}
    if (PROFILE, SEED) == ("ring", 0):
        check(set(extra) == {"fixture"}, "supplement")
        t = extra["fixture"]["totals"]
        check(
            t["dispatch"] == 26
            and t["submit"] == t["map"] == 16
            and t["allocations"] == t["destroys"] == 10
            and len(extra["fixture"]["reports"]) == 4,
            "original fixture roster",
        )
        clean["fixture"] = {
            k: t[k]
            for k in (
                "dispatch",
                "submit",
                "map",
                "upload",
                "download",
                "allocations",
                "destroys",
                "pipelines",
            )
        }
    elif (PROFILE, SEED) == ("ring", 9):
        check(set(extra) == {"arithmetic"}, "supplement")
        a = extra["arithmetic"]
        check(
            [(x["label"], x["n"]) for x in a] == [("dot", 10000), ("sin", 1029), ("edge", 18)],
            "arith roster",
        )
        clean["arithmetic"] = [
            {
                k: z[k]
                for k in ("label", "n", "alloc", "upload", "download", "dispatch", "map", "limits")
            }
            for z in a
        ]
    elif (PROFILE, SEED) == ("ring", 17):
        check(set(extra) == {"witnesses"}, "supplement")
        a = extra["witnesses"]
        check(
            [(z["layer"], z["side"]) for z in a]
            == [("h", 1), ("h", -1), ("k", 1), ("k", -1), ("zero", 0), ("uncertain", 0)],
            "witness roster",
        )
        clean["witnesses"] = [
            dict(
                layer=z["layer"],
                side=z["side"],
                reason=z.get("reason"),
                guarded=z["selective"]["guarded"],
                resolved=z["selective"]["resolved"],
                unresolved=z["selective"]["unresolved"],
            )
            for z in a
        ]
    else:
        check(set(extra) == {"faults"}, "supplement")
        a = extra["faults"]
        if SEED == 0:
            check(
                set(a)
                == {
                    "cap0",
                    "capInsufficient",
                    "softwareRefused",
                    "order",
                    "stale",
                    "foreign",
                    "parallel",
                    "limitStructural",
                    "signedZero",
                },
                "refusal roster",
            )
            check(
                a["cap0"] == "resource_limit"
                and a["capInsufficient"] in ("resource_limit", "RESOURCE_LIMIT")
                and a["softwareRefused"] == "software_refused"
                and all(
                    a[k] == "unsupported_profile" for k in ("order", "stale", "foreign", "parallel")
                )
                and a["limitStructural"] is True
                and a["signedZero"] == dict(identity=True, nativeBits=True, chunk=1),
                "refusal reasons",
            )
        else:
            modes = (
                {"cancel": "cancelled", "timeout": "timeout"}
                if SEED == 9
                else {"loss": "device_lost", "metadata": "invalid_readback"}
            )
            check(set(a) == set(modes) | {"recovery"} and a["recovery"] is True, "fault roster")
            for k, v in modes.items():
                check(
                    a[k] == dict(reason=v, hit=True, remaining=0, last_completed=1), "fault result"
                )
        clean["faults"] = a
    raw = r["privateData"]
    keys = {"boundaries"}
    if (PROFILE, SEED) == ("ring", 9):
        keys.add("arithmetic")
    if (PROFILE, SEED) == ("ring", 17):
        keys.add("witnesses")
    check(set(raw) == keys and len(raw["boundaries"]) == 5, "private schema")
    private = encode(raw)
    check(len(private) <= 32 * 1024**2, "private size")
    with os.fdopen(os.open(PRIVATE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as fp:
        fp.write(private)
    return dict(
        reports=reports,
        extra_native=clean,
        optimized_calls=20,
        diagnostic_calls=all_diag,
        proxies=0,
        remaining_python=0,
        native_errors=0,
        liveProxyAtNative=0,
        events=r["events"],
    )


def main():
    check(PROFILE in ("ring", "vant") and SEED in (0, 9, 17), "matrix")
    receipt("source", success=False)
    os.environ["RVI03_RECEIPT"] = "/tmp/rvsp-old-unused.json"
    old = module(OLD / "browser_gate.py", "rvsp_old_verifier")
    manifest = verify_source(old)
    release = old.verify_dist()
    receipt("site", success=False)
    with tempfile.TemporaryDirectory(prefix="rvsp-f9-") as tmp:
        site = Path(tmp)
        builds, data = site_setup(site, old)
        server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=site))
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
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
                    page.on(
                        "console", lambda msg: errors.append(1) if msg.type == "error" else None
                    )
                    # Bounded diagnostic progress, never data or feedback to the Worker.
                    phases = {
                        "bootstrap",
                        "pyodide_loaded",
                        "teacher_init",
                        "teacher_initialized",
                        "teacher_chunk",
                        "teacher_closed",
                        "diagnostic_init",
                        "diagnostic_initialized",
                        "diagnostic_chunk",
                        "diagnostic_closed",
                        "natural_complete",
                        "fixture_start",
                        "fixture_complete",
                        "arithmetic_start",
                        "arithmetic_done",
                        "witness_start",
                        "witness_case",
                        "refusals",
                        "signed_zero",
                        "fault_cancel",
                        "fault_timeout",
                        "fault_loss",
                        "fault_metadata",
                        "recovery",
                        "complete",
                    }
                    latest = None
                    progress_open = True

                    def observe_progress(packet):
                        nonlocal latest
                        if not progress_open:
                            return
                        if not (
                            type(packet) is dict
                            and set(packet)
                            == {
                                "progress",
                                "seq",
                                "phase",
                                "ordinal",
                                "teacher",
                                "diagnostic",
                                "extra",
                                "events",
                                "elapsed_ms",
                            }
                            and packet["progress"] is True
                            and type(packet["phase"]) is str
                            and packet["phase"] in phases
                            and all(
                                type(packet[k]) is int and lo <= packet[k] <= hi
                                for k, lo, hi in (
                                    ("seq", 1, 96),
                                    ("ordinal", -1, 2),
                                    ("teacher", 0, 20),
                                    ("diagnostic", 0, 150),
                                    ("extra", 0, 6),
                                    ("events", 0, 4096),
                                    ("elapsed_ms", 0, 285000),
                                )
                            )
                            and (
                                latest is None
                                or (
                                    packet["seq"] == latest["seq"] + 1
                                    and all(
                                        packet[k] >= latest[k]
                                        for k in ("teacher", "diagnostic", "events", "elapsed_ms")
                                    )
                                )
                            )
                            and (latest is not None or packet["seq"] == 1)
                        ):
                            errors.append(1)
                            return
                        latest = dict(packet)
                        # Remains useful if the outer fixed 300s timeout kills the process.
                        receipt(
                            "worker_progress",
                            success=False,
                            source_manifest=manifest,
                            progress=latest,
                        )

                    page.expose_function("f9Progress", observe_progress)
                    page.goto(f"http://127.0.0.1:{server.server_port}/index.html")
                    r = page.evaluate(
                        """() => new Promise(resolve=>{const w=new Worker('/gate/worker.mjs',{type:'module'});let chain=Promise.resolve();const timer=setTimeout(()=>{w.terminate();resolve({success:false,stage:'browser_timeout'});},285000);const done=v=>{chain.then(()=>{clearTimeout(timer);w.terminate();resolve(v);},()=>{clearTimeout(timer);w.terminate();resolve({success:false,stage:'worker_event'});});};w.onmessage=e=>{if(e.data?.progress===true){chain=chain.then(()=>window.f9Progress(e.data));return;}done(e.data);};w.onerror=()=>done({success:false,stage:'worker_event'});w.postMessage('rvsp-gate');})"""
                    )
                    progress_open = False
                    if not isinstance(r, dict) or r.get("success") is not True:
                        labels = {}
                        for k in ("stage", "reason", "check"):
                            v = r.get(k) if isinstance(r, dict) else None
                            labels[k] = (
                                v
                                if isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9 _/-]{1,64}", v)
                                else None
                            )
                        rejection = r.get("rejection") if isinstance(r, dict) else None
                        arms = {
                            "cap0",
                            "capInsufficient",
                            "softwareRefused",
                            "order",
                            "stale",
                            "foreign",
                            "parallel",
                            "cancel",
                            "timeout",
                            "loss",
                            "metadata",
                        }
                        reasons = {
                            "resource_limit",
                            "RESOURCE_LIMIT",
                            "software_refused",
                            "unsupported_profile",
                            "timeout",
                            "cancelled",
                            "device_lost",
                            "invalid_readback",
                            "closed",
                            "compute_failed",
                        }
                        if not (
                            type(rejection) is dict
                            and set(rejection) == {"arm", "expected", "observed", "threw"}
                            and type(rejection["arm"]) is str
                            and rejection["arm"] in arms
                            and type(rejection["expected"]) is list
                            and 1 <= len(rejection["expected"]) <= 2
                            and all(
                                isinstance(v, str) and v in reasons for v in rejection["expected"]
                            )
                            and (
                                rejection["observed"] is None
                                or isinstance(rejection["observed"], str)
                                and rejection["observed"] in reasons | {"other"}
                            )
                            and type(rejection["threw"]) is bool
                        ):
                            rejection = None
                        receipt(
                            "worker_failure",
                            success=False,
                            worker_stage=labels["stage"],
                            reason=labels["reason"],
                            check_label=labels["check"],
                            progress=latest,
                            rejection=rejection,
                        )
                        raise RuntimeError("worker gate failed")
                    try:
                        check(not errors, "page errors/progress")
                        check(
                            latest is not None
                            and latest["phase"] == "complete"
                            and latest["teacher"] == 20
                            and latest["diagnostic"] == r["allDiag"],
                            "progress complete",
                        )
                        info = validate(r, data)
                    except RuntimeError as exc:
                        label = str(exc)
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
                        source_manifest=manifest,
                        release=release,
                        builds=builds,
                        **info,
                        progress=latest,
                    )
                finally:
                    browser.close()
        finally:
            server.shutdown()
            server.server_close()
            t.join(timeout=2)


if __name__ == "__main__":
    main()
