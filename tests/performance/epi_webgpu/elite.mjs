import {evaluate} from "./evaluation.mjs";

export const ELITE_KERNEL_VERSION = "epi16-bellman-envelope-v1";

const code = `
override origin:bool=false;
override legacyArgmin:bool=false;
struct Params { nx:u32, ny:u32, nz:u32, p:u32, steps:u32, slack:f32, g:f32, _pad:u32 }
@group(0) @binding(0) var<uniform> cfg:Params;
@group(0) @binding(1) var<storage,read> scores:array<f32>;
@group(0) @binding(2) var<storage,read> source:array<vec2f>;
@group(0) @binding(3) var<storage,read_write> owners:array<i32>;
@group(0) @binding(4) var<storage,read_write> candidate:array<vec2f>;
@group(0) @binding(5) var<storage,read_write> counts:array<atomic<u32>>;
@group(0) @binding(6) var<storage,read> updated:array<f32>;
@group(0) @binding(7) var<storage,read_write> envelope:array<f32>;

// Pass 1 (Value Switching): pointwise lower envelope W(x) = min_{p in P} Vbar_p(x).
@compute @workgroup_size(64)
fn build_envelope(@builtin(global_invocation_id) id:vec3u) {
  let i=id.x;
  if (i>=arrayLength(&envelope)) {return;}
  var best=2.0f;
  for(var j=0u; j<cfg.p; j++) {
    let v=scores[i*cfg.p+j];
    if (v>=0.0 && v<=1.0 && v<best) { best=v; }
  }
  envelope[i]=select(-1.0f,best,best<=1.0f);
}

// Interpolate nodal envelope W at successor (q, layer) with conservative -1 infeasibility.
fn interp_envelope(q:vec2f, layer:u32) -> f32 {
  let hi=vec2u(cfg.nx-1u,cfg.ny-1u);
  if (any(q<vec2f(0.0)) || any(q>vec2f(hi))) { return -1.0f; }
  let base=vec2u(floor(q));
  let f=q-vec2f(base);
  var v=0.0f;
  for(var k=0u; k<4u; k++) {
    let offset=vec2u(k&1u,k>>1u);
    let weights=select(vec2f(1.0)-f,f,offset==vec2u(1u));
    let w=weights.x*weights.y;
    if (w>0.0) {
      let c=min(base+offset,hi);
      let z=envelope[(layer*cfg.ny+c.y)*cfg.nx+c.x];
      if (z<0.0) { return -1.0f; }
      v+=w*z;
    }
  }
  return clamp(v,0.0f,1.0f);
}

// Pass 2 (Policy Switching): greedy harmonic Bellman improvement over U_P(x) using I W[x_next].
@compute @workgroup_size(64)
fn pick(@builtin(global_invocation_id) id:vec3u) {
  let i=id.x;
  if (i>=arrayLength(&owners)) {return;}
  if (legacyArgmin) {
    var best=2.0f;
    var winner=-1i;
    for(var j=0u; j<cfg.p; j++) {
      let v=scores[i*cfg.p+j];
      if (v>=0.0 && v<=1.0 && v<best) {
        best=v;
        winner=i32(j);
      }
    }
    owners[i]=winner;
    if (winner<0) {
      atomicAdd(&counts[0],1u);
      return;
    }
    candidate[i]=source[i*cfg.p+u32(winner)];
    return;
  }
  let x=i%cfg.nx;
  let y=(i/cfg.nx)%cfg.ny;
  let layer=i/(cfg.nx*cfg.ny);
  let terminal=select(x==0u,i==0u,origin);
  if (terminal) {
    var best=2.0f;
    var winner=-1i;
    for(var j=0u; j<cfg.p; j++) {
      let v=scores[i*cfg.p+j];
      if (v>=0.0 && v<=1.0 && v<best) {
        best=v;
        winner=i32(j);
      }
    }
    owners[i]=winner;
    if (winner<0) {
      atomicAdd(&counts[0],1u);
      return;
    }
    candidate[i]=source[i*cfg.p+u32(winner)];
    return;
  }
  let pos=vec2f(f32(x),f32(y));
  let nextLayer=max(layer,1u)-1u;
  var bestQ=2.0f;
  var winner=-1i;
  for(var j=0u; j<cfg.p; j++) {
    let u=source[i*cfg.p+j];
    let w=interp_envelope(pos+u,nextLayer);
    if (w>=0.0) {
      let a=cfg.g*(1.0f-w);
      let q=(w+a)/(1.0f+a);
      if (q>=0.0 && q<=1.0 && q<bestQ) {
        bestQ=q;
        winner=i32(j);
      }
    }
  }
  owners[i]=winner;
  if (winner<0) {
    atomicAdd(&counts[0],1u);
    return;
  }
  candidate[i]=source[i*cfg.p+u32(winner)];
}

// Separate closed-loop diagnostic: interpolate controls, not transformed costs.
fn command(q:vec2f,hi:vec2u,layer:u32)->vec2f {
  let base=vec2u(floor(q));
  let f=q-vec2f(base);
  var u=vec2f(0.0);
  for(var k=0u;k<4u;k++) {
    let offset=vec2u(k&1u,k>>1u);
    let w=select(vec2f(1.0)-f,f,offset==vec2u(1u));
    let c=min(base+offset,hi);
    u+=w.x*w.y*candidate[(layer*cfg.ny+c.y)*cfg.nx+c.x];
  }
  return u;
}

@compute @workgroup_size(64)
fn audit(@builtin(global_invocation_id) id:vec3u) {
  let i=id.x;
  if (i>=arrayLength(&owners)) {return;}
  let v=updated[i];
  let env=envelope[i];
  if (v<0.0 || (env>=0.0 && v>env+cfg.slack)) {
    atomicAdd(&counts[1],1u);
  }
  let hi=vec2u(cfg.nx-1u,cfg.ny-1u);
  var q=vec2f(f32(i%cfg.nx),f32((i/cfg.nx)%cfg.ny));
  var layer=i/(cfg.nx*cfg.ny);
  for(var t=0u;t<cfg.steps;t++) {
    if(q.x==0.0 && (!origin || (q.y==0.0 && layer==0u))) {return;}
    q+=command(q,hi,layer);
    layer=max(layer,1u)-1u;
    if(any(q<vec2f(0.0)) || any(q>vec2f(hi))) {
      atomicAdd(&counts[2],1u);
      return;
    }
  }
  if(q.x!=0.0 || (origin && (q.y!=0.0 || layer!=0u))) {atomicAdd(&counts[3],1u);}
}`;

// The incumbent and every parent stay untouched, even on failed validation.
export async function buildElite(device,actions,options) {
  const {nx,ny,policies,budgetBytes,steps=128,slack=2e-6,g=1,operator="bellman_envelope"}=options;
  if (operator!=="bellman_envelope" && operator!=="legacy_argmin") {
    throw RangeError("Operador inválido: "+operator);
  }
  const nz=options.nz??1;
  const n=nx*ny*nz;
  const fixed=16*n+64;
  const required=fixed+8*n*(policies+1)+32+16*(options.block??1);
  if (!Number.isSafeInteger(required) || !Number.isSafeInteger(budgetBytes)
      || required>budgetBytes || !Number.isInteger(steps) || steps<1 || steps>4096
      || !Number.isFinite(slack) || slack<0 || slack>=1) throw RangeError("Orçamento ou auditoria");
  const parents=await evaluate(device,actions,{...options,budgetBytes:budgetBytes-fixed});
  if (!parents.converged) {
    parents.destroy();
    return {accepted:false,reason:"parents-truncated",operator,kernelVersion:ELITE_KERNEL_VERSION,destroy(){}};
  }
  const owned=[];
  let elite;
  const destroy=()=>{ parents.destroy(); owned.forEach(b=>b.destroy()); elite?.destroy(); };
  function make(size,usage) {
    const buffer=device.createBuffer({size,usage});
    owned.push(buffer);
    return buffer;
  }
  const U=GPUBufferUsage;
  let scoped=false;
  async function finish() {
    scoped=false;
    const errors=await Promise.all([device.popErrorScope(),device.popErrorScope()]);
    const err=errors.find(Boolean);
    if(err) throw err;
  }
  function begin() {
    device.pushErrorScope("out-of-memory");
    device.pushErrorScope("validation");
    scoped=true;
  }
  try {
    begin();
    const module=device.createShaderModule({code});
    const params=make(32,U.UNIFORM|U.COPY_DST);
    const pBuf=new ArrayBuffer(32);
    const pu=new Uint32Array(pBuf), pf=new Float32Array(pBuf);
    pu[0]=nx; pu[1]=ny; pu[2]=nz; pu[3]=policies; pu[4]=steps;
    pf[5]=slack; pf[6]=g; pu[7]=0;
    device.queue.writeBuffer(params,0,pBuf);
    const owners=make(4*n,U.STORAGE|U.COPY_SRC);
    const candidate=make(8*n,U.STORAGE|U.COPY_SRC);
    const counts=make(16,U.STORAGE|U.COPY_SRC);
    const envelope=make(4*n,U.STORAGE|U.COPY_SRC);
    const read=make(16,U.MAP_READ|U.COPY_DST);
    const originVal=Number(options.origin??false);
    const legacyVal=Number(operator==="legacy_argmin");
    async function run(entryPoint) {
      const constants=entryPoint==="build_envelope"?{}
        :entryPoint==="pick"?{origin:originVal,legacyArgmin:legacyVal}
        :{origin:originVal};
      const pipe=await device.createComputePipelineAsync({layout:"auto",compute:{module,entryPoint,constants}});
      const buffers=entryPoint==="build_envelope"
        ?[params,parents.values,null,null,null,null,null,envelope]
        :entryPoint==="pick"
          ?[params,parents.values,actions,owners,candidate,counts,null,envelope]
          :[params,null,null,owners,candidate,counts,elite.values,envelope];
      const entries=buffers.flatMap((buffer,binding)=>buffer?[{binding,resource:{buffer}}]:[]);
      const group=device.createBindGroup({layout:pipe.getBindGroupLayout(0),entries});
      const enc=device.createCommandEncoder();
      const pass=enc.beginComputePass();
      pass.setPipeline(pipe);
      pass.setBindGroup(0,group);
      pass.dispatchWorkgroups(Math.ceil(n/64));
      pass.end();
      if(entryPoint!=="build_envelope") enc.copyBufferToBuffer(counts,0,read,0,16);
      device.queue.submit([enc.finish()]);
      await finish();
      if(entryPoint==="build_envelope") return null;
      await read.mapAsync(GPUMapMode.READ);
      const result=Array.from(new Uint32Array(read.getMappedRange()));
      read.unmap();
      options.trace?.(entryPoint,1);
      return result;
    }
    await run("build_envelope");
    begin();
    const [missing]=await run("pick");
    if(missing) return {accepted:false,reason:"missing",missing,owners,envelope,parentValues:parents.values,
      operator,kernelVersion:ELITE_KERNEL_VERSION,destroy};
    elite=await evaluate(device,candidate,{...options,policies:1,budgetBytes:8*n+16+8*(options.block??1)});
    if(!elite.converged) return {accepted:false,reason:"elite-truncated",owners,envelope,parentValues:parents.values,
      operator,kernelVersion:ELITE_KERNEL_VERSION,destroy};
    begin();
    const [,regressions,exits,timeouts]=await run("audit");
    const accepted=regressions+exits+timeouts===0;
    return {accepted,reason:accepted?"ok":"audit",regressions,exits,timeouts,owners,envelope,
      parentValues:parents.values,actions:accepted?candidate:null,values:accepted?elite.values:null,
      required,operator,kernelVersion:ELITE_KERNEL_VERSION,destroy};
  } catch(err) {
    destroy();
    throw err;
  } finally {
    if(scoped) await finish();
  }
}
