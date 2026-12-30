// Offline mocks of the actual one-case Worker; no browser or GPU execution.
import assert from 'node:assert/strict';
import {copyFileSync, mkdtempSync, readFileSync, rmSync, writeFileSync} from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {Diagnostic} from './diagnostic.mjs';

const root=mkdtempSync(path.join(os.tmpdir(),'nan-guard-mock-')),from=new URL('.',import.meta.url);
const mockNative=`
export const need=(p,label)=>{if(!p)throw new Error(label);};
export const install=()=>{};export const isSoftware=a=>Boolean(a);
export const sha=async()=> 'a'.repeat(64);
let current;
export const beginTrace=()=>current={events:[],writes:[],reads:[],errors:0};
export const trace=()=>current;
`;
const mockSelective=`export function prepareSelective(){if(globalThis.faults.has('prepare_selective'))throw new Error('PRIVATE preparation secret');return {modules:{vjp:'vjp'},stock:new Uint8Array(4),physics:new Float32Array(4)};}`;
const mockScore=`export const prepareActorVIScoreShader=()=>{throw new Error('FORBIDDEN RB');};`;
const mockTerm=`export const prepareActorCScoreShader=()=> 'c';`;
const mockShared=`export const prepareActorSharedScoreShader=()=> 'shared';`;
try{
 for(const f of ['worker.mjs','diagnostic.mjs'])copyFileSync(new URL(f,from),path.join(root,f));
 for(const [f,s] of Object.entries({'native.mjs':mockNative,'selective.js':mockSelective,'score.js':mockScore,'term.js':mockTerm,'shared.js':mockShared,'package.json':'{"type":"module"}'}))writeFileSync(path.join(root,f),s);
 const {runArm,run}=await import(pathToFileURL(path.join(root,'worker.mjs')));
 const {trace}=await import(pathToFileURL(path.join(root,'native.mjs')));
 const originalNav=Object.getOwnPropertyDescriptor(globalThis,'navigator'),originalFetch=globalThis.fetch;
 let disposals=[],objects=[],alloc=0,bindid=0,entry,activeBind,profile;
 const ev=(...event)=>trace().events.push(event);
 const fault=label=>{if(globalThis.faults.has(label))throw new Error('PRIVATE secret '+label);};
 const words=b=>new Uint32Array(b.bytes.buffer);
 function makeDevice(){
  alloc=0;bindid=0;objects=[];
  return {
   pushErrorScope(){fault('scope_push');},
   async popErrorScope(){fault('scope_pop');return null;},
   createBuffer({size}){
    if(alloc===1)fault('allocate');const id=++alloc,bytes=new Uint8Array(size);ev('new',id);
    const obj={id,bytes,mapState:'unmapped',
     destroy(){disposals.push(id);ev('destroy',id);if(id===1)fault('cleanup');},
     async mapAsync(){ev('map',id);fault('map');this.mapState='mapped';},
     getMappedRange(){ev('range',id);fault('read');const copy=bytes.slice();if(profile==='wrong_map')copy[0]^=1;trace().reads.push({bytes:copy});return bytes.buffer;},
     unmap(){ev('unmap',id);fault('unmap');this.mapState='unmapped';},
    };
    objects.push(obj);return obj;
   },
   destroy(){disposals.push('device');ev('device_destroy');fault('device_destroy');},
   createShaderModule(){ev('module');fault('module');return {async getCompilationInfo(){ev('compile_info');fault('compile_info');return {messages:[]};}};},
   createBindGroupLayout(){fault('layout');return {};},createPipelineLayout(){return {};},
   createBindGroup({entries}){const id=++bindid;ev('bind',id,entries.map(e=>[e.binding,e.resource.buffer.id,0,-1]));return {id};},
   async createComputePipelineAsync({compute}){fault('pipeline');entry=compute.entryPoint;ev('pipeline',entry);return {entry};},
   queue:{
    writeBuffer(b,off,v){
     const raw=ArrayBuffer.isView(v)?new Uint8Array(v.buffer,v.byteOffset,v.byteLength):new Uint8Array(v);
     b.bytes.set(raw,off);const copy=raw.slice();if(profile==='wrong_upload'&&b.id===1)copy[3]=0;
     trace().writes.push({buffer:b.id,offset:off,bytes:copy});ev('write',b.id,off,raw.length,0);
    },
    submit(){ev('submit');fault('submit');},
   },
   createCommandEncoder(){ev('encoder');fault('encode');return {
    beginComputePass(){return {setPipeline(){},setBindGroup(_n,b){activeBind=b.id;},dispatchWorkgroups(){
     ev('dispatch',1,entry,activeBind,1,1,1);fault('dispatch');
     const score=objects[2],progress=objects[3],guard=objects[5],ctl=objects[6];
     if(!['missing_flag_sentinel','missing_flag_no_write'].includes(profile)&&!(profile==='shared_missing_flag'&&entry==='actor_shared_score'))words(progress)[4]=1;
     if(profile==='missing_flag_sentinel'||profile==='shared_missing_flag'&&entry==='actor_shared_score'){
      const f=new Float32Array(score.bytes.buffer);f.fill(0);
      for(let i=0;i<64;i++){f[i*24]=1;f[i*24+23]=1;}guard.bytes.fill(0);
     }
     if(profile==='other_pr')words(progress)[5]=1;
     if(profile==='ctl')words(ctl)[67]=1;
     if(profile==='output')score.bytes[0]^=1;
     if(profile==='raw_flag')words(progress)[4]=0xdeadbeef;
    },end(){}};},
    copyBufferToBuffer(src,offset,dst,dstoff,size){ev('copy');fault('copy');dst.bytes.set(src.bytes.subarray(offset,offset+size),dstoff);},
    finish(){return {};},
   };},
  };
 }
 function setup(mode,faults=[]){
  alloc=0;bindid=0;objects=[];disposals=[];profile=mode;globalThis.faults=new Set(faults);
  Object.defineProperty(globalThis,'navigator',{configurable:true,value:{gpu:{async requestAdapter(){fault('adapter');return {async requestDevice(){fault('device');ev('device');return makeDevice();}};}}}});
 }
 const a={name:'q01',model:{ir:{nodes:[]}},physics:[1],rows:Array.from({length:64},()=>Array(8).fill(0))};
 const roster=[{id:'c_nan_count',phase:1,n:NaN,total:1,chunk:0,cursor:0,noWrite:true,fail:true}];
 const observationCases=[
  ['compliant',null,{pr4_class:'one',control_ok:true,score_unchanged:true,guard_unchanged:true}],
  ['missing_flag_sentinel','control',{pr4_class:'zero',control_ok:false,score_failed_sentinel_all64:true,guard_zero_all64:true,score_unchanged:false,guard_unchanged:false}],
  ['missing_flag_no_write','control',{pr4_class:'zero',control_ok:false,score_unchanged:true,guard_unchanged:true}],
  ['other_pr','control',{pr4_class:'one',control_ok:false,other_pr_unchanged:false,other_pr_mismatch_count:1}],
  ['ctl','control',{pr4_class:'one',control_ok:false,ctl_unchanged:false,ctl_mismatch_count:1}],
  ['output','no_write',{pr4_class:'one',control_ok:true,score_unchanged:false,guard_unchanged:true}],
  ['wrong_map','actual_map',{actual_map_equal:false}],
  ['wrong_upload',null,{uploaded_count_is_nan:false,uploaded_count_is_canonical_nan:false,upload_count_bits_match:false,input_upload_matches:false}],
  ['raw_flag','control',{pr4_class:'other',pr4_matches_expected:false}],
  ['shared_missing_flag','control',{pr4_class:'zero',control_ok:false,score_failed_sentinel_all64:true,guard_zero_all64:true}],
 ];
 globalThis.self={isSecureContext:true,crossOriginIsolated:true};
 globalThis.fetch=async()=>({json:async()=>Array.from({length:8},(_,i)=>i===0?a:{name:'other',rows:a.rows})});
 for(const [mode,error,expected] of observationCases){
  setup(mode);
  const seen=[],diag=new Diagnostic(p=>seen.push(p));
  if(error)await assert.rejects(run(0,diag),new RegExp('^Error: '+error+'$'));
  else await run(0,diag);
  const snap=diag.snapshot(),arm=mode==='shared_missing_flag'?'shared':'c',obs=snap.finished[arm].guard;
  for(const [k,v] of Object.entries(expected))assert.equal(obs[k],v,mode+':'+k);
  assert.equal(obs.host_count_is_nan,true,mode);assert.equal(obs.host_count_is_canonical_nan,true,mode);
  assert.equal(obs.progress_upload_matches,true,mode);assert.equal(obs.ctl_upload_matches,true,mode);assert.equal(obs.native_identity,true,mode);
  assert.equal(snap.finished[arm].counts.dispatch,1,mode);assert.equal(snap.finished[arm].counts.copy,4,mode);
  assert.equal(snap.finished[arm].counts.write,arm==='shared'?10:7,mode);
  const expectedDisposals=[1,2,3,4,5,6,7,8,'device',...(error&&arm==='c'?[]:[1,2,3,4,5,6,7,8,9,10,11,'device'])];
  assert.deepEqual(disposals,expectedDisposals,mode);
  if(!error){
   assert.equal(snap.finished.shared.counts.write,10,mode);
   assert.equal(snap.finished.shared.counts.bind,3,mode);
   assert.equal(snap.finished.shared.guard.native_identity,true,mode);
   assert.equal(snap.comparison.bitwise_equal,true,mode);
  }
  if(error)assert.equal(snap.primary.code,error,mode);
  const json=JSON.stringify(seen);
  for(const raw of ['2143289344','3735928559','PRIVATE','secret'])assert.ok(!json.includes(raw),mode);
  assert.ok(Object.values(obs).every(v=>typeof v==='boolean'||typeof v==='number'||['zero','one','other'].includes(v)));
  if(process.argv.includes('--emit'))console.log(JSON.stringify({mode,worker_ok:error===null,progress:snap}));
 }
 // Primary failure and cleanup remain independently visible, with no raw exception.
 setup('missing_flag_sentinel',['cleanup']);const dual=new Diagnostic();
 await assert.rejects(runArm(a,'c',roster,dual),/control/);
 assert.equal(dual.primary.code,'control');assert.equal(dual.cleanup.buffer.failed,1);assert.equal(dual.cleanup.device.success,1);
 setup('compliant',['pipeline']);const incomplete=new Diagnostic();
 await assert.rejects(runArm(a,'c',roster,incomplete),/PRIVATE/);
 assert.equal(incomplete.primary.stage,'pipeline');assert.equal(incomplete.guard,null);
 assert.equal(incomplete.cleanup.device.success,1);assert.ok(!JSON.stringify(incomplete.snapshot()).includes('PRIVATE'));
 // Actual Worker entry point runs only q01/c_nan_count, even if asked for another cell.
 globalThis.self={isSecureContext:true,crossOriginIsolated:true};
 globalThis.fetch=async()=>({json:async()=>Array.from({length:8},(_,i)=>i===0?a:{name:'other',rows:a.rows})});
 setup('compliant');const success=new Diagnostic();
 assert.deepEqual(await run(0,success),{name:'q01',case:'c_nan_count',arms:['c','shared']});
 assert.equal(success.stage,'complete');assert.deepEqual(Object.keys(success.finished),['c','shared']);
 setup('compliant');await assert.rejects(run(1,new Diagnostic()),/cell/);
 await assert.rejects(runArm(a,'rb',roster,new Diagnostic()),/cell/);
 await assert.rejects(runArm(a,'c',[{...roster[0],n:1}],new Diagnostic()),/cell/);
 globalThis.fetch=originalFetch;delete globalThis.self;
 if(originalNav)Object.defineProperty(globalThis,'navigator',originalNav);else delete globalThis.navigator;
 // Exact runner transport preserves final/timeout progress; no real worker.
 const pageSource=readFileSync(new URL('runner.py',from),'utf8').match(/PAGE_RUN = """([\s\S]*?)"""/)[1];
 let instance,timer,terminated=0,posted=[];
 class TestWorker{constructor(){instance=this;}postMessage(v){posted.push(v);}terminate(){terminated++;}}
 const pfn=new Function('Worker','window','setTimeout','clearTimeout','return ('+pageSource+')');
 const fn=pfn(TestWorker,{rvcProgress:async()=>{}},(f,ms)=>{assert.equal(ms,360000);timer=f;return 1;},()=>{});
 let p=fn(0);instance.onmessage({data:{kind:'progress',progress:{stage:'map'}}});timer();
 assert.deepEqual(await p,{ok:false,transport:'worker_timeout',last:{stage:'map'}});
 p=fn(0);instance.onmessage({data:{kind:'terminal',ok:false,progress:{stage:'cleanup'}}});
 assert.deepEqual(await p,{ok:false,transport:'worker_failure',last:{stage:'cleanup'}});
 assert.deepEqual(posted,[0,0]);assert.equal(terminated,2);
 console.log('offline corrected C/shared NaN guard: 10 observation profiles, independent cleanup, init failure, case/arm restrictions, watchdog passed');
}finally{rmSync(root,{recursive:true,force:true});}
