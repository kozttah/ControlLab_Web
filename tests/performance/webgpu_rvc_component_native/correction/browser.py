"""Original A1 native component gate, irreversibly restricted to one cell."""

from __future__ import annotations

import functools
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(HERE.parent))
from browser_gate import Handler, pack as a1_pack  # noqa: E402
from fixtures import canonical, sha  # noqa: E402
from check_receipt import roster, pins as parent_pins, BROWSER  # noqa: E402
from labels import LABELS  # noqa: E402
from derive import derive  # noqa: E402
from check import compare_native, fixture, pins, check, need, SCOPE  # noqa: E402
from source_gate_d2 import verify  # noqa: E402

LABELS = LABELS | {
    "parent_worker_pin",
    "reverse_seam",
    "reverse_exact",
    "state_append_only",
    "ancestor_identity",
    "fixed_cell",
    "diagnostic_roster",
    "endpoint_exact",
    "reverse_shader",
    "unexpected_shader_seam",
    "derived_worker_pin",
}


def safe(label):
    return label if type(label) is str and label in LABELS else "unknown"


def atom(path, obj):
    b = canonical(obj)
    need(len(b) <= 65536, "receipt_bound")
    p = path.with_suffix(".tmp")
    p.write_bytes(b)
    p.chmod(0o600)
    p.replace(path)


def pack(site, cells, *, enforce=True):
    bundles, shaders = a1_pack(site, cells)
    old = parent_pins()
    need(sha((site / "fixture.json").read_bytes()) == old["fixture"], "fixture_pin")
    for n in ("derive.mjs", "native.mjs", "worker.mjs", "selective.js"):
        need(bundles[n] == old["bundles"][n], "bundle_pin")
    worker = derive((site / "worker.mjs").read_bytes())
    (site / "worker.mjs").write_bytes(worker)
    bundles["worker.mjs"] = sha(worker)
    (site / "derive_shaders.mjs").write_bytes((HERE / "derive_shaders.mjs").read_bytes())
    bundles["derive_shaders.mjs"] = sha((site / "derive_shaders.mjs").read_bytes())
    derived = json.loads(
        subprocess.check_output(["node", str(site / "derive_shaders.mjs")], cwd=ROOT)
    )
    need(derived["current"] == shaders, "shader_pin")
    need(derived["reversed"] == old["shaders"], "reverse_shader")
    result = dict(bundles=bundles, shaders=shaders)
    if enforce:
        need(result == pins(), "bundle_pin")
        (site / "pins.json").write_bytes(canonical(result))
    return result


def run(site):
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
                need(browser.version == BROWSER, "browser_pin")
                page = browser.new_page()
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                need(page.evaluate("isSecureContext&&crossOriginIsolated"), "secure_context")
                return page.evaluate(
                    """async()=>await new Promise(resolve=>{const w=new Worker('/worker.mjs',{type:'module'});let end=false;const done=x=>{if(end)return;end=true;clearTimeout(t);w.terminate();resolve(x);};const t=setTimeout(()=>done({ok:false,label:'worker_timeout'}),110000);w.onerror=()=>done({ok:false,label:'worker_error'});w.onmessage=e=>done(e.data);w.postMessage(9);})"""
                )
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def main():
    path = Path(os.environ["RVC_D2_RECEIPT"])
    r = dict(
        schema="rvc-component-d2/1",
        stage="source",
        success=False,
        scope=SCOPE,
        hardware=False,
        qualified=False,
        training=False,
    )
    atom(path, r)
    try:
        source = verify()
        c = fixture()
        r.update(source=source, browser=BROWSER, fixture=parent_pins()["fixture"], stage="pack")
        atom(path, r)
        with tempfile.TemporaryDirectory(prefix="rvc05-d2-") as tmp:
            site = Path(tmp)
            result = pack(site, roster())
            r["bundles"] = result["bundles"]
            r["stage"] = "native"
            atom(path, r)
            w = run(site)
        need(
            type(w) is dict and w.get("ok") is True,
            safe(w.get("label") if type(w) is dict else None),
        )
        r["stage"] = "numeric"
        atom(path, r)
        r["record"] = compare_native(c, w["result"])
        del w
        r["stage"] = "correction_complete"
        r["success"] = True
        need(check(r, source), "receipt_independent")
        atom(path, r)
    except Exception as e:
        r.update(success=False, failure_label=safe(str(e)))
        atom(path, r)
        raise


if __name__ == "__main__":
    main()
