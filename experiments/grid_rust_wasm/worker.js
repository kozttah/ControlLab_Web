importScripts('pyodide.js');
onmessage=async ({data:[name]})=>{
  try {
    const py=await loadPyodide({indexURL:new URL("./",location).href});
    await py.loadPackage(["numpy","scipy"]);
    py.unpackArchive(await (await fetch("source.zip")).arrayBuffer(),"zip");
    py.globals.set("case_name",name);
    const start=performance.now();
    const bytes=await (await fetch("grid.wasm")).arrayBuffer();
    const {instance}=await WebAssembly.instantiate(bytes);
    const api=instance.exports;
    const installMs=performance.now()-start;
    self.makeTable=(mode,arr)=>{
      const buf=arr.getBuffer("f64");
      try {
        const ptr=api.reserve(buf.data.length);
        new Float64Array(api.memory.buffer,ptr,buf.data.length).set(buf.data);
      } finally {buf.release()}
      return api.prepare(mode);
    };
    for(const op of ["solve","dump"]) self[op]=(...args)=>{
      const n=api[op](...args);
      return new Float64Array(api.memory.buffer,api.data(),n);
    };
    const result=JSON.parse(py.runPython("import json, bench; json.dumps(bench.run([case_name])[case_name])"));
    postMessage({...result,pyodide:py.version,installMs,bytes:bytes.byteLength,heap:api.memory.buffer.byteLength});
  } catch(e){postMessage({error:String(e)})}
};
