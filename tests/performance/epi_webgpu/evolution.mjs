import {buildElite} from "./elite.mjs";

const code = `
struct Config {
  p:u32, seed:u32, generation:u32, accepted:u32,
  lo:vec2f, hi:vec2f, rate:f32, sigma:f32
}
@group(0) @binding(0) var<uniform> cfg:Config;
@group(0) @binding(1) var<storage,read> costs:array<f32>;
@group(0) @binding(2) var<storage,read> parents:array<vec2f>;
@group(0) @binding(3) var<storage,read_write> fitness:array<f32>;
@group(0) @binding(4) var<storage,read> elite:array<vec2f>;
@group(0) @binding(5) var<storage,read_write> children:array<vec2f>;
@group(0) @binding(6) var<storage,read_write> invalid:atomic<u32>;

var<workgroup> sums:array<f32,64>;
@compute @workgroup_size(64)
fn score(@builtin(workgroup_id) group:vec3u,@builtin(local_invocation_index) k:u32) {
  let p=group.x;
  var sum=0.0;
  for(var i=k*cfg.p+p; i<arrayLength(&costs); i+=64u*cfg.p) {
    let v=costs[i];
    sum+=select(v,1.0,v<0.0);
    let u=parents[i];
    if(any(u<cfg.lo) || any(u>cfg.hi)) { atomicStore(&invalid,1u); }
  }
  sums[k]=sum;
  workgroupBarrier();
  for(var stride=32u;stride>0u;stride>>=1u) {
    if(k<stride) { sums[k]+=sums[k+stride]; }
    workgroupBarrier();
  }
  if(k==0u) {fitness[p]=sums[0]/f32(arrayLength(&costs)/cfg.p);}
}

fn hash32(input:u32)->u32 {
  var z=input;
  z=(z^(z>>16u))*0x7feb352du;
  z=(z^(z>>15u))*0x846ca68bu;
  return z^(z>>16u);
}
fn rnd(index:u32,stream:u32)->f32 {
  let key=hash32(cfg.seed^0xd1b54a35u)^hash32(cfg.generation+1u);
  let bits=hash32(hash32(index+0x9e3779b9u)^hash32(stream+101u)^key);
  return (f32(bits>>9u)+0.5)/8388608.0;
}
fn tournament(child:u32,s:u32)->u32 {
  let a=min(cfg.p-1u,u32(rnd(child,s)*f32(cfg.p)));
  let b=min(cfg.p-1u,u32(rnd(child,s+1u)*f32(cfg.p)));
  return select(a,b,fitness[b]<fitness[a] || (fitness[b]==fitness[a] && b<a));
}
@compute @workgroup_size(64)
fn breed(@builtin(global_invocation_id) id:vec3u) {
  let i=id.x;
  if(i>=arrayLength(&children)) {return;}
  let j=i%cfg.p;
  let offset=i-j;
  if(j==0u) {
    if(cfg.accepted==1u) { children[i]=elite[i/cfg.p]; }
    else { children[i]=parents[i]; }
    return;
  }
  let a=offset+tournament(j,0u);
  let b=offset+tournament(j,2u);
  var u=parents[a];
  if(j%2u==1u) {
    let x=costs[a];
    let y=costs[b];
    if(y>=0.0 && (x<0.0 || y<x)) {u=parents[b];}
  } else {
    u=mix(u,parents[b],rnd(j,4u));
  }
  if(rnd(i,5u)<cfg.rate) {
    let angle=6.28318530718*rnd(i,6u);
    let radius=sqrt(-2.0*log(rnd(i,7u)));
    u+=cfg.sigma*(cfg.hi-cfg.lo)*radius*vec2f(cos(angle),sin(angle));
  }
  children[i]=clamp(u,cfg.lo,cfg.hi);
}`;

// Caller owns the initial population. No readback of policy tables.
export async function evolve(device,initial,opts) {
  const {nx,ny,policies:p,seed,generations,bounds,budgetBytes,rate=.1,sigma=.05}=opts;
  const n=nx*ny*(opts.nz??1), bytes=8*n*p;
  const overhead=2*bytes+4*p+48;
  const required=overhead+12*n+52+8*n*(p+1)+32+16*(opts.block??1);
  if (![nx,ny,p,generations,budgetBytes].every(x=>Number.isSafeInteger(x)&&x>0)
      || p<3 || p>device.limits.maxComputeWorkgroupsPerDimension
      || !Number.isSafeInteger(required) || required>budgetBytes || initial.size!==bytes
      || bytes>device.limits.maxStorageBufferBindingSize || generations>0xffffffff
      || !Number.isInteger(seed) || seed<0 || seed>0xffffffff
      || ![rate,sigma].every(v=>Number.isFinite(v)&&v>=0&&v<=1)
      || !Array.isArray(bounds) || bounds.length!==2
      || ![0,1].every(i=>Array.isArray(bounds[i]) && bounds[i].length===2
        && bounds[i][0]<=bounds[i][1] && bounds[i].every(x=>Number.isFinite(x)&&Math.abs(x)<=1e30)))
    throw RangeError("População, limites, orçamento ou evolução");
  const module=device.createShaderModule({code});
  const [score,breed]=await Promise.all(["score","breed"].map(entryPoint=>
    device.createComputePipelineAsync({layout:"auto",compute:{module,entryPoint}})));
  const U=GPUBufferUsage, owned=[];
  const destroy=()=>owned.forEach(b=>b.destroy());
  function make(size,usage) {
    const buffer=device.createBuffer({size,usage});
    owned.push(buffer);
    return buffer;
  }
  const history=[];
  let scoped=false;
  function start() {
    device.pushErrorScope("out-of-memory");
    device.pushErrorScope("validation");
    scoped=true;
  }
  async function finish() {
    scoped=false;
    const error=(await Promise.all([device.popErrorScope(),device.popErrorScope()])).find(Boolean);
    if(error) throw error;
  }
  try {
    start();
    const tables=[0,1].map(()=>make(bytes,U.STORAGE|U.COPY_SRC));
    const fitness=make(4*p,U.STORAGE|U.COPY_SRC);
    const config=make(40,U.UNIFORM|U.COPY_DST);
    const invalid=make(4,U.STORAGE|U.COPY_SRC);
    const read=make(4,U.MAP_READ|U.COPY_DST);
    const [[x0,x1],[y0,y1]]=bounds;
    device.queue.writeBuffer(config,16,new Float32Array([x0,y0,x1,y1,rate,sigma]));
    await finish();
    let parents=initial;
    for(let g=0;g<generations;g++) {
      opts.trace?.("start",g);
      const r=await buildElite(device,parents,{...opts,budgetBytes:budgetBytes-overhead});
      try {
        if(!r.parentValues) throw Error("Avaliação dos pais truncada");
        const next=tables[g%2];
        start();
        device.queue.writeBuffer(config,0,new Uint32Array([p,seed,g,Number(r.accepted)]));
        const enc=device.createCommandEncoder();
        function dispatch(pipe,buffers,groups) {
          const entries=buffers.flatMap((buffer,binding)=>buffer?[{binding,resource:{buffer}}]:[]);
          const group=device.createBindGroup({layout:pipe.getBindGroupLayout(0),entries});
          const pass=enc.beginComputePass();
          pass.setPipeline(pipe);
          pass.setBindGroup(0,group);
          pass.dispatchWorkgroups(groups);
          pass.end();
        }
        dispatch(score,[config,r.parentValues,parents,fitness,null,null,invalid],p);
        dispatch(breed,[config,r.parentValues,parents,fitness,r.actions??parents,next],Math.ceil(n*p/64));
        enc.copyBufferToBuffer(invalid,0,read,0,4);
        device.queue.submit([enc.finish()]);
        await finish();
        await read.mapAsync(GPUMapMode.READ);
        const bad=new Uint32Array(read.getMappedRange())[0];
        read.unmap();
        if(bad) throw RangeError("Ações fora da caixa");
        history.push({generation:g,accepted:r.accepted,reason:r.reason,missing:r.missing,
          regressions:r.regressions,exits:r.exits,timeouts:r.timeouts});
        if(opts.snapshot) await opts.snapshot(next,g);
        opts.trace?.("end",g);
        parents=next;
      } finally {r.destroy();}
    }
    return {actions:parents,history,required,destroy};
  } catch(err) {
    destroy();
    throw err;
  } finally {
    if(scoped) await finish();
  }
}
