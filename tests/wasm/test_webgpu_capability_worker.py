"""Independent I01 functional witness; no solver routing or physical GPU speed claim."""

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
SOURCE = ROOT / "web/worker/optimal_webgpu_capability.ts"
DIST = ROOT / "web/dist"

# This module is intentionally not a production RPC entry point. The harness bundles
# the exact audited product module, with the same esbuild target as the Worker build.
ENTRY = r"""
import {probeOptimalWebGpu} from "SOURCE_PATH";
const counters = {dispatch:0, submit:0, map:0, read:[], bufferDestroy:0, deviceDestroy:0};
function instrument(name, method, callback) {
  const p = self[name].prototype;
  const original = p[method];
  p[method] = function(...args) {
    const result = Reflect.apply(original,this,args);
    callback(result,args);
    return result;
  };
}
async function run(mode){
  if (mode === 'native') {
    instrument('GPUComputePassEncoder','dispatchWorkgroups',()=>counters.dispatch++);
    instrument('GPUQueue','submit',()=>counters.submit++);
    instrument('GPUBuffer','mapAsync',()=>counters.map++);
    instrument('GPUBuffer','getMappedRange',result=>counters.read.push(...new Uint32Array(result)));
    instrument('GPUBuffer','destroy',()=>counters.bufferDestroy++);
    instrument('GPUDevice','destroy',()=>counters.deviceDestroy++);
    const result = await probeOptimalWebGpu({timeoutMs:10000});
    return {result,counters,secure:self.isSecureContext,worker:Object.prototype.toString.call(self)};
  }
  if (mode === 'native-absence') return {result:await probeOptimalWebGpu({timeoutMs:10000})};
  if (mode === 'absence') {
    // Browser fault injection, not proof of absence on a physical device.
    Object.defineProperty(navigator,'gpu',{value:undefined});
    return {result:await probeOptimalWebGpu()};
  }
  if (mode === 'cancel-pending') {
    const controller=new AbortController();
    const environment={dedicatedWorker:true,secureContext:self.isSecureContext,gpu:{requestAdapter:()=>new Promise(()=>{})}};
    const result=probeOptimalWebGpu({environment,signal:controller.signal,timeoutMs:2000});
    setTimeout(()=>controller.abort(),0);
    return {result:await result};
  }
  if (mode === 'preabort') {
    const controller=new AbortController();controller.abort();
    return {result:await probeOptimalWebGpu({signal:controller.signal})};
  }
  // Real Chromium adapter and device, with injected faults at the checked boundary.
  const adapter=await navigator.gpu.requestAdapter();
  if(!adapter) throw Error('adapter required');
  const adapterLike = {limits:adapter.limits,info:adapter.info,requestDevice:()=>adapter.requestDevice()};
  const environment={dedicatedWorker:true,secureContext:self.isSecureContext,gpu:{requestAdapter:async()=>adapterLike}};
  if (mode==='device-failure') {
    adapterLike.requestDevice=()=>Promise.reject(new Error('injected grant failure'));
  } else if (mode==='resource') {
    adapterLike.limits={maxBufferSize:15,maxStorageBufferBindingSize:16,maxStorageBuffersPerShaderStage:1,maxComputeInvocationsPerWorkgroup:4,maxComputeWorkgroupSizeX:4,maxComputeWorkgroupsPerDimension:1};
    adapterLike.requestDevice=async()=>{throw Error('must not request device');};
  } else if (mode==='loss') {
    adapterLike.requestDevice=async()=>{
      const device=await adapter.requestDevice();
      const create=device.createComputePipelineAsync.bind(device);
      const lost=device.lost;
      const proxy=new Proxy(device,{get(target,key){
        if(key==='createComputePipelineAsync')return async options=>{
          await create(options);device.destroy();await lost;await new Promise(()=>{});
        };
        const value=Reflect.get(target,key,target);return typeof value==='function'?value.bind(target):value;
      }});
      return proxy;
    };
  } else { throw Error('unknown mode'); }
  return {result:await probeOptimalWebGpu({environment,timeoutMs:10000})};
}
self.onmessage=async ({data})=>{try {self.postMessage(await run(data));} catch(error) {self.postMessage({error:String(error)});}};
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
    site = tmp_path_factory.mktemp("webgpu-i01-worker")
    entry = site / "entry.ts"
    entry.write_text(ENTRY.replace("SOURCE_PATH", SOURCE.as_posix()))
    (site / "index.html").write_text("<!doctype html><title>F9 capability witness</title>")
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
      const timer=setTimeout(()=>{worker.terminate();reject(Error('Worker timeout'));},15000);
      const done=(callback,value)=>{clearTimeout(timer);worker.terminate();callback(value);};
      worker.onmessage=event=>done(resolve,event.data);
      worker.onerror=()=>done(reject,Error('Worker failed'));
      worker.postMessage(mode);
    })""",
        mode,
    )
    assert "error" not in response
    return response


def test_real_gpu_compute_in_dedicated_worker(browser_page):
    observed = invoke(browser_page, "native")
    assert observed["secure"] is True
    assert observed["worker"] == "[object DedicatedWorkerGlobalScope]"
    assert observed["result"]["available"] is True
    assert observed["result"]["reason"] is None
    assert observed["result"]["checkedRows"] == 4
    # Independent arithmetic oracle plus native browser method observations.
    assert observed["counters"] == {
        "dispatch": 1,
        "submit": 1,
        "map": 1,
        "read": [3, 10, 17, 24],
        "bufferDestroy": 2,
        "deviceDestroy": 1,
    }


@pytest.mark.parametrize(
    "mode,reason",
    [
        ("absence", "api_unavailable"),
        ("preabort", "cancelled"),
        ("cancel-pending", "cancelled"),
        ("device-failure", "device_failed"),
        ("resource", "limits_unsupported"),
        ("loss", "device_lost"),
    ],
)
def test_worker_failure_closed(browser_page, mode, reason):
    observed = invoke(browser_page, mode)
    assert observed["result"]["available"] is False
    assert observed["result"]["reason"] == reason
    assert observed["result"]["checkedRows"] == 0


def test_native_browser_webgpu_disabled(probe_site):
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=os.getenv("CONTROLLAB_CHROMIUM"),
            args=["--disable-webgpu", "--disable-blink-features=WebGPU"],
        )
        try:
            page = browser.new_page()
            page.goto(probe_site + "/index.html")
            observed = invoke(page, "native-absence")
            assert observed["result"]["available"] is False
            assert observed["result"]["reason"] in {"api_unavailable", "adapter_unavailable"}
            assert observed["result"]["checkedRows"] == 0
        finally:
            browser.close()
