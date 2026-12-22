// Reproduction copy: binary paths are positional arguments (stock, scalar, SIMD).
import fs from 'node:fs';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
const stock=process.argv[2];
const scalar=process.argv[3];
const simd=process.argv[4];
const sha=b=>createHash('sha256').update(b).digest('hex');
const names=['stock','scalar','simd'];
const bins=[stock,scalar,simd].map(p=>fs.readFileSync(p));
const mod=await Promise.all(bins.map(b=>WebAssembly.instantiate(b,{})));
const es=mod.map(m=>m.instance.exports);
for(const e of es){assert.equal(e.cl_abi_version(),1);}
const bits=x=>Buffer.from(new Uint8Array(x.buffer,x.byteOffset,x.byteLength)).toString('hex');
let s=9827751;
const sample=()=>{s=(Math.imul(s,1664525)+1013904223)>>>0;return (s/4294967296-0.5)*2;};
function call(e,width,rows,p,x,kind){
  const saved=width.reduce((a,b)=>a+b,0), out=width.at(-1), count=p.length;
  const allocations=[];
  function alloc(type,n){const ptr=e['cl_alloc_'+type](n);assert.ok(ptr>0);allocations.push([type,ptr,n]);return ptr;}
  let wp, pp, xp, ap, yp, cp, gp, ip;
  try{
    wp=alloc('i32',width.length);pp=alloc('f64',count);xp=alloc('f64',x.length);
    ap=alloc('f64',rows*saved);yp=alloc('f64',rows*out);
    cp=alloc('f64',rows*out);gp=alloc('f64',count);ip=alloc('f64',x.length);
    function f(ptr,n){return new Float64Array(e.memory.buffer,ptr,n);}
    new Int32Array(e.memory.buffer,wp,width.length).set(width);
    f(pp,count).set(p);f(xp,x.length).set(x);
    f(ap,rows*saved).fill(17);f(yp,rows*out).fill(-19);
    f(cp,rows*out).fill(.125);f(gp,count).fill(51);f(ip,x.length).fill(-53);
    const rc=e.cl_actor_mlp_forward_batch(rows,width.length,wp,count+(kind==='bad_count'?1:0),saved,pp,xp,ap,yp);
    const res={rc,a:bits(f(ap,rows*saved)),y:bits(f(yp,rows*out)),g:null};
    assert.equal(rc,kind==='bad_count'?1:kind==='normal'?0:2);
    if(rc===0){const v=e.cl_actor_mlp_vjp_batch(rows,width.length,wp,count,saved,7,pp,ap,cp,gp,ip);assert.equal(v,0);
      res.g=bits(f(gp,count));res.i=bits(f(ip,x.length));
    }
    return res;
  } finally {for(const [type,ptr,n] of allocations.reverse()){e['cl_free_'+type](ptr,n);}}
}
const shapes=[[2,1,1],[2,3,2],[2,2,3],[2,4,4],[6,16,2],[12,32,4],[20,64,8]];
let cases=0, rowsOk=0, vjpCases=0;const outputs=[];
for(const w of shapes){
 const n=w.slice(1).reduce((a,o,i)=>a+(w[i]+1)*o,0);
 for(const kind of ['normal','overflow','nan','bad_count']){
   const rows=(w[0]===2?3:33);
   const x=Float64Array.from({length:rows*w[0]},sample), p=Float64Array.from({length:n},sample);
   x[0]=-0.0;x[1]=Number.MIN_VALUE;p[0]=-0.0;p[1]=Number.MIN_VALUE;
   if(kind==='overflow'){x[w[0]]=Number.MAX_VALUE;p[0]=Number.MAX_VALUE;}
   if(kind==='nan')new BigUint64Array(x.buffer)[w[0]]=0x7ff8000000000011n;
   const rr=es.map(e=>call(e,w,rows,p,x,kind));
   assert.deepEqual(rr[0],rr[1],JSON.stringify([w,kind,'stock-vs-scalar']));
   assert.deepEqual(rr[1],rr[2],JSON.stringify([w,kind,'scalar-vs-simd']));
   const r=rr[0];cases++;if(r.rc===0){rowsOk+=rows;vjpCases++;}
   outputs.push({w,kind,rows,rc:r.rc,av:sha(Buffer.from(r.a,'hex')),yv:sha(Buffer.from(r.y,'hex')),grad:r.g&&sha(Buffer.from(r.g,'hex'))});
 }
}
console.log(JSON.stringify({binaries:names.map((name,i)=>({name,sha:sha(bins[i])})),cases,rowsOk,vjpCases,transcript:sha(Buffer.from(JSON.stringify(outputs))),node:process.version},null,2));
