import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {actorCReservation,combinedCReservation} from "../../../web/worker/optimal_webgpu_actor_vi_rbc.ts";
import {r80HandoffProfile} from "../../../web/worker/optimal_webgpu_rva_actor_handoff.ts";
import {trainPrivateRVAC,type RVACOptions} from "../../../web/worker/optimal_webgpu_rva_c_session.ts";
import {PyProxyRegistry} from "../../../web/worker/pyproxy_guard.ts";
import type {PyodideInterfaceLike} from "../../../web/worker/pyodide_worker.ts";

const MAX=96*1024**2,base={capacity:256,maxBytes:MAX,audit:false,mode:"C"} as RVACOptions;
const raw={profile:"mobile",training:{seed:0,updates:40}};
test("RVC06 cap, mode, seed and cancellation preflight refuses before Python or adapter",async()=>{
 const registry=new PyProxyRegistry();let calls=0;const py={pyimport(){calls++;throw Error("unexpected");}} as unknown as PyodideInterfaceLike;
 for(const [dto,opt,reason] of [
  [{...raw,training:{seed:17,updates:40}},base,"unsupported_profile"],
  [{...raw,training:{seed:0,updates:2}},base,"unsupported_profile"],
  [{...raw,profile:"ring"},base,"unsupported_profile"],
  [raw,{...base,mode:"B"},"unsupported_profile"],
  [raw,{...base,experimentalFusedR80:false},"unsupported_profile"],
  [raw,{...base,epochs:3},"unsupported_profile"],
  [raw,{...base,physicalBenchmark:true},"unsupported_profile"],
  [raw,{...base,epochs:80,physicalBenchmark:true,allowSoftwareDiagnostic:true},"unsupported_profile"],
  [raw,{...base,epochs:80,audit:true,onAuditBlock:async()=>{}},"unsupported_profile"],
  [raw,{...base,epochs:80,maxBytes:combinedCReservation(0,false,"C",80)-1},"resource_limit"],
  [raw,{...base,mode:"RBC",maxBytes:combinedCReservation(0,false,"RBC")-1},"resource_limit"],
  [raw,{...base,audit:true,onAuditBlock:async()=>{},maxBytes:combinedCReservation(0,true)-1},"resource_limit"],
  [raw,{...base,maxBytes:MAX+1},"resource_limit"],
  [raw,{...base,runTimeoutMs:30001},"timeout"],
 ] as const){
  const r=await trainPrivateRVAC(py,registry,dto,opt as never);assert.equal(r.status,"failed");assert.equal(r.reason,reason);assert.equal(r.cleanup,true);
 }
 const abort=new AbortController();abort.abort();const r=await trainPrivateRVAC(py,registry,raw,{...base,signal:abort.signal});assert.equal(r.reason,"cancelled");
 assert.equal(calls,0);assert.equal(registry.activeProxies,0);
});
/** Cross-check against the independent frozen F1 inventory before opening any
 * adapter. The synthetic DTO deliberately stops at a rejected adapter. */
function reservation(seed:number,mode:string,audit:boolean,maxBytes:number,limits:Record<string,number>,epochs=2){
 const {layout:L,reservation:R}=r80HandoffProfile(seed),a=actorCReservation(seed,audit,mode as "C"|"RBC");
 return {seed,mode,rows:a.rows,epochs,history_reserve:(epochs===80?4:2)*1024**2,profile_cap:MAX,requested_cap:maxBytes,audited:audit,
  total_bytes:R.criticBytes+R.extraBytes+a.totalBytes+(epochs===80?4:2)*1024**2,source_reservation:{total_bytes:R.criticBytes},
  actor_reservation:{rows:a.rows,epochs,total_bytes:a.totalBytes,minibatch_attempts:epochs*24,max_adam_updates:epochs*24,audit_bytes:a.auditWords*4,audit_disk_cap:a.auditWords*96,
   device_bytes:a.deviceBytes,host_bytes:a.hostBytes,gpu_buffers:a.buffers.map(b=>[b.name,b.size])},
  handoff_device_bytes:R.explicitBytes,handoff_host_bytes:4*R.explicitBytes+2*1024**2,handoff_total_bytes:R.extraBytes,witness_bytes:L.witnessBytes,teacher_bytes:L.teacherBytes,
  actor_input_bytes:4056,order_bytes:4*a.rows,pack_bytes:9688,handoff_buffers:[["handoff_status",L.statusBytes],["handoff_modelWitness",L.modelBytes],["handoff_sealMap",L.witnessBytes]],device_limits:Object.entries(limits)};
}
test("RVC06 cross-checks complete F1 reservation and distinguishes C/RBC before opening",async()=>{
 const own=Object.getOwnPropertyDescriptor(globalThis,"navigator"),secure=Object.getOwnPropertyDescriptor(globalThis,"isSecureContext"),ctor=Object.getOwnPropertyDescriptor(globalThis,"constructor");
 let adapter=0,pyCalls=0,malformed=false;
 try{
  Object.defineProperty(globalThis,"navigator",{value:{gpu:{requestAdapter:async()=>{adapter++;return null;}}},configurable:true});
  Object.defineProperty(globalThis,"isSecureContext",{value:true,configurable:true});Object.defineProperty(globalThis,"constructor",{value:class DedicatedWorkerGlobalScope{},configurable:true});
  const registry=new PyProxyRegistry(),py={pyimport(name:string){
   assert.equal(name,"control_lab.core.optimal_webgpu_rva_c_session");pyCalls++;
   const f=Object.assign(()=>{}, {callKwargs:(caps:Record<string,unknown>)=>{
    const {seed,mode,audit,max_bytes,epochs,...limits}=caps;const r=reservation(seed as number,mode as string,audit as boolean,max_bytes as number,limits as Record<string,number>,epochs as number|undefined);
    if(malformed)r.actor_reservation.gpu_buffers[3][1]=1;return r;
   }});return {rva_c_reservation:f};
  },toPy(v:unknown){return v;}} as unknown as PyodideInterfaceLike;
  for(const seed of [0,9])for(const mode of ["C","RBC"] as const)for(const audit of [false,true]){
   const r=await trainPrivateRVAC(py,registry,{profile:"mobile",training:{seed,updates:40}},{...base,mode,audit,...(audit?{onAuditBlock:async()=>{}}:{}),allowSoftwareDiagnostic:true});
   assert.equal(r.status,"failed");assert.equal(r.reason,"adapter_unavailable");assert.equal(r.cleanup,true);
  }
  const long=await trainPrivateRVAC(py,registry,raw,{...base,mode:"RBC",epochs:80,allowSoftwareDiagnostic:true});assert.equal(long.reason,"adapter_unavailable");
  assert.equal(pyCalls,9);assert.equal(adapter,9);
  const physical=await trainPrivateRVAC(py,registry,raw,{...base,epochs:80,physicalBenchmark:true});assert.equal(physical.reason,"adapter_unavailable");assert.equal(adapter,10);
  malformed=true;const r=await trainPrivateRVAC(py,registry,raw,{...base,mode:"RBC"});assert.equal(r.reason,"resource_limit");assert.equal(adapter,10);assert.equal(registry.activeProxies,0);
 }finally{
  for(const [name,d] of [["navigator",own],["isSecureContext",secure],["constructor",ctor]] as const){if(d)Object.defineProperty(globalThis,name,d);else Reflect.deleteProperty(globalThis,name);}
 }
});
test("RVC06 source-only route uses old u40 sole source, private typed lease, actual final seal and no public dispatch",()=>{
 const read=(f:string)=>readFileSync(new URL("../../../web/worker/"+f,import.meta.url).pathname,"utf8"),s=read("optimal_webgpu_rva_c_session.ts");
 assert.ok(s.includes("source=await openPrivateRVT(")&&s.includes("source.consumeFinalTeacherRB(seed,")&&s.includes("handoff=new ResidentCHandoff("));
 assert.ok(s.includes("for(let b=0;b<20;b++)")&&s.includes("for(let epoch=1;epoch<=epochs;epoch++)")&&s.includes("awaiting_post_seal"));
 assert.ok(s.indexOf("await handoff.postseal()")<s.indexOf("get(\"rva_c_finish\")"));
 assert.ok(s.includes("gradient_sha256")&&s.includes("r_gradient_sha256")&&s.includes("b_gradient_sha256")&&s.includes("registry.activeProxies===0"));
 assert.ok(!s.includes("requestAdapter")&&!s.includes("queue.writeBuffer")&&!s.includes("rva_r80_commit")&&!s.includes("createR80Handoff"));
 assert.ok(!read("pyodide_worker.ts").includes("optimal_webgpu_rva_c_session"),"no public route");
});
test("C opt-in diagnostic uses closed outcome, stage and bounded counters without arbitrary errors",async()=>{
 const registry=new PyProxyRegistry();
 const py={pyimport(){throw Error("untrusted details must not appear");},toPy(v:unknown){return v;}} as unknown as PyodideInterfaceLike;
 const absent={actorEpoch:0,status:"failed",actorState:"absent",committed:null,trainedEpochs:null,
  handoffs:{started:0,completed:0},actorBoundaries:{started:0,completed:0},actorProgress:{started:0,completed:0},cleanupFailed:false};
 const plain=await trainPrivateRVAC(py,registry,raw,base);assert.equal(plain.diagnostic,undefined);
 const cap=await trainPrivateRVAC(py,registry,raw,{...base,maxBytes:0,diagnostic:true});
 assert.deepEqual(cap.diagnostic,{...absent,stage:"admission",reason:"resource_limit"});
 const rejected=await trainPrivateRVAC(py,registry,raw,{...base,diagnostic:true});
 assert.deepEqual(rejected.diagnostic,{...absent,stage:"reserve_preflight",reason:"invalid_readback"});
 assert.ok(!JSON.stringify(rejected.diagnostic).includes("untrusted"));
 assert.equal(registry.activeProxies,0);
});
test("C composition forwards the separate validated opener/init budget only for the actual software path",()=>{
 const s=readFileSync(new URL("../../../web/worker/optimal_webgpu_rva_c_session.ts",import.meta.url).pathname,"utf8");
 assert.ok(s.includes("timeoutMs:opt.runTimeoutMs??30000,initTimeoutMs:opt.initTimeoutMs??30000,softwareDiagnostic:opt.allowSoftwareDiagnostic===true&&source?.softwareDiagnostic===true,onAuditBlock:opt.onAuditBlock"));
 assert.ok(s.includes("(opt.runTimeoutMs??30000)<=30000"));
});
