"""One isolated native run, exactly preregistered cases, no training."""

from __future__ import annotations
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
from playwright.sync_api import sync_playwright
from fixtures import wire, canonical, sha
from numeric import compare, stock, need
from check_receipt import BROWSER, pins, roster, verify_native, check
from source_gate import verify
from labels import safe

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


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
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; worker-src 'self'; connect-src 'self'; object-src 'none';base-uri 'none';form-action 'none'",
        }.items():
            self.send_header(k, v)
        super().end_headers()

    def log_message(self, *_args):
        pass


def atom(p, r):
    raw = canonical(r)
    need(len(raw) <= 1048576, "receipt_bound")
    q = p.with_suffix(".tmp")
    q.write_bytes(raw)
    q.chmod(0o600)
    q.replace(p)


def pack(site, cells):
    (site / "index.html").write_text(
        "<!doctype html><meta charset=utf-8><title>RVC05 private components</title>"
    )
    (site / "fixture.json").write_bytes(canonical(wire(cells)))
    (site / "package.json").write_text('{"type":"module"}')
    for k, source in {
        "worker": HERE / "worker.mjs",
        "native": ROOT / "tests/performance/webgpu_rva_actor/native.mjs",
        "derive": HERE / "derive.mjs",
    }.items():
        (site / (k + ".mjs")).write_bytes(source.read_bytes())
    for k, source in {
        "selective": "optimal_webgpu_rvi_selective.ts",
        "rollout": "optimal_webgpu_actor_c_rollout.ts",
        "term": "optimal_webgpu_actor_c_term.ts",
    }.items():
        subprocess.run(
            [
                str(ROOT / "web/node_modules/.bin/esbuild"),
                "web/worker/" + source,
                "--bundle",
                "--format=esm",
                "--platform=browser",
                "--target=es2022",
                "--legal-comments=none",
                f"--outfile={site / k}.js",
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
        )
    bundle = {
        p.name: sha(p.read_bytes()) for p in sorted(site.iterdir()) if p.suffix in (".js", ".mjs")
    }
    shaders = json.loads(subprocess.check_output(["node", str(site / "derive.mjs")], cwd=ROOT))
    return bundle, shaders


def main():
    path = Path(os.environ["RVC_COMPONENT_RECEIPT"])
    r = dict(
        schema="rvc-component-native/1",
        stage="source",
        success=False,
        hardware=False,
        training=False,
        qualified=False,
        records=[],
    )
    atom(path, r)
    try:
        r["source"] = verify()
        cells = roster()
        r["fixture"] = pins()["fixture"]
        r["browser"] = BROWSER
        r["stage"] = "pack"
        atom(path, r)
        with tempfile.TemporaryDirectory(prefix="rvc05-") as temp:
            site = Path(temp)
            bundles, shaders = pack(site, cells)
            need(bundles == pins()["bundles"] and shaders == pins()["shaders"], "bundle_pin")
            (site / "pins.json").write_bytes(canonical(pins()))
            r["bundles"] = bundles
            atom(path, r)
            server = ThreadingHTTPServer(
                ("127.0.0.1", 0), functools.partial(Handler, directory=site)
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
                        need(browser.version == BROWSER, "browser_pin")
                        page = browser.new_page()
                        page.goto(f"http://127.0.0.1:{server.server_port}/")
                        need(
                            page.evaluate("isSecureContext&&crossOriginIsolated"), "secure_context"
                        )
                        for i, c in enumerate(cells):
                            r["stage"] = "native"
                            atom(path, r)
                            w = page.evaluate(
                                """async i=>await new Promise(resolve=>{const w=new Worker('/worker.mjs',{type:'module'});let end=false;const done=x=>{if(end)return;end=true;clearTimeout(t);w.terminate();resolve(x);};const t=setTimeout(()=>done({ok:false,label:'worker_timeout'}),110000);w.onerror=()=>done({ok:false,label:'worker_error'});w.onmessage=e=>done(e.data);w.postMessage(i);})""",
                                i,
                            )
                            need(
                                type(w) is dict and w.get("ok") is True,
                                safe(w.get("label") if isinstance(w, dict) else None),
                            )
                            o = w["result"]
                            r["stage"] = "numeric"
                            atom(path, r)
                            verify_native(c, o)
                            summary = compare(c, o)
                            st = stock(c)
                            r["records"].append(
                                dict(
                                    name=c["name"],
                                    summary=summary,
                                    native=o["native"],
                                    faults=o["faults"],
                                    readback_sha256=o["raw_sha256"],
                                    stock=st,
                                )
                            )
                            del w, o
                            atom(path, r)
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)
        r["stage"] = "complete"
        r["success"] = True
        need(check(r, r["source"]), "receipt_independent")
        atom(path, r)
    except Exception as exc:
        r["success"] = False
        r["failure_label"] = safe(str(exc))
        atom(path, r)
        raise


if __name__ == "__main__":
    main()
