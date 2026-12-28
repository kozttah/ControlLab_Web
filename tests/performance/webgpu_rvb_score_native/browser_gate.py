"""One exact independent software Worker component gate; no training or timing."""

from __future__ import annotations
import base64
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
from rvb_score_fixtures import build_cases, canonical, sha, wire  # noqa: E402
from rvb_score_numeric import compare, require  # noqa: E402
from check_receipt import (  # noqa: E402
    FIXTURE_SHA,
    BROWSER,
    BUNDLES,
    check_native,
    check_faults,
    check_native_faults,
    check_summary,
    check,
)
from source_gate import verify  # noqa: E402


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".mjs": "text/javascript",
        ".js": "text/javascript",
    }

    def end_headers(self):
        for k, v in {
            "Cross-Origin-Opener-Policy": "same-origin",
            "Cross-Origin-Embedder-Policy": "require-corp",
            "Cross-Origin-Resource-Policy": "same-origin",
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; worker-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'",
        }.items():
            self.send_header(k, v)
        super().end_headers()

    def log_message(self, *_args):
        pass


def atom(path, obj):
    raw = canonical(obj)
    require(len(raw) <= 128 * 1024, "receipt_bound")
    p = path.with_suffix(".tmp")
    p.write_bytes(raw)
    p.chmod(0o600)
    p.replace(path)


def pack(site, cells):
    (site / "index.html").write_text(
        "<!doctype html><meta charset=utf-8><title>RVB04 private software score gate</title>"
    )
    data = canonical(wire(cells))
    require(sha(data) == FIXTURE_SHA, "fixture_pin")
    (site / "fixture.json").write_bytes(data)
    shutil.copyfile(HERE / "worker.mjs", site / "worker.mjs")
    shutil.copyfile(ROOT / "tests/performance/webgpu_rva_actor/native.mjs", site / "native.mjs")
    for source, dest in (
        ("optimal_webgpu_actor_vi_score.ts", "score.js"),
        ("optimal_webgpu_rvi_selective.ts", "selective.js"),
    ):
        subprocess.run(
            [
                str(ROOT / "web/node_modules/.bin/esbuild"),
                str(ROOT / "web/worker" / source),
                "--bundle",
                "--format=esm",
                "--platform=browser",
                "--target=es2022",
                "--legal-comments=none",
                f"--outfile={site / dest}",
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
        )
    return dict(
        score=sha((site / "score.js").read_bytes()),
        selective=sha((site / "selective.js").read_bytes()),
        observer=sha((site / "native.mjs").read_bytes()),
        worker=sha((site / "worker.mjs").read_bytes()),
    )


def run_worker(site):
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=site))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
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
                require(browser.version == BROWSER, "browser_pin")
                page = browser.new_page()
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                require(
                    page.evaluate("isSecureContext&&crossOriginIsolated"),
                    "secure_worker_context",
                )
                return page.evaluate(
                    """async()=>await new Promise(resolve=>{const w=new Worker('/worker.mjs',{type:'module'});const progress=[];let closed=false;const done=x=>{if(closed)return;closed=true;clearTimeout(t);w.terminate();resolve({...x,progress});};const t=setTimeout(()=>done({ok:false,label:'worker_timeout'}),1400000);w.onerror=()=>done({ok:false,label:'worker_error'});w.onmessage=e=>{const d=e.data;if(Number.isInteger(d?.progress)){if(d.stage!=='score_cell'||d.progress!==progress.length||progress.length>=8)return done({ok:false,label:'bad_progress'});progress.push(d.progress);return;}done(d);};})"""
                )
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def main():
    path = Path(os.environ["RVB_SCORE_RECEIPT"])
    result = dict(
        schema="rvb-score-native/1",
        stage="source",
        success=False,
        software=True,
        hardware=False,
        qualified=False,
        training=False,
        records=[],
    )
    atom(path, result)
    try:
        source = verify()
        cells = build_cases()
        require(sha(canonical(wire(cells))) == FIXTURE_SHA, "fixture_pin")
        result.update(source=source, browser=BROWSER, fixture_sha256=FIXTURE_SHA, stage="pack")
        atom(path, result)
        with tempfile.TemporaryDirectory(prefix="rvb-score-") as temp:
            site = Path(temp)
            result["bundles"] = pack(site, cells)
            require(result["bundles"] == BUNDLES, "bundle_identity")
            result["stage"] = "native_worker"
            atom(path, result)
            w = run_worker(site)
        require(type(w) is dict, "worker_completion")
        progress = w.get("progress")
        require(
            type(progress) is list
            and len(progress) <= 8
            and progress == list(range(len(progress))),
            "worker_progress",
        )
        result["progress"] = progress
        if w.get("ok") is not True:
            label = w.get("label")
            require(
                False,
                label
                if type(label) is str and re.fullmatch(r"[a-zA-Z0-9_+.-]{1,64}", label)
                else "worker_completion",
            )
        require(progress == list(range(8)), "worker_completion")
        require(
            w["result"]["software"] is True and w["result"]["hardware"] is False,
            "software_only",
        )
        records = w["result"]["records"]
        require(type(records) is list and len(records) == len(cells), "native_roster")
        result["stage"] = "independent_numeric"
        atom(path, result)
        for c, r in zip(cells, records, strict=True):
            require(r["name"] == c["name"], "native_order")
            check_native(c, r["native"])
            check_faults(c["name"], r["faults"])
            check_native_faults(c, r["native_faults"])
            sb = base64.b64decode(r["score"], validate=True)
            mb = base64.b64decode(r["meta"], validate=True)
            require(sha(sb + mb) == r["native"]["readback_sha256"], "mapped_combined_hash")
            summary = compare(c, r)
            check_summary(c, summary)
            result["records"].append(
                dict(
                    name=c["name"],
                    summary=summary,
                    native=r["native"],
                    faults=r["faults"],
                    native_faults=r["native_faults"],
                )
            )
            atom(path, result)
        result.update(
            stage="complete",
            success=True,
            totals={
                "devices": 8,
                "dispatches": 8,
                "rows": 74,
                "maps": 8,
                "copies": 16,
                "unresolved": 1,
                "fd_components": 66,
                "native_fault_dispatches": 2,
                "native_fault_maps": 2,
                "native_fault_copies": 4,
            },
        )
        require(check(result, source), "independent_receipt")
        atom(path, result)
    except Exception as e:
        # Only bounded sanitized stage/label; no rows, physics/weights,
        # compiler logs, native handles or device identifiers in receipt.
        label = str(e)
        if not re.fullmatch(r"[a-zA-Z0-9_+.-]{1,64}", label):
            label = "failed"
        result["success"] = False
        result["failure_label"] = label
        atom(path, result)
        raise


if __name__ == "__main__":
    main()
