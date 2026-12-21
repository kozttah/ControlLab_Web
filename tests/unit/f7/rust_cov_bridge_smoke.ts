/** Test-only Worker entry. Bundle only in a disposable release server for COV12 smoke. */
import { OptimalWasmRuntime } from "../../../web/worker/optimal_wasm_runtime.ts";
import { openMeshlessWasmBridge, MESHLESS_WASM_PYTHON_ADAPTER } from "../../../web/worker/meshless_wasm.ts";
import { SCIENTIFIC_WASM_PYTHON_ADAPTER, STAGE_KERNELS_PYTHON_ADAPTER } from "../../../web/worker/scientific_wasm.ts";

self.onmessage = async (event: MessageEvent<string>) => {
  const url = new URL("./pyodide/pyodide.mjs", self.location.href).href;
  const {loadPyodide} = await import(url);
  const py = await loadPyodide({indexURL: new URL("./pyodide/",self.location.href).href});
  await py.loadPackage(["numpy","scipy",new URL("./wheels/control_lab-1.0.0-py3-none-any.whl",self.location.href).href]);
  const runtime = new OptimalWasmRuntime();
  await runtime.load({wasmUrl:new URL("./wasm/optimal_control_rust.wasm",self.location.href).href});
  const opts = { taskId:"cov12-private" };
  runtime.beginTask(opts.taskId);
  const scientific=runtime.openScientificBridge(opts);
  // The disposable fixture also witnesses existing retained-domain transport.
  const meshless=openMeshlessWasmBridge(runtime,opts,false,true);
  let sink;
  try {
    if (!scientific) throw new Error("Missing scientific ABI");
    py.globals.set("_cl_scientific_bridge",scientific);
    py.globals.set("_cl_meshless_bridge",meshless);
    for (const source of [MESHLESS_WASM_PYTHON_ADAPTER,SCIENTIFIC_WASM_PYTHON_ADAPTER,STAGE_KERNELS_PYTHON_ADAPTER]) {
      (await py.runPythonAsync(source)).destroy();
    }
    self.postMessage({ready:true});
    sink=await py.runPythonAsync(event.data);
    self.postMessage({result:JSON.parse(sink),scientific:scientific.counts(),
      critic:meshless.counts("critic"),actor:meshless.counts("actor")});
  } catch (error) {
    self.postMessage({error:String(error)});
  } finally {
    py.globals.delete("_cl_stage_kernels"); py.globals.delete("_cl_scientific_kernels");
    py.globals.delete("_cl_meshless_kernels"); py.globals.delete("_cl_meshless_bridge");
    py.globals.delete("_cl_scientific_bridge");
    meshless.close(); scientific?.close(); runtime.endTask(opts.taskId); runtime.dispose();
  }
};
