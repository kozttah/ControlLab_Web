/* F9 independent native observation, real browser prototypes only. */
export const need=(p,label)=>{if(!p)throw new Error(label);};
const SHA=/^[a-f0-9]{64}$/;
export async function sha(v){return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",v)),x=>x.toString(16).padStart(2,"0")).join("");}
const once=(a,b,label)=>need(JSON.stringify(a)===JSON.stringify(b),label);
const equalBytes=(a,b)=>a.length===b.length&&a.every((x,i)=>x===b[i]);
export const isSoftware=a=>!!a&&(a.isFallbackAdapter===true||a.info?.isFallbackAdapter===true||/swiftshader|llvmpipe|software rasterizer/i.test([a.info?.architecture,a.info?.device,a.info?.description,a.info?.vendor].join(" ")));
let active=null;
const maps=new WeakMap(),pipelines=new WeakMap(),binds=new WeakMap(),passes=new WeakMap(),encoders=new WeakMap(),commands=new WeakMap();
function evt(e){need(active&&active.events.length<4096,"trace_bound");active.events.push(e);}
function id(m,o){need(m.has(o),"native_identity");return m.get(o);}
function wrap(klass,name,fn){const p=self[klass]?.prototype;need(typeof p?.[name]==="function","native_method");const o=p[name];p[name]=function(...args){return fn.call(this,o,args);};}
const call=(fn,ctx,args)=>Reflect.apply(fn,ctx,args);
export function install(){
 wrap("GPUAdapter","requestDevice",function(o,a){return Promise.resolve(call(o,this,a)).then(d=>{need(active&&!active.device,"one_device");active.device=d;const s=active;d.addEventListener("uncapturederror",()=>s.errors++);evt(["device"]);return d;});});
 wrap("GPUDevice","createBuffer",function(o,a){const b=call(o,this,a),n=active.buffers.length+1;maps.set(b,n);active.buffers.push(b);evt(["new",n,a[0].size,a[0].usage,!!a[0].mappedAtCreation]);return b;});
 wrap("GPUBuffer","destroy",function(o,a){evt(["destroy",id(maps,this)]);return call(o,this,a);});
 wrap("GPUDevice","destroy",function(o,a){evt(["device_destroy"]);return call(o,this,a);});
 wrap("GPUDevice","createShaderModule",function(o,a){evt(["module"]);return call(o,this,a);});
 wrap("GPUShaderModule","getCompilationInfo",function(o,a){evt(["compile_info"]);return call(o,this,a);});
 wrap("GPUDevice","createComputePipelineAsync",function(o,a){const name=a[0].compute.entryPoint;return Promise.resolve(call(o,this,a)).then(p=>{pipelines.set(p,name);evt(["pipeline",name]);return p;});});
 wrap("GPUDevice","createComputePipeline",function(o,a){evt(["sync_pipeline"]);return call(o,this,a);});
 wrap("GPUDevice","createBindGroup",function(o,a){const b=call(o,this,a),n=++active.nextBind;binds.set(b,n);evt(["bind",n,a[0].entries.map(e=>[e.binding,id(maps,e.resource.buffer),e.resource.offset??0,e.resource.size??-1])]);return b;});
 wrap("GPUQueue","writeBuffer",function(o,a){const v=a[2],scale=ArrayBuffer.isView(v)?v.BYTES_PER_ELEMENT:1,offset=(a[3]??0)*scale,n=a[4]===undefined?v.byteLength-offset:a[4]*scale;
  const bytes=new Uint8Array(ArrayBuffer.isView(v)?v.buffer:v,(ArrayBuffer.isView(v)?v.byteOffset:0)+offset,n).slice();
  const buffer=id(maps,a[0]);active.writes.push({buffer,offset:a[1],bytes});evt(["write",buffer,a[1],n,offset]);return call(o,this,a);});
 wrap("GPUDevice","createCommandEncoder",function(o,a){const e=call(o,this,a);encoders.set(e,++active.nextEncoder);evt(["encoder",active.nextEncoder]);return e;});
 wrap("GPUCommandEncoder","beginComputePass",function(o,a){
  const f=active.fault;if(f?.mode==="unknown_flag"&&!f.hit&&active.lastEntry==="actor_reduce"){
   // Real intervening D2D command, between completed reduce encoding and
   // native decide encoding; no CPU fabricated readback.
   f.hit=true;this.copyBufferToBuffer(f.scratch,0,active.buffers[6],48,4);
  }
  const p=call(o,this,a);passes.set(p,{encoder:id(encoders,this),entry:null,binding:null});return p;});
 wrap("GPUComputePassEncoder","setPipeline",function(o,a){const p=passes.get(this);need(p,"pass");p.entry=id(pipelines,a[0]);return call(o,this,a);});
 wrap("GPUComputePassEncoder","setBindGroup",function(o,a){const p=passes.get(this);need(p&&a[0]===0,"bind_index");p.binding=id(binds,a[1]);return call(o,this,a);});
 wrap("GPUComputePassEncoder","dispatchWorkgroups",function(o,a){const p=passes.get(this);need(p?.entry&&p.binding,"dispatch");active.lastEntry=p.entry;evt(["dispatch",p.encoder,p.entry,p.binding,a[0],a[1]??1,a[2]??1]);return call(o,this,a);});
 wrap("GPUComputePassEncoder","dispatchWorkgroupsIndirect",function(o,a){evt(["indirect"]);return call(o,this,a);});
 wrap("GPUCommandEncoder","copyBufferToBuffer",function(o,a){evt(["copy",id(encoders,this),id(maps,a[0]),a[1],id(maps,a[2]),a[3],a[4]]);return call(o,this,a);});
 wrap("GPUCommandEncoder","finish",function(o,a){const c=call(o,this,a);commands.set(c,id(encoders,this));return c;});
 wrap("GPUQueue","submit",function(o,a){evt(["submit",...a[0].map(c=>id(commands,c))]);const r=call(o,this,a),f=active.fault;if(f?.mode==="loss"&&!f.hit){f.hit=true;active.device.destroy();}return r;});
 wrap("GPUBuffer","mapAsync",function(o,a){evt(["map",id(maps,this),a[0],a[1]??0,a[2]??-1]);const p=call(o,this,a);const f=active.fault;
  if(f?.mode==="cancel"&&!f.hit){f.hit=true;queueMicrotask(()=>f.ctl.abort());}
  if(f?.mode==="timeout"&&!f.hit){f.hit=true;Promise.resolve(p).catch(()=>{});return new Promise(()=>{});}
  return p;});
 wrap("GPUBuffer","getMappedRange",function(o,a){evt(["range",id(maps,this),a[0]??0,a[1]??-1]);const r=call(o,this,a),f=active.fault;
  if(f?.mode==="nan_pack"&&!f.hit){f.hit=true;new Float32Array(r)[0]=NaN;}
  active.reads.push({buffer:id(maps,this),bytes:new Uint8Array(r).slice()});return r;});
 wrap("GPUBuffer","unmap",function(o,a){evt(["unmap",id(maps,this)]);return call(o,this,a);});
}
export function beginTrace(){active={events:[],writes:[],reads:[],buffers:[],device:null,nextBind:0,nextEncoder:0,lastEntry:null,errors:0,fault:null};return active;}
export function inject(trace,mode,ctl){need(trace===active&&!trace.fault,"fault_state");let scratch=null;if(mode==="unknown_flag"){
 scratch=trace.device.createBuffer({size:4,usage:4|8});
 trace.device.queue.writeBuffer(scratch,0,Uint32Array.of(7));
 }trace.fault={mode,ctl,scratch,hit:false};}
export function cleanFault(trace){const f=trace.fault;if(f?.scratch)f.scratch.destroy();}
const N=1534,P=338,BATCHES=24,PACK=5472,AUDIT=448800;
const usage=[136,136,136,128,128,128,136,136,140,9,132,9],sizes=[55224,6136,4056,86528,768,1352,64,192,5472,5472,448800,448800];
const entries=["actor_forward_vjp","actor_reduce","actor_decide","actor_adam","actor_advance","actor_pack","actor_audit_pre","actor_audit_post"];
const bindsExpected=[[1,2,3,4,5,7],[4,6,7],[6,5,7],[3,6,8,7],[7],[3,6,7,9],[3,7,11],[3,6,7,11]];
const get=(trace,type)=>trace.events.filter(e=>e[0]===type);
export async function verifyInit(trace,audit,expected){
 const n=audit?12:10, k=audit?8:6;
 const news=get(trace,"new"), ps=get(trace,"pipeline"), bs=get(trace,"bind");
 once(news,Array.from({length:n},(_,i)=>["new",i+1,sizes[i],usage[i],false]),"native_buffers");
 once(ps,entries.slice(0,k).map(a=>["pipeline",a]),"native_pipelines");
 once(bs,Array.from({length:k},(_,i)=>["bind",i+1,(audit&&i===0?[...bindsExpected[0],11]:bindsExpected[i]).map((b,j)=>[j,b,0,-1])]),"native_bindings");
 need(get(trace,"device").length===1&&get(trace,"module").length===k&&get(trace,"compile_info").length===k&&get(trace,"sync_pipeline").length===0&&get(trace,"dispatch").length===0,"native_init");
 once(get(trace,"write"),[["write",1,0,55224,0],["write",3,0,4056,0]],"native_init_writes");
 need(await sha(trace.writes[0].bytes)===expected.teacher_upload_sha&&await sha(trace.writes[1].bytes)===expected.initial_network_sha,"native_init_content");
 trace.events.length=trace.writes.length=0;need(trace.reads.length===0,"init_read");
}
export async function verifyEpoch(trace,audit,epoch,result,orderHash,priorClock){
 const ds=get(trace,"dispatch"),cs=get(trace,"copy"),sub=get(trace,"submit"),m=get(trace,"map"),range=get(trace,"range"),unmap=get(trace,"unmap");
 const enc=trace.nextEncoder-(audit?1:0), second=trace.nextEncoder, expect=[];
 for(let j=0;j<BATCHES;j++){
  if(audit)expect.push(["dispatch",enc,entries[6],7,16,1,1]);
  expect.push(["dispatch",enc,entries[0],1,1,1,1],["dispatch",enc,entries[1],2,6,1,1],["dispatch",enc,entries[2],3,1,1,1],["dispatch",enc,entries[3],4,6,1,1]);
  if(audit)expect.push(["dispatch",enc,entries[7],8,16,1,1]);
  expect.push(["dispatch",enc,entries[4],5,1,1,1]);
 }
 expect.push(["dispatch",enc,entries[5],6,22,1,1]);
 once(ds,expect,"native_dispatches");
 once(cs,[["copy",enc,9,0,10,0,PACK],...(audit?[["copy",second,11,0,12,0,AUDIT]]:[])],"native_copies");
 once(sub,[["submit",enc],...(audit?[["submit",second]]:[])],"native_submit");
 once(m,[["map",10,1,0,PACK],...(audit?[["map",12,1,0,AUDIT]]:[])],"native_map");
 once(range,[["range",10,0,PACK],...(audit?[["range",12,0,AUDIT]]:[])],"native_range");
 once(unmap,[["unmap",10],...(audit?[["unmap",12]]:[])],"native_unmap");
 once(get(trace,"write"),[["write",2,0,6136,0],["write",7,0,64,0],["write",8,0,192,0]],"native_epoch_writes");
 need(get(trace,"new").length===0&&get(trace,"pipeline").length===0&&get(trace,"bind").length===0&&get(trace,"indirect").length===0&&trace.errors===0,"native_residence");
 need(await sha(trace.writes[0].bytes)===orderHash,"native_order_content");
 const pr=new Uint32Array(trace.writes[1].bytes.buffer),exp=new Uint32Array(16);exp[0]=N;exp[2]=exp[3]=priorClock;new Float32Array(exp.buffer)[10]=1e30;
 once(Array.from(pr),Array.from(exp),"native_initial_progress");
 const bc=new Float32Array(trace.writes[2].bytes.buffer);need(bc.every((v,i)=>Object.is(v,Math.fround(1-(i%2?.999:.9)**(priorClock+Math.floor(i/2)+1)))),"native_bias_correction");
 need(result.epoch===epoch&&result.clock===priorClock+BATCHES&&result.updates===BATCHES&&result.skipped===0&&result.batches===BATCHES,"actual_result");
 need(trace.reads.length===(audit?2:1)&&equalBytes(trace.reads[0].bytes,result.bytes),"actual_pack_bytes");
 if(audit)need(result.audit instanceof Uint32Array&&equalBytes(trace.reads[1].bytes,new Uint8Array(result.audit.buffer,result.audit.byteOffset,result.audit.byteLength)),"actual_audit_bytes");
 // Native chronology must be writes -> all dispatches -> pack D2D -> submit -> map/range/unmap -> optional audit D2D and readback.
 const filtered=trace.events.filter(e=>["write","dispatch","copy","submit","map","range","unmap"].includes(e[0]));
 once(filtered,[...get(trace,"write"),...expect,cs[0],sub[0],m[0],range[0],unmap[0],...(audit?[cs[1],sub[1],m[1],range[1],unmap[1]]:[])],"native_chronology");
 const evidence={dispatches:ds.length,copies:cs.length,maps:m.length,submits:sub.length,uploaded:trace.writes.reduce((a,x)=>a+x.bytes.length,0),downloaded:trace.reads.reduce((a,x)=>a+x.bytes.length,0),pack_sha:await sha(result.bytes),audit_sha:audit?await sha(trace.reads[1].bytes):null};
 trace.events.length=trace.reads.length=trace.writes.length=0;return evidence;
}
export function verifyCleanup(trace,count,{deviceCount=1,expectErrors=0}={}){
 const destroyed=get(trace,"destroy").map(e=>e[1]).sort((a,b)=>a-b);
 once(destroyed,Array.from({length:count},(_,i)=>i+1),"native_buffer_cleanup");
 need(get(trace,"device_destroy").length===deviceCount&&trace.errors===expectErrors,"native_device_cleanup");
}
