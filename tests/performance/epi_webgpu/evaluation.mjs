// Unit grid and time step. Integrator x' = u, absorbing left edge.
// Value -1 denotes infeasibility. Value 1 is a valid saturated upper bound.
const shader = `
override origin:bool=false;
struct Grid { nx:u32, ny:u32, p:u32, g:f32 }
@group(0) @binding(0) var<uniform> grid: Grid;
@group(0) @binding(1) var<storage,read> actions: array<vec2f>;
@group(0) @binding(2) var<storage,read> prev: array<f32>;
@group(0) @binding(3) var<storage,read_write> next: array<f32>;
@group(0) @binding(4) var<storage,read_write> residual: array<atomic<u32>>;
override cutoff:u32=0u;

fn backup(q:vec2f, policy:u32, layer:u32) -> f32 {
  let hi = vec2u(grid.nx-1u,grid.ny-1u);
  if (any(q < vec2f(0.0)) || any(q > vec2f(hi))) { return -1.0; }
  let base = vec2u(floor(q));
  let f = q - vec2f(base);
  var v = 0.0;
  for (var k=0u; k<4u; k++) {
    let offset = vec2u(k & 1u, k >> 1u);
    let weights = select(vec2f(1.0)-f,f,offset == vec2u(1u));
    let w = weights.x * weights.y;
    if (w > 0.0) {
      let c = min(base+offset,hi);
      let z = prev[((layer*grid.ny+c.y)*grid.nx+c.x)*grid.p+policy];
      if (z < 0.0) { return -1.0; }
      v += w*z;
    }
  }
  v = clamp(v,0.0,1.0);
  let a = grid.g*(1.0-v);
  return (v+a)/(1.0+a);
}

@compute @workgroup_size(64)
fn main(@builtin(global_invocation_id) id:vec3u) {
  let i = id.x;
  if (i >= arrayLength(&next)) { return; }
  let node = i/grid.p;
  let x = node%grid.nx;
  let terminal=select(x==0u,node==0u,origin);
  if (grid.g == 0.0) {
    next[i] = select(1.0,0.0,terminal);
    return;
  }
  // Each binding exposes one more slot. A stopped pass leaves a zero
  // residual in the cleared buffer, so later passes cannot change either table.
  let slot=arrayLength(&residual)-1u;
  if (slot>0u && atomicLoad(&residual[slot-1u])<=cutoff) {return;}
  var v = 0.0;
  if (!terminal) {
    let layer=node/(grid.nx*grid.ny);
    v = backup(vec2f(f32(x),f32((node/grid.nx)%grid.ny))+actions[i],i%grid.p,max(layer,1u)-1u);
  }
  next[i] = v;
  let change = abs(v-prev[i]);
  // Nonnegative finite floats have the same ordering as their unsigned bits.
  if (change > 0.0) { atomicMax(&residual[slot],bitcast<u32>(change)); }
}`;

export async function evaluate(device, actions, {nx,ny,nz=1,origin=false,policies,g=1,tolerance=1e-6,
                                                maxSweeps=128,budgetBytes,trace,block=1}) {
  const n=nx*ny*nz*policies, bytes=4*n, groups=Math.ceil(n/64);
  if (![1,8,16,32].includes(block)) throw RangeError("Bloco Jacobi");
  const required=2*bytes+16+8*block;
  if (![nx,ny,nz,policies,maxSweeps,budgetBytes].every(k=>Number.isSafeInteger(k)&&k>0)
      || typeof origin!=="boolean" || (nz>1 && !origin) || nx<2 || ny<2 || !Number.isSafeInteger(required) || required>budgetBytes
      || groups>device.limits.maxComputeWorkgroupsPerDimension
      || actions.size!==2*bytes || actions.size>device.limits.maxStorageBufferBindingSize
      || !(actions.usage & GPUBufferUsage.STORAGE)
      || !Number.isFinite(g) || Math.fround(g)<1.1754943508222875e-38
      || !Number.isFinite(Math.fround(g)) || !(tolerance>=0 && tolerance<1)
      || !Number.isFinite(tolerance)) throw RangeError("Malha, ações, custo, parada ou memória");
  // Round downward to preserve the JS comparison for non-f32 tolerances.
  const rounded=new Float32Array([tolerance===0?0:tolerance]);
  const cutoff=new Uint32Array(rounded.buffer)[0]-(rounded[0]>tolerance?1:0);
  const pipe=await device.createComputePipelineAsync({
    layout:"auto", compute:{module:device.createShaderModule({code:shader}),entryPoint:"main",constants:{origin:Number(origin),cutoff}}
  });
  const owned=[];
  const destroy=()=>owned.forEach(b=>b.destroy());
  function buffer(size,usage) {
    const b=device.createBuffer({size,usage});
    owned.push(b);
    return b;
  }
  const U=GPUBufferUsage;
  device.pushErrorScope("out-of-memory");
  device.pushErrorScope("validation");
  let scoped=true;
  function endScopes() {
    scoped=false;
    return Promise.all([device.popErrorScope(),device.popErrorScope()]);
  }
  try {
    const params=buffer(16,U.UNIFORM|U.COPY_DST);
    const values=[0,1].map(()=>buffer(bytes,U.STORAGE|U.COPY_SRC));
    const delta=buffer(4*block,U.STORAGE|U.COPY_SRC|U.COPY_DST);
    const read=buffer(4*block,U.MAP_READ|U.COPY_DST);
    const bindings=Array.from({length:block},(_,slot)=>values.map((v,i)=>device.createBindGroup({
      layout:pipe.getBindGroupLayout(0),
      entries:[params,actions,v,values[1-i],delta].map((buffer,binding)=>({
        binding,resource:binding===4?{buffer,size:4*(slot+1)}:{buffer}
      }))
    })));
    function dispatch(src,measure,count=1) {
      const enc=device.createCommandEncoder();
      enc.clearBuffer(delta);
      for(let j=0;j<count;j++) {
        const pass=enc.beginComputePass();
        pass.setPipeline(pipe);
        pass.setBindGroup(0,bindings[j][(src+j)%2]);
        pass.dispatchWorkgroups(groups);
        pass.end();
      }
      if (measure) enc.copyBufferToBuffer(delta,0,read,0,4*count);
      device.queue.submit([enc.finish()]);
    }
    device.queue.writeBuffer(params,0,new Uint32Array([nx,ny,policies,0]));
    dispatch(1,false);
    const initErrors=await endScopes();
    const err=initErrors.find(Boolean);
    if (err) throw err;
    device.queue.writeBuffer(params,12,new Float32Array([g]));
    let residual=Infinity,sweeps=0,reads=0,submitted=0;
    while(sweeps<maxSweeps && residual>tolerance) {
      const count=Math.min(block,maxSweeps-sweeps);
      dispatch(sweeps%2,true,count);
      await read.mapAsync(GPUMapMode.READ);
      const deltas=new Float32Array(read.getMappedRange());
      reads++;
      submitted+=count;
      for(let j=0;j<count;j++) {
        residual=deltas[j];
        sweeps++;
        if(residual<=tolerance) break;
      }
      read.unmap();
    }
    trace?.("evaluation",sweeps,{reads,submitted});
    return {values:values[sweeps%2],sweeps,residual,reads,submitted,converged:residual<=tolerance,
            required,destroy};
  } catch (e) {
    if (scoped) await endScopes();
    destroy();
    throw e;
  }
}
