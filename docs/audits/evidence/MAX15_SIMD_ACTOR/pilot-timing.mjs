// Reproduction copy: binary paths are positional arguments (stock, scalar, SIMD).
import fs from 'node:fs';import os from 'node:os';import assert from 'node:assert/strict';import {createHash} from 'node:crypto';
const specs=[
 {name:'stock',path:process.argv[2],sha:'e14ac9a5e92bd35c1765c6b2aada70d9052bcd2cebf26e06f3561568f2acb76d'},
 {name:'scalar',path:process.argv[3],sha:'980c0655c71b6c5586386941af1d586b4d9950804cf40d02ee76d5eaee5812ca'},
 {name:'simd',path:process.argv[4],sha:'de950019055194badbd01a645e8e0543873723d7a314443e95103601aa1e2b91'}
];
const sha=b=>createHash('sha256').update(b).digest('hex');
const mods=[];for(const spec of specs){const b=fs.readFileSync(spec.path);assert.equal(sha(b),spec.sha);mods.push(await WebAssembly.instantiate(b,{}));}
const cases=[{width:[6,32,32,2],rows:32,reps:500},{width:[12,64,64,4],rows:128,reps:100},{width:[20,64,64,8],rows:128,reps:100}];
const orders=[[0,1,2],[1,2,0],[2,0,1],[2,1,0],[1,0,2],[0,2,1],[2,0,1],[0,2,1],[1,0,2],[2,1,0],[1,2,0],[0,1,2]];
let seed=61377;const rng=()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return (seed/4294967296-.5)*.5;};
function setup(e,width,rows,p,x){assert.equal(e.cl_abi_version(),1);const saved=width.reduce((a,b)=>a+b),out=width.at(-1),count=p.length;
  const allocs=[];function a(type,n){const ptr=e['cl_alloc_'+type](n);assert.ok(ptr>0);allocs.push([type,ptr,n]);return ptr;}
  const wp=a('i32',width.length),pp=a('f64',count),xp=a('f64',x.length),ap=a('f64',rows*saved),yp=a('f64',rows*out);
  function f(ptr,n){return new Float64Array(e.memory.buffer,ptr,n);}
  new Int32Array(e.memory.buffer,wp,width.length).set(width); f(pp,count).set(p);f(xp,x.length).set(x);
  f(ap,rows*saved).fill(71);f(yp,rows*out).fill(-19);
  function run(reps){let status=0;const t=performance.now();for(let i=0;i<reps;i++){status|=e.cl_actor_mlp_forward_batch(rows,width.length,wp,count,saved,pp,xp,ap,yp);}const d=performance.now()-t;assert.equal(status,0);return d;}
  const hash=()=>sha(Buffer.concat([Buffer.from(e.memory.buffer,ap,rows*saved*8),Buffer.from(e.memory.buffer,yp,rows*out*8)]));
  const release=()=>{for(const [type,ptr,n] of allocs.reverse())e['cl_free_'+type](ptr,n);};
  return {run,hash,release};
}
const result=[];
function quantile(xs,q){const v=[...xs].sort((a,b)=>a-b);const i=(v.length-1)*q,lo=Math.floor(i);return v[lo]+(i-lo)*(v[Math.min(lo+1,v.length-1)]-v[lo]);}
function stats(xs){return {median:quantile(xs,.5),iqr:quantile(xs,.75)-quantile(xs,.25),range:[Math.min(...xs),Math.max(...xs)]};}
for(const c of cases){
 const count=c.width.slice(1).reduce((a,n,i)=>a+(c.width[i]+1)*n,0),p=Float64Array.from({length:count},rng),x=Float64Array.from({length:c.rows*c.width[0]},rng);
 const instances=mods.map(m=>setup(m.instance.exports,c.width,c.rows,p,x));
 try{
  instances.forEach((a)=>a.run(60));
  const hs=instances.map(a=>a.hash());assert.equal(new Set(hs).size,1);
  const measurements=[];
  for(const order of orders){const ms=[0,0,0];for(const i of order)ms[i]=instances[i].run(c.reps);measurements.push({order:order.map(i=>specs[i].name),ms});}
  assert.ok(instances.every(a=>a.hash()===hs[0]));
  const factors=measurements.map(r=>[r.ms[0]/r.ms[2],r.ms[1]/r.ms[2],r.ms[0]/r.ms[1]]);
  result.push({...c,outputSha:hs[0],measurements,ms:specs.map((sp,i)=>({name:sp.name,...stats(measurements.map(a=>a.ms[i]))})),ratios:{stockOverSimd:stats(factors.map(x=>x[0])),scalarOverSimd:stats(factors.map(x=>x[1])),stockOverScalar:stats(factors.map(x=>x[2]))}});
 }finally{instances.forEach(a=>a.release());}
}
console.log(JSON.stringify({node:process.version,cpu:os.cpus()[0]?.model,arch:process.arch,arms:specs.map(({name,sha})=>({name,sha})),endpoint:'Kernel ABI calls from Node on resident buffers; includes validation/layout and call overhead; excludes compilation, allocation/copies and Worker; synthetic shapes, no trained data',result},null,2));
