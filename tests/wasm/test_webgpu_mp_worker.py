"""F9 MP03: built Worker, real Pyodide wheel and native WebGPU calls.

Explicit software adapter: functional execution only. No public MP route, no
hardware performance claim, no full MP04 scientific qualification.
"""

from __future__ import annotations

import functools
import hashlib
import json
import os
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import numpy as np
import pytest
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from control_lab.core.meshless import MeshlessProblem
from control_lab.optimization.optimal_control.meshless_gpi import _network_from_weights
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from tests.performance.meshless_worker_perf import fixture

ROOT = Path(__file__).resolve().parents[2]
DIST = ROOT / "web/dist"
FROZEN = "f0873d1635cb97447292dba3edfdc2ad0d4558849441907e2730fd465c09d4e1"

ENTRY = r"""
// Register first and stop propagation so the shipped bundle's own listener
// remains installed but cannot consume the independent diagnostic envelope.
self.addEventListener("message",async (event)=>{
 event.stopImmediatePropagation();
 const {data}=event;
 let runtime;
 let stage="bootstrap-import";
 try{
  const {PyodideWorkerRuntime}=await import("/dist/worker/pyodide_worker.js");
  stage="runtime-construct";
  const {mode,problem}=data;
  const messages=[];
  runtime=new PyodideWorkerRuntime({origin:self.location.origin,
      optimalWasmBase:self.location.origin+"/dist/",
      postMessage:message=>messages.push(message)});
  stage="runtime-init";
  await runtime.handleMessage({kind:"init",msg_id:"init",config:{
      indexURL:"/dist/pyodide/",packages:["numpy","scipy",
      "/dist/wheels/control_lab-1.0.0-py3-none-any.whl"]}});
  if(!messages.some(m=>m.kind==="init_ok"))throw Error("init");
  stage="public-reject";
  if(runtime.getCapabilities().operations.some(x=>/private.*mp|webgpu.*mp/i.test(x)))throw Error("public capability");
  messages.length=0;
  await runtime.handleMessage({kind:"private_webgpu_mp",msg_id:"exposure",problem});
  if(!messages.some(m=>m.kind==="control_error"&&m.error.code==="VALIDATION_ERROR"))throw Error("public route");
  messages.length=0;
  stage="native-wrap";
  const counters={dispatch:0,submit:0,map:0,read:0,bufferCreate:0,bufferDestroy:0,
      deviceDestroy:0,liveProxyAtNative:0,corruptions:0,losses:0,timeoutInjections:0,cancelInjections:0,
      pipelineFulfilled:0,pipelineRejected:0,errorScopeValidation:0,errorScopeOOM:0,errorScopeInternal:0,errorScopeOther:0};
  const ctl=new AbortController();
  let device; const destroyedBuffers=new WeakSet();
  const shaderModules=[]; let shaderModuleCount=0;
  function wrap(klass,method,callback){
      const p=self[klass].prototype,original=p[method];
      p[method]=function(...args){
          const count=runtime.getDiagnosticsStats().pyproxy.activeProxies;
          if(count)counters.liveProxyAtNative++;
          return callback(Reflect.apply(original,this,args),args,this);
      };
  }
  wrap("GPUAdapter","requestDevice",async p=>{
      device=await p;
      if(mode==="resource"){
          const original=device.limits;
          Object.defineProperty(device,"limits",{value:new Proxy(original,{get(t,k){
              return k==="maxStorageBufferBindingSize"?4:Reflect.get(t,k,t);
          }})});
      }
      return device;
  });
  wrap("GPUDevice","createShaderModule",r=>{
      shaderModuleCount++;
      if(shaderModules.length<8)shaderModules.push(r);
      return r;
  });
  wrap("GPUDevice","createComputePipelineAsync",p=>{
      Promise.resolve(p).then(()=>counters.pipelineFulfilled++,()=>counters.pipelineRejected++);
      return p;
  });
  wrap("GPUDevice","popErrorScope",p=>{
      Promise.resolve(p).then(e=>{
          if(e===null)return;
          if(typeof GPUValidationError!=="undefined"&&e instanceof GPUValidationError)counters.errorScopeValidation++;
          else if(typeof GPUOutOfMemoryError!=="undefined"&&e instanceof GPUOutOfMemoryError)counters.errorScopeOOM++;
          else if(typeof GPUInternalError!=="undefined"&&e instanceof GPUInternalError)counters.errorScopeInternal++;
          else counters.errorScopeOther++;
      },()=>counters.errorScopeOther++);
      return p;
  });
  wrap("GPUComputePassEncoder","dispatchWorkgroups",r=>{counters.dispatch++;return r;});
  wrap("GPUQueue","submit",r=>{
      counters.submit++;
      if(mode==="loss"&&!counters.losses){counters.losses++;device.destroy();}
      return r;
  });
  wrap("GPUBuffer","mapAsync",p=>{
      counters.map++;
      if(mode==="timeout"&&!counters.timeoutInjections){
          counters.timeoutInjections++;
          // Consume native result but hold the wrapper indefinitely; timer must handle it.
          Promise.resolve(p).catch(()=>{});
          return new Promise(()=>{});
      }
      if(mode==="cancel"&&!counters.cancelInjections){
          counters.cancelInjections++;
          Promise.resolve(p).catch(()=>{});
          queueMicrotask(()=>ctl.abort());
          return p;
      }
      return p;
  });
  wrap("GPUBuffer","getMappedRange",r=>{
      counters.read++;
      if(mode==="corrupt"&&!counters.corruptions){
          counters.corruptions++;
          new Float32Array(r)[5]=16777215;
      }
      return r;
  });
  wrap("GPUDevice","createBuffer",r=>{counters.bufferCreate++;return r;});
  wrap("GPUBuffer","destroy",(r,args,buffer)=>{
      if(!destroyedBuffers.has(buffer)){destroyedBuffers.add(buffer);counters.bufferDestroy++;}
      return r;
  });
  wrap("GPUDevice","destroy",r=>{counters.deviceDestroy++;return r;});
  if(mode==="absence")Object.defineProperty(navigator,"gpu",{value:undefined,configurable:true});
  if(mode==="public"){
      self.postMessage({publicRejected:true,counters,stats:runtime.getDiagnosticsStats()});
      return;
  }
  stage="training";
  let result=null,error=null;
  const progress=[];
  try{
      result=await runtime.runPrivateWebGpuMp(problem,{
            signal:ctl.signal,timeoutMs:10000,onProgress:e=>progress.push(e)});
  }catch(e){error={code:e.code??null,name:e.name??null,message:String(e.message??e)};}
  const after=runtime.getDiagnosticsStats();
  let retry=null;
  if(mode==="cancel"){
      stage="cancel-retry";
      // Same runtime after canceled native map: fresh session, no reused stage.
      Object.defineProperty(navigator,"gpu",{value:undefined,configurable:true});
      retry=await runtime.runPrivateWebGpuMp(problem,{timeoutMs:10000});
  }
  stage="post-result";
  // Query compilation diagnostics only after algorithm/cleanup: no wait in kernel timing.
  const compilation=[];
  for(const mod of shaderModules){
      if(compilation.length>=16)break;
      try{
          const info=await Promise.race([mod.getCompilationInfo(),
              new Promise(resolve=>setTimeout(()=>resolve(null),1000))]);
          if(info===null){compilation.push({kind:"unavailable",line:0,column:0});continue;}
          for(const m of info.messages){
              if(compilation.length>=16)break;
              if(m.type!=="error")continue;
              const category=/reserved|keyword/i.test(m.message)?"reserved":
                  /syntax|expected|unexpected|parse/i.test(m.message)?"syntax":
                  /type|conversion|overload/i.test(m.message)?"type":"other";
              compilation.push({kind:category,line:m.lineNum,column:m.linePos});
          }
      }catch{if(compilation.length<16)compilation.push({kind:"unavailable",line:0,column:0});}
  }
  self.postMessage({result,error,after,stats:runtime.getDiagnosticsStats(),counters,progress,retry,
      compilation,shaderModuleCount});
 }catch(e){self.postMessage({fatalStage:stage});}
});
"""


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


@pytest.fixture(scope="module")
def mp_site(tmp_path_factory):
    manifest = json.loads((DIST / "release-manifest.json").read_text())
    assets = manifest["assets"]
    assert len({a["path"] for a in assets}) == len(assets)
    for asset in assets:
        raw = (DIST / asset["path"]).read_bytes()
        assert len(raw) == asset["size"]
        assert hashlib.sha256(raw).hexdigest() == asset["sha256"]
    assert "worker/pyodide_worker.js" in {a["path"] for a in assets}
    site = tmp_path_factory.mktemp("f9-webgpu-mp-worker")
    (site / "dist").symlink_to(DIST, target_is_directory=True)
    (site / "index.html").write_text("<!doctype html><title>MP03 native witness</title>")
    (site / "probe.js").write_text(ENTRY)
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=site))
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.fixture(scope="module")
def mp_page(mp_site):
    with sync_playwright() as p:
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
        page.goto(mp_site + "/index.html")
        try:
            yield page
        finally:
            context.close()
            browser.close()


def problem(short=False):
    value = fixture(6, False, False, 0)
    parsed = MeshlessProblem.from_dict(value)
    raw = json.dumps(parsed.to_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    assert hashlib.sha256(raw.encode()).hexdigest() == FROZEN
    if short:
        value["training"].update(points=768, validation_points=16, updates=1)
    return value


def record_diagnostic(reply, mode, record_property):
    """Bounded numeric/typed facts only; never serialize arbitrary errors or messages."""
    if record_property is None:
        return
    error = reply.get("error")
    code = error.get("code") if isinstance(error, dict) else None
    reasons = {
        "adapter_unavailable",
        "unsupported_profile",
        "resource_limit",
        "device_lost",
        "timeout",
        "invalid_readback",
    }
    result = reply.get("result")
    p = result.get("provenance", {}) if isinstance(result, dict) else {}
    n = result.get("native", {}) if isinstance(result, dict) else {}
    native_fields = ("submissions", "readbacks", "rows")
    counter_fields = (
        "dispatch",
        "submit",
        "map",
        "read",
        "bufferCreate",
        "bufferDestroy",
        "deviceDestroy",
        "liveProxyAtNative",
        "corruptions",
        "losses",
        "timeoutInjections",
        "cancelInjections",
        "pipelineFulfilled",
        "pipelineRejected",
        "errorScopeValidation",
        "errorScopeOOM",
        "errorScopeInternal",
        "errorScopeOther",
    )

    def integer(v):
        return v if type(v) is int and 0 <= v <= 2**53 else None

    def reason_counts(values):
        counts = {key: 0 for key in sorted(reasons)}
        counts["other"] = 0
        entries = values.items() if isinstance(values, dict) else ((v, 1) for v in values)
        for value, count in entries:
            k = value if isinstance(value, str) and value in reasons else "other"
            if integer(count) is not None:
                counts[k] += count
        return counts

    diag = {
        "error": (
            code
            if code in {"CANCELLED", "RESOURCE_LIMIT", "VALIDATION_ERROR", "INTERNAL_ERROR"}
            else "other"
            if error is not None
            else None
        ),
        "status": (
            result.get("status")
            if isinstance(result, dict) and result.get("status") == "done"
            else "other"
            if result is not None
            else None
        ),
        "native": {key: integer(n.get(key)) for key in native_fields},
        "counters": {key: integer(reply.get("counters", {}).get(key)) for key in counter_fields},
        "ticketReasons": reason_counts(
            t.get("reason") for t in n.get("tickets", []) if t.get("reason") is not None
        ),
        "fallbackReasons": reason_counts(p.get("transport_fallback_reasons", [])),
        "shaderModuleCount": integer(reply.get("shaderModuleCount")),
        "compilation": [
            {
                "kind": m["kind"],
                "line": integer(m["line"]),
                "column": integer(m["column"]),
            }
            for m in reply.get("compilation", [])[:16]
            if m.get("kind") in {"reserved", "syntax", "type", "other", "unavailable"}
        ],
    }
    record_property("mp03_diag_" + mode, json.dumps(diag, sort_keys=True))


def invoke(page, mode, short=False, record_property=None):
    try:
        reply = page.evaluate(
            """data=>new Promise((resolve,reject)=>{
            const w=new Worker('/probe.js',{type:'module'});
            const timer=setTimeout(()=>{w.terminate();reject(Error('MP03_STAGE_worker-timeout'));},300000);
            const done=(f,x)=>{clearTimeout(timer);w.terminate();f(x);};
            w.onmessage=e=>done(resolve,e.data);
            w.onerror=e=>done(reject,Error('MP03_STAGE_worker-event-error'));
            w.postMessage(data);
            })""",
            {"mode": mode, "problem": problem(short)},
        )
    except PlaywrightError as error:
        # Fixed categories only. Preserve the failure, never treat it as a pass.
        message = str(error)
        stage = (
            "worker-timeout"
            if "MP03_STAGE_worker-timeout" in message
            else "worker-event-error"
            if "MP03_STAGE_worker-event-error" in message
            else "page-evaluate"
        )
        pytest.fail("MP03_STAGE_" + stage, pytrace=False)
    if "fatalStage" in reply:
        stage = reply["fatalStage"]
        allowed = {
            "bootstrap-import",
            "runtime-construct",
            "runtime-init",
            "public-reject",
            "native-wrap",
            "training",
            "cancel-retry",
            "post-result",
        }
        pytest.fail(
            "MP03_STAGE_" + (stage if isinstance(stage, str) and stage in allowed else "unknown"),
            pytrace=False,
        )
    record_diagnostic(reply, mode, record_property)
    assert reply["stats"]["pyproxy"]["activeProxies"] == 0
    assert reply["stats"]["active_request_ids"] == []
    assert reply["counters"]["liveProxyAtNative"] == 0
    return reply


def check_terminal(reply):
    assert reply["error"] is None, reply["error"]
    assert reply["after"]["pyproxy"]["activeProxies"] == 0
    terminal = reply["result"]
    assert terminal["status"] == "done"
    p, n = terminal["provenance"], terminal["native"]
    c = reply["counters"]
    assert n["submissions"] == c["submit"] == c["dispatch"]
    assert n["readbacks"] <= c["read"] <= c["map"] <= c["submit"]
    assert n["submissions"] == p["reported_gpu_submissions"]
    assert n["readbacks"] == p["reported_gpu_readbacks"]
    assert n["readbacks"] == p["accepted_observation_readbacks"]
    assert n["rows"] == p["accepted_observation_candidates"]
    ledger = n["tickets"]
    assert [t["generation"] for t in ledger] == list(range(1, len(ledger) + 1))
    assert all(len(t["critic_hash"]) == len(t["group_digest"]) == 64 for t in ledger)
    assert sum(t["submitted"] for t in ledger) == n["submissions"]
    assert sum(t["readback"] for t in ledger) == n["readbacks"]
    assert sum(t["rows"] for t in ledger if t["readback"]) == n["rows"]
    assert all(t["submitted"] and t["reason"] is None for t in ledger if t["readback"])
    assert all(t["reason"] is not None for t in ledger if not t["readback"])
    assert p["net_avoided_f64_candidates"] == (
        p["proposed"] - p["winner_replays"] - p["row_replays"] - p["group_replays"]
    )
    assert terminal["result"]["validation"]["vi_evaluations"] == p["proposed"]
    assert terminal["result"]["critic"]["weights"]
    assert terminal["result"]["vi_history"]
    # Python private provenance explicitly lacks native authentication; JS receipt
    # is independently corroborated by instrumented browser calls here, not attested hardware.
    assert p["hardware_execution_verified"] is False
    return terminal


def check_fallback(terminal, expected):
    p, n = terminal["provenance"], terminal["native"]
    assert n["readbacks"] == n["rows"] == p["accepted_observation_candidates"] == 0
    assert p["proposed"] == p["group_replays"] > 0
    assert p["net_avoided_f64_candidates"] == 0
    assert p["engine_effective"] == "python"
    assert p["precision"] == "f64_reference"
    assert expected in p["transport_fallback_reasons"]
    assert any(t["reason"] == expected for t in n["tickets"])


def check_reference_equal(a, b):
    for key in ("critic", "vi_history", "validation"):
        assert a["result"][key] == b["result"][key]


def test_mp03_real_native_positive(mp_page, record_property):
    actual = invoke(mp_page, "positive", record_property=record_property)
    terminal = check_terminal(actual)
    p, n = terminal["provenance"], terminal["native"]
    assert n["readbacks"] > 0 and n["rows"] > 0 and n["uploadBytes"] > 0
    assert n["downloadBytes"] > 0 and n["peakBufferBytes"] > 0
    assert p["winner_replays"] > 0 and p["net_avoided_f64_candidates"] > 0
    assert actual["counters"]["deviceDestroy"] > 0
    assert actual["counters"]["bufferDestroy"] == actual["counters"]["bufferCreate"] > 0
    reference = check_terminal(invoke(mp_page, "absence", record_property=record_property))
    check_fallback(reference, "adapter_unavailable")
    assert terminal["result"]["validation"] == reference["result"]["validation"]
    parsed = MeshlessProblem.from_dict(problem())
    model = MeshlessModel.from_problem(parsed)
    samples = np.concatenate(list(model.sample_splits(1536, 96, 96, 0).values()))
    prep = model.normalize_state(samples)
    networks = [
        _network_from_weights(parsed, model, "critic", q["result"]["critic"])
        for q in (terminal, reference)
    ]
    delta = np.abs(networks[0].forward(prep)[0] - networks[1].forward(prep)[0])
    assert np.max(delta) <= 0.005
    assert np.sqrt(np.mean(delta**2)) <= 0.001
    for key in (
        "submissions",
        "readbacks",
        "rows",
        "uploadBytes",
        "downloadBytes",
        "peakBufferBytes",
    ):
        record_property(key, int(n[key]))
    for key in (
        "proposed",
        "winner_replays",
        "row_replays",
        "group_replays",
        "net_avoided_f64_candidates",
    ):
        record_property(key, int(p[key]))
    record_property("max_value_delta", float(np.max(delta)))
    record_property("rms_value_delta", float(np.sqrt(np.mean(delta**2))))


@pytest.fixture(scope="module")
def exact_short(mp_page):
    result = check_terminal(invoke(mp_page, "absence", short=True))
    check_fallback(result, "adapter_unavailable")
    return result


@pytest.mark.parametrize(
    ("mode", "reason", "marker"),
    [
        ("resource", "resource_limit", None),
        ("corrupt", "invalid_readback", "corruptions"),
        ("loss", "device_lost", "losses"),
        ("timeout", "timeout", "timeoutInjections"),
    ],
)
def test_mp03_typed_fallback(mp_page, exact_short, mode, reason, marker, record_property):
    reply = invoke(mp_page, mode, short=True, record_property=record_property)
    terminal = check_terminal(reply)
    check_fallback(terminal, reason)
    check_reference_equal(terminal, exact_short)
    if marker:
        assert reply["counters"][marker] == 1
        assert reply["counters"]["submit"] > 0
    else:
        assert reply["counters"]["submit"] == 0
    assert reply["counters"]["deviceDestroy"] > 0
    assert reply["counters"]["bufferDestroy"] == reply["counters"]["bufferCreate"]


def test_mp03_cancel_late_and_retry(mp_page, exact_short, record_property):
    reply = invoke(mp_page, "cancel", short=True, record_property=record_property)
    assert reply["result"] is None
    assert reply["error"]["code"] == "CANCELLED"
    assert reply["after"]["pyproxy"]["activeProxies"] == 0
    assert reply["counters"]["cancelInjections"] == 1
    assert reply["counters"]["submit"] > 0
    assert reply["counters"]["deviceDestroy"] > 0
    assert reply["counters"]["bufferDestroy"] == reply["counters"]["bufferCreate"]
    assert reply["retry"]["status"] == "done"
    check_fallback(reply["retry"], "adapter_unavailable")
    check_reference_equal(reply["retry"], exact_short)


def test_mp03_no_public_route(mp_page):
    reply = invoke(mp_page, "public", short=True)
    assert reply["publicRejected"]
    assert reply["counters"]["submit"] == 0
