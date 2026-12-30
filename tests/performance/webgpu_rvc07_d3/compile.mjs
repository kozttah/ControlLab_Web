// Compiler-only diagnostic. Capture the original serial init's exact descriptors
// on an inert device, then replay all twenty on a fresh native device.
import {diagnose} from './diagnose.mjs';
const PAIR=['actor_vi_score','actor_c_score'];
const need=(ok)=>{if(!ok)throw Error('invariant');};
const own=(x,keys)=>Object.keys(x).sort().join('|')===keys.split('|').sort().join('|');
export async function capture(fixture,hash){
 const buffers=[],plans=[],layouts=new Map(),bindings=new Map(),live=new Set();
 let forbidden=0,closed=0;
 const deny=()=>{forbidden++;throw Error('forbidden_execution');};
 const mock={
  limits:{maxBufferSize:96*1024**2,maxStorageBufferBindingSize:96*1024**2,maxStorageBuffersPerShaderStage:8,maxComputeInvocationsPerWorkgroup:64,maxComputeWorkgroupSizeX:64,maxComputeWorkgroupsPerDimension:65535},
  lost:new Promise(()=>{}),queue:{submit:deny,writeBuffer:deny},createCommandEncoder:deny,createComputePipeline:deny,
  createBuffer(desc){need(own(desc,'size|usage'));const index=buffers.push({...desc})-1;const b={...desc,index,destroy(){need(live.delete(b));closed++;}};live.add(b);return b;},
  createShaderModule(desc){need(own(desc,'code'));return {code:desc.code,getCompilationInfo:async()=>({messages:[]})};},
  createBindGroupLayout(desc){need(own(desc,'entries'));const layout={};layouts.set(layout,structuredClone(desc));return layout;},
  createPipelineLayout(desc){need(own(desc,'bindGroupLayouts')&&desc.bindGroupLayouts.length===1&&layouts.has(desc.bindGroupLayouts[0]));return {layout:desc.bindGroupLayouts[0]};},
  createBindGroup(desc){need(own(desc,'layout|entries')&&layouts.has(desc.layout)&&!bindings.has(desc.layout));bindings.set(desc.layout,desc.entries.map(e=>{need(own(e,'binding|resource')&&own(e.resource,'buffer')&&live.has(e.resource.buffer));return {binding:e.binding,index:e.resource.buffer.index};}));return {};},
  async createComputePipelineAsync(desc){need(own(desc,'layout|compute')&&own(desc.compute,'module|entryPoint'));const l=desc.layout.layout;need(layouts.has(l)&&bindings.has(l));plans.push({entry:desc.compute.entryPoint,code:desc.compute.module.code,layout:layouts.get(l),bind:bindings.get(l)});return {};}
 };
 const r=await diagnose(mock,fixture,()=>{},hash);
 need(r.success&&r.stats.forbidden===0&&forbidden===0&&live.size===0&&closed===buffers.length&&buffers.length===19&&plans.length===20&&new Set(plans.map(p=>p.entry)).size===20);
 const identity=plans.map(({entry,layout,bind})=>({entry,layout,bind,sha256:r.hashes[entry]}));
 need(identity.every((p,i)=>p.entry===r.steps[i].entry));
 for(const p of plans)need(await hash(p.code)===r.hashes[p.entry]);
 const descriptor_sha256=await hash(JSON.stringify({buffers,plans:identity}));
 return {buffers,plans,hashes:r.hashes,descriptor_sha256};
}
export function waves(plans,mode){
 need(['serial','width2'].includes(mode));
 const order=plans.map(p=>p.entry);
 need(PAIR.every(x=>order.includes(x))&&order.indexOf(PAIR[0])<order.indexOf(PAIR[1]));
 if(mode==='serial')return plans.map(p=>[p]);
 return plans.flatMap(p=>p.entry===PAIR[1]?[]:[p.entry===PAIR[0]?[p,plans[order.indexOf(PAIR[1])]]:[p]]);
}
export async function replay(device,plan,mode,emit,timeout=75000){
 need(timeout===75000);
 const phases=waves(plan.plans,mode),steps=[],buff=[],retained=[],stats={allocation:0,destroy:0,errors:0,started:0,completed:0,max_pending:0,forbidden:0};
 // Do not expose any native dispatch surface to replay jobs.
 const deny=()=>{stats.forbidden++;throw Error('forbidden_execution');};
 const gpu={lost:device.lost,queue:{submit:deny,writeBuffer:deny},createCommandEncoder:deny,createComputePipeline:deny};
 for(const k of ['createShaderModule','createBuffer','createBindGroupLayout','createPipelineLayout','createBindGroup','createComputePipelineAsync'])gpu[k]=device[k].bind(device);
 let pending=0,done=false,reason='other',stop;
 const interrupted=new Promise((_,reject)=>{stop=reject;});void interrupted.catch(()=>{});
 const start=performance.now(),deadline=start+timeout;
 const fail=()=>{throw Error('timeout');};
 const check=()=>{if(done||performance.now()>=deadline)fail();};
 const wait=p=>Promise.race([p,interrupted]);
 const timer=setTimeout(()=>stop(Error('timeout')),timeout);
 void gpu.lost.then(()=>stop(Error('device_lost')),()=>stop(Error('device_lost')));
 const update=()=>emit(snapshot(false));
 const snapshot=success=>({mode,timeout,hashes:plan.hashes,descriptor_sha256:plan.descriptor_sha256,steps:structuredClone(steps),elapsed:Math.round(performance.now()-start),success,reason,stats:{...stats},training:false,dispatches:0});
 async function one(p){
  check();const s={entry:p.entry};steps.push(s);
  const begin=k=>{check();s[k]={begin:Math.round(performance.now()-start),end:null};update();};
  const end=k=>{check();s[k].end=Math.round(performance.now()-start);update();};
  begin('module');const module=gpu.createShaderModule({code:p.code});end('module');
  begin('info');const info=await wait(module.getCompilationInfo());check();s.info.errors=info.messages.filter(m=>m.type==='error').length;stats.errors+=s.info.errors;end('info');if(s.info.errors)throw Error('compile_error');
  const layout=gpu.createBindGroupLayout(p.layout);
  const pipelineLayout=gpu.createPipelineLayout({bindGroupLayouts:[layout]});
  const bind=gpu.createBindGroup({layout,entries:p.bind.map(e=>({binding:e.binding,resource:{buffer:buff[e.index]}}))});
  begin('pipeline');pending++;
  try{const promise=gpu.createComputePipelineAsync({layout:pipelineLayout,compute:{module,entryPoint:p.entry}});
   s.pipeline.issued=Math.round(performance.now()-start);stats.started++;stats.max_pending=Math.max(stats.max_pending,pending);update();
   const pipeline=await wait(promise);check();retained.push({pipeline,bind});stats.completed++;end('pipeline');}
  finally{pending--;}
 }
 try{
  for(const b of plan.buffers){check();buff.push(gpu.createBuffer(b));stats.allocation++;}
  for(const wave of phases){check();const settled=await Promise.allSettled(wave.map(one));const bad=settled.find(x=>x.status==='rejected');if(bad)throw bad.reason;}
  check();need(stats.completed===20&&stats.started===20&&stats.errors===0&&pending===0);reason='complete';
 }catch(e){reason=['timeout','device_lost','compile_error','invariant'].includes(e?.message)?e.message:'other';}
 finally{done=true;clearTimeout(timer);retained.length=0;for(const b of buff){try{b.destroy();stats.destroy++;}catch{/* unavailable */}}}
 need(stats.allocation===stats.destroy&&stats.forbidden===0);
 return snapshot(reason==='complete');
}
