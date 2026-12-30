// Diagnostic only: execute the pinned production init method with synthetic
// correctly-shaped buffers; no teacher claim, constructor, or training.
import {ResidentActorC,actorCReservation,prepareActorCShaders,prepareSelective,prepareActorVIScoreShader,prepareActorCRolloutShader,prepareActorCTermShaders} from './candidate_omission.mjs';
const ORDER=['actor_rb_forward','actor_rb_r_vjp','actor_rb_b_vjp','actor_rb_reduce','actor_rb_decide','actor_adam','actor_advance','actor_c_pack','actor_c_zero_rb','actor_c_combine','actor_vi_score','actor_c_rollout','actor_c_scan','actor_c_init','actor_c_forward','actor_c_score','actor_c_vjp','actor_c_accumulate','actor_c_stats','actor_c_finish'];
const need=(ok)=>{if(!ok)throw new Error('diagnostic_invariant');};
export async function diagnose(device,fixture,emit,hash,timeout=75000,mode='C',omit=false){
 const order=omit&&mode==='C'?ORDER.filter(x=>x!=='actor_vi_score'):ORDER;
 need(timeout===75000);
 const {model,physics}=fixture, rows=actorCReservation(0,false).rows;
 need(rows===1534&&model.ir.nodes.length===90);
 const vjp=prepareSelective(model,[0,0],Float32Array.from(physics)).modules.vjp;
 const shaders={...prepareActorCShaders(false),actor_vi_score:prepareActorVIScoreShader(vjp,90),...prepareActorCRolloutShader(vjp,90,rows),...prepareActorCTermShaders(vjp,90,rows,false)};
 need(Object.keys(shaders).length===20&&ORDER.every(k=>typeof shaders[k]==='string'));
 const hashes=Object.fromEntries(await Promise.all(ORDER.map(async k=>[k,await hash(shaders[k])])));
 const steps=[],stats={allocation:0,destroy:0,forbidden:0,errors:0};
 let done=false, result='other', start=performance.now(),outstanding=false,cur;
 const mark=(stage)=>{need(!done&&!outstanding);const p=cur[stage]={begin:Math.round(performance.now()-start),end:null};outstanding=true;emit({steps,hashes,timeout,rows,success:false,phase:stage});return ()=>{if(done)return;p.end=Math.round(performance.now()-start);outstanding=false;emit({steps,hashes,timeout,rows,success:false,phase:stage});};};
 const actual=new Map();
 const alloc=(size,usage)=>{const b=device.createBuffer({size,usage});actual.set(b,true);stats.allocation++;return b;};
 const forbidden=()=>{stats.forbidden++;throw new Error('forbidden_execution');};
 // Native objects are passed through unchanged to WebGPU. Only module info
 // and asynchronous pipeline promises are observed; no compilation overlapped.
 const facade={limits:device.limits,lost:device.lost,queue:{submit:forbidden,writeBuffer:forbidden},createCommandEncoder:forbidden,createComputePipeline:forbidden,
  createShaderModule({code}){const entry=order[steps.length];need(entry&&code===shaders[entry]);cur={entry};steps.push(cur);const finish=mark('module');const raw=device.createShaderModule({code});finish();return {raw,getCompilationInfo(){const finish=mark('info');return raw.getCompilationInfo().then(v=>{if(!done)cur.info.errors=v.messages.filter(m=>m.type==='error').length;finish();return v;});}};},
  createBindGroupLayout:x=>device.createBindGroupLayout(x),createPipelineLayout:x=>device.createPipelineLayout(x),createBindGroup:x=>device.createBindGroup(x),
  createComputePipelineAsync(desc){need(desc.compute.entryPoint===cur.entry);const finish=mark('pipeline');return device.createComputePipelineAsync({...desc,compute:{...desc.compute,module:desc.compute.module.raw}}).then(p=>{finish();return p;});}
 };
 const buffers=new Map();
 // Supply actual byte sizes/usage from pinned actor reservation and source ABI.
 for(const b of actorCReservation(0,false).buffers)buffers.set(b.name,alloc(b.size,b.usage));
 const source={graphNodes:90,vjp,model:alloc((90+366)*4,128),physics:alloc(2*(90+46)*4,128),check(){}};
 // Invoke exact candidate init + bounded/close/check/buffer methods.
 // No ticket or producer session exists, all inputs remain zero.
 const actor=Object.assign(Object.create(ResidentActorC.prototype),{device:facade,rows,source,buffers,ops:new Map(),audit:false,mode,initTimeoutMs:timeout,timeoutMs:30000,counters:{pipelineCreates:0,buffersDestroyed:0},initialized:false,closed:false,lost:false,busy:false,abort(){}});
 start=performance.now();
 try{await actor.init();need(actor.initialized&&actor.counters.pipelineCreates===order.length&&steps.length===order.length&&!outstanding);result='complete';}
 catch(e){result=['timeout','compute_failed','device_lost','cancelled','resource_limit','closed'].includes(e?.reason)?e.reason:'other';}
 finally{done=true;actor.close();source.model.destroy();source.physics.destroy();}
 // actor.close destroys the reservation, source buffers are ours.
 stats.destroy=actor.counters.buffersDestroyed+2;
 need(stats.forbidden===0&&stats.destroy===stats.allocation);
 return {steps,hashes,timeout,rows,elapsed:Math.round(performance.now()-start),result,success:result==='complete',stats,training:false,dispatches:0};
}
