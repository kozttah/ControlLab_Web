"""Actual isolated-browser RVA04 software Worker gate; no hardware timing."""

from __future__ import annotations

import functools
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUTPUT = Path(os.environ["RVA_R_RECEIPT"])
BROWSER = "151.0.7922.34"
PH = ROOT / "tests/performance/webgpu_rvt_physical/pack.py"


def need(ok, label):
    if not ok:
        raise ValueError(label)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def dump(p, obj):
    payload = (
        json.dumps(obj, allow_nan=False, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()
    need(len(payload) <= 128 * 1024, "receipt_bound")
    tmp = p.with_suffix(".tmp")
    tmp.write_bytes(payload)
    tmp.chmod(0o600)
    tmp.replace(p)


def manifest():
    mf = HERE / "SOURCE_SHA256.txt"
    for row in mf.read_text().splitlines():
        expected, name = row.split("  ", 1)
        p = ROOT / name
        need(
            re.fullmatch("[0-9a-f]{64}", expected) and p.is_file() and sha(p) == expected,
            "source_manifest",
        )
    return sha(mf)


def build(site):
    release = ROOT / "web/dist"
    subprocess.run(
        [sys.executable, "scripts/build_release.py", "--verify"],
        cwd=ROOT,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    mf = release / "release-manifest.json"
    release_hash = sha(mf)
    for row in json.loads(mf.read_text())["assets"]:
        p = release / row["path"]
        need(
            p.stat().st_size == row["size"] and sha(p) == row["sha256"],
            "release_manifest",
        )
    shutil.copytree(release, site / "dist")
    for name in ("numeric.py", "worker_reference.py", "native.mjs", "worker.mjs"):
        shutil.copyfile(HERE / name, site / name)
    subprocess.run(
        [
            str(ROOT / "web/node_modules/.bin/esbuild"),
            str(ROOT / "web/worker/optimal_webgpu_actor_r.ts"),
            "--bundle",
            "--format=esm",
            "--platform=browser",
            "--target=es2022",
            "--legal-comments=none",
            f"--outfile={site / 'actor.js'}",
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    # Reuse only the accepted F9 fixture constructor. No new model or label
    # from the GPU implementation. Original DTO and initial hash unmodified.
    s = importlib.util.spec_from_file_location("_rva_ph_fixture", PH)
    need(s and s.loader, "fixture_loader")
    f = importlib.util.module_from_spec(s)
    s.loader.exec_module(f)
    raw = f.fixture(ROOT)["q01"]["raw"]
    need(
        hashlib.sha256(
            json.dumps(
                raw,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
                allow_nan=False,
            ).encode()
        ).hexdigest()
        == "e16f4fa97618341e1da4e98820ca220e9aa555c820f8266c07db62323d92759e",
        "fixture_identity",
    )
    dump(site / "fixture.json", raw)
    (site / "index.html").write_text(
        "<!doctype html><meta charset=utf-8><title>RVA04 private software gate</title><p>private diagnostic</p>"
    )
    return {
        "release_manifest_sha256": release_hash,
        "fixture_file_sha256": sha(site / "fixture.json"),
        "actor_bundle_sha256": sha(site / "actor.js"),
    }


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".mjs": "text/javascript",
        ".js": "text/javascript",
        ".wasm": "application/wasm",
    }

    def end_headers(self):
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'unsafe-eval' 'wasm-unsafe-eval'; worker-src 'self' blob:; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'",
        )
        super().end_headers()

    def log_message(self, *_args):
        pass


def check_result(r):
    need(
        r["status"] == "complete_science" and r["software"] is True and r["cleanup"] is True,
        "software_scope",
    )
    need(
        r["reference"]["critic_work"] == [40, 960, 81, 66816, 469422]
        and r["reference"]["actor_clock"] == 48
        and r["reference"]["teacher_rows"] == [1536, 1534, 10782],
        "stock_work",
    )
    need(
        r["admission"] == {"software_refused": True, "cap_minus_one_refused": True},
        "admission",
    )
    for lane, audit in (("lean", False), ("audit", True)):
        a = r[lane]
        need(
            len(a["epochs"]) == 2 and a["modeled_bytes"] == (8474336 if audit else 3088736),
            "modeled_inventory",
        )
        c = a["counters"]
        need(
            (
                c["epochs"],
                c["batches"],
                c["updates"],
                c["skipped"],
                c["dispatches"],
                c["maps"],
                c["teacherUploads"],
            )
            == (2, 48, 48, 0, 338 if audit else 242, 4 if audit else 2, 1),
            "work_counts",
        )
        for i, e in enumerate(a["epochs"], 1):
            n = e["native"]
            b = e["commit"]
            need(
                e["ticket_refusals"] == {"stale": True, "foreign": True, "parallel": True},
                "actual_worker_ticket_refusals",
            )
            need(
                n["dispatches"] == (169 if audit else 121)
                and n["maps"] == (2 if audit else 1)
                and n["uploaded"] == 6392
                and n["downloaded"] == (454272 if audit else 5472),
                "native_epoch_counts",
            )
            need(
                b["commit"]["epoch"] == i
                and b["commit"]["clock"] == i * 24
                and b["pack_sha256"] == n["pack_sha"]
                and b["audit_sha256"] == n["audit_sha"],
                "native_commit",
            )
            need(re.fullmatch("[0-9a-f]{64}", n["pack_sha"]), "pack_hash")
            if audit:
                d = b["scientific"]
                need(
                    d["epoch"] == i
                    and d["clock"] == i * 24
                    and d["rows"] == 1534
                    and d["batches"] == 24
                    and d["pack_sha256"] == n["pack_sha"]
                    and d["audit_sha256"] == n["audit_sha"],
                    "science_epoch",
                )
                need(
                    all(
                        d["reference_masks"][k]["sign_far_disagreements"] == 0
                        for k in ("raw64", "represented64", "ordered32")
                    ),
                    "mask_far",
                )
            else:
                need(
                    b["scientific"] is None and n["audit_sha"] is None,
                    "lean_no_diagnostics",
                )
    for x, y in zip(r["lean"]["epochs"], r["audit"]["epochs"], strict=True):
        need(
            x["native"]["pack_sha"] == y["native"]["pack_sha"]
            and x["commit"]["commit"]["network_sha256"] == y["commit"]["commit"]["network_sha256"],
            "audit_lean_equivalence",
        )
    modes = {
        "unknown_flag": "invalid_readback",
        "nan_pack": "invalid_readback",
        "cancel": "cancelled",
        "loss": "device_lost",
        "timeout": "timeout",
    }
    need(set(r["faults"]) == set(modes), "fault_roster")
    for mode, reason in modes.items():
        need(
            r["faults"][mode]
            == {
                "reason": reason,
                "retained_epoch": 1,
                "clock": 24,
                "actual_fault": True,
            },
            "fault_outcome",
        )
    need(
        r["saturated"] == {"valid": True, "clock": 3, "skipped": 1, "loss": 4},
        "actual_zero_gradient",
    )
    need(
        r["kink"]["valid"] is True
        and r["kink"]["clock"] == 1
        and r["kink"]["masks"] == [0, 0, 1]
        and 0 <= r["kink"]["error"] <= 4.34e-5,
        "actual_near_relu",
    )


def main():
    identity = {
        "commit": git("rev-parse", "HEAD"),
        "tree": git("rev-parse", "HEAD^{tree}"),
        "source_manifest": manifest(),
    }
    need(
        git("status", "--porcelain", "--untracked-files=no") == "",
        "tracked_source_dirty",
    )
    stage = {"stage": "build", "success": False, "source": identity}
    dump(OUTPUT, stage)
    with tempfile.TemporaryDirectory(prefix="rva04-private-") as tmp:
        site = Path(tmp)
        identity.update(build(site))
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(Handler, directory=str(site))
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f"http://127.0.0.1:{server.server_port}/"
        try:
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
                    need(browser.version == BROWSER, "browser_version")
                    page = browser.new_page()

                    # Dedicated Worker emits fixed stage only. No console, raw
                    # arrays, session capabilities, graph or trace logged.
                    def progress(_source, label):
                        need(
                            isinstance(label, str) and re.fullmatch("[a-z0-9_]{1,64}", label),
                            "stage_label",
                        )
                        stage["stage"] = label
                        dump(OUTPUT, stage)

                    page.expose_binding("rva_progress", progress)
                    page.goto(url)
                    r = page.evaluate("""async()=>{const w=new Worker('/worker.mjs',{type:'module'});
                        try{return await new Promise((resolve,reject)=>{const t=setTimeout(()=>reject(Error('page_timeout')),275000);
                          w.onmessage=e=>{const m=e.data;if(m.type==='progress'){window.rva_progress(m.stage);return;}
                           if(m.type==='complete'||m.type==='failed'){clearTimeout(t);resolve(m);}};
                          w.onerror=()=>{clearTimeout(t);reject(Error('worker_error'));};});
                        }finally{w.terminate();}}""")
                    need(r["type"] in ("failed", "complete"), "worker_schema")
                    if r["type"] == "failed":
                        for k in ("stage", "reason", "label"):
                            need(
                                isinstance(r[k], str) and re.fullmatch("[a-zA-Z0-9_]{1,80}", r[k]),
                                "failure_shape",
                            )
                        dump(
                            OUTPUT,
                            {
                                "stage": r["stage"],
                                "success": False,
                                "reason": r["reason"],
                                "label": r["label"],
                                "metrics": r.get("metrics"),
                                "source": identity,
                                "scope": "software_r2_only",
                            },
                        )
                        return 1
                    result = r["result"]
                    check_result(result)
                    dump(
                        OUTPUT,
                        {
                            "stage": "complete",
                            "success": True,
                            "scope": "isolated_r2_software_science_not_quality",
                            "hardware": False,
                            "qualified": False,
                            "source": identity,
                            "browser": BROWSER,
                            "result": result,
                        },
                    )
                    return 0
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join(timeout=5)
            server.server_close()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:
        # Preserve the latest sanitized stage; only bounded error class in log.
        print("RVA04 gate failed:", type(error).__name__, flush=True)
        sys.exit(1)
