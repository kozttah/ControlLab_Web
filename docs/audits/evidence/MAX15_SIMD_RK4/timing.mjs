import fs from 'node:fs';import os from 'node:os';import assert from 'node:assert/strict';import {createHash} from 'node:crypto';
const sha=b=>createHash('sha256').update(b).digest('hex');
const pin=JSON.parse(fs.readFileSync('parity.json','utf8')).binaries;
const es=[];for(const spec of pin){const b=fs.readFileSync(spec.name+'/wasm32-unknown-unknown/release/optimal_control_rust.wasm');assert.equal(sha(b),spec.sha);es.push((await WebAssembly.instantiate(b,{})).instance.exports);}
const names=pin.map(p=>p.name);assert.deepEqual(names,['stock','scalar','simd','stock-simd']);
const orders=[[0,1,2,3],[1,2,3,0],[2,3,0,1],[3,0,1,2],[3,2,1,0],[2,1,0,3],[1,0,3,2],[0,3,2,1]];
let seed=12345;function rand(){seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/2**32;}
function graph(d,m,kind){
 const op=[],a=[],b=[],c=[],active=[];
 function push(o,aa=-1,bb=-1,cc=0){const i=op.length;op.push(o);a.push(aa);b.push(bb);c.push(cc);active.push(o===0?0:1);return i;}
 const syms=Array.from({length:d+m},(_,i)=>push(1,i));
 let outputs=[];
 if(kind==='cost'){outputs=[push(0,-1,-1,1)];}
 else if(kind==='linear'){assert.equal(d%m,0);const width=d/m;for(let i=0;i<d;i++)outputs.push(i%width===width-1?syms[d+Math.floor(i/width)]:syms[i+1]);}
 else for(let i=0;i<d;i++)outputs.push(push(4,push(9,syms[(i+1)%d]),syms[d+i%m]));
 return [op,a,b,c,active,outputs];
}
const configs=[{d:6,m:2,kind:'linear',rows:128,dt:.1,substeps:1,reps:150},{d:12,m:4,kind:'linear',rows:128,dt:.1,substeps:1,reps:100},{d:20,m:4,kind:'linear',rows:128,dt:.1,substeps:1,reps:60},{d:6,m:2,kind:'nonlinear',rows:128,dt:.1,substeps:2,reps:80}];
function setup(e,p){
  const {d,m,rows,dt,substeps,kind,x,u}=p, all=[];
  const view=(f,ptr,n)=>new(f==='f64'?Float64Array:Int32Array)(e.memory.buffer,ptr,n);
  function alloc(f,arr){const q=e['cl_alloc_'+f](arr.length);assert.ok(q>0);all.push([f,q,arr.length]);view(f,q,arr.length).set(arr);return q;}
  function vals(f,n,v){return alloc(f,new(f==='f64'?Float64Array:Int32Array)(n).fill(v));}
  function tape(g){return[g[0].length,...g.map((arr,i)=>alloc(i===3?'f64':'i32',arr))];}
  const dyn=tape(graph(d,m,kind)),cg=tape(graph(d,m,'cost'));
  const op=vals('f64',rows*d,-13),cp=vals('f64',rows,-17),ap=vals('i32',rows,-21),tp=vals('i32',rows,-23);
  const inputs=[Array(d).fill(-2),Array(d).fill(2),Array(d).fill(1.5),Array(d).fill(1.7),x,u].map(v=>alloc('f64',v));
  const args=[d,m,rows,dt,substeps,...dyn,0,...cg,...inputs,op,cp,ap,tp];
  function run(n){let rc=0;const t=performance.now();for(let i=0;i<n;i++)rc|=e.cl_vi_rk4_batch(...args);const ms=performance.now()-t;assert.equal(rc,0);return ms;}
  function snapshot(){for(const v of view('i32',ap,rows))assert.equal(v,1);for(const v of view('i32',tp,rows))assert.equal(v,0);return sha(Buffer.concat([Buffer.from(e.memory.buffer,op,rows*d*8),Buffer.from(e.memory.buffer,cp,rows*8),Buffer.from(e.memory.buffer,ap,rows*4),Buffer.from(e.memory.buffer,tp,rows*4)]));}
  function release(){for(const [f,p,n] of all.reverse())e['cl_free_'+f](p,n);}
  return {run,snapshot,release};
}
function quantile(xs,q){const a=[...xs].sort((x,y)=>x-y),i=(a.length-1)*q,j=Math.floor(i);return a[j]+(i-j)*(a[Math.min(j+1,a.length-1)]-a[j]);}
function stats(xs){return{median:quantile(xs,.5),iqr:quantile(xs,.75)-quantile(xs,.25),range:[Math.min(...xs),Math.max(...xs)],wins:xs.filter(v=>v>1).length};}
const result=[];
for(const c of configs){
 const x=Array.from({length:c.rows*c.d},()=>2*rand()-1),u=Array.from({length:c.rows*c.m},()=>Math.floor(rand()*3)-1);
 const inst=es.map(e=>setup(e,{...c,x,u}));try{
  inst.forEach(a=>a.run(20));const h=inst.map(a=>a.snapshot());assert.equal(new Set(h).size,1);
  const measurements=[];for(const order of orders){const ms=[0,0,0,0];for(const i of order)ms[i]=inst[i].run(c.reps);measurements.push({order:order.map(i=>names[i]),ms});}
  assert.ok(inst.every(a=>a.snapshot()===h[0]));
  result.push({...c,outputSha:h[0],measurements,ratios:{stockOverLocalSimd:stats(measurements.map(r=>r.ms[0]/r.ms[2])),scalarOverLocalSimd:stats(measurements.map(r=>r.ms[1]/r.ms[2])),stockOverGlobalSimd:stats(measurements.map(r=>r.ms[0]/r.ms[3])),stockOverScalar:stats(measurements.map(r=>r.ms[0]/r.ms[1]))}});
 }finally{inst.forEach(a=>a.release());}
}
console.log(JSON.stringify({node:process.version,cpu:os.cpus()[0]?.model,arms:pin,endpoint:'Node actual cl_vi_rk4_batch ABI including tape interpreter and its allocations and JS call overhead, excludes external allocation/copy/compilation/Worker; synthetic states and action rows, no active bound/target in timed cases, not WG02 end-to-end',result},null,2));
