"""Actual portable-package dedicated software Worker gate (not physical speed)."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

import pytest


def mark(stage, success=False):
    # Fixed bounded engineering stage only; no logs or raw arrays.
    Path("/tmp/rvtphys-browser-status.json").write_text(
        json.dumps({"stage": stage, "success": success}) + "\n"
    )


@pytest.mark.skipif(
    not os.environ.get("RVTPH_PACKAGE"), reason="Private portable gate not requested"
)
def test_real_portable_worker(tmp_path):
    from playwright.sync_api import sync_playwright

    mark("package_extract")
    path = Path(os.environ["RVTPH_PACKAGE"])
    with zipfile.ZipFile(path) as archive:
        assert archive.testzip() is None
        archive.extractall(tmp_path)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}/"
    server = subprocess.Popen(
        [sys.executable, "serve.py", "--port", str(port)],
        cwd=tmp_path,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 30
        while True:
            try:
                with urllib.request.urlopen(url, timeout=1) as response:
                    assert response.status == 200
                    assert response.headers["Cross-Origin-Embedder-Policy"] == "require-corp"
                    break
            except OSError:
                assert server.poll() is None and time.monotonic() < deadline
                time.sleep(0.2)
        mark("browser_launch")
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
                page = browser.new_page(accept_downloads=True)
                mark("browser_initialization")
                page.goto(url)
                page.get_by_text("Pacote pronto.", exact=False).wait_for(timeout=30000)
                page.locator("#confirm").check()
                mark("physical_software_refusal")
                page.locator("#opening").click()
                page.get_by_text("Abertura não admitida;", exact=False).wait_for(timeout=120000)
                assert page.locator("#triplet").is_disabled()
                with page.expect_download() as dl:
                    page.locator("#save").click()
                result = json.loads(Path(dl.value.path()).read_text())
                assert result["opening"]["reason"] == "software_refused"
                assert result["status"] == "opening_failed"
                assert result["arms"] == [] and result["quality"] is None
                # The same served bundle, direct smoke entry (not user-visible)
                # with a separately labelled stock *software* adapter.
                mark("stock_software_u2_lean")
                smoke = page.evaluate("""async () => {
                  const fx=await fetch('/fixture.json').then(r=>r.json());
                  const w=new Worker('/worker.js',{type:'module'});
                  try{return await new Promise((resolve,reject)=>{
                    const timer=setTimeout(()=>reject(Error('software smoke timeout')),300000);
                    w.onmessage=e=>{if(e.data.type==='complete'||e.data.type==='failed'){clearTimeout(timer);resolve(e.data);}};
                    w.onerror=()=>{clearTimeout(timer);reject(Error('worker smoke failure'));};
                    w.postMessage({type:'start',engine:'software_smoke',fixture:fx.ring});
                  });}finally{w.terminate();}
                }""")
                assert smoke["type"] == "complete", smoke.get("reason")
                assert smoke["result"]["software"] is True
                assert smoke["result"]["stage"] == "software_smoke"
                n = smoke["result"]["train"]["native"]
                assert (n["teacherChunks"], n["minibatches"], n["diagnosticReads"], n["maps"]) == (
                    20,
                    48,
                    0,
                    18,
                )
                assert smoke["result"]["cleanup"] is True
                # Real Q01 CPU + real production Rust/WASM main teacher on the
                # same packaged Worker. GPU alias below tests quality plumbing
                # ONLY and is neither native GPU computation nor evidence.
                mark("q01_actual_python_rust_and_quality")
                q = page.evaluate("""async () => {
                  const fx=(await fetch('/fixture.json').then(r=>r.json())).q01;
                  function req(w,m,t){
                   return new Promise((resolve,reject)=>{
                    const timer=setTimeout(()=>done(reject,Error('request timeout')),1200000);
                    const err=()=>done(reject,Error('request failure'));
                    const cb=e=>{if(e.data.type===t)done(resolve,e.data);if(e.data.type==='failed')done(reject,Error(e.data.reason));};
                    function done(fn,v){clearTimeout(timer);w.removeEventListener('message',cb);w.removeEventListener('error',err);fn(v);}
                    w.addEventListener('message',cb);w.addEventListener('error',err);w.postMessage(m);
                   });
                  }
                  const report={},params={};
                  for(const engine of ['python','rust']){
                   const w=new Worker('/worker.js',{type:'module'});
                   try{report[engine]=(await req(w,{type:'start',engine,fixture:fx},'complete')).result;params[engine]=(await req(w,{type:'retrieve'},'snapshot')).params;}
                   finally{w.terminate();}
                  }
                  params.webgpu=params.python;
                  const q=new Worker('/worker.js',{type:'module'});
                  try{report.quality=(await req(q,{type:'quality',fixture:fx,params},'quality')).quality;}
                  finally{q.terminate();}
                  return report;
                }""")
                for engine in ("python", "rust"):
                    assert q[engine]["success"] is True
                    tr = q[engine]["train"]
                    assert (
                        tr["actual_updates"],
                        tr["clock"],
                        tr["actual_teachers"],
                        tr["origins"],
                        tr["candidates"],
                    ) == (40, 960, 81, 66816, 469422)
                assert q["rust"]["train"]["engine_report"]["engine_effective"] == "hybrid"
                assert q["rust"]["bridge_trace"]["bridge_greedy_calls"] > 0
                assert q["quality"]["rust_wasm"]["status"] == "accepted"
                assert q["quality"]["fp64_parity"]["allclose"] is True
                mark("complete_engineering", True)
            finally:
                browser.close()
    finally:
        server.terminate()
        server.wait(timeout=15)
