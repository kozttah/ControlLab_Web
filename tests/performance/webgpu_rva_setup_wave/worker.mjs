import {openPrivateRVT} from './session.js';
import {PyProxyRegistry} from './registry.js';
const check=(v,c)=>{if(!v)throw Error(c);};
const now=()=>performance.now();
const hash=async b=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b)),x=>x.toString(16).padStart(2,'0')).join('');
const encode=s=>new TextEncoder().encode(s);
self.onmessage=async ({data:mode})=>{
 const restore=[], events=[], comp=[], jobs=[], modules=[], uploads=[], devices=new WeakSet(), buffers=new WeakMap(), shaders=new WeakMap();
 let registry,py,session,origin=now(),occupancy=0,peak=0,sequence=0,device=null,errors=0,liveProxy=0,hit=false,adapterSoftware=false,reason=null;
 const ctl=new AbortController();let boot=0,open=0,profile=null,status=null,info=null,counters=null,cleanup=false;
 const stamp=()=>now()-origin;
 const push=(e)=>{check(events.length<256,'event_bound');events.push(e);};
 const wrap=(k,n,f)=>{const p=self[k].prototype,o=p[n];check(typeof o==='function','native_method');p[n]=function(...a){if(registry?.activeProxies)liveProxy++;return f.call(this,o,a);};restore.push(()=>p[n]=o);};
 const call=(o,t,a)=>Reflect.apply(o,t,a);
 const tracked=(kind,id,p)=>{const e={kind,id,start:stamp(),start_seq:++sequence,end:null,end_seq:null,outcome:null};comp.push(e);occupancy++;peak=Math.max(peak,occupancy);
  const q=Promise.resolve(p).then(v=>{e.end=stamp();e.end_seq=++sequence;e.outcome='resolved';occupancy--;return v;},err=>{e.end=stamp();e.end_seq=++sequence;e.outcome='rejected';occupancy--;throw err;});jobs.push(q);void q.catch(()=>{});return q;};
 const route=mode==='serial'||mode==='width2'||mode==='default';
 try{
 check(['serial','width2','default','cap','soft','badmode','info_error','cancel'].includes(mode),'mode');
 check(isSecureContext&&(Object.prototype.toString.call(self)==='[object DedicatedWorkerGlobalScope]'||self.constructor?.name==='DedicatedWorkerGlobalScope'),'worker_scope');
 wrap('GPU','requestAdapter',function(o,a){push(['adapter']);return Promise.resolve(call(o,this,a)).then(ad=>{const i=ad?.info??{};adapterSoftware=!!ad&&(i.isFallbackAdapter===true||ad.isFallbackAdapter===true||/swiftshader|llvmpipe|software rasterizer/i.test([i.architecture,i.device,i.description,i.vendor].join(' ')));check(adapterSoftware,'software_required');return ad;});});
 wrap('GPUAdapter','requestDevice',function(o,a){return Promise.resolve(call(o,this,a)).then(d=>{check(device===null,'one_device');device=d;devices.add(d);d.addEventListener('uncapturederror',()=>errors++);push(['device']);return d;});});
 wrap('GPUDevice','createBuffer',function(o,a){check(devices.has(this),'device_owner');const b=call(o,this,a),id=events.filter(e=>e[0]==='new').length+1;buffers.set(b,id);push(['new',id,a[0].size,a[0].usage,!!a[0].mappedAtCreation]);return b;});
 wrap('GPUBuffer','destroy',function(o,a){push(['destroy',buffers.get(this)]);return call(o,this,a);});
 wrap('GPUDevice','destroy',function(o,a){check(this===device,'destroy_owner');push(['device_destroy']);return call(o,this,a);});
 wrap('GPUDevice','createShaderModule',function(o,a){check(this===device,'module_owner');const v=call(o,this,a),id=modules.length+1;modules.push(a[0].code);shaders.set(v,id);push(['module',id]);return v;});
 wrap('GPUShaderModule','getCompilationInfo',function(o,a){const id=shaders.get(this);check(id,'known_module');push(['info',id]);const p=tracked('info',id,call(o,this,a));return mode==='info_error'&&id===1?(p.then(()=>{hit=true;throw Error('injected_info_error');})):p;});
 wrap('GPUDevice','createComputePipelineAsync',function(o,a){check(this===device,'pipeline_owner');const d=a[0].compute,id=shaders.get(d.module);check(id,'pipeline_module');push(['pipeline',d.entryPoint,id]);const p=tracked('pipeline',d.entryPoint,call(o,this,a));if(mode==='cancel'&&comp.filter(e=>e.kind==='pipeline').length===2){hit=true;queueMicrotask(()=>ctl.abort());}return p;});
 wrap('GPUDevice','createComputePipeline',function(o,a){push(['sync_pipeline']);return call(o,this,a);});
 wrap('GPUDevice','createBindGroup',function(o,a){check(this===device,'bind_owner');push(['bind',a[0].entries.map(e=>[e.binding,buffers.get(e.resource.buffer),e.resource.offset??0,e.resource.size??-1])]);return call(o,this,a);});
 wrap('GPUQueue','writeBuffer',function(o,a){check(this===device.queue,'queue_owner');const x=a[2],scale=ArrayBuffer.isView(x)?x.BYTES_PER_ELEMENT:1,off=(a[3]??0)*scale,n=a[4]===undefined?x.byteLength-off:a[4]*scale;const bytes=ArrayBuffer.isView(x)?new Uint8Array(x.buffer,x.byteOffset+off,n).slice():new Uint8Array(x,off,n).slice();const id=buffers.get(a[0]);check(id,'known_upload');uploads.push({id,bytes});push(['write',id,a[1],n,off]);return call(o,this,a);});
 // Prohibited opening work is recorded then fails immediately, never executes.
 for(const [klass,name] of [['GPUDevice','createCommandEncoder'],['GPUQueue','submit'],['GPUBuffer','mapAsync'],['GPUBuffer','getMappedRange'],['GPUCommandEncoder','copyBufferToBuffer'],['GPUComputePassEncoder','dispatchWorkgroups'],['GPUComputePassEncoder','dispatchWorkgroupsIndirect']])wrap(klass,name,()=>{push(['prohibited',name]);throw Error('opening_only');});
 const bootStart=now(),{loadPyodide}=await import('/dist/pyodide/pyodide.mjs');py=await loadPyodide({indexURL:'/dist/pyodide/'});await py.loadPackage(['numpy','scipy','/dist/wheels/control_lab-1.0.0-py3-none-any.whl']);registry=new PyProxyRegistry();boot=now()-bootStart;
 const fixture=await fetch('/fixture.json').then(r=>{check(r.ok,'fixture');return r.json();});const opts={capacity:256,maxBytes:mode==='cap'?1:96*1024**2,allowSoftwareDiagnostic:mode!=='soft',initTimeoutMs:mode==='soft'?30000:75000,runTimeoutMs:30000,signal:ctl.signal};
 if(mode!=='default')opts.experimentalSetup=mode==='badmode'?'width3':mode==='serial'?'serial':'width2';
 origin=now();try{session=await openPrivateRVT(py,registry,fixture.raw,opts);open=stamp();profile=session.setupProfile??null;status=session.status();info=session.info;counters=session.counters;}catch(e){open=stamp();reason=e?.reason??e?.code??(String(e?.message??'').includes('RESOURCE_LIMIT')?'resource_limit':'untyped');}
 if(session){check(route,'unexpected_open');session.close();session=undefined;}
 if(jobs.length){await Promise.race([Promise.allSettled(jobs),new Promise((_,r)=>setTimeout(()=>r(Error('late_compile_nonsettled')),30000))]);}
 const empty=py.runPython("len(__import__('control_lab.core.optimal_webgpu_rvi_selective_train_session',fromlist=['_sessions'])._sessions)");cleanup=empty===0&&registry.activeProxies===0;
 check(cleanup&&liveProxy===0&&occupancy===0,'cleanup');
 if(route){check(reason===null&&status?.committed===0&&status?.clock===0&&status?.generation===0&&status?.state==='ready','initial_state');check(info?.reservation?.total_bytes===71437752,'reserve');}
 else check(reason!==null&&status===null,'no_partial_session');
 const hashes=[];for(const x of uploads){hashes.push([x.id,x.bytes.length,await hash(x.bytes)]);}
 const mhash=[];for(const s of modules)mhash.push(await hash(encode(s)));
 const identity=info?Object.fromEntries(Object.entries(info.identity).filter(([k])=>!['owner','token'].includes(k))):null;
 self.postMessage({success:true,mode,software:adapterSoftware,boot_ms:boot,opening_ms:open,profile,identity,checkpoint:status?{generation:status.generation,committed:status.committed,clock:status.clock,state:status.state}:null,counters,events,comp,peak,hashes,module_hashes:mhash,errors,liveProxy,reason,hit,cleanup});
 }catch(e){try{session?.close();}catch{}self.postMessage({success:false,mode,reason:typeof e?.message==='string'&&/^[a-z0-9_]+$/.test(e.message)?e.message:'failed',events:events.map(e=>e[0]),cleanup});}
 finally{for(const f of restore.reverse())f();}
};
