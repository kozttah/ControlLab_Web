"""Independent I04 async boundary witness; no solver routing or physical GPU speed claim."""

from __future__ import annotations

import functools
import hashlib
import json
import os
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
from threading import Thread

import pytest
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "web/worker/optimal_webgpu_async.ts"
DIST = ROOT / "web/dist"

# This module is intentionally not a production RPC entry point. The harness bundles
# the exact audited product module, with the same esbuild target as the Worker build.
ENTRY = r"""
import { runWebGpuHints, WebGpuAsyncStage } from "SOURCE_PATH";
const counters={dispatch:0,submit:0,map:0,read:[],bufferCreate:0,bufferDestroy:0,deviceDestroy:0};
function instrument(name,method,callback){
 const p=self[name].prototype, original=p[method];
 p[method]=function(...args){const result=Reflect.apply(original,this,args);callback(result,args);return result;};
}
function batch(){
 // Distinct patterns: middle winner, incumbent tie, strict first tie, final winner.
 return {pairs:new Float32Array([0.5,0.8,0.125,0.25,0.5,0.6,
  0.5,0.5,0.25,0.5, 0.25,0.25,0.25,0.25,
  0.75,0.75,0.5,0.5,0.125,0.125]),
  offsets:new Uint32Array([0,3,5,7,10]),incumbents:new Float32Array([-1,0.125,-1,-1])};
}
function plain(result){return {...result,hints:result.hints===null?null:Array.from(result.hints)};}
async function run(mode){
 instrument('GPUComputePassEncoder','dispatchWorkgroups',()=>counters.dispatch++);
 instrument('GPUQueue','submit',()=>counters.submit++);
 instrument('GPUBuffer','mapAsync',()=>counters.map++);
 instrument('GPUBuffer','getMappedRange',result=>counters.read.push(...new Int32Array(result)));
 instrument('GPUDevice','createBuffer',()=>counters.bufferCreate++);
 instrument('GPUBuffer','destroy',()=>counters.bufferDestroy++);
 instrument('GPUDevice','destroy',()=>counters.deviceDestroy++);
 const options={timeoutMs:10000};
 if(mode==='absence')Object.defineProperty(navigator,'gpu',{value:undefined});
 if(mode==='resource'){options.maxBufferBytes=1;}
 if(mode==='preabort') {const c=new AbortController();c.abort();options.signal=c.signal;}
 if(mode==='invalid-batch'){const b=batch();b.offsets[2]=2;return {result:plain(await runWebGpuHints(b,options)),counters};}
 if(mode==='timeout') {
 options.timeoutMs=10; options.environment={dedicatedWorker:true,secureContext:true,gpu:{requestAdapter:()=>new Promise(()=>{})}};
 }
 if(mode==='loss'){
 const adapter=await navigator.gpu.requestAdapter();
 options.environment={dedicatedWorker:true,secureContext:true,gpu:{requestAdapter:async()=>({limits:adapter.limits,requestDevice:async()=>{
   const d=await adapter.requestDevice();const orig=d.createComputePipelineAsync.bind(d);const lost=d.lost;
   return new Proxy(d,{get(t,k){if(k==='createComputePipelineAsync')return async o=>{await orig(o);d.destroy();await lost;await new Promise(()=>{});};
      const value=Reflect.get(t,k,t);return typeof value==='function'?value.bind(t):value;}});
 }})}};
 }
 if(mode==='corrupt-read'){
 const original=GPUBuffer.prototype.getMappedRange;
 GPUBuffer.prototype.getMappedRange=function(...args){const b=Reflect.apply(original,this,args);new Int32Array(b)[0]=99;return b;};
 }
 if(mode==='python-certificate'){
 const pyodideUrl='/dist/pyodide/pyodide.mjs'; const {loadPyodide}=await import(pyodideUrl);
 const py=await loadPyodide({indexURL:'/dist/pyodide/'});
 await py.loadPackage(['numpy','scipy','/dist/wheels/control_lab-1.0.0-py3-none-any.whl']);
 // Read back an actual Python-built array as a JSON string; no PyProxy stays across await.
 const prepare=JSON.parse(py.runPython(`
import json
import numpy as np
from control_lab.optimization.optimal_control.reverse_gpi_rk4 import AdjointResult, CompositionInputs
from control_lab.optimization.optimal_control.webgpu_mixed_decision import certify_group
rows=[[(.5,.8),(.125,.25),(.5,.6)],[(.5,.5),(.25,.5)],[(.25,.25),(.25,.25)],[(.75,.75),(.5,.5),(.125,.125)]]
inc=[None,.125,None,None]
offsets=[0]
for row in rows:
    offsets.append(offsets[-1]+len(row))
json.dumps(dict(pairs=[v for row in rows for p in row for v in p],offsets=offsets,incumbents=[x if x is not None else -1 for x in inc]))
`));
 const b={pairs:new Float32Array(prepare.pairs),offsets:new Uint32Array(prepare.offsets),incumbents:new Float32Array(prepare.incumbents)};
 const runner=new WebGpuAsyncStage();
 let resumeCalls=0;
 const r=await runner.run(b,options,(hints,reason)=>{
  resumeCalls++;
  if(reason || !hints)throw Error('GPU required in positive Python witness');
  // Hints are plain data; exact host inputs retained inside Python; certificate/recheck
  // uses real I03 implementation and strict f64 incumbent, never the shader value.
  py.globals.set('hint_json',JSON.stringify(Array.from(hints)));
  return JSON.parse(py.runPython(`
def eval_row(row, incumbent, hint):
    calls=[]
    state=np.zeros(1)
    commands=[np.array([float(j)]) for j in range(len(row))]
    def score(state, command):
        j=int(command[0]);calls.append(j)
        g,w=row[j]
        c=g*(1-w)
        return AdjointResult(state,(w+c)*(1/(1+c)),state.copy(),command.copy(),True,False)
    score.composition=lambda _,u: CompositionInputs(*row[int(u[0])])
    previous=None if incumbent is None else AdjointResult(state,incumbent,state.copy(),state.copy(),True,False)
    choice=certify_group(score,state,commands,previous,lambda *_: hint,lambda:None)
    if choice is not None:
        return [choice.index,True,calls]
    best=-1;value=incumbent if incumbent is not None else float('inf')
    for j,u in enumerate(commands):
        candidate=score(state,u)
        if candidate.value<value:
            best,value=j,candidate.value
    return [best,False,calls]
json.dumps([eval_row(row,previous,hint) for row,previous,hint in zip(rows,inc,json.loads(hint_json),strict=True)])
`));
 });
 return {stage:{...r,hintResult:plain(r.hintResult)},resumeCalls,counters};
 }
 if(mode.startsWith('stage-')){
 const stage=new WebGpuAsyncStage();let calls=0, usedHint=null;
 const resume=(hints,reason)=>{
   calls++;usedHint=hints?Array.from(hints):null;
   if(mode==='stage-throw')throw Error('host rejected');
   if(mode==='stage-promise')return Promise.resolve(1);
   return {usedHint,reason};
 };
 if(mode==='stage-fallback')options.maxBufferBytes=1;
 if(mode==='stage-cancel'){const c=new AbortController();c.abort();options.signal=c.signal;}
 if(mode==='stage-stale'){
   const delayed={dedicatedWorker:true,secureContext:true,gpu:{requestAdapter:()=>new Promise(()=>{})}};
   const first=stage.run(batch(),{...options,environment:delayed},resume);
   const second=stage.run(batch(),options,resume);
   const a=await first,b=await second;
   return {first:{...a,hintResult:plain(a.hintResult)},second:{...b,hintResult:plain(b.hintResult)},calls,counters};
 }
 const r=await stage.run(batch(),options,resume);
 return {stage:{...r,hintResult:plain(r.hintResult)},calls,counters};
 }
 return {result:plain(await runWebGpuHints(batch(),options)),counters,worker:Object.prototype.toString.call(self)};
}
self.onmessage=async ({data})=>{try{self.postMessage(await run(data));}catch(e){self.postMessage({error:String(e)});}};
"""


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


@pytest.fixture(scope="module")
def probe_site(tmp_path_factory):
    assert SOURCE.is_file(), "exact product module required"
    manifest = json.loads((DIST / "release-manifest.json").read_text())
    for asset in manifest["assets"]:
        raw = (DIST / asset["path"]).read_bytes()
        assert len(raw) == asset["size"]
        assert hashlib.sha256(raw).hexdigest() == asset["sha256"]
    site = tmp_path_factory.mktemp("webgpu-i04-worker")
    entry = site / "entry.ts"
    entry.write_text(ENTRY.replace("SOURCE_PATH", SOURCE.as_posix()))
    (site / "dist").symlink_to(DIST, target_is_directory=True)
    (site / "index.html").write_text("<!doctype html><title>F9 asynchronous hint witness</title>")
    subprocess.run(
        [
            str(ROOT / "web/node_modules/.bin/esbuild"),
            str(entry),
            "--bundle",
            "--format=esm",
            "--platform=browser",
            "--target=es2022",
            f"--outfile={site / 'probe.js'}",
        ],
        check=True,
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=site))
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.fixture
def browser_page(probe_site):
    with sync_playwright() as p:
        # Explicit software adapter for functionality only; do not use these timings.
        browser = p.chromium.launch(
            executable_path=os.getenv("CONTROLLAB_CHROMIUM"),
            args=[
                "--enable-unsafe-webgpu",
                "--use-angle=swiftshader",
                "--enable-unsafe-swiftshader",
                "--enable-dawn-features=allow_unsafe_apis",
            ],
        )
        context = browser.new_context(service_workers="block")
        page = context.new_page()
        page.goto(probe_site + "/index.html")
        try:
            yield page
        finally:
            context.close()
            browser.close()


def invoke(page, mode):
    response = page.evaluate(
        """mode => new Promise((resolve,reject)=>{
      const worker=new Worker('/probe.js',{type:'module'});
      const timer=setTimeout(()=>{worker.terminate();reject(Error('Worker timeout'));},mode==='python-certificate'?120000:20000);
      const done=(callback,value)=>{clearTimeout(timer);worker.terminate();callback(value);};
      worker.onmessage=event=>done(resolve,event.data);
      worker.onerror=()=>done(reject,Error('Worker failed'));
      worker.postMessage(mode);
    })""",
        mode,
    )
    assert "error" not in response
    return response


def test_actual_async_gpu_worker(browser_page):
    got = invoke(browser_page, "native")
    assert got["worker"] == "[object DedicatedWorkerGlobalScope]"
    result, counters = got["result"], got["counters"]
    assert result["reason"] is None and result["hints"] == [1, -1, 0, 2]
    assert counters["dispatch"] == counters["submit"] == counters["map"] == 1
    assert counters["read"][::2] == [1, -1, 0, 2]
    assert counters["read"][1::2] == [0x5A17C0DE ^ i for i in range(4)]
    assert counters["bufferCreate"] == counters["bufferDestroy"] == 3
    assert counters["deviceDestroy"] == 1
    t = result["telemetry"]
    assert t["adapterAvailable"] and t["submissions"] == t["readbacks"] == 1
    assert t["readbackRows"] == 4
    assert t["uploadBytes"] == 132 and t["downloadBytes"] == 32
    assert t["allocatedBufferBytes"] == 196 and t["submitToMapMs"] >= 0


@pytest.mark.parametrize(
    "mode,reason",
    [
        ("absence", "adapter_unavailable"),
        ("preabort", "cancelled"),
        ("resource", "resource_limit"),
        ("invalid-batch", "unsupported_profile"),
        ("timeout", "timeout"),
        ("loss", "device_lost"),
        ("corrupt-read", "invalid_readback"),
    ],
)
def test_async_hint_failure_closed(browser_page, mode, reason):
    got = invoke(browser_page, mode)
    result = got["result"]
    assert result["reason"] == reason and result["hints"] is None
    assert result["telemetry"]["readbacks"] == result["telemetry"]["readbackRows"] == 0
    if mode == "corrupt-read":
        assert got["counters"]["submit"] == got["counters"]["map"] == 1
        assert got["counters"]["bufferCreate"] == got["counters"]["bufferDestroy"] == 3
        assert got["counters"]["deviceDestroy"] == 1


def test_stage_actual_resume(browser_page):
    got = invoke(browser_page, "stage-native")
    assert got["stage"]["outcome"] == "complete" and got["calls"] == 1
    assert got["stage"]["value"] == {"usedHint": [1, -1, 0, 2], "reason": None}


def test_stage_reference_fallback(browser_page):
    got = invoke(browser_page, "stage-fallback")
    assert got["stage"]["outcome"] == "complete" and got["calls"] == 1
    assert got["stage"]["value"] == {"usedHint": None, "reason": "resource_limit"}


@pytest.mark.parametrize(
    "mode,reason,calls",
    [
        ("stage-cancel", "cancelled", 0),
        ("stage-throw", "host_failed", 1),
        ("stage-promise", "host_failed", 1),
    ],
)
def test_stage_cannot_return_partial_or_async_value(browser_page, mode, reason, calls):
    got = invoke(browser_page, mode)
    assert got["stage"]["outcome"] == "incomplete"
    assert got["stage"]["reason"] == reason and got["calls"] == calls
    assert "value" not in got["stage"]


def test_stage_suppresses_stale_completion(browser_page):
    got = invoke(browser_page, "stage-stale")
    assert got["first"]["outcome"] == "incomplete" and got["first"]["reason"] == "stale"
    assert "value" not in got["first"] and got["calls"] == 1
    assert got["second"]["outcome"] == "complete"
    assert got["second"]["value"]["usedHint"] == [1, -1, 0, 2]
    assert got["second"]["generation"] > got["first"]["generation"]


def test_actual_python_f64_resume_in_dedicated_worker(browser_page):
    got = invoke(browser_page, "python-certificate")
    assert got["stage"]["outcome"] == "complete" and got["resumeCalls"] == 1
    result = got["stage"]["value"]
    assert [x[0] for x in result] == [1, -1, 0, 2]
    assert [x[1] for x in result] == [True, True, False, True]
    # The exact tie is not certified and needs full reference search.
    assert result[2][2][-2:] == [0, 1]
    assert got["stage"]["hintResult"]["telemetry"]["readbackRows"] == 4
