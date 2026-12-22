// Frozen synthetic corpus. Each input drives a separate chain of d/m integrators.
const wasmHash = "e14ac9a5e92bd35c1765c6b2aada70d9052bcd2cebf26e06f3561568f2acb76d";
const seed = 12345;
async function digest(bytes) {
  const hash = await crypto.subtle.digest("SHA-256",bytes);
  return Array.from(new Uint8Array(hash), x=>x.toString(16).padStart(2,"0")).join("");
}

function corpus(d,m,n) {
  const actions = 3**m, rows = n*actions, chain = d/m;
  const x = new Float32Array(rows*d), u = new Float32Array(rows*m);
  let rng = seed;
  for (let i=0;i<n;i++) {
    const state = Float32Array.from({length:d},()=>{
      rng = (Math.imul(1664525,rng)+1013904223)>>>0;
      return rng/2147483648-1;
    });
    for (let a=0;a<actions;a++) {
      const r = i*actions+a;
      x.set(state,r*d);
      for (let k=0;k<m;k++) u[r*m+k] = Math.floor(a/3**(m-1-k))%3-1;
    }
  }
  return {x,u,d,m,rows,chain};
}

// Exact polynomial for one RK4 step of a nilpotent linear system.
// For chain length five the exact continuous flow also has a fifth-order term.
function oracle({x,u,d,m,rows,chain}) {
  const expected = new Float64Array(rows*(d+3));
  for (let r=0;r<rows;r++) {
    for (let j=0;j<d;j++) {
      const channel = Math.floor(j/chain), end = (channel+1)*chain;
      let v = x[r*d+j], factor = 1;
      for (let k=1;k<=4 && j+k<=end;k++) {
        factor *= 0.1/k;
        v += factor*(j+k===end ? u[r*m+channel] : x[r*d+j+k]);
      }
      expected[r*(d+3)+j] = v;
    }
    // |x|<=1 and |u|<=1 imply all stages stay below 1.11. Target [1.5,1.7]^d.
    expected.set([0.1,1,0],r*(d+3)+d);
  }
  return expected;
}

async function rust(bytes,{x,u,d,m,rows,chain},boundsSpec=[-2,2,1.5,1.7]) {
  // Fresh instance per profile. No pointer survives its instance.
  const {instance:{exports:e}} = await WebAssembly.instantiate(bytes);
  function alloc(len,integer=false,fill=0) {
    const ptr = integer ? e.cl_alloc_i32(len) : e.cl_alloc_f64(len);
    if (!ptr) throw Error("Falha de alocação WASM");
    const view = ()=>new (integer?Int32Array:Float64Array)(e.memory.buffer,ptr,len);
    view().fill(fill);
    return {ptr,view};
  }
  const op=alloc(d,true,1), a=alloc(d,true), b=alloc(d,true,-1);
  const c=alloc(d), active=alloc(d,true,1), out=alloc(d,true);
  for (let j=0;j<d;j++) {
    a.view()[j] = (j+1)%chain ? j+1 : d+Math.floor(j/chain);
    out.view()[j] = j;
  }
  const bounds=boundsSpec.map(v=>alloc(d,false,v).ptr);
  const X=alloc(x.length), U=alloc(u.length), Y=alloc(x.length);
  const cost=alloc(rows), ok=alloc(rows,true), term=alloc(rows,true);
  const args=[d,m,rows,0.1,1,d,op.ptr,a.ptr,b.ptr,c.ptr,active.ptr,out.ptr,
    0,0,0,0,0,0,0,0,...bounds,X.ptr,U.ptr,Y.ptr,cost.ptr,ok.ptr,term.ptr];
  return ()=>{
    const start=performance.now();
    X.view().set(x);
    U.view().set(u);
    const ready=performance.now();
    const rc=e.cl_vi_rk4_batch(...args);
    if(rc!==0) throw Error("RK4 WASM: "+rc);
    const end=performance.now();
    const result=new Float64Array(rows*(d+3));
    const y=Y.view(), costs=cost.view(), valid=ok.view(), terminal=term.view();
    for(let r=0;r<rows;r++) {
      const off=r*(d+3);
      for(let j=0;j<d;j++) result[off+j]=y[r*d+j];
      result[off+d]=costs[r];
      result[off+d+1]=valid[r];
      result[off+d+2]=terminal[r];
    }
    return {result,totalMs:performance.now()-start,callMs:end-ready};
  };
}

function wgsl(d,m,chain,finish=null) {
  return `
@group(0) @binding(0) var<storage,read> states: array<f32>;
@group(0) @binding(1) var<storage,read> actions: array<f32>;
@group(0) @binding(2) var<storage,read_write> output: array<f32>;
alias State = array<f32,${d}>;
fn flow(x:State, r:u32) -> State {
  var v:State;
  ${Array.from({length:d},(_,j)=>`v[${j}]=${(j+1)%chain?'x['+(j+1)+']':'actions[r*'+m+'u+'+Math.floor(j/chain)+'u]'};`).join('\n')}
  return v;
}
fn step(x:State, v:State, h:f32) -> State {
  var y:State;
  ${Array.from({length:d},(_,j)=>`y[${j}]=x[${j}]+h*v[${j}];`).join('\n')}
  return y;
}
fn inside(x:State, lo:f32, hi:f32) -> bool {
  return ${Array.from({length:d},(_,j)=>`(x[${j}]>=lo && x[${j}]<=hi)`).join(' && ')};
}
@compute @workgroup_size(64)
fn main(@builtin(global_invocation_id) id:vec3u) {
  let r=id.x;
  if(r>=arrayLength(&states)/${d}u){return;}
  var x:State;
  let base=r*${d+3}u;
  for(var i=0u;i<${d}u;i++){ x[i]=states[r*${d}u+i]; }
  let a=flow(x,r);
  let s2=step(x,a,0.05);
  let b=flow(s2,r);
  let s3=step(x,b,0.05);
  let c=flow(s3,r);
  let s4=step(x,c,0.1);
  let k=flow(s4,r);
  var y:State;
  ${Array.from({length:d},(_,j)=>`y[${j}]=x[${j}]+(0.1/6.0)*(a[${j}]+2*b[${j}]+2*c[${j}]+k[${j}]);`).join('\n')}
${finish ?? `  for(var i=0u;i<${d}u;i++){ output[base+i]=y[i]; }
  let valid=inside(x,-2,2)&&inside(s2,-2,2)&&inside(s3,-2,2)&&inside(s4,-2,2)&&inside(y,-2,2);
  output[base+${d}u]=0.1;
  output[base+${d+1}u]=select(0.,1.,valid);
  output[base+${d+2}u]=select(0.,1.,inside(x,1.5,1.7)||inside(y,1.5,1.7));`}
}`;
}

async function gpu(device,{x,u,d,m,rows,chain}) {
  const B=GPUBufferUsage, size=rows*(d+3)*4;
  const make=(size,usage)=>device.createBuffer({size,usage});
  const X=make(x.byteLength,B.STORAGE|B.COPY_DST), U=make(u.byteLength,B.STORAGE|B.COPY_DST);
  const Y=make(size,B.STORAGE|B.COPY_SRC), read=make(size,B.COPY_DST|B.MAP_READ);
  const shader=wgsl(d,m,chain);
  const pipeline=await device.createComputePipelineAsync({layout:"auto",
    compute:{module:device.createShaderModule({code:shader}),entryPoint:"main"}});
  const group=device.createBindGroup({layout:pipeline.getBindGroupLayout(0),
    entries:[X,U,Y].map((buffer,binding)=>({binding,resource:{buffer}}))});
  return {shaderHash:await digest(new TextEncoder().encode(shader)),release:()=>[X,U,Y,read].forEach(b=>b.destroy()),
    run:async()=>{
      const start=performance.now();
      device.queue.writeBuffer(X,0,x);
      device.queue.writeBuffer(U,0,u);
      const encoder=device.createCommandEncoder(), pass=encoder.beginComputePass();
      pass.setPipeline(pipeline);
      pass.setBindGroup(0,group);
      pass.dispatchWorkgroups(Math.ceil(rows/64));
      pass.end();
      encoder.copyBufferToBuffer(Y,0,read,0,size);
      device.queue.submit([encoder.finish()]);
      await read.mapAsync(GPUMapMode.READ);
      const result=new Float64Array(new Float32Array(read.getMappedRange()));
      read.unmap();
      return {result,totalMs:performance.now()-start};
    }};
}

function verify(result,expected,d,tolerance) {
  if(result.length!==expected.length) throw Error("Dimensão incorreta");
  let max=0;
  for(let i=0;i<result.length;i++) {
    const error=Math.abs(result[i]-expected[i]);
    if(!Number.isFinite(error)||error>(i%(d+3)>d?0:tolerance))
      throw Error(`Divergência no índice ${i}: ${result[i]} vs ${expected[i]}`);
    max=Math.max(max,error);
  }
  return max;
}
function summary(series) {
  const [firstMs,...warmMs]=series;
  const sorted=[...warmMs].sort((a,b)=>a-b);
  return {firstMs,warmMs,medianMs:sorted[4],iqrMs:sorted[6]-sorted[2]};
}
async function profile(bytes,device,data) {
  const {x,u,rows,d,m}=data, expected=oracle(data);
  const start=performance.now();
  const wasm=await rust(bytes,data);
  const ready=performance.now();
  device.pushErrorScope("validation");
  const kernel=await gpu(device,data);
  const prepared=performance.now();
  const rustMs=[],gpuMs=[],callMs=[];
  let rustError=0,gpuError=0;
  try {
    for(let i=0;i<10;i++) {
      const rs=()=>{
        const r=wasm();
        rustMs.push(r.totalMs);
        callMs.push(r.callMs);
        rustError=Math.max(rustError,verify(r.result,expected,d,1e-12));
      };
      const wg=async()=>{
        const r=await kernel.run();
        gpuMs.push(r.totalMs);
        gpuError=Math.max(gpuError,verify(r.result,expected,d,1e-6));
      };
      if(i%2===0){rs();await wg();}else{await wg();rs();}
    }
    const error=await device.popErrorScope();
    if(error) throw Error(error.message);
    return {d,m,rows,xHash:await digest(x),uHash:await digest(u),shaderHash:kernel.shaderHash,
      rustError,gpuError,gpuBytesIn:x.byteLength+u.byteLength,gpuBytesOut:rows*(d+3)*4,
      wasmSetupMs:ready-start,gpuSetupMs:prepared-ready,
      wasmTotal:summary(rustMs),wasmCallOnly:summary(callMs),gpuTotal:summary(gpuMs)};
  } finally { kernel.release(); }
}
export {wasmHash,digest,corpus,rust,wgsl,summary};
if(document.querySelector("#run")) {
const button=document.querySelector("#run"), save=document.querySelector("#save");
const statusLine=document.querySelector("#status"), report=document.querySelector("#report");
button.onclick=async()=>{
  const n=Number(document.querySelector("#size").value);
  let device;
  save.disabled=button.disabled=true;
  delete document.body.dataset.done;
  report.textContent="";
  const table=document.querySelector("table"), body=table.tBodies[0];
  table.hidden=true;
  body.replaceChildren();
  try {
    statusLine.textContent="Conferindo o binário e o adaptador…";
    if(![16,256,1024].includes(n)) throw Error("Lote inválido");
    const response=await fetch("./optimal_control_rust.wasm");
    if(!response.ok) throw Error("Copie o WASM conforme o README.");
    const bytes=await response.arrayBuffer();
    if(await digest(bytes)!==wasmHash) throw Error("O hash do WASM diverge da referência congelada.");
    const adapter=await navigator.gpu?.requestAdapter();
    if(!adapter) throw Error("WebGPU indisponível. Use localhost ou HTTPS com navegador compatível.");
    const info=adapter.info;
    device=await adapter.requestDevice();
    const results={schema:"WG-02/1",wasmHash,n,seed,browser:navigator.userAgent,
      vendor:info?.vendor,architecture:info?.architecture,description:info?.description,
      fallback:adapter.isFallbackAdapter??info?.isFallbackAdapter??null,profiles:[]};
    for(const [d,m] of [[6,2],[12,4],[20,4]]) {
      statusLine.textContent=`Conferindo ${d} estados e ${m} entradas…`;
      results.profiles.push(await profile(bytes,device,corpus(d,m,n)));
    }
    report.textContent=JSON.stringify(results,null,2);
    statusLine.textContent="Três perfis validados. Confirme o adaptador antes de interpretar os tempos.";
    const software=results.fallback || /swiftshader|llvmpipe|software/i.test([results.architecture,results.description].join(" "));
    if(software) statusLine.textContent="Validação numérica concluída em software. Sem medida de GPU física.";
    for(const p of results.profiles) {
      const row=body.insertRow(), a=p.wasmTotal.medianMs, b=p.gpuTotal.medianMs;
      const fmt=v=>v.toLocaleString("pt-BR",{maximumFractionDigits:3});
      for(const v of [p.d+"×"+p.m,fmt(a),fmt(b),software||!a||!b?"—":fmt(a/b)+"×"]) row.insertCell().textContent=v;
    }
    table.hidden=false;
    save.disabled=false;
  } catch(e) { statusLine.textContent="Ensaio incompleto"; report.textContent=String(e); }
  finally { device?.destroy(); button.disabled=false; document.body.dataset.done="yes"; }
};
save.onclick=()=>{
  const a=document.createElement("a");
  a.href=URL.createObjectURL(new Blob([report.textContent],{type:"application/json"}));
  a.download="wg02-rk4.json";
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),1000);
};
}
