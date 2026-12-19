importScripts('pyodide.js');
onmessage=async ({data:[name,kind,task,seed="0"]})=>{
  try {
    const py=await loadPyodide({indexURL:new URL("./",location).href});
    await py.loadPackage(["numpy","scipy"]);
    py.unpackArchive(await (await fetch("source.zip")).arrayBuffer(),"zip");
    py.globals.set("case_name",name);
    py.globals.set("seed",Number(seed));
    let moduleBytes=0, installMs=0, memoryBytes=0, copiedBytes=0;
    if(kind!=="ref"){
      const start=performance.now();
      const bytes=await (await fetch(name+"-"+kind+".wasm")).arrayBuffer();
      moduleBytes=bytes.byteLength;
      const {instance}=await WebAssembly.instantiate(bytes);
      const api=instance.exports;
      self.compute=(op,n,h,arr)=>{
        const buf=arr.getBuffer("f64");
        try {
          copiedBytes+=buf.data.byteLength;
          if(buf.data.length>131072)throw Error("input capacity");
          new Float64Array(api.memory.buffer,api.input(),buf.data.length).set(buf.data);
        } finally {buf.release()}
        const size=api.run(op,n,h);
        if(!size)throw Error("unsupported block");
        memoryBytes=api.memory.buffer.byteLength;
        copiedBytes+=8*size;
        return new Float64Array(api.memory.buffer,api.output(),size);
      };
      py.runPython("import adapter;adapter.install()");
      installMs=performance.now()-start;
    }
    let result;
    if (task==="probe") result=py.runPython("import probe;probe.run(case_name,seed)");
    else {
      py.globals.set("small",task==="short");
      result=py.runPython("import train;train.train(case_name, 2 if small else 40, seed, True, small)");
    }
    postMessage({...JSON.parse(result),moduleBytes,installMs,memoryBytes,copiedBytes});
  } catch(e){postMessage({error:String(e)})}
}
