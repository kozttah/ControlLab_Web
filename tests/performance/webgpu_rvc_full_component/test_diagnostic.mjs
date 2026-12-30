// Offline mocks: actual full gate entry point and native observer shape only.
// No GPU, shader compilation, physical calculation, or numerical acceptance.
import assert from 'node:assert/strict';
import {copyFileSync,mkdtempSync,readFileSync,rmSync,writeFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import os from 'node:os';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {Diagnostic} from './diagnostic.mjs';

const root=mkdtempSync(path.join(os.tmpdir(),'full-component-mock-')),from=new URL('.',import.meta.url);
const mockNative=`
import {createHash} from 'node:crypto';
export const need=(p,label)=>{if(!p)throw new Error(label);};
export const install=()=>{};export const isSoftware=a=>Boolean(a);
export const sha=async v=>createHash('sha256').update(v).digest('hex');
let current;
export const beginTrace=()=>current={events:[],writes:[],reads:[],errors:0};
export const trace=()=>current;
`;
const mockSelective=`export function prepareSelective(){if(globalThis.faults.has('prepare_selective'))throw new Error('PRIVATE preparation secret');return {modules:{vjp:'vjp'},stock:new Uint8Array(4),physics:new Float32Array(4)};}`;
try{
 for(const f of ['worker.mjs','diagnostic.mjs'])copyFileSync(new URL(f,from),path.join(root,f));
 const modules={
  'native.mjs':mockNative,'selective.js':mockSelective,
  'score.js':"export const prepareActorVIScoreShader=()=> 'rb';export const validateActorVIScoreReadback=()=>{if(globalThis.currentKind==='uncertain')throw {reason:'numerically_uncertain'};};",
  'term.js':"export const prepareActorCScoreShader=()=> 'c';",
  'shared.js':"export const prepareActorSharedScoreShader=()=> 'shared';",
  'package.json':'{"type":"module"}',
 };
 for(const [f,s] of Object.entries(modules))writeFileSync(path.join(root,f),s);
 const {run,runArm}=await import(pathToFileURL(path.join(root,'worker.mjs')));
 const {trace}=await import(pathToFileURL(path.join(root,'native.mjs')));
 const originalNav=Object.getOwnPropertyDescriptor(globalThis,'navigator'),originalFetch=globalThis.fetch;
 let disposals=[],objects=[],alloc=0,bindid=0,entry,activeBind,encid=0;
 const ev=(...event)=>trace().events.push(event);
 const fault=label=>{if(globalThis.faults.has(label))throw new Error('PRIVATE secret '+label);};
 const words=b=>new Uint32Array(b.bytes.buffer);
 function simulate(){
  // Independent synthetic control-path mock; no physical math.
  const input=new Float32Array(objects[0].bytes.buffer),score=new Float32Array(objects[2].bytes.buffer);
  const pr=words(objects[3]),meta=objects[5].bytes,ctl=words(objects[6]),n=input[0];
  const phase=entry==='actor_vi_score'?0:entry==='actor_c_score'?1:activeBind-1;
  function sentinel(row){score.fill(0,row*24,(row+1)*24);score[row*24]=score[row*24+23]=1;meta.fill(0,row*400,(row+1)*400);}
  if(phase===1){
   if(pr[4]!==0)return;
   const base=64*ctl[65],expected=Math.min(64,ctl[64]-Math.min(base,ctl[64]));
   if(!Number.isFinite(n)||ctl[65]>=16||ctl[67]!==Math.min(base,ctl[64])||n!==expected){pr[4]|=1;return;}
   if(n===0)return;
  }else if(phase!==0){pr[4]|=1;return;}
  if(!Number.isFinite(n)||n<1||n>64||Math.floor(n)!==n){for(let r=0;r<64;r++)sentinel(r);return;}
  for(let r=0;r<n;r++){
   if(Number.isNaN(input[r*8+1]))sentinel(r);
   else{score.fill(0,r*24,(r+1)*24);meta.fill(0,r*400,(r+1)*400);}
  }
 }
 function makeDevice(){
  alloc=bindid=encid=0;objects=[];
  return {
   pushErrorScope(){fault('scope_push');},
   async popErrorScope(){fault('scope_pop');return null;},
   createBuffer({size}){
    if(alloc===1)fault('allocate');const id=++alloc,bytes=new Uint8Array(size);ev('new',id);
    const obj={id,bytes,mapState:'unmapped',
     destroy(){disposals.push(id);ev('destroy',id);if(id===1)fault('cleanup');},
     async mapAsync(){ev('map',id);fault('map');this.mapState='mapped';},
     getMappedRange(){ev('range',id);fault('read');trace().reads.push({bytes:bytes.slice()});return bytes.buffer;},
     unmap(){ev('unmap',id);fault('unmap');this.mapState='unmapped';},
    };objects.push(obj);return obj;
   },
   destroy(){disposals.push('device');ev('device_destroy');},
   createShaderModule(){ev('module');fault('module');return {async getCompilationInfo(){ev('compile_info');fault('compile_info');return {messages:[]};}};},
   createBindGroupLayout(){fault('layout');return {};},createPipelineLayout(){return {};},
   createBindGroup({entries}){const id=++bindid;ev('bind',id,entries.map(e=>[e.binding,e.resource.buffer.id,0,-1]));return {id};},
   async createComputePipelineAsync({compute}){fault('pipeline');entry=compute.entryPoint;ev('pipeline',entry);return {entry};},
   queue:{
    writeBuffer(b,off,v){
     const raw=ArrayBuffer.isView(v)?new Uint8Array(v.buffer,v.byteOffset,v.byteLength):new Uint8Array(v);
     b.bytes.set(raw,off);trace().writes.push({buffer:b.id,offset:off,bytes:raw.slice()});ev('write',b.id,off,raw.length,0);
    },
    submit(){ev('submit');fault('submit');},
   },
   createCommandEncoder(){const id=++encid;ev('encoder');fault('encode');return {
    beginComputePass(){return {setPipeline(){},setBindGroup(_n,b){activeBind=b.id;},dispatchWorkgroups(){ev('dispatch',id,entry,activeBind,1,1,1);fault('dispatch');simulate();},end(){}};},
    copyBufferToBuffer(src,offset,dst,dstoff,size){ev('copy');fault('copy');dst.bytes.set(src.bytes.subarray(offset,offset+size),dstoff);},
    finish(){return {};},
   };},
  };
 }
 function setup(faults=[]){
  alloc=bindid=encid=0;objects=[];disposals=[];globalThis.faults=new Set(faults);
  Object.defineProperty(globalThis,'navigator',{configurable:true,value:{gpu:{async requestAdapter(){fault('adapter');return {async requestDevice(){fault('device');ev('device');return makeDevice();}};}}}});
 }
 const names=['q01','asymmetric','guard_h_+1','guard_h_-1','guard_k_+1','guard_k_-1','guard_zero_+0','guard_uncertain_+0'];
 const sizes=[64,4,1,1,1,1,1,1],kinds=['regular','regular','guard','guard','guard','guard','guard','uncertain'];
 const fixture=names.map((name,i)=>({name,kind:kinds[i],model:{ir:{nodes:[]}},physics:[1],rows:Array.from({length:sizes[i]},()=>Array(8).fill(0))}));
 globalThis.self={isSecureContext:true,crossOriginIsolated:true};
 globalThis.fetch=async()=>({json:async()=>fixture});
 let dispatches=0,allocations=0,writes=0;
 for(let i=0;i<8;i++){
  setup();globalThis.currentKind=kinds[i];
  const seen=[],diag=new Diagnostic(p=>seen.push(p)),out=await run(i,diag),snap=diag.snapshot();
  assert.equal(out.name,names[i]);assert.equal(out.n,sizes[i]);assert.equal(out.comparison.length,i===0?17:3);
  assert.deepEqual(Object.keys(snap.finished),['rb','c','shared']);assert.equal(snap.primary,null);assert.equal(snap.stage,'complete');
  for(const [arm,count,buffers,binds,armWrites] of i===0?[['rb',7,8,1,37],['c',9,8,1,47],['shared',17,11,3,90]]:[['rb',2,8,1,12],['c',1,8,1,7],['shared',3,11,3,20]]){
   const a=snap.finished[arm];assert.equal(a.counts.dispatch,count);assert.equal(a.counts.new,buffers);assert.equal(a.counts.bind,binds);assert.equal(a.counts.write,armWrites);assert.equal(a.cleanup.buffer.success,buffers);
   dispatches+=count;allocations+=buffers;writes+=armWrites;
  }
  for(const v of out.comparison)if(v.id!=='wrong_phase')assert.equal(v.sha,v.stock_sha);
  if(i===0){
   const nan=out.comparison.find(v=>v.id==='c_nan_count');
   assert.equal(nan.sha,'96ab79d234327272f0f7c2cdad9482236d1c46f912722d46991c052f5267ada8');
  }
  assert.equal(disposals.filter(x=>x==='device').length,3);
  assert.ok(!JSON.stringify(seen).includes('PRIVATE'));
  // Only mock synthetic inputs in offline output; production receipt never contains score/meta.
  if(process.argv.includes('--emit'))console.log(JSON.stringify({index:i,progress:snap,record:out}));
 }
 assert.equal(dispatches,75);assert.equal(allocations,216);assert.equal(writes,447);
 // Fail before first dispatch and then on a late-index profile, preserving independent cleanup.
 setup(['pipeline','cleanup']);const dual=new Diagnostic();
 await assert.rejects(run(0,dual),/PRIVATE secret pipeline/);
 assert.equal(dual.primary.stage,'pipeline');assert.equal(dual.primary.arm,'rb');assert.equal(dual.cleanup.buffer.failed,1);assert.equal(dual.cleanup.device.success,1);
 setup(['map']);const late=new Diagnostic();await assert.rejects(run(7,late),/PRIVATE secret map/);
 assert.equal(late.primary.stage,'map');assert.equal(late.primary.case,'rb_valid');assert.equal(late.cleanup.device.success,1);
 setup();for(const invalid of [-1,8,1.5])await assert.rejects(run(invalid,new Diagnostic()),/cell/);
 // Worker refuses reordered or truncated fixture.
 globalThis.fetch=async()=>({json:async()=>fixture.slice(1)});await assert.rejects(run(0,new Diagnostic()),/cell/);
 globalThis.fetch=originalFetch;delete globalThis.self;
 if(originalNav)Object.defineProperty(globalThis,'navigator',originalNav);else delete globalThis.navigator;
 // Actual runner PAGE_RUN watchdog preserved (no browser).
 const pageSource=readFileSync(new URL('runner.py',from),'utf8').match(/PAGE_RUN = """([\s\S]*?)"""/)[1];
 let instance,timer,terminated=0,posted=[];
 class TestWorker{constructor(){instance=this;}postMessage(v){posted.push(v);}terminate(){terminated++;}}
 const pfn=new Function('Worker','window','setTimeout','clearTimeout','return ('+pageSource+')');
 const fn=pfn(TestWorker,{rvcProgress:async()=>{}},(f,ms)=>{assert.equal(ms,360000);timer=f;return 1;},()=>{});
 let p=fn(7);instance.onmessage({data:{kind:'progress',progress:{stage:'map'}}});timer();
 assert.deepEqual(await p,{ok:false,transport:'worker_timeout',last:{stage:'map'}});
 assert.deepEqual(posted,[7]);assert.equal(terminated,1);
 console.log('offline full gate: 8 profile mocks, 75 dispatches, 216 allocations, 447 writes, exact NaN packet, cleanup/failure/roster/watchdog passed');
}finally{rmSync(root,{recursive:true,force:true});}
