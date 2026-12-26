"""F9 isolated synthetic fixture WebGPU software-adapter functional gate."""

from __future__ import annotations

import functools
import hashlib
import http.server
import json
import math
import os
from pathlib import Path
import threading

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
OUTPUT = Path(os.environ["RESIDENT_RECEIPT"])
PIN = "a1d309386470157d9993c31acb7a27d2d9f05e231250558096a7897d5380c57e"
BROWSER = "151.0.7922.34"
ROSTER = [("ring", 405, 81), ("ring", 162, None), ("vant", 655, 131), ("vant", 150, None)]


def check(predicate: bool, label: str) -> None:
    if not predicate:
        raise RuntimeError(label)


def finite_bound(value: object, maximum: float) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value <= maximum


def receipt(stage: str, **extra: object) -> None:
    data = dict(
        stage=stage,
        source_manifest_sha256=PIN,
        scope="synthetic_isolated_functional_software_only",
        **extra,
    )
    OUTPUT.write_text(json.dumps(data, allow_nan=False, separators=(",", ":")) + "\n")


class Quiet(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        super().do_GET()

    def log_message(self, *_args):
        pass


def validate_report(r: dict, index: int) -> dict:
    label, rows, origins = ROSTER[index]
    check(r["fixture"] == label, "fixture-roster")
    a = r["all"]
    check(a["rows"] == rows and a["regretScope"] == "stage_local_no_incumbent", "rows")
    for k in ("validCandidates", "validOrigins", "gradientExcluded"):
        check(type(a[k]) is int and 0 <= a[k] <= rows, "count")
    check(
        0 < a["validOrigins"] <= a["validCandidates"]
        and 0 <= a["gradientExcluded"] < a["validCandidates"],
        "nonvacuous",
    )
    for k, limit in (
        ("maxScore", 1e-4),
        ("maxEndpoint", 1e-4),
        ("maxGradient", 1e-4),
        ("rel95", 1e-4),
        ("regretMax", 1e-4),
        ("regret95", 1e-5),
    ):
        check(finite_bound(a[k], limit), "numerical")
    g = r["greedy"]
    if origins is None:
        check(g is None, "stage")
    else:
        check(
            g["origins"] == origins
            and g["initialCandidates"] == rows
            and 0 < g["descentCandidates"] <= 3 * origins,
            "greedy-count",
        )
        for k, limit in (("actionErr", 2e-6), ("scoreErr", 1e-6), ("gradientErr", 1e-4)):
            check(finite_bound(g[k], limit), "greedy-numerical")
    c = r["counters"]
    descent = int(origins is None)
    check(c["modelUploads"] == 1 + descent and c["pipelineCreates"] == 2, "reuse")
    check(c["dispatches"] == c["readbacks"] == 4 + descent, "dispatch")
    for k in ("uploadBytes", "downloadBytes", "allocatedBytes"):
        check(type(c[k]) is int and 0 < c[k] <= 32 * 1024 * 1024, "bytes")
    return {
        "fixture": label,
        "stage": "descent" if descent else "initial",
        "all": a,
        "greedy": g,
        "counters": c,
    }


def main() -> None:
    receipt("source", success=False)
    check(
        hashlib.sha256((ROOT / "SOURCE_SHA256.txt").read_bytes()).hexdigest() == PIN,
        "source-manifest",
    )
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT))
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        receipt("browser", success=False)
        with sync_playwright() as p:
            browser = p.chromium.launch(
                executable_path=p.chromium.executable_path,
                args=[
                    "--enable-unsafe-webgpu",
                    "--use-angle=swiftshader",
                    "--enable-unsafe-swiftshader",
                    "--enable-dawn-features=allow_unsafe_apis",
                ],
            )
            try:
                check(browser.version == BROWSER, "browser-version")
                context = browser.new_context(service_workers="block")
                page = context.new_page()
                page.set_default_timeout(120_000)
                errors = []
                console_errors = []
                page.on("pageerror", lambda _e: errors.append("pageerror"))
                page.on(
                    "console",
                    lambda m: console_errors.append("console_error") if m.type == "error" else None,
                )
                page.goto(f"http://127.0.0.1:{server.server_port}/index.html")
                page.wait_for_function("typeof window.runFixtureGate === 'function'")
                receipt("software-refusal", success=False)
                witness = page.evaluate("""async () => {
                  const a = await navigator.gpu?.requestAdapter();
                  if (!a) return false;
                  const i=a.info??{};
                  return i.isFallbackAdapter===true||/swiftshader|llvmpipe|software|lavapipe|warp/i.test([i.vendor,i.architecture,i.description].join(' '));
                }""")
                check(witness is True, "software-adapter-unavailable")
                refusal = page.evaluate("() => window.runFixtureGate(false)")
                check(refusal == {"status": "adapter_unqualified", "gpu": False}, "normal-refusal")
                receipt("fixture-execution", success=False)
                page.evaluate("""() => {
                  const roster=[[GPUDevice,'createBuffer'],[GPUDevice,'createComputePipelineAsync'],[GPUQueue,'writeBuffer'],[GPUQueue,'submit'],[GPUBuffer,'mapAsync'],[GPUBuffer,'destroy']];
                  window.__residentWitness={};
                  window.__residentUncaptured=0;
                  const oldRequest=GPUAdapter.prototype.requestDevice;
                  GPUAdapter.prototype.requestDevice=async function(...args){
                    const d=await oldRequest.apply(this,args);
                    d.addEventListener('uncapturederror',()=>{window.__residentUncaptured++;});
                    return d;
                  };
                  for(const [ctor,name] of roster){
                    const proto=ctor.prototype, original=proto[name];
                    window.__residentWitness[name]=0;
                    proto[name]=function(...args){
                      window.__residentWitness[name]++;
                      return original.apply(this,args);
                    };
                  }
                }""")
                result = page.evaluate("() => window.runFixtureGate(true)")
                check(
                    result.get("status") == "complete"
                    and result.get("gpu") is True
                    and result.get("adapter") == "software_diagnostic",
                    "software-execution",
                )
                check(result.get("scope") == "isolated_fp32_functional_only_not_qualified", "scope")
                check(len(result.get("reports", [])) == 4, "roster")
                reports = [validate_report(x, i) for i, x in enumerate(result["reports"])]
                actual = page.evaluate("() => window.__residentWitness")
                check(
                    actual
                    == {
                        "createBuffer": 8,
                        "createComputePipelineAsync": 4,
                        "writeBuffer": 14,
                        "submit": 10,
                        "mapAsync": 10,
                        "destroy": 8,
                    },
                    "native-calls",
                )
                positive_errors = {
                    "page": len(errors),
                    "console": len(console_errors),
                    "uncaptured": page.evaluate("() => window.__residentUncaptured"),
                }
                check(all(x == 0 for x in positive_errors.values()), "positive-errors")
                receipt("resource-negative", success=False)
                negatives = page.evaluate("""async () => {
                  const {prepare,Resident}=await import('./resident.mjs');
                  const fixture=await (await fetch('./fixtures/wgsl-ring-initial.json')).json();
                  const d=await (await navigator.gpu.requestAdapter()).requestDevice();
                  const m=prepare(fixture.descriptor.model);
                  const caught=async f=>{try{await f();return false;}catch{return true;}};
                  let r, outputs={};
                  try {
                    outputs.cap=await caught(()=>new Resident(d,m,64,16));
                    r=new Resident(d,m,64);
                    const a=new AbortController();a.abort();
                    outputs.init_cancel=await caught(()=>r.init(a.signal));
                    await r.init();
                    outputs.reinit=await caught(()=>r.init());
                    outputs.nonfinite=await caught(()=>r.run([[NaN,0,0,0,0,0,0,0]]));
                    const inrow=[...fixture.descriptor.states[0],...fixture.descriptor.commands[0]];
                    outputs.run_cancel=await caught(()=>r.run([inrow],'all_vjp',a.signal));
                    const running=r.run([inrow]);
                    d.destroy();
                    outputs.device_loss=await caught(()=>running);
                    await d.lost;
                    outputs.closed=r.closed===true;
                    outputs.closed_run=await caught(()=>r.run([inrow]));
                    return outputs;
                  } finally {r?.close();d.destroy();}
                }""")
                check(
                    set(negatives)
                    == {
                        "cap",
                        "init_cancel",
                        "reinit",
                        "nonfinite",
                        "run_cancel",
                        "device_loss",
                        "closed",
                        "closed_run",
                    }
                    and all(x is True for x in negatives.values()),
                    "negative",
                )
                check(not errors, "pageerror")
                negative_errors = {
                    "page": len(errors),
                    "console": len(console_errors),
                    "uncaptured": page.evaluate("() => window.__residentUncaptured"),
                }
                receipt(
                    "complete",
                    success=True,
                    browser=BROWSER,
                    software=True,
                    normal_refusal=True,
                    reports=reports,
                    native_calls=actual,
                    positive_errors=positive_errors,
                    negative_errors=negative_errors,
                    negatives=negatives,
                )
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
