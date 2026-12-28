"""Small native shader canaries; no controller training or source lease."""

from __future__ import annotations
import functools
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
import shutil
import subprocess
import threading

from playwright.sync_api import sync_playwright

from derive_short import ROOT, HERE


def run_canaries(folder):
    site = folder / "native-canaries"
    site.mkdir()
    (site / "index.html").write_text("<!doctype html><meta charset=utf-8>")
    shutil.copyfile(HERE / "canary.mjs", site / "canary.mjs")
    (site / "entry.mjs").write_text(
        'import {run} from "./canary.mjs"; run().then(r=>postMessage({ok:true,r}),()=>postMessage({ok:false}));'
    )
    for src, name in (
        ("optimal_webgpu_actor_r.ts", "stock.js"),
        ("optimal_webgpu_actor_r_fused.ts", "fused.js"),
    ):
        subprocess.run(
            [
                str(ROOT / "web/node_modules/.bin/esbuild"),
                str(ROOT / "web/worker" / src),
                "--bundle",
                "--format=esm",
                "--platform=browser",
                "--target=es2022",
                "--legal-comments=none",
                f"--outfile={site / name}",
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
        )
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(SimpleHTTPRequestHandler, directory=site)
    )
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
                assert browser.version == "151.0.7922.34"
                page = browser.new_page()
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                # Whole evaluate bounded and fail-stop. No retries.
                result = page.evaluate(
                    "async()=>await new Promise((resolve,reject)=>{const w=new Worker('/entry.mjs',{type:'module'});const done=(f,x)=>{clearTimeout(t);w.terminate();f(x)};const t=setTimeout(()=>done(reject,Error('canary_timeout')),120000);w.onerror=()=>done(reject,Error('canary_worker'));w.onmessage=e=>e.data?.ok?done(resolve,e.data.r):done(reject,Error('canary_failure'));})"
                )
                assert result["software"] is result["cleanup"] is True
                assert set(result["results"]) == {"zero", "positive", "flag"}
                return result
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
