import fs from 'node:fs';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
const names=['stock','scalar','simd','stock-simd'];
const sha=b=>createHash('sha256').update(b).digest('hex');
const bins=names.map(n=>fs.readFileSync(n+'/wasm32-unknown-unknown/release/optimal_control_rust.wasm'));
const es=await Promise.all(bins.map(async b=>(await WebAssembly.instantiate(b,{})).instance.exports));
const bits=x=>Buffer.from(new Uint8Array(x.buffer,x.byteOffset,x.byteLength)).toString('hex');
let seed=98765;
function rand(){seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/2**32;}
function graph(d,m,kind){
 const op=[],a=[],b=[],c=[],active=[];
 function push(o,aa=-1,bb=-1,cc=0){const i=op.length;op.push(o);a.push(aa);b.push(bb);c.push(cc);active.push(o===0?0:1);return i;}
 const syms=Array.from({length:d+m},(_,i)=>push(1,i));
 let outputs=[];
 if(kind==='cost'){let q=push(0,-1,-1,1);for(const x of syms)q=push(4,q,push(6,x,x));outputs=[q];}
 else if(kind==='constant'){outputs=Array.from({length:d},(_,i)=>syms[d+i%m]);}
 else if(kind==='sqrt'){outputs=Array.from({length:d},(_,i)=>push(20,syms[i]));}
 else for(let i=0;i<d;i++){outputs.push(push(4,push(9,syms[(i+1)%d]),syms[d+i%m]));}
 return [op,a,b,c,active,outputs];
}
function call(e, profile,mode){
 const {d,m,rows,dt,substeps,kind,x,u,lo,hi,tlo,thi,cost}=profile;
 const all=[];
 const view=(f,p,n)=>new (f==='f64'?Float64Array:Int32Array)(e.memory.buffer,p,n);
 function alloc(f,arr){let p=e['cl_alloc_'+f](arr.length);assert.ok(p>0);all.push([f,p,arr.length]);view(f,p,arr.length).set(arr);return p;}
 function vals(f,n,v){return alloc(f,new (f==='f64'?Float64Array:Int32Array)(n).fill(v));}
 function tape(g){return [g[0].length,...g.map((arr,i)=>alloc(i===3?'f64':'i32',arr))];}
 try {
 const dyn=tape(graph(d,m,kind)),cg=tape(graph(d,m,'cost'));
 const op=vals('f64',rows*d,-13),cp=vals('f64',rows,-17),ap=vals('i32',rows,-21),tp=vals('i32',rows,-23);
 const n=rows*d*substeps*4,rp=vals('f64',n,-29);
 const args=[d,m,rows,dt,substeps,...dyn,+cost,...cg,...[lo,hi,tlo,thi,x,u].map(v=>alloc('f64',v)),op,cp,ap,tp];
 if(mode!=='cl_vi_rk4_batch')args.push(rp,n);
 const rc=e[mode](...args); assert.equal(rc,0);
 return {rc,o:bits(view('f64',op,rows*d)),c:bits(view('f64',cp,rows)),a:bits(view('i32',ap,rows)),t:bits(view('i32',tp,rows)),r:mode==='cl_vi_rk4_batch'?null:bits(view('f64',rp,n)),
   adm:[...view('i32',ap,rows)],term:[...view('i32',tp,rows)]};
 }finally{for(const [f,p,n] of all.reverse())e['cl_free_'+f](p,n);}
}
const rows=35, modes=['cl_vi_rk4_batch','cl_vi_rk4_retain_batch','cl_vi_rk4_domain_retain_batch'];
let counts={cases:0,rows:0,admissible:0,rejected:0,terminal:0};const transcript=[];
for(const d of [1,2,3,6,7,12,20,63])for(const kind of ['nonlinear','constant','sqrt'])for(const cost of [false,true]){
 const m=d===63?1:2,dt=.2,substeps=3;
 const lo=Array(d).fill(-1),hi=Array(d).fill(1),tlo=Array(d).fill(-.1),thi=Array(d).fill(.1);
 const x=Array.from({length:rows*d},()=>2*rand()-1),u=Array.from({length:rows*m},()=>4*rand()-2);
 const row=(r,v)=>x.fill(v,r*d,(r+1)*d),action=(r,v)=>u.fill(v,r*m,(r+1)*m);
 row(0,0);action(0,0);x[0]=-0;
 row(1,.98);action(1,2);
 row(2,-.98);action(2,-2);
 row(3,0);action(3,Number.MAX_VALUE);
 row(4,0);action(4,Number.MIN_VALUE);
 row(5,2);
 row(6,.2);x[6*d+d-1]=NaN;
 row(7,.3);u[7*m]=Infinity;
 row(8,-.2);
 row(9,.2);x[9*d+d-1]=1-Number.EPSILON/2;
 row(10,0);x[10*d]=Number.MIN_VALUE;
 row(11,.9);action(11,2);
 for(const mode of modes){
 const results=es.map(e=>call(e,{d,m,rows,dt,substeps,kind,cost,x,u,lo,hi,tlo,thi},mode));
 for(let i=1;i<results.length;i++)assert.deepEqual(results[0],results[i],JSON.stringify([d,kind,cost,mode,names[i]]));
 const r=results[0];
 const domain=mode.includes('domain_');
 assert.equal(r.term[0],domain?0:1);
 assert.equal(r.adm[5],0);assert.equal(r.adm[6],0);assert.equal(r.adm[7],0);
 if(kind==='sqrt')assert.equal(r.adm[8],0);
 if(kind==='constant'){
   assert.equal(r.adm[1],0);assert.equal(r.adm[2],0);assert.equal(r.adm[11],0);
   const b=Buffer.from(r.o,'hex');
   assert.equal(b.readDoubleLE(d*8),.98+(.5*(dt/substeps))*2);
   assert.equal(b.readDoubleLE(11*d*8),.9+(dt/substeps)*2);
   if(r.r){
      const retained=Buffer.from(r.r,'hex'),stride=d*substeps*4;
      assert.equal(retained.readDoubleLE((stride+d)*8),-29);
      assert.equal(retained.readDoubleLE((11*stride+2*d)*8),.9+(.5*(dt/substeps))*2);
      assert.equal(retained.readDoubleLE((11*stride+3*d)*8),-29);
   }
 }
 counts.cases++;counts.rows+=rows;counts.admissible+=r.adm.filter(a=>a===1).length;counts.rejected+=r.adm.filter(a=>a===0).length;counts.terminal+=r.term.filter(a=>a===1).length;
 transcript.push([d,kind,cost,mode,sha(JSON.stringify(r))]);
 }
}
assert.ok(counts.terminal&&counts.rejected&&counts.admissible);
console.log(JSON.stringify({binaries:names.map((name,i)=>({name,sha:sha(bins[i])})),...counts,transcript:sha(JSON.stringify(transcript)),node:process.version},null,2));
