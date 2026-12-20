import assert from 'node:assert/strict';
import fs from 'node:fs';

// Exercise the shipped Wasm ABI directly, not the production Worker (WP06).
const module = new WebAssembly.Module(fs.readFileSync(process.argv[2]));
assert.deepEqual(WebAssembly.Module.imports(module), []);
const {exports: e} = new WebAssembly.Instance(module);
const f = (n) => e.cl_alloc_f64(n);
const i = (n) => e.cl_alloc_i32(n);
const view = (p,n) => new Float64Array(e.memory.buffer,p,n);
function compare(x,y) {
  assert.equal(x.length,y.length);
  for(let k=0;k<x.length;k++) assert.ok(Math.abs(x[k]-y[k])<1e-13);
}
const widths=i(3), params=f(9), x=f(4), saved=f(10), raw=f(2), cot=f(2), gp=f(9), gx=f(4);
new Int32Array(e.memory.buffer,widths,3).set([2,2,1]);
view(params,9).set([1,-1,2,0,0,0,2,3,0.1]);
view(x,4).set([1,0,-1,0]);
view(cot,2).set([0.7,-0.3]);
assert.equal(e.cl_actor_mlp_forward_batch(2,3,widths,9,5,params,x,saved,raw),0);
compare(view(raw,2),[2.1,3.1]);
compare(view(saved,10),[1,0,1,0,Math.tanh(2.1),-1,0,0,1,Math.tanh(3.1)]);
assert.equal(e.cl_actor_mlp_vjp_batch(2,3,widths,9,5,7,params,saved,cot,gp,gx),0);
compare(view(gp,9),[1.4,0.9,0,0,1.4,-0.9,0.7,-0.3,0.4]);
compare(view(gx,4),[1.4,2.8,0.9,0]);
assert.equal(e.cl_actor_mlp_vjp_batch(2,3,widths,9,5,4,params,saved,cot,0,gx),0);
const a=1-Math.tanh(2.1)**2,b=1-Math.tanh(3.1)**2;
compare(view(gx,4),[1.4*a,2.8*a,0.9*b,0]);

const g=f(2), z=f(2), modelDx=f(4), scale=f(2), out=f(4), factor=f(2);
view(g,2).set([0.3,0.2]);
view(z,2).set([0.3,0.8]);
view(modelDx,4).set([1,2,3,4]);
view(scale,2).set([2,4]);
assert.equal(e.cl_actor_trajectory_adjoint_batch(2,2,g,z,modelDx,gx,scale,out,factor),0);
compare(view(out,4),[1+0.7*a,2+0.7*a,3+0.45*b,4]);
compare(view(factor,2),[(1/1.21)**2,(1/1.04)**2]);
assert.equal(e.cl_actor_mlp_forward_batch(513,3,0,0,0,0,0,0,0),1);
assert.equal(e.cl_actor_mlp_vjp_batch(2,3,widths,10,5,7,params,saved,cot,gp,gx),1);
assert.equal(e.cl_actor_trajectory_adjoint_batch(513,2,0,0,0,0,0,0,0),1);
console.log('Wasm actor forward, parameter VJP, state VJP, trajectory recurrence and bounds passed.');
