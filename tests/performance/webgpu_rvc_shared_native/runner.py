"""Native shared-score equivalence component; no training or timing qualification."""

from __future__ import annotations
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path.cwd()
HERE = Path(__file__).resolve().parent
OLD = ROOT / "tests/performance/webgpu_rvb_score_native"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(OLD))
from rvb_score_fixtures import build_cases, canonical, sha, wire  # noqa: E402
from rvb_score_numeric import require  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from shared_numeric import compare  # noqa: E402

BROWSER = "151.0.7922.34"
FIXTURE = "6584e40f0364da79c24cd209d91617b7469b52718cb594267205cb3e9f75fdb5"
SCORE = ROOT / "web/worker/optimal_webgpu_actor_c_term_shared.ts"
SHARED_SHA = "9e14a8e2cada3145df571ed74b39aabebe862294d893380cade6368d4ad16b7a"


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".mjs": "text/javascript",
        ".js": "text/javascript",
    }

    def end_headers(self):
        for key, value in {
            "Cross-Origin-Opener-Policy": "same-origin",
            "Cross-Origin-Embedder-Policy": "require-corp",
            "Cross-Origin-Resource-Policy": "same-origin",
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; worker-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'",
        }.items():
            self.send_header(key, value)
        super().end_headers()

    def log_message(self, *_args):
        pass


def atom(path, receipt):
    raw = canonical(receipt)
    require(len(raw) <= 512 * 1024, "receipt_bound")
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(raw)
    tmp.chmod(0o600)
    tmp.replace(path)


def pack(site, fixture):
    (site / "index.html").write_text(
        "<!doctype html><meta charset=utf-8><title>Shared score component</title>"
    )
    (site / "fixture.json").write_bytes(fixture)
    shutil.copyfile(HERE / "worker.mjs", site / "worker.mjs")
    shutil.copyfile(ROOT / "tests/performance/webgpu_rva_actor/native.mjs", site / "native.mjs")
    require(not SCORE.exists(), "overlay_collision")
    try:
        shutil.copyfile(Path(os.environ["SHARED_SOURCE"]), SCORE)
        require(sha(SCORE.read_bytes()) == SHARED_SHA, "shared_pin")
        for f, dest in (
            ("optimal_webgpu_actor_vi_score.ts", "score.js"),
            ("optimal_webgpu_actor_c_term.ts", "term.js"),
            ("optimal_webgpu_actor_c_term_shared.ts", "shared.js"),
            ("optimal_webgpu_rvi_selective.ts", "selective.js"),
        ):
            subprocess.run(
                [
                    str(ROOT / "web/node_modules/.bin/esbuild"),
                    str(ROOT / "web/worker" / f),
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
    finally:
        SCORE.unlink(missing_ok=True)
    return {p.name: sha(p.read_bytes()) for p in sorted(site.iterdir())}


def main():
    path = Path(os.environ["COMPONENT_RECEIPT"])
    receipt = dict(
        schema="rvc-shared-component/1",
        success=False,
        stage="preflight",
        source=os.environ["CANDIDATE_SHA"],
        shared_commit=os.environ["SHARED_COMMIT"],
        diagnostic_commit=os.environ["GITHUB_SHA"],
        browser=BROWSER,
        hardware=False,
        training=False,
        records=[],
    )
    atom(path, receipt)
    try:
        cells = build_cases()
        raw = canonical(wire(cells))
        require(sha(raw) == FIXTURE and len(cells) == 8, "fixture_pin")
        receipt.update(stage="pack", fixture_sha256=sha(raw))
        atom(path, receipt)
        with tempfile.TemporaryDirectory(prefix="rvc-shared-score-") as tmp:
            site = Path(tmp)
            receipt["bundles"] = pack(site, raw)
            receipt["stage"] = "native"
            atom(path, receipt)
            server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=site))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    for i, c in enumerate(cells):
                        receipt["current_cell"] = c["name"]
                        atom(path, receipt)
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
                                "secure_worker",
                            )
                            result = page.evaluate(
                                """i=>new Promise(resolve=>{const w=new Worker('/worker.mjs',{type:'module'});let ended=false;const end=x=>{if(ended)return;ended=true;clearTimeout(timer);w.terminate();resolve(x)};const timer=setTimeout(()=>end({ok:false,label:'worker_timeout'}),360000);w.onerror=()=>end({ok:false,label:'worker_error'});w.onmessage=e=>end(e.data);w.postMessage(i)})""",
                                i,
                            )
                            require(type(result) is dict, "result_type")
                            if result.get("ok") is not True:
                                label = result.get("label")
                                require(
                                    False,
                                    label
                                    if type(label) is str
                                    and re.fullmatch(r"[a-zA-Z0-9_.+-]{1,96}", label)
                                    else "worker_failure",
                                )
                            record = result["result"]
                            summary = compare(c, record)
                            summary.update(
                                name=c["name"],
                                comparison=record["comparison"],
                                native=record["native"],
                            )
                            receipt["records"].append(summary)
                            atom(path, receipt)
                        finally:
                            browser.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)
        require(len(receipt["records"]) == 8, "complete_roster")
        receipt.update(success=True, stage="complete")
        receipt.pop("current_cell", None)
        atom(path, receipt)
        return 0
    except Exception as exc:
        label = str(exc)
        receipt["failure"] = (
            label if re.fullmatch(r"[a-zA-Z0-9_.+ -]{1,96}", label) else type(exc).__name__
        )
        atom(path, receipt)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
