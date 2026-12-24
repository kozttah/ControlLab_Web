import {buildElite} from "./elite.mjs";

export const EVOLUTION_KERNEL_VERSION = "epi16-bellman-envelope-v1";

const code = `
override origin:bool=false;
override legacyArgmin:bool=false;
struct Config {
  p:u32, seed:u32, generation:u32, accepted:u32,
  lo:vec2f, hi:vec2f, rate:f32, sigma:f32,
  nx:u32, ny:u32, nz:u32, nSwitchParents:u32,
  g:f32, _p0:u32
}
@group(0) @binding(0) var<uniform> cfg:Config;
@group(0) @binding(1) var<storage,read> costs:array<f32>;
@group(0) @binding(2) var<storage,read> parents:array<vec2f>;
@group(0) @binding(3) var<storage,read_write> fitness:array<f32>;
@group(0) @binding(4) var<storage,read> elite:array<vec2f>;
@group(0) @binding(5) var<storage,read_write> children:array<vec2f>;
@group(0) @binding(6) var<storage,read_write> invalid:atomic<u32>;
@group(0) @binding(7) var<storage,read_write> childEnv:array<f32>;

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

// Pass 1 for switching crossover: build per-child pointwise lower envelope over its parent subset.
@compute @workgroup_size(64)
fn child_envelope(@builtin(global_invocation_id) id:vec3u) {
  let i=id.x;
  if(i>=arrayLength(&childEnv)) {return;}
  let j=i%cfg.p;
  if(j==0u || (j%2u)==0u) {
    childEnv[i]=-1.0f;
    return;
  }
  let offset=i-j;
  let pa=tournament(j,0u);
  let pb=tournament(j,2u);
  var best=2.0f;
  let va=costs[offset+pa];
  if(va>=0.0 && va<=1.0 && va<best) {best=va;}
  let vb=costs[offset+pb];
  if(vb>=0.0 && vb<=1.0 && vb<best) {best=vb;}
  if(cfg.nSwitchParents>=3u) {
    let pc=tournament(j,8u);
    let vc=costs[offset+pc];
    if(vc>=0.0 && vc<=1.0 && vc<best) {best=vc;}
  }
  childEnv[i]=select(-1.0f,best,best<=1.0f);
}

fn interp_child_env(q:vec2f, layer:u32, child:u32) -> f32 {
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
      let z=childEnv[((layer*cfg.ny+c.y)*cfg.nx+c.x)*cfg.p+child];
      if (z<0.0) { return -1.0f; }
      v+=w*z;
    }
  }
  return clamp(v,0.0f,1.0f);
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
  let pa=tournament(j,0u);
  let pb=tournament(j,2u);
  let a=offset+pa;
  let b=offset+pb;
  var u=parents[a];
  if(j%2u==1u) {
    if(legacyArgmin) {
      let x=costs[a];
      let y=costs[b];
      if(y>=0.0 && (x<0.0 || y<x)) {u=parents[b];}
    } else {
      let node=i/cfg.p;
      let gx=node%cfg.nx;
      let gy=(node/cfg.nx)%cfg.ny;
      let layer=node/(cfg.nx*cfg.ny);
      let terminal=select(gx==0u,node==0u,origin);
      if(terminal) {
        let x=costs[a];
        let y=costs[b];
        if(y>=0.0 && (x<0.0 || y<x)) {u=parents[b];}
        if(cfg.nSwitchParents>=3u) {
          let c=offset+tournament(j,8u);
          let z=costs[c];
          let curBest=select(x,y,y>=0.0 && (x<0.0 || y<x));
          if(z>=0.0 && (curBest<0.0 || z<curBest)) {u=parents[c];}
        }
      } else {
        let pos=vec2f(f32(gx),f32(gy));
        let nextLayer=max(layer,1u)-1u;
        var parIds:array<u32,3>;
        parIds[0]=pa;
        parIds[1]=pb;
        parIds[2]=select(pa,tournament(j,8u),cfg.nSwitchParents>=3u);
        let nPar=min(cfg.nSwitchParents,3u);
        var bestQ=2.0f;
        var found=false;
        for(var k=0u; k<nPar; k++) {
          let candU=parents[offset+parIds[k]];
          let w=interp_child_env(pos+candU,nextLayer,j);
          if(w>=0.0) {
            let av=cfg.g*(1.0f-w);
            let q=(w+av)/(1.0f+av);
            if(q>=0.0 && q<=1.0 && q<bestQ) {
              bestQ=q;
              u=candU;
              found=true;
            }
          }
        }
        if(!found) {
          var bestV=2.0f;
          for(var k=0u; k<nPar; k++) {
            let v=costs[offset+parIds[k]];
            if(v>=0.0 && v<=1.0 && v<bestV) { bestV=v; u=parents[offset+parIds[k]]; }
          }
        }
      }
    }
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
  const {nx,ny,policies:p,seed,generations,bounds,budgetBytes,rate=.1,sigma=.05,
    g=1,operator="bellman_envelope",nSwitchParents=2}=opts;
  if (operator!=="bellman_envelope" && operator!=="legacy_argmin") {
    throw RangeError("Operador inválido: "+operator);
  }
  if (!Number.isInteger(nSwitchParents) || nSwitchParents<2 || nSwitchParents>3) {
    throw RangeError("nSwitchParents deve ser 2 ou 3");
  }
  const nz=opts.nz??1;
  const n=nx*ny*nz, bytes=8*n*p;
  const childEnvBytes=4*n*p;
  const overhead=2*bytes+childEnvBytes+4*p+72;
  const required=overhead+16*n+64+8*n*(p+1)+32+16*(opts.block??1);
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
  const originVal=Number(opts.origin??false);
  const legacyVal=Number(operator==="legacy_argmin");
  const module=device.createShaderModule({code});
  const [score,childEnvPipe,breed]=await Promise.all([
    device.createComputePipelineAsync({layout:"auto",compute:{module,entryPoint:"score"}}),
    device.createComputePipelineAsync({layout:"auto",compute:{module,entryPoint:"child_envelope"}}),
    device.createComputePipelineAsync({layout:"auto",compute:{module,entryPoint:"breed",constants:{origin:originVal,legacyArgmin:legacyVal}}}),
  ]);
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
    const childEnv=make(childEnvBytes,U.STORAGE|U.COPY_SRC);
    const fitness=make(4*p,U.STORAGE|U.COPY_SRC);
    const config=make(64,U.UNIFORM|U.COPY_DST);
    const invalid=make(4,U.STORAGE|U.COPY_SRC);
    const read=make(4,U.MAP_READ|U.COPY_DST);
    const [[x0,x1],[y0,y1]]=bounds;
    const staticBuf=new ArrayBuffer(48);
    const sf=new Float32Array(staticBuf), su=new Uint32Array(staticBuf);
    sf[0]=x0; sf[1]=y0; sf[2]=x1; sf[3]=y1; sf[4]=rate; sf[5]=sigma;
    su[6]=nx; su[7]=ny; su[8]=nz; su[9]=nSwitchParents;
    sf[10]=g; su[11]=0;
    device.queue.writeBuffer(config,16,staticBuf);
    await finish();
    let parents=initial;
    for(let gen=0;gen<generations;gen++) {
      opts.trace?.("start",gen);
      const r=await buildElite(device,parents,{...opts,operator,budgetBytes:budgetBytes-overhead});
      try {
        if(!r.parentValues) throw Error("Avaliação dos pais truncada");
        const next=tables[gen%2];
        start();
        device.queue.writeBuffer(config,0,new Uint32Array([p,seed,gen,Number(r.accepted)]));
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
        dispatch(score,[config,r.parentValues,parents,fitness,null,null,invalid,null],p);
        if (operator==="bellman_envelope") {
          dispatch(childEnvPipe,[config,r.parentValues,null,fitness,null,null,null,childEnv],Math.ceil(n*p/64));
        }
        dispatch(breed,[config,r.parentValues,parents,fitness,r.actions??parents,next,null,childEnv],Math.ceil(n*p/64));
        enc.copyBufferToBuffer(invalid,0,read,0,4);
        device.queue.submit([enc.finish()]);
        await finish();
        await read.mapAsync(GPUMapMode.READ);
        const bad=new Uint32Array(read.getMappedRange())[0];
        read.unmap();
        if(bad) throw RangeError("Ações fora da caixa");
        history.push({generation:gen,accepted:r.accepted,reason:r.reason,missing:r.missing,
          regressions:r.regressions,exits:r.exits,timeouts:r.timeouts});
        if(opts.snapshot) await opts.snapshot(next,gen);
        opts.trace?.("end",gen);
        parents=next;
      } finally {r.destroy();}
    }
    return {actions:parents,history,required,operator,kernelVersion:EVOLUTION_KERNEL_VERSION,destroy};
  } catch(err) {
    destroy();
    throw err;
  } finally {
    if(scoped) await finish();
  }
}
