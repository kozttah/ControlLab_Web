"""One case only with exact A1 inputs; no native run on import."""

from __future__ import annotations
import functools
from http.server import ThreadingHTTPServer
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from browser_gate import Handler, pack as a1_pack  # noqa:E402
from check_receipt import roster, pins as parent_pins  # noqa:E402
from fixtures import canonical, sha  # noqa:E402
from labels import LABELS  # noqa:E402
from source_gate_diag import verify  # noqa:E402
from derive import derive  # noqa:E402
from check import check, check_result, check_partial, pins, need  # noqa:E402

LABELS = LABELS | {
    "diagnostic_roster",
    "validator_unexpected",
    "classifier_disagreement",
    "probe_timeout",
    "probe_cap",
    "probe_compile",
    "probe_readback",
    "probe_chronology",
    "probe_error",
    "diagnostic_receipt",
    "diagnostic_result_keys",
    "primary_native_exact",
    "diagnostic_keys",
    "validator_consistency",
    "first_conjunct",
    "progress_class",
    "bounded_progress",
    "bounded_counts",
    "bounded_stops",
    "bounded_margins",
    "margin_range_shape",
    "margin_range",
    "probe_cleanup",
    "probe_fault",
    "probe_keys",
    "probe_value",
    "probe_native_exact",
    "diagnostic_identity",
    "a1_exact",
    "new_roster",
    "ancestor_identity",
    "manifest_row",
    "parent_worker_pin",
    "derivation_anchor",
    "reverse_anchor",
    "reverse_exact",
    "probe_shader_pin",
    "loss_network_class",
    "bounded_flags",
    "classifier_pin",
    "derived_worker_pin",
}


def safe(label):
    return label if type(label) is str and label in LABELS else "unknown"


def atom(path, obj):
    b = canonical(obj)
    need(len(b) <= 64 * 1024, "receipt_bound")
    p = path.with_suffix(".tmp")
    p.write_bytes(b)
    p.chmod(0o600)
    p.replace(path)


def pack(site, cells):
    bundles, shaders = a1_pack(site, cells)
    pp = parent_pins()
    need(
        bundles == pp["bundles"]
        and shaders == pp["shaders"]
        and sha((site / "fixture.json").read_bytes()) == pp["fixture"],
        "bundle_pin",
    )
    raw = (site / "worker.mjs").read_bytes()
    derived = derive(raw)
    need(sha(derived) == pins()["derived_worker"], "derived_worker_pin")
    (site / "worker.mjs").write_bytes(derived)
    c = (HERE / "classify.mjs").read_bytes()
    need(sha(c) == pins()["classifier"], "classifier_pin")
    # Static probe WGSL bytes are independently pinned; no native generation.
    s = re.search(rb"export const PROBE_SHADER=\x60(.*?)\x60;", c, re.S)
    need(s is not None and sha(s.group(1)) == pins()["probe_shader"], "probe_shader_pin")
    (site / "classify.mjs").write_bytes(c)
    (site / "pins.json").write_bytes(canonical(pp))
    return bundles


def run(site):
    # Identical software browser args to A1. Only difference is fixed case 9
    # and 20s additional diagnostic probe budget after original readback.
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
                need(browser.version == "151.0.7922.34", "browser_pin")
                page = browser.new_page()
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                need(page.evaluate("isSecureContext&&crossOriginIsolated"), "secure_context")
                return page.evaluate(
                    """async()=>await new Promise(resolve=>{const w=new Worker('/worker.mjs',{type:'module'});let end=false,phase=false,primary=null;const done=x=>{if(end)return;end=true;clearTimeout(t);w.terminate();resolve(primary===null?x:{...x,primary});};let t=setTimeout(()=>done({ok:false,label:'worker_timeout'}),110000);w.onerror=()=>done({ok:false,label:'worker_error'});w.onmessage=e=>{if(e.data?.diagnostic_phase==='probe'&&!phase){phase=true;primary=e.data.primary;clearTimeout(t);t=setTimeout(()=>done({ok:false,label:'probe_timeout'}),20000);return;}done(e.data);};w.postMessage(9);})"""
                )
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def main():
    path = Path(os.environ["RVC_DIAG_RECEIPT"])
    r = dict(
        schema="rvc-component-diagnostic/1",
        success=False,
        stage="source",
        scope="single_cell_diagnostic_not_acceptance",
    )
    atom(path, r)
    try:
        source = verify()
        r.update(
            source=source, browser="151.0.7922.34", fixture=parent_pins()["fixture"], stage="pack"
        )
        atom(path, r)
        with tempfile.TemporaryDirectory(prefix="rvc05-diag-") as t:
            site = Path(t)
            r["bundles"] = pack(site, roster())
            r["derived_worker"] = pins()["derived_worker"]
            r["classifier"] = pins()["classifier"]
            r["stage"] = "native"
            atom(path, r)
            result = run(site)
        if type(result) is dict and "primary" in result:
            need(check_partial(result["primary"]), "diagnostic_result_keys")
            r.update(primary_record=result["primary"], stage="probe", success=False)
            atom(path, r)
        need(
            type(result) is dict and result.get("ok") is True,
            safe(result.get("label") if type(result) is dict else None),
        )
        record = result["result"]
        need(check_result(record), "diagnostic_result_keys")
        r.pop("primary_record", None)
        r.update(record=record, success=True, stage="diagnostic_complete")
        need(check(r, source), "diagnostic_receipt")
        atom(path, r)
    except Exception as e:
        r.update(success=False, failure_label=safe(str(e)))
        atom(path, r)
        raise


if __name__ == "__main__":
    main()
