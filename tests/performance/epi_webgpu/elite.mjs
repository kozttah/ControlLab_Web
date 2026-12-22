import {evaluate} from "./evaluation.mjs";

const code = `
override origin:bool=false;
struct Params { nx:u32, ny:u32, p:u32, steps:u32, slack:f32 }
@group(0) @binding(0) var<uniform> cfg:Params;
@group(0) @binding(1) var<storage,read> scores:array<f32>;
@group(0) @binding(2) var<storage,read> source:array<vec2f>;
@group(0) @binding(3) var<storage,read_write> owners:array<i32>;
@group(0) @binding(4) var<storage,read_write> candidate:array<vec2f>;
@group(0) @binding(5) var<storage,read_write> counts:array<atomic<u32>>;
@group(0) @binding(6) var<storage,read> updated:array<f32>;

@compute @workgroup_size(64)
fn pick(@builtin(global_invocation_id) id:vec3u) {
  let i=id.x;
  if (i>=arrayLength(&owners)) {return;}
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
  if (v<0.0 || v>scores[i*cfg.p+u32(owners[i])]+cfg.slack) {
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
  const {nx,ny,policies,budgetBytes,steps=128,slack=2e-6}=options;
  const n=nx*ny*(options.nz??1);
  const fixed=12*n+52;
  const required=fixed+8*n*(policies+1)+32+16*(options.block??1);
  if (!Number.isSafeInteger(required) || !Number.isSafeInteger(budgetBytes)
      || required>budgetBytes || !Number.isInteger(steps) || steps<1 || steps>4096
      || !Number.isFinite(slack) || slack<0 || slack>=1) throw RangeError("Orçamento ou auditoria");
  const parents=await evaluate(device,actions,{...options,budgetBytes:budgetBytes-fixed});
  if (!parents.converged) {
    parents.destroy();
    return {accepted:false,reason:"parents-truncated",destroy(){}};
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
    const params=make(20,U.UNIFORM|U.COPY_DST);
    device.queue.writeBuffer(params,0,new Uint32Array([nx,ny,policies,steps]));
    device.queue.writeBuffer(params,16,new Float32Array([slack]));
    const owners=make(4*n,U.STORAGE|U.COPY_SRC);
    const candidate=make(8*n,U.STORAGE|U.COPY_SRC);
    const counts=make(16,U.STORAGE|U.COPY_SRC);
    const read=make(16,U.MAP_READ|U.COPY_DST);
    async function run(entryPoint) {
      const pipe=await device.createComputePipelineAsync({layout:"auto",compute:{module,entryPoint,constants:entryPoint==="audit"?{origin:Number(options.origin??false)}:{}}});
      const buffers=[params,parents.values,elite?null:actions,owners,candidate,counts,elite?.values];
      const entries=buffers.flatMap((buffer,binding)=>buffer?[{binding,resource:{buffer}}]:[]);
      const group=device.createBindGroup({layout:pipe.getBindGroupLayout(0),entries});
      const enc=device.createCommandEncoder();
      const pass=enc.beginComputePass();
      pass.setPipeline(pipe);
      pass.setBindGroup(0,group);
      pass.dispatchWorkgroups(Math.ceil(n/64));
      pass.end();
      enc.copyBufferToBuffer(counts,0,read,0,16);
      device.queue.submit([enc.finish()]);
      await finish();
      await read.mapAsync(GPUMapMode.READ);
      const result=Array.from(new Uint32Array(read.getMappedRange()));
      read.unmap();
      options.trace?.(entryPoint,1);
      return result;
    }
    const [missing]=await run("pick");
    if(missing) return {accepted:false,reason:"missing",missing,owners,parentValues:parents.values,destroy};
    elite=await evaluate(device,candidate,{...options,policies:1,budgetBytes:8*n+16+8*(options.block??1)});
    if(!elite.converged) return {accepted:false,reason:"elite-truncated",owners,parentValues:parents.values,destroy};
    begin();
    const [,regressions,exits,timeouts]=await run("audit");
    const accepted=regressions+exits+timeouts===0;
    return {accepted,reason:accepted?"ok":"audit",regressions,exits,timeouts,owners,
      parentValues:parents.values,actions:accepted?candidate:null,values:accepted?elite.values:null,required,destroy};
  } catch(err) {
    destroy();
    throw err;
  } finally {
    if(scoped) await finish();
  }
}
