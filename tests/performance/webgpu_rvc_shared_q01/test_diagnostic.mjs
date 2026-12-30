// Offline mocks only: exercise the actual isolated Worker entry point without WebGPU.
import assert from 'node:assert/strict';
import {copyFileSync, mkdtempSync, readFileSync, rmSync, writeFileSync} from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {Diagnostic} from './diagnostic.mjs';

const root=mkdtempSync(path.join(os.tmpdir(),'q01-mock-'));
const from=new URL('.',import.meta.url);
const mockNative=`
export const need=(p,label)=>{if(!p)throw new Error(label);};
export const install=()=>{};
export const isSoftware=a=>Boolean(a);
export const sha=async()=> 'a'.repeat(64);
let current;
export const beginTrace=()=>current={events:[],reads:[],errors:0};
export const trace=()=>current;
`;
const mockSelective=`export function prepareSelective(){if(globalThis.faults.has('prepare_selective'))throw new Error('private preparation text');return {modules:{vjp:'vjp'},stock:new Uint8Array(4),physics:new Float32Array(4)};}`;
const mockScore=`export const prepareActorVIScoreShader=()=>{if(globalThis.faults.has('prepare_shader'))throw new Error('private shader text');return 'rb';};export const validateActorVIScoreReadback=()=>{};`;
const mockTerm=`export const prepareActorCScoreShader=()=> 'c';`;
const mockShared=`export const prepareActorSharedScoreShader=()=> 'shared';`;
try {
 for(const f of ['worker.mjs','diagnostic.mjs'])copyFileSync(new URL(f,from),path.join(root,f));
 for(const [f,s] of Object.entries({'native.mjs':mockNative,'selective.js':mockSelective,'score.js':mockScore,'term.js':mockTerm,'shared.js':mockShared,'package.json':'{"type":"module"}'}))writeFileSync(path.join(root,f),s);
 const {runArm,run}=await import(pathToFileURL(path.join(root,'worker.mjs')));
 const {trace}=await import(pathToFileURL(path.join(root,'native.mjs')));
 const originalNav=Object.getOwnPropertyDescriptor(globalThis,'navigator');
 let disposals=[],alloc=0,bindid=0,entry,activeBind;
 const ev=(...event)=>trace().events.push(event);
 const fault=label=>{if(globalThis.faults.has(label))throw new Error('PRIVATE secret value '+label);};
 function makeDevice(){
  return {
   pushErrorScope(){fault('scope_push');},
   async popErrorScope(){fault('scope_pop');return null;},
   createBuffer({size}){
    if(alloc===1)fault('allocate');const id=++alloc,bytes=new Uint8Array(size);ev('new',id);
    return {
     id,bytes,mapState:'unmapped',
     destroy(){disposals.push(id);ev('destroy',id);if(id===1)fault('cleanup');},
     async mapAsync(){ev('map',id);fault('map');this.mapState='mapped';},
     getMappedRange(){ev('range',id);fault('read');const ret=bytes.buffer;trace().reads.push({bytes:bytes.slice()});return ret;},
     unmap(){ev('unmap',id);fault('unmap');this.mapState='unmapped';},
    };
   },
   destroy(){disposals.push('device');ev('device_destroy');fault('device_destroy');},
   createShaderModule(){ev('module');fault('module');return {async getCompilationInfo(){ev('compile_info');fault('compile_info');return {messages:[]};}};},
   createBindGroupLayout(){fault('layout');return {};},createPipelineLayout(){return {};},
   createBindGroup(){ev('bind',++bindid);return {id:bindid};},
   async createComputePipelineAsync({compute}){fault('pipeline');entry=compute.entryPoint;ev('pipeline',entry);return {entry};},
   queue:{
    writeBuffer(b,off,v){const raw=ArrayBuffer.isView(v)?new Uint8Array(v.buffer,v.byteOffset,v.byteLength):new Uint8Array(v);b.bytes.set(raw,off);ev('write',b.id,off,raw.length,0);},
    submit(){ev('submit');fault('submit');},
   },
   createCommandEncoder(){ev('encoder');fault('encode');return {
    beginComputePass(){return {setPipeline(){},setBindGroup(_n,b){activeBind=b.id;},dispatchWorkgroups(){ev('dispatch',1,entry,activeBind,1,1,1);fault('dispatch');},end(){}};},
    copyBufferToBuffer(src,offset,dst,dstoff,size){ev('copy');fault('copy');dst.bytes.set(src.bytes.subarray(offset,offset+size),dstoff);if(globalThis.faults.has('validate'))dst.bytes[6144+25600+16]=255;},
    finish(){return {};},
   };},
  };
 }
 function setup(faults){
  alloc=0;bindid=0;disposals=[];globalThis.faults=new Set(faults);
  Object.defineProperty(globalThis,'navigator',{configurable:true,value:{gpu:{async requestAdapter(){fault('adapter');return {async requestDevice(){fault('device');ev('device');return makeDevice();}};}}}});
 }
 const a={model:{ir:{nodes:[]}},physics:[1],rows:Array.from({length:64},()=>Array(8).fill(0))};
 const roster=[{id:'rb_valid',phase:0,n:64}];
 setup([]);
 const all=[];
 const good=new Diagnostic(p=>all.push(p));
 const result=await runArm(a,'rb',roster,good);
 assert.equal(result.records.length,1);assert.equal(result.native.dispatches.length,1);
 assert.equal(result.native.buffers,8);assert.equal(result.native.destroyed,8);
 assert.deepEqual(disposals,[1,2,3,4,5,6,7,8,'device']);
 assert.equal(good.finished.rb.cleanup.scope.success,1);
 assert.equal(good.finished.rb.cleanup.buffer.success,8);
 // No reference error: phases used by trace check after finally is in scope.
 const scenarios=[
  ['adapter',0,false],['device',0,false],['prepare_selective',0,true],['prepare_shader',0,true],
  ['scope_push',0,true],['allocate',1,true],['module',8,true],['compile_info',8,true],
  ['layout',8,true],['pipeline',8,true],['encode',8,true],['dispatch',8,true],
  ['copy',8,true],['submit',8,true],['map',8,true],['read',8,true],['unmap',8,true],
  ['validate',8,true],['scope_pop',8,true],['cleanup',8,true],['device_destroy',8,true],
 ];
 for(const [label,n,device] of scenarios){
  setup([label]);
  const seen=[],diag=new Diagnostic(p=>seen.push(p));
  await assert.rejects(runArm(a,'rb',roster,diag));
  const snapshot=diag.snapshot();
  const want=['cleanup','device_destroy'].includes(label)?'cleanup':label;
  assert.equal(snapshot.primary.stage,want,label);
  assert.equal(snapshot.primary.arm,'rb',label);
  assert.equal(snapshot.primary.code,label==='validate'?'control':'unclassified',label);
  assert.equal(snapshot.cleanup.buffer.attempt,n,label);
  assert.equal(disposals.includes('device'),device,label);
  assert.ok(!JSON.stringify(seen).includes('PRIVATE')&&!JSON.stringify(seen).includes('secret'),label);
 }
 setup(['pipeline','cleanup']);
 const dual=new Diagnostic();
 await assert.rejects(runArm(a,'rb',roster,dual));
 assert.equal(dual.primary.stage,'pipeline');
 assert.deepEqual(dual.cleanup.buffer,{attempt:8,success:7,failed:1});
 assert.deepEqual(dual.cleanup.device,{attempt:1,success:1,failed:0});
 // RB scope regression and privacy, plus C/SHARED success and failure metadata.
 const both=[...roster,{id:'c_valid',phase:1,n:64,total:64,chunk:0,cursor:0}];
 for(const [arm,n,buf] of [['c',1,8],['shared',2,11]]){
  setup([]);const diag=new Diagnostic();const res=await runArm(a,arm,both,diag);
  assert.equal(res.records.length,n);assert.equal(res.native.buffers,buf);assert.equal(diag.finished[arm].cleanup.buffer.success,buf);
 }
 for(const arm of ['c','shared']){
  setup(['pipeline']);
  const diag=new Diagnostic();
  await assert.rejects(runArm(a,arm,roster,diag));
  assert.equal(diag.primary.arm,arm);
  assert.equal(diag.primary.stage,'pipeline');
 }
 // Q01 selection is enforced in the actual worker entry point before any adapter call.
 const priorFetch=globalThis.fetch;
 globalThis.self={isSecureContext:true,crossOriginIsolated:true};
 globalThis.fetch=async()=>({json:async()=>Array.from({length:8},(_,i)=>({name:i===0?'q01':'other',rows:a.rows}))});
 setup(['adapter']);
 const wrong=new Diagnostic();
 await assert.rejects(run(1,wrong),/cell/);
 assert.equal(wrong.stage,'fixture');
 const right=new Diagnostic();
 await assert.rejects(run(0,right),/PRIVATE secret value adapter/);
 assert.equal(right.primary.arm,'rb');assert.equal(right.primary.stage,'adapter');
 globalThis.fetch=priorFetch;delete globalThis.self;
 if(originalNav)Object.defineProperty(globalThis,'navigator',originalNav);else delete globalThis.navigator;
 // Exercise the exact PAGE_RUN transport: no browser, no GPU; preserve last progress on watchdog.
 const source=readFileSync(new URL('runner.py',from),'utf8');
 const pageSource=source.match(/PAGE_RUN = """([\s\S]*?)"""/)[1];
 let instance,timer,terminated=0,posted=[];
 class TestWorker{constructor(){instance=this;}postMessage(v){posted.push(v);}terminate(){terminated++;}}
 const pfn=new Function('Worker','window','setTimeout','clearTimeout','return ('+pageSource+')');
 const inbound=[];
 const fn=pfn(TestWorker,{rvcProgress:async p=>{inbound.push(p);}},
  (f,ms)=>{assert.equal(ms,360000);timer=f;return 1;},()=>{});
 let p=fn(0);instance.onmessage({data:{kind:'progress',progress:{stage:'pipeline'}}});timer();
 assert.deepEqual(await p,{ok:false,transport:'worker_timeout',last:{stage:'pipeline'}});
 p=fn(0);instance.onmessage({data:{kind:'progress',progress:{stage:'map'}}});instance.onerror({});
 assert.deepEqual(await p,{ok:false,transport:'worker_error',last:{stage:'map'}});
 p=fn(0);instance.onmessage({data:{kind:'terminal',ok:false,progress:{stage:'cleanup'}}});
 assert.deepEqual(await p,{ok:false,transport:'worker_failure',last:{stage:'cleanup'}});
 assert.deepEqual(posted,[0,0,0]);assert.equal(terminated,3);assert.equal(inbound.length,2);
 console.log('offline Q01 worker mock: success, 21 stage faults, two cleanup faults, C/SHARED, index guard and watchdog transport passed');
}finally{rmSync(root,{recursive:true,force:true});}
