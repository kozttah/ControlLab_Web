import {evolve} from "./evolution.mjs";

const hash=async a=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",a)),
  v=>v.toString(16).padStart(2,"0")).join("");

async function copy(device,b) {
  const size=b.size,read=device.createBuffer({size,usage:GPUBufferUsage.COPY_DST|GPUBufferUsage.MAP_READ});
  try {
    const enc=device.createCommandEncoder();
    enc.copyBufferToBuffer(b,0,read,0,size);
    device.queue.submit([enc.finish()]);
    await read.mapAsync(GPUMapMode.READ);
    return new Float32Array(read.getMappedRange()).slice();
  } finally {read.destroy();}
}

// Diagnostic replay only. One vec4 per step holds the control and next state.
async function replay(device,table,o) {
  const {nx,ny,nz,steps}=o,n=nx*ny*nz;
  const code=`
  const nx=${nx}u;
  const ny=${ny}u;
  const steps=${steps}u;
  @group(0) @binding(0) var<storage,read> a:array<vec2f>;
  @group(0) @binding(1) var<storage,read_write> path:array<vec4f>;
  @compute @workgroup_size(64)
  fn main(@builtin(global_invocation_id) id:vec3u) {
    let i=id.x;
    if(i>=arrayLength(&a)){return;}
    var q=vec2f(f32(i%nx),f32((i/nx)%ny));
    var z=i/(nx*ny);
    let hi=vec2u(nx-1u,ny-1u);
    for(var t=0u;t<steps;t++) {
      if(all(q==vec2f(0.0)) && z==0u){return;}
      let base=vec2u(floor(q));
      let f=q-vec2f(base);
      var u=vec2f(0.0);
      for(var k=0u;k<4u;k++){
        let off=vec2u(k&1u,k>>1u);
        let w=select(vec2f(1.0)-f,f,off==vec2u(1u));
        let c=min(base+off,hi);
        u+=w.x*w.y*a[(z*ny+c.y)*nx+c.x];
      }
      q+=u;
      path[i*steps+t]=vec4f(u,q);
      if(any(q<vec2f(0.0)) || any(q>vec2f(hi))){return;}
      z=max(1u,z)-1u;
    }
  }`;
  const pipe=await device.createComputePipelineAsync({layout:"auto",compute:{
    module:device.createShaderModule({code}),entryPoint:"main"}});
  const U=GPUBufferUsage;
  const input=device.createBuffer({size:table.byteLength,usage:U.STORAGE|U.COPY_DST});
  const output=device.createBuffer({size:n*steps*16,usage:U.STORAGE|U.COPY_SRC});
  try {
    device.queue.writeBuffer(input,0,table);
    const group=device.createBindGroup({layout:pipe.getBindGroupLayout(0),
      entries:[input,output].map((buffer,binding)=>({binding,resource:{buffer}}))});
    const enc=device.createCommandEncoder(),pass=enc.beginComputePass();
    pass.setPipeline(pipe);pass.setBindGroup(0,group);pass.dispatchWorkgroups(Math.ceil(n/64));pass.end();
    device.queue.submit([enc.finish()]);
    return await copy(device,output);
  } finally {input.destroy();output.destroy();}
}

async function inspect(device,table,o) {
  const {nx,ny,nz,steps}=o, buffer=await replay(device,table,o);
  const counts=()=>({ok:0,exit:0,timeout:0});
  const out={gpu:counts(),js:counts(),affine:counts(),affineMismatches:0,mismatches:0,failures:[],hash:await hash(table)};
  // Save the exact f32 policy for offline replay, including signed zeroes.
  out.policyLE=btoa(String.fromCharCode(...new Uint8Array(table.buffer)));
  function roll(i,gpu,affine=false) {
    let x=i%nx,y=Math.floor(i/nx)%ny,z=Math.floor(i/(nx*ny));
    const path=[];
    for(let t=0;t<steps && (x||y||z);t++) {
      const state=[x,y,z];
      let dx=0,dy=0,sx=0,sy=0;
      if(gpu) {
        const k=(i*steps+t)*4;
        dx=buffer[k];dy=buffer[k+1];x=buffer[k+2];y=buffer[k+3];
      } else {
        for(let j=Math.floor(x);j<=Math.ceil(x);j++) for(let k=Math.floor(y);k<=Math.ceil(y);k++){
          const off=((z*ny+k)*nx+j)*2,w=(1-Math.abs(j-x))*(1-Math.abs(k-y));
          dx+=table[off]*w;dy+=table[off+1]*w;
          // For this integrator interpolation reproduces the identity map.
          sx+=(j+table[off])*w;sy+=(k+table[off+1])*w;
        }
        x=affine?sx:x+dx;y=affine?sy:y+dy;
      }
      z=Math.max(0,z-1);
      const margin=Math.min(x,y,nx-1-x,ny-1-y);
      path.push({step:t+1,state,action:[dx,dy],next:[x,y,z],margin,distance:Math.hypot(x,y,z)});
      if(margin<0) return {status:"exit",path};
    }
    return {status:x||y||z?"timeout":"ok",path};
  }
  for(let i=0;i<nx*ny*nz;i++) {
    const a=roll(i,true),b=roll(i,false),c=roll(i,false,true);
    out.affine[c.status]++;
    const changed=a.status!==c.status || a.path.length!==c.path.length;
    if(changed) out.affineMismatches++;
    out.gpu[a.status]++;out.js[b.status]++;
    const mismatch=a.status!==b.status || a.path.length!==b.path.length;
    if(mismatch) out.mismatches++;
    if(mismatch || changed || a.status!=="ok") {
      const first=a.path.findIndex((v,k)=>v.next.some((x,j)=>x!==b.path[k]?.next[j]));
      const k=first<0?Math.min(a.path.length,b.path.length):first;
      out.failures.push({node:i,gpu:a.status,js:b.status,
        affine:c.status,lastAffine:c.path.at(-1),firstGPU:a.path[k],firstJS:b.path[k],lastGPU:a.path.at(-1),lastJS:b.path.at(-1)});
    }
  }
  return out;
}

async function trial(device,nz,seed,check) {
  const nx=17,ny=13,p=16,initial=new Float32Array(nx*ny*nz*p*2);
  let state=seed;
  function step(){state=(Math.imul(1664525,state)+1013904223)>>>0;return 1+(state>>>31);}
  for(let i=0;i<nx*ny*nz;i++) for(let j=0;j<p;j++)
    initial.set([-Math.min(i%nx,j?step():1),-Math.min(Math.floor(i/nx)%ny,j?step():1)],2*(i*p+j));
  const b=device.createBuffer({size:initial.byteLength,usage:GPUBufferUsage.STORAGE|GPUBufferUsage.COPY_DST});
  const populations=[await hash(initial)];
  const opts={nx,ny,nz,seed,origin:true,policies:p,steps:32,generations:6,
    bounds:[[-2,0],[-2,0]],rate:.15,sigma:.15,budgetBytes:64*1024*1024};
  let r,table;
  try {
    device.queue.writeBuffer(b,0,initial);
    r=await evolve(device,b,{...opts,snapshot:async (next,g)=>{
      check(g);
      const data=await copy(device,next);
      populations.push(await hash(data));
      table=data.filter((_,i)=>i%(2*p)<2);
    }});
    return {opts,populations,history:r.history,diagnosis:await inspect(device,table,opts)};
  } finally {b.destroy();r?.destroy();}
}

export async function diagnose(device,nz,check=()=>{}) {
  const runs=[];
  for(const seed of [12345,12345,12346]) {
    check(runs.length,0);
    runs.push(await trial(device,nz,seed,g=>check(runs.length,g+1)));
  }
  const firstDifference=r=>runs[0].populations.findIndex((x,i)=>x!==r.populations[i]);
  return {nz,runs,repeatDifference:firstDifference(runs[1]),alternateDifference:firstDifference(runs[2])};
}

export async function probe(device) {
  // u(0) is unused at the target but contributes to interpolation near it.
  const data=new Float32Array([-(2**-26),0,-1,0,-1.25,0,0,-1,-1,-1,-1.25,-1]);
  const d=await inspect(device,data,{nx:3,ny:2,nz:1,steps:4});
  if(!d.failures.some(x=>x.node===2 && x.js==="exit")) throw Error("Sonda de fronteira");
  return d;
}
