import ast
import json
from pathlib import Path
import os
from playwright.sync_api import sync_playwright
from http.server import ThreadingHTTPServer
from threading import Thread
from functools import partial
from scripts.browser_harness import ReleaseHandler, DIST


def function(file, name):
    src = Path("tests/unit/f6", file).read_text()
    return ast.get_source_segment(
        src,
        next(
            node
            for node in ast.parse(src).body
            if isinstance(node, ast.FunctionDef) and node.name == name
        ),
    )


def private_worker(python):
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(ReleaseHandler, directory=DIST))
    Thread(target=server.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ["CONTROLLAB_CHROMIUM"])
        page = browser.new_page(service_workers="block")
        page.on(
            "response", lambda response: print("HTTP", response.status, response.url, flush=True)
        )
        page.goto(f"http://127.0.0.1:{server.server_port}/probe.html")
        data = page.evaluate(
            """async source=>{
          const invoke=(cancel)=>new Promise((resolve,reject)=>{
            const w=new Worker('/cov12-private-worker.js',{type:'module'});
            w.onmessage=e=>{
              if(e.data.ready && !cancel) return;
              w.terminate(); resolve(e.data);
            };
            w.onerror=e=>{w.terminate();reject(Error(e.message))};
            w.postMessage(source);
          });
          const stopped=await invoke(true);
          if(!stopped.ready) throw Error('test Worker could not start for cancellation');
          return await invoke(false);
        }""",
            python,
        )
        browser.close()
    server.shutdown()
    print(json.dumps(data), flush=True)
    assert "error" not in data, data
    return data


def test_cov12_private():
    python = """import json
import numpy as np
from control_lab.core.meshless import MeshlessProblem
from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.core.optimal_rust_contract import compile_expression_graph
from control_lab.optimization.optimal_control import build_transport,solve_policy
from control_lab.optimization.optimal_control.rollout import rollout_policy
from control_lab.optimization.optimal_control.meshless_gpi import diagnose_meshless_actor, train_meshless_gpi
from control_lab.optimization.optimal_control.actor_loss_train import train_harmonic_vi
from control_lab.optimization.optimal_control.terminal_meshless import resolve_meshless_terminal
"""
    for file, name in [
        ("test_optimal_control_transport.py", "problem"),
        ("test_rust_cov_sim.py", "meshless"),
        ("test_rust_cov_gpi.py", "fixture"),
    ]:
        python += "\n" + function(file, name) + "\n"
    python += """
g=_cl_stage_kernels
assert set(g)=={"terminal_kernel","sim_kernels","rust_gpi_kernels","rust_direct_gpi_kernels","rust_kernels"},set(g)
p=problem(cost="1+x1^2")
tr=build_transport(p)
sol=solve_policy(p,tr)
r=rollout_policy(p,tr,sol,[.25],1,step=.0625,sim_kernels=g["sim_kernels"])
assert r.stop_reason=="target_reached" and abs(r.accumulated_cost-(.25+.25**3/3))<1e-12
m=meshless(window=1e-13)
r=diagnose_meshless_actor(m,lambda _:np.array([1.]),sim_kernels=g["sim_kernels"])
assert r["runs"][0]["arrival_time"]==.25 and r["runs"][0]["times"][-1]>.25
assert r["runs"][0]["window_completed"]
meta,actions,dx=g["terminal_kernel"](np.array([[.25],[.5]]),np.array([0.]),np.array([0.]),
    [0],np.array([[1.]]),np.array([[2.]]),[-1.],[1.],.25,True)
assert np.array_equal(actions[:,0],[-.5,-1.])
grazing=compile_expression_graph(p.dynamics,["x1","u"])
y,stage,mask=g["sim_kernels"]["sim_fn"](grazing,
    np.array([[np.nextafter(1.,0.)],[1.],[np.nextafter(1.,2.)]]),np.zeros((3,1)),np.full(3,.25),
    mode=0,substeps=1,bounds=np.array([-1.,1.,-1.,1.]))
assert mask.tolist()==[0,0,1] and y[1,0]==1.
terminal_report={}
ctx=resolve_meshless_terminal(meshless(lqr=True),terminal_kernel=g["terminal_kernel"],rust_report=terminal_report)
t=diagnose_meshless_actor(ctx,lambda _:np.array([0.0]),sim_kernels=g["sim_kernels"])
assert t["runs"][0]["reached"] and terminal_report
out={}
for mode,key in [("gpi","rust_gpi_kernels"),("direct_gpi","rust_direct_gpi_kernels")]:
    p=fixture(variant=mode)
    w=train_meshless_gpi(p,**{key:g[key]})
    assert w["actor"] and w["critic"]
    out[mode]={k:v for k,v in w.items() if "kernel_counts" in k}
dto=fixture(variant="gpi").to_dict()
dto["training_method"]="harmonic_vi"
dto["training"].update(updates=3,warmup=0,block_size=1)
dto["actor_loss"]={"pretrain":{"epochs":0,"weights":{}},"refinement":{"epochs":1,"weights":{"e":.7}},"horizon":2}
p=MeshlessProblem.from_dict(dto)
snap=train_harmonic_vi(p,critic_only=True)["critic"]
refit=train_harmonic_vi(p,critic_weights=snap,engine="rust_wasm",rust_kernels=g["rust_kernels"])
assert refit["critic"]==snap
out["score"]=refit["engine_report"]
out["sim"]=g["sim_kernels"]["counters"]
json.dumps(out,allow_nan=False)
"""
    data = private_worker(python)
    assert "error" not in data, data
    assert data["scientific"]["sim"]["calls"] and data["scientific"]["terminal"]["calls"]
    assert data["actor"]
    assert data["result"]["gpi"]["gpi_kernel_counts"]["rust_rk4_rows"] > 0
    assert data["result"]["direct_gpi"]["gpi_kernel_counts"]["rust_saved_rk4_rows"] > 0
    assert data["result"]["score"]["stages"]["actor_refine"]["rust_score_rk4_rows"] > 0
    assert data["scientific"]["sim"]["ok_rows"] < data["scientific"]["sim"]["rows"]
