import fs from 'node:fs';
import assert from 'node:assert/strict';
const module = new WebAssembly.Module(fs.readFileSync(process.argv[2]));
assert.deepEqual(WebAssembly.Module.imports(module), []);
const {exports:e}=new WebAssembly.Instance(module,{});
const N=2,D=1,M=1;
const f=(len)=>e.cl_alloc_f64(len), i=(len)=>e.cl_alloc_i32(len);
const fa=(p,len)=>new Float64Array(e.memory.buffer,p,len), ia=(p,len)=>new Int32Array(e.memory.buffer,p,len);
const lo=f(1),hi=f(1),nom=f(1),steps=f(3),u0=f(2),proposal=f(2);
fa(lo,1)[0]=2;fa(hi,1)[0]=6;fa(nom,1)[0]=4;fa(steps,3).set([0.25,0.5,1]);
fa(u0,2).set([4,4]);
function trampoline(n, fn) {
  const section=(id,payload)=>[id,payload.length,...payload];
  const bytes=[0,97,115,109,1,0,0,0,
      ...section(1,[1,0x60,n,...Array(n).fill(0x7f),1,0x7f]),
      ...section(2,[1,1,109,1,102,0,0]),
      ...section(7,[1,1,102,0,0])];
  const instance=new WebAssembly.Instance(new WebAssembly.Module(Uint8Array.from(bytes)),{m:{f:fn}});
  const table=e.__indirect_function_table;
  const idx=table.grow(1);
  table.set(idx,instance.exports.f);
  return idx;
}
let gnCalls=0, scored=0, gnRequests=0;
const gn=trampoline(6,(count,ids,p,g,w,ok)=>{
  gnCalls++;
  const cmds=fa(p,count), idx=ia(ids,count);
  for(let j=0;j<count;j++){
    fa(g,count)[j]=1+(cmds[j]-(3+2*idx[j]))**2;
    fa(w,count)[j]=0;
    ia(ok,count)[j]=1;
  }
  return 0;
});
assert.equal(e.cl_vi_gn_propose_batch(N,M,lo,hi,u0,gn,proposal),0);
assert.ok(fa(proposal,2)[0]<4 && fa(proposal,2)[1]>4);
const search=trampoline(8,(op,count,ids,p,v,dx,du,ok)=>{
  if (op===1) {
    gnRequests++;
    assert.equal(count,2);
    const rc=e.cl_vi_gn_propose_batch(count,M,lo,hi,p,gn,proposal);
    assert.equal(rc,0);
    for (let j=0;j<count;j++) fa(v,count)[j]=(fa(proposal,count)[j]-4)/2;
    return 0;
  }
  scored+=count;
  const cmds=fa(p,count),idx=ia(ids,count);
  for(let j=0;j<count;j++){
    const err=cmds[j]-(3+2*idx[j]);
    fa(v,count)[j]=0.1*err**2;
    fa(dx,count)[j]=0;
    fa(du,count)[j]=0.2*err;
    ia(ok,count)[j]=1;
  }
  return 0;
});
const acts=f(2), vals=f(2), grad=f(2), ok=i(2), count=i(1);
assert.equal(e.cl_vi_greedy_search_batch(N,D,M,lo,hi,nom,steps,3,1,search,acts,vals,grad,ok,count),0);
assert.deepEqual([...fa(acts,2)],[3,5]);
assert.deepEqual([...fa(vals,2)],[0,0]);
assert.deepEqual([...ia(ok,2)],[1,1]);
assert.equal(ia(count,1)[0],scored);
assert.equal(gnRequests,1);
console.log(JSON.stringify({actualActions:[...fa(acts,2)], scored,gnRequests,gnCalls,imports:WebAssembly.Module.imports(module),tableGrew:true}));

// Nominal ties with one boundary in each lane; without refinement the nominee wins.
assert.equal(e.cl_vi_greedy_search_batch(N,D,M,lo,hi,nom,steps,0,0,search,acts,vals,grad,ok,count),0);
assert.deepEqual([...fa(acts,2)],[4,4]);
assert.equal(ia(count,1)[0],6);
// Unsupported batch lengths must refuse before dereferencing caller pointers.
assert.equal(e.cl_vi_greedy_search_batch(513,D,M,0,0,0,0,0,0,search,0,0,0,0,0),1);
assert.equal(e.cl_vi_gn_propose_batch(513,M,0,0,0,gn,0),1);
