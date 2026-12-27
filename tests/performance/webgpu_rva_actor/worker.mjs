/* Actual software-only Worker gate. No production or physical benchmark. */
import {ResidentActorR,actorRReservation} from "./actor.js";
import {need,sha,isSoftware,install,beginTrace,inject,cleanFault,verifyInit,verifyEpoch,verifyCleanup} from "./native.mjs";

const CAP=16*1024*1024,N=1534,P=338,PACK=5472,RAW="e16f4fa97618341e1da4e98820ca220e9aa555c820f8266c07db62323d92759e";
let stage="bootstrap",py=null;
const status=s=>{stage=s;self.postMessage({type:"progress",stage:s});};
const reason=e=>typeof e?.reason==="string"?e.reason:"gate_failure";
const decode=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
function encode(a){const x=a instanceof Uint8Array?a:new Uint8Array(a.buffer,a.byteOffset,a.byteLength);let s="";for(let i=0;i<x.length;i+=0x2000)s+=String.fromCharCode(...x.subarray(i,i+0x2000));return btoa(s);}
function f32(s){const b=decode(s);return new Float32Array(b.buffer,b.byteOffset,b.byteLength/4);}
function call(name,...args){
 py.globals.set("_rva_args",JSON.stringify(args));py.globals.set("_rva_name",name);
 try{const value=py.runPython("globals()[_rva_name](*json.loads(_rva_args))");if(typeof value!=="string"&&typeof value!=="boolean"){value?.destroy?.();throw new Error("unexpected_python_proxy");}return value;}
 catch(e){const m=String(e).match(/GateError: ([a-zA-Z0-9_]{1,80})\s*$/);if(m)throw new Error(m[1]);throw e;}
 finally{py.globals.delete("_rva_args");py.globals.delete("_rva_name");}
}
const obj=(...args)=>JSON.parse(call(...args));
function limits(l){return {max_buffer_size:l.maxBufferSize,max_storage_binding:l.maxStorageBufferBindingSize,max_workgroups:l.maxComputeWorkgroupsPerDimension,max_invocations:l.maxComputeInvocationsPerWorkgroup,max_workgroup_size_x:l.maxComputeWorkgroupSizeX,max_storage_buffers:l.maxStorageBuffersPerShaderStage};}
async function soft(allow){
 const a=await navigator.gpu.requestAdapter();
 need(a&&isSoftware(a),"software_adapter_expected");
 if(!allow)throw {reason:"software_refused"};
 return await a.requestDevice();
}
function counts(t,name){return t.events.filter(e=>e[0]===name).length;}
async function open(audited,cap=CAP){
 const trace=beginTrace();const dev=await soft(true);const owner=crypto.randomUUID();
 let token=null,actor=null;
 const ctl=new AbortController();
 try{
  token=call("py_begin",owner,JSON.stringify(limits(dev.limits)),cap,audited);
  const d=obj("py_descriptor",owner,token),input=obj("py_inputs",owner,token);
  need(d.identity.owner===owner&&d.identity.token===token&&d.identity.runtime==="pyodide"&&d.identity.raw_hash===RAW&&d.identity.critic_hash===reference.critic_hash&&d.checkpoint.clock===0&&d.checkpoint.epoch===0,"f1_descriptor");
  for(const k of Object.keys(reference.identity))need(reference.identity[k]===d.identity[k],"f1_reference_identity");
  const plan=actorRReservation(N,audited);
  need(plan.totalBytes===d.reservation.total_bytes&&plan.deviceBytes===d.reservation.device_bytes&&plan.hostBytes===d.reservation.host_bytes,"reservation_parity");
  need(d.pack_bytes===PACK&&d.reservation.epochs===2&&d.reservation.minibatch_attempts===48,"f1_descriptor_layout");
  need(plan.buffers.length===d.reservation.gpu_buffers.length&&plan.buffers.every((b,i)=>b.name===d.reservation.gpu_buffers[i][0]&&b.size===d.reservation.gpu_buffers[i][1]),"reservation_inventory");
  actor=new ResidentActorR(dev,{rows:N,states:f32(input.states),actions:f32(input.actions),scores:f32(input.scores),params:f32(input.params),moments:f32(input.moments),variances:f32(input.variances),clock:0,criticHash:d.identity.critic_hash,teacherHash:d.identity.teacher32_hash},{maxBytes:cap,audit:audited,signal:ctl.signal,timeoutMs:30000});
  await actor.init();
  await verifyInit(trace,audited,reference);
  return {trace,dev,owner,token,actor,ctl,audited,plan};
 }catch(e){actor?.close();if(token)call("py_close",owner,token);dev.destroy();throw e;}
}
async function epoch(arm,e){
 const t=obj("py_epoch",arm.owner,arm.token);need(t.epoch===e&&t.generation===e,"f1_ticket");
 const before=arm.trace.events.length,bad=obj("py_ticket_negatives",arm.owner,arm.token,JSON.stringify(t));need(bad.stale&&bad.foreign&&bad.parallel&&arm.trace.events.length===before,"actual_worker_ticket_refusals");
 const order=decode(call("py_order",arm.owner,arm.token,JSON.stringify(t)));
 need(await sha(order)===reference.order_sha[e-1]&&t.order_sha256===reference.order_sha[e-1],"f1_order");
 const result=await arm.actor.trainEpoch(new Uint32Array(order.buffer,order.byteOffset,order.byteLength/4));
 const native=await verifyEpoch(arm.trace,arm.audited,e,result,t.order_sha256,(e-1)*24);
 const audit=arm.audited?encode(new Uint8Array(result.audit.buffer,result.audit.byteOffset,result.audit.byteLength)):"";
 const commit=obj("py_commit",arm.owner,arm.token,JSON.stringify(t),encode(result.bytes),audit);
 if(commit.science_failure){const e=new Error(commit.science_failure);e.metrics=commit.metrics;throw e;}
 need(commit.pack_sha256===native.pack_sha&&commit.audit_sha256===native.audit_sha,"f1_actual_packet_link");
 return {native,commit,ticket_refusals:bad};
}
function close(arm,{loss=false}={}){
 arm.actor.close();cleanFault(arm.trace);
 need(call("py_close",arm.owner,arm.token)===true,"registry_cleanup");
 if(!loss)arm.dev.destroy();
 verifyCleanup(arm.trace,arm.plan.buffers.length+(arm.trace.fault?.scratch?1:0));
 need(arm.actor.isClosed,"closed_actor");
}
async function positive(audit){
 status(audit?"audit_init":"lean_init");
 const arm=await open(audit);const results=[];
 try{for(let e=1;e<=2;e++){status((audit?"audit_epoch_":"lean_epoch_")+e);results.push(await epoch(arm,e));}
  const c=arm.actor.counters;
  need(c.epochs===2&&c.batches===48&&c.updates===48&&c.skipped===0&&c.teacherUploads===1&&c.uploadBytes===72064&&c.maps===(audit?4:2)&&c.dispatches===(audit?338:242)&&c.copies===(audit?4:2)&&c.submits===(audit?4:2)&&c.copyBytes===(audit?908544:10944),"method_counters_actual");
  return {epochs:results,counters:{...c},modeled_bytes:arm.plan.totalBytes};
 }finally{close(arm);}
}
async function faults(mode){
 status("fault_"+mode);const arm=await open(false);let expected=mode==="unknown_flag"||mode==="nan_pack"?"invalid_readback":mode==="loss"?"device_lost":mode==="cancel"?"cancelled":"timeout";
 try{
  const first=(await epoch(arm,1)).commit.commit;
  const ticket=obj("py_epoch",arm.owner,arm.token);
  const order=decode(call("py_order",arm.owner,arm.token,JSON.stringify(ticket)));
  inject(arm.trace,mode,arm.ctl);
  let typed=null;
  try{await arm.actor.trainEpoch(new Uint32Array(order.buffer));}
  catch(e){typed=reason(e);}
  need(typed===expected&&arm.trace.fault.hit,"actual_fault_typed");
  if(mode==="unknown_flag"){
   const read=arm.trace.reads.find(r=>r.buffer===10);need(read,"actual_native_fault_pack");
   const p=new Uint32Array(read.bytes.buffer);
   need(p[4*P+4]===4&&p[4*P+1]===0&&p[4*P+2]===24&&p[4*P+5]===0&&p[4*P+12]===7,"actual_unknown_flag_rejection");
   need(arm.trace.events.some(e=>e[0]==="copy"&&e[2]===11&&e[4]===7&&e[5]===48&&e[6]===4),"actual_fault_copy");
  }
  if(mode==="nan_pack")need(arm.trace.reads.some(r=>r.buffer===10&&Number.isNaN(new Float32Array(r.bytes.buffer)[0])),"actual_fault_nan");
  if(mode==="cancel"||mode==="timeout")need(counts(arm.trace,"map")===1,"actual_fault_map");
  if(mode==="loss")need(counts(arm.trace,"device_destroy")===1,"actual_device_loss");
  const a=obj("py_abort",arm.owner,arm.token,JSON.stringify(ticket),expected);
  need(a.epoch===1&&a.clock===24&&a.digest===first.digest&&a.network_sha===first.network_sha256,"last_complete_retained");
  need(arm.actor.counters.epochs===1&&arm.actor.counters.batches===24&&arm.actor.counters.updates===24,"no_partial_training_commit");
  return {reason:typed,retained_epoch:1,clock:24,actual_fault:true};
 }finally{close(arm,{loss:mode==="loss"&&arm.trace.fault?.hit===true});}
}
async function admission(){
 status("default_software_refusal");
 let trace=beginTrace(),typed=null;try{await soft(false);}catch(e){typed=reason(e);}
 need(typed==="software_refused"&&counts(trace,"device")===0&&counts(trace,"new")===0,"software_refusal");
 status("cap_minus_one");trace=beginTrace();const dev=await soft(true);let token=null;
 try{let rejected=false;try{token=call("py_begin","cap-fault",JSON.stringify(limits(dev.limits)),3088735,false);}catch(e){rejected=String(e).includes("ResourceLimitError");}
  need(rejected&&!token&&counts(trace,"new")===0&&call("py_empty")===true,"cap_refusal");
 }finally{if(token)call("py_close","cap-fault",token);dev.destroy();}
 verifyCleanup(trace,0);
 return {software_refused:true,cap_minus_one_refused:true};
}
function canaryReads(trace,o){
 const p=trace.reads[0],a=trace.reads[1],ab=new Uint8Array(o.audit.buffer,o.audit.byteOffset,o.audit.byteLength);
 need(trace.reads.length===2&&p.buffer===10&&a.buffer===12&&p.bytes.length===o.bytes.length&&a.bytes.length===ab.length&&p.bytes.every((x,i)=>x===o.bytes[i])&&a.bytes.every((x,i)=>x===ab[i]),"actual_canary_mapped_bytes");
}
async function canary(){
 status("actual_saturated_zero");const trace=beginTrace(),dev=await soft(true);
 const params=new Float32Array(P),m=new Float32Array(P).fill(Math.fround(.3)),v=new Float32Array(P).fill(Math.fround(.7));
 params[0]=-0;params[P-2]=40;params[P-1]=-40;
 const inp={rows:2,states:new Float32Array(12),actions:Float32Array.of(-1,1,-1,1),scores:Float32Array.of(.5,.5),params,moments:m,variances:v,clock:3,criticHash:"a".repeat(64),teacherHash:"b".repeat(64)};
 const r=new ResidentActorR(dev,inp,{maxBytes:CAP,audit:true,timeoutMs:30000});
 try{
  await r.init();const o=await r.trainEpoch(Uint32Array.of(0,1)),a=o.audit,af=new Float32Array(a.buffer),pack=new Uint32Array(o.bytes.buffer);canaryReads(trace,o);
  need(o.clock===3&&o.updates===0&&o.skipped===1&&o.value===4&&o.gradientNorm===0&&o.lastGradient.every(x=>x===0),"actual_saturated_skip");
  const pp=new Uint32Array(params.buffer),mm=new Uint32Array(m.buffer),vv=new Uint32Array(v.buffer);
  need(pp.every((x,i)=>x===pack[i])&&mm.every((x,i)=>x===pack[P+i])&&vv.every((x,i)=>x===pack[2*P+i]),"actual_skip_unchanged_bits");
  for(let i=0;i<2;i++){const b=36*i;need(a[b]===i&&af[b+1]===1&&af[b+2]===-1&&a[b+3]===0&&a[b+4]===0&&af[b+6]===4,"actual_saturation_relu");}
  const b=72;need(a[b]===3&&a[b+1]===3&&a[b+4]===0,"canary_witness_clock");
  need(counts(trace,"new")===12&&counts(trace,"pipeline")===8&&counts(trace,"dispatch")===8&&counts(trace,"map")===2&&trace.errors===0,"actual_canary_native");
  return {valid:true,clock:3,skipped:1,loss:4};
 }finally{r.close();dev.destroy();verifyCleanup(trace,12);}
}
async function kinkCanary(){
 status("actual_relu_kink");
 const trace=beginTrace(),dev=await soft(true);
 const p=new Float32Array(P),m=new Float32Array(P),v=new Float32Array(P);
 p[0]=1;p[84]=-.5;p[98]=1;p[308]=1;
 const eps=2**-24,x=new Float32Array(18);x[0]=.5-eps;x[6]=.5;x[12]=.5+eps;
 const r=new ResidentActorR(dev,{rows:3,states:x,actions:Float32Array.of(1,0,1,0,1,0),scores:Float32Array.of(.5,.5,.5),params:p,moments:m,variances:v,clock:0,criticHash:"a".repeat(64),teacherHash:"b".repeat(64)},{maxBytes:CAP,audit:true,timeoutMs:30000});
 try{
  await r.init();const o=await r.trainEpoch(Uint32Array.of(0,1,2)),a=o.audit,f=new Float32Array(a.buffer);canaryReads(trace,o);
  for(let i=0;i<3;i++){const b=36*i,expected=i===2?1:0;need(a[b]===i&&a[b+3]===expected&&a[b+4]===expected&&f[b+8]===(i-1)*eps&&f[b+22]===(i===2?eps:0),"actual_near_relu_masks");}
  const want=(Math.tanh(eps)-1)/3*(1-Math.tanh(eps)**2);
  need(o.clock===1&&o.updates===1&&o.skipped===0&&Math.abs(o.lastGradient[84]-want)<=1e-5+1e-4*Math.abs(want)&&Math.abs(o.lastGradient[294]-want)<=1e-5+1e-4*Math.abs(want),"actual_near_relu_vjp");
  need(counts(trace,"new")===12&&counts(trace,"pipeline")===8&&counts(trace,"dispatch")===8&&counts(trace,"map")===2&&trace.errors===0,"actual_near_relu_native");
  return {valid:true,clock:1,masks:[0,0,1],error:Math.max(Math.abs(o.lastGradient[84]-want),Math.abs(o.lastGradient[294]-want))};
 }finally{r.close();dev.destroy();verifyCleanup(trace,12);}
}
let reference=null;
async function main(){
 need(isSecureContext&&crossOriginIsolated&&!!navigator.gpu,"browser_context");
 status("pyodide");const mod=await import("/dist/pyodide/pyodide.mjs");py=await mod.loadPyodide({indexURL:"/dist/pyodide/"});
 await py.loadPackage(["numpy","scipy","/dist/wheels/control_lab-1.0.0-py3-none-any.whl"]);
 py.FS.writeFile("/tmp/_rva_f9_numeric.py",await fetch("./numeric.py",{cache:"no-store"}).then(r=>{need(r.ok,"numeric_source");return r.text();}));
 py.runPython("import sys; sys.path.insert(0, '/tmp')");
 py.runPython(await fetch("./worker_reference.py",{cache:"no-store"}).then(r=>{need(r.ok,"reference_source");return r.text();}));
 status("stock_cpu_reference");const raw=await fetch("./fixture.json",{cache:"no-store"}).then(r=>{need(r.ok,"fixture");return r.json();});
 reference=obj("prepare",JSON.stringify(raw));need(reference.actor_clock===48&&reference.critic_hash==="b2c8e2ced530ac5085e3fc5cab179c333e688d657efd62e56b768e9619635210","actual_stock_reference");
 install();
 const admitted=await admission(),lean=await positive(false),audit=await positive(true);
 for(let i=0;i<2;i++)need(lean.epochs[i].native.pack_sha===audit.epochs[i].native.pack_sha&&lean.epochs[i].commit.commit.network_sha256===audit.epochs[i].commit.commit.network_sha256,"audit_lean_identical_checkpoint");
 const cases={};for(const mode of ["unknown_flag","nan_pack","cancel","loss","timeout"])cases[mode]=await faults(mode);
 const saturated=await canary(),kink=await kinkCanary();need(call("py_empty")===true,"final_registry_cleanup");
 status("complete");
 return {status:"complete_science",software:true,reference,admission:admitted,lean,audit,faults:cases,saturated,kink,cleanup:true};
}
main().then(result=>self.postMessage({type:"complete",result})).catch(e=>{const r=reason(e);let message=typeof e?.message==="string"?e.message:"";if(!/^[a-zA-Z0-9_]{1,80}$/.test(message))message="typed_or_internal";const metrics=e?.metrics&&Object.keys(e.metrics).length===2&&Number.isFinite(e.metrics.max_abs)&&Number.isFinite(e.metrics.rel95)?e.metrics:null;self.postMessage({type:"failed",stage,reason:r,label:message,metrics});});
