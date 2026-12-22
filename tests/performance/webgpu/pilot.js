"use strict";
// One thread per (state, action). Layout: two triples (position, velocity, acceleration).
const shader = `
@group(0) @binding(0) var<storage, read> states: array<f32>;
@group(0) @binding(1) var<storage, read_write> values: array<f32>;

fn flow(x: vec3f, u: f32) -> vec3f { return vec3f(x.y, x.z, u); }
fn rk(x: vec3f, u: f32) -> vec3f {
  let a = flow(x,u);
  let b = flow(x + 0.05*a,u);
  let c = flow(x + 0.05*b,u);
  let d = flow(x + 0.1*c,u);
  return x + (0.1/6.0)*(a + 2.0*b + 2.0*c + d);
}
fn hidden(x: vec3f) -> f32 {
  let h = vec3f(x.x + 0.5*x.y, x.y + 0.25*x.z, x.z);
  return dot(max(h,vec3f(0.0)) + max(-h,vec3f(0.0)),vec3f(0.5,0.3,0.2));
}
@compute @workgroup_size(64)
fn main(@builtin(global_invocation_id) id: vec3u) {
  let i = id.x;
  if (i >= arrayLength(&values)) { return; }
  let j = (i / 9u)*6u;
  let x = rk(vec3f(states[j],states[j+1u],states[j+2u]),f32((i/3u)%3u)-1.0);
  let y = rk(vec3f(states[j+3u],states[j+4u],states[j+5u]),f32(i%3u)-1.0);
  let v = hidden(x) + hidden(y);
  let z = v / (1.0 + v);
  let stage = 0.1*(1.0-z);
  values[i] = (z+stage)/(1.0+stage);
}`;

// Independent exact zero-order-hold solution, not a second RK4 implementation.
function reference(states, j, u) {
  const h = 0.1, q = states[j], v = states[j+1], a = states[j+2];
  const q1 = q + h*v + h*h*a/2 + h**3*u/6;
  const v1 = v + h*a + h*h*u/2;
  const a1 = a + h*u;
  return 0.5*Math.abs(q1+v1/2) + 0.3*Math.abs(v1+a1/4) + 0.2*Math.abs(a1);
}

function cpuStep(s,j,u) {
  const x = [s[j],s[j+1],s[j+2]];
  const f = ([,v,a])=>[v,a,u];
  const add = (d,t)=>x.map((xi,i)=>xi+t*d[i]);
  const a = f(x), b = f(add(a,0.05)), c = f(add(b,0.05)), d = f(add(c,0.1));
  const [q,v,r] = x.map((xi,i)=>xi+0.1/6*(a[i]+2*b[i]+2*c[i]+d[i]));
  return 0.5*Math.abs(q+v/2)+0.3*Math.abs(v+r/4)+0.2*Math.abs(r);
}

function check(states, values) {
  let maxError = 0, mismatches = 0, maxRegret = 0, close = 0;
  let rechecks = 0, hybridMismatches = 0;
  const actions = Array(9).fill(0);
  for (let i=0; i<states.length/6; i++) {
    let best = 0, chosen = 0, second = Infinity;
    const scores = [];
    for (let k=0; k<9; k++) {
      const v = reference(states,6*i,Math.floor(k/3)-1) + reference(states,6*i+3,k%3-1);
      scores.push((v+0.1)/(1+v+0.1));
      const value = values[9*i+k];
      if (!Number.isFinite(value)) throw Error("Saída não finita");
      maxError = Math.max(maxError,Math.abs(value-scores[k]));
      if (scores[k] < scores[best]) { second = scores[best]; best = k; }
      else if (k) second = Math.min(second,scores[k]);
      if (value < values[9*i+chosen]) chosen = k;
    }
    // Experimental safeguard, not a certified error bound. Re-evaluate the
    // entire row in f64 by RK4, independently of the analytical oracle.
    let hybrid = chosen;
    const row = values.subarray(9*i,9*i+9);
    if (row.some((v,k)=>k!==chosen && v-row[chosen]<=2e-6)) {
      rechecks++;
      let min = Infinity;
      for (let k=0; k<9; k++) {
        const v = cpuStep(states,6*i,Math.floor(k/3)-1) + cpuStep(states,6*i+3,k%3-1);
        const z = v/(1+v), c = 0.1*(1-z), score = (z+c)/(1+c);
        if (score < min) { min = score; hybrid = k; }
      }
    }
    if (hybrid !== best) hybridMismatches++;
    actions[chosen]++;
    if (second-scores[best] <= 2e-6) close++;
    if (chosen !== best) mismatches++;
    maxRegret = Math.max(maxRegret,scores[chosen]-scores[best]);
  }
  return {rechecks,hybridMismatches,maxError,mismatches,maxRegret,close,actions,pass:maxError<=1e-6 && mismatches===0};
}

async function run(n, stress) {
  const adapter = await navigator.gpu?.requestAdapter();
  if (!adapter) throw Error("WebGPU indisponível. Tente um navegador compatível em localhost ou HTTPS.");
  const device = await adapter.requestDevice();
  const states = new Float32Array(n*6);
  let seed = 12345;
  for (let i=0;i<states.length;i++) {
    seed = (Math.imul(1664525,seed)+1013904223)>>>0;
    states[i] = seed/2147483648-1;
  }
  // Solve for equal scores of u=0 and u=-1 near a=0.05.
  // q and v stay positive. |a1| is the only term that changes sign.
  if (stress) {
    const h = 0.1;
    const gap = 0.5*(h**3/6 + h*h/4) + 0.3*(h*h/2 + h/4);
    const tie = (h-gap/0.2)/2;
    for (let i=0;i<n;i++) {
      states.set([0.7,0.3,tie+((i%33)-16)*1e-8,0,0,0],6*i);
    }
  }
  const size = n*9*4, U = GPUBufferUsage;
  try {
    device.pushErrorScope("validation");
    const input = device.createBuffer({size:states.byteLength,usage:U.STORAGE|U.COPY_DST});
    const output = device.createBuffer({size,usage:U.STORAGE|U.COPY_SRC});
    const read = device.createBuffer({size,usage:U.COPY_DST|U.MAP_READ});
    const start = performance.now();
    const pipeline = await device.createComputePipelineAsync({
      layout:"auto",compute:{module:device.createShaderModule({code:shader}),entryPoint:"main"}
    });
    const compilationMs = performance.now()-start;
    const group = device.createBindGroup({layout:pipeline.getBindGroupLayout(0),
      entries:[input,output].map((buffer,binding)=>({binding,resource:{buffer}}))});
    const times = [];
    let result;
    for (let t=0;t<6;t++) {
      const begin = performance.now();
      device.queue.writeBuffer(input,0,states);
      const encoder = device.createCommandEncoder();
      const pass = encoder.beginComputePass();
      pass.setPipeline(pipeline);
      pass.setBindGroup(0,group);
      pass.dispatchWorkgroups(Math.ceil(n*9/64));
      pass.end();
      encoder.copyBufferToBuffer(output,0,read,0,size);
      device.queue.submit([encoder.finish()]);
      await read.mapAsync(GPUMapMode.READ);
      const values = new Float32Array(read.getMappedRange().slice(0));
      read.unmap();
      times.push(performance.now()-begin);
      const current = check(states,values);
      if (result && JSON.stringify(result)!==JSON.stringify(current)) throw Error("Resultado não repetível");
      result = current;
    }
    const error = await device.popErrorScope();
    if (error) throw Error(error.message);
    const info = adapter.info;
    return {browser:navigator.userAgent,vendor:info?.vendor,architecture:info?.architecture,
      fallback:info?.isFallbackAdapter??"desconhecido",n,candidates:n*9,stress,seed:stress?null:12345,
      compilationMs,firstMs:times[0],warmMs:times.slice(1),medianMs:times.slice(1).sort((a,b)=>a-b)[2],...result};
  } finally { device.destroy(); }
}

const button = document.querySelector("#run"), report = document.querySelector("#report");
button.onclick = async () => {
  button.disabled = true;
  delete document.body.dataset.done;
  report.textContent = "Calculando…";
  try { report.textContent = JSON.stringify(await run(Number(document.querySelector("#size").value), document.querySelector("#stress").checked),null,2); }
  catch (e) { report.textContent = String(e); }
  finally { button.disabled = false; document.body.dataset.done = "yes"; }
};
