// Isolated research component. Not a production engine, no Auto, no FP64 certificate.
const NX=6,NU=2,STRIDE=4+NX+NX+NU+3+NU+1;
export {STRIDE};
const S=6,U=2,H=14;
const finite=x=>Number.isFinite(x)&&Number.isFinite(Math.fround(x));
const expect=(ok,msg)=>{if(!ok)throw Error(msg);};
const vector=(x,n)=>{expect(Array.isArray(x)&&x.length===n&&x.every(finite),'vector');return x.map(Math.fround);};
export function prepare(model,nominal=[0,0]){
 expect(model?.substeps===1&&finite(model.dt)&&Math.fround(model.dt)>0&&model.dt<=1,'profile');
 const ir=model.ir,nodes=ir.nodes;
 expect(Array.isArray(nodes)&&nodes.length>0&&nodes.length<=256&&ir.outputs.length===NX&&ir.symbols.length===NX+NU,'IR dimensions');
 expect(ir.outputs.every(x=>Number.isInteger(x)&&x>=0&&x<nodes.length),'IR outputs');
 const data=[],off={};
 nodes.forEach((node,i)=>{const {opcode:op,a,b,c}=node;expect([0,1,2,3,4,5,6,7,9].includes(op),'opcode');
 if(op===0)expect(finite(c),'constant');
 else if(op===1)expect(Number.isInteger(a)&&a>=0&&a<NX+NU,'symbol');
 else{expect(Number.isInteger(a)&&a>=0&&a<i,'operand');if([4,5,6,7].includes(op))expect(Number.isInteger(b)&&b>=0&&b<i,'operand2');
 if(op===7)expect(nodes[b].opcode===0&&Math.fround(nodes[b].c)!==0,'constant division');}
 data.push(op===0?Math.fround(c):0);
 });
 for(const k of ['state_lower','state_upper','target_lower','target_upper','center','scale','action_lower','action_upper']){
 off[k]=data.length;data.push(...vector(model[k],k.startsWith('action')?NU:NX));
 }
 for(let i=0;i<NX;i++){expect(data[off.scale+i]>0&&data[off.state_lower+i]<data[off.state_upper+i]&&data[off.target_lower+i]<=data[off.target_upper+i]&&data[off.state_lower+i]>=-1&&data[off.state_upper+i]<=1&&data[off.target_lower+i]>=data[off.state_lower+i]&&data[off.target_upper+i]<=data[off.state_upper+i],'bounds');}
 off.nominal=data.length;data.push(...vector(nominal,NU));for(let i=0;i<NU;i++)expect(data[off.action_lower+i]<data[off.action_upper+i]&&data[off.action_lower+i]>=-1&&data[off.action_upper+i]<=1&&data[off.nominal+i]>=data[off.action_lower+i]&&data[off.nominal+i]<=data[off.action_upper+i],'action domain');
 off.dt=data.length;data.push(Math.fround(model.dt));
 expect(Array.isArray(model.params)&&model.params.length===6,'params');
 const shapes=[[NX,H],[H],[H,H],[H],[H,1],[1]];
 const weights=[];
 model.params.forEach((v,i)=>{weights.push(data.length);let sh=shapes[i];if(sh.length===1)data.push(...vector(v,sh[0]));else{expect(Array.isArray(v)&&v.length===sh[0],'matrix');for(const row of v)data.push(...vector(row,sh[1]));}});
 const forward=nodes.map((n,i)=>{let a='v['+n.a+'u]',b='v['+n.b+'u]';let expr=({0:'model['+i+'u]',1:n.a<NX?'x['+n.a+'u]':'u['+(n.a-NX)+'u]',2:a,3:'-'+a,4:a+'+'+b,5:a+'-'+b,6:a+'*'+b,7:a+'/'+b,9:'sin('+a+')'})[n.opcode];return `v[${i}u]=${expr}; if(!finite(v[${i}u])){return Flow(zero_state(),v,false);}`;}).join('\n');
 const reverse=nodes.map((n,i)=>{let q='a['+i+'u]',a='a['+n.a+'u]',b='a['+n.b+'u]',va='f.tape['+n.a+'u]',vb='f.tape['+n.b+'u]';return ({0:'',1:`deriv[${n.a}u]+=${q};`,2:`${a}+=${q};`,3:`${a}-=${q};`,4:`${a}+=${q};${b}+=${q};`,5:`${a}+=${q};${b}-=${q};`,6:`${a}+=${q}*${vb};${b}+=${q}*${va};`,7:`${a}+=${q}*(1./${vb});`,9:`${a}+=${q}*cos(${va});`})[n.opcode];}).reverse().join('\n');
 const b=(k,i='i')=>`model[${off[k]}u+${i}]`;
 const shader=`
@group(0) @binding(0) var<storage,read> inputs_buf:array<f32>;
@group(0) @binding(1) var<storage,read> model:array<f32>;
@group(0) @binding(2) var<storage,read_write> outputs_buf:array<f32>;
alias State=array<f32,6>; alias Action=array<f32,2>; alias Grad=array<f32,8>; alias Tape=array<f32,${nodes.length}>;
struct Flow{value:State,tape:Tape,ok:bool,}
struct EvalResult{value:f32,valid:bool,terminal:bool,fin:bool,y:State,dx:State,du:Action,dm:f32,tm:f32,kink:f32,}
fn finite(x:f32)->bool{return (bitcast<u32>(x)&0x7f800000u)!=0x7f800000u;}
fn zero_state()->State{var x:State;return x;}
fn zero_action()->Action{var x:Action;return x;}
fn flow(x:State,u:Action)->Flow{var v:Tape;${forward}
 return Flow(State(${ir.outputs.map(x=>'v['+x+'u]').join(',')}),v,true);}
fn vjp(f:Flow,cot:State)->Grad{var a:Tape;var deriv:Grad;
 ${ir.outputs.map((v,j)=>`a[${v}u]+=cot[${j}u];`).join('\n')}
 ${reverse}
 return deriv;}
fn state_finite(x:State)->bool{for(var i=0u;i<6u;i++){if(!finite(x[i])){return false;}}return true;}
fn inside(x:State)->bool{for(var i=0u;i<6u;i++){if(!finite(x[i])||x[i]<${b('state_lower')}||x[i]>${b('state_upper')}){return false;}}return true;}
fn inside_target(x:State)->bool{for(var i=0u;i<6u;i++){if(x[i]<${b('target_lower')}||x[i]>${b('target_upper')}){return false;}}return true;}
fn margin(x:State,terminal:bool)->f32{var d=1e20;for(var i=0u;i<6u;i++){let lo=select(${b('state_lower')},${b('target_lower')},terminal);let hi=select(${b('state_upper')},${b('target_upper')},terminal);d=min(d,min(abs(x[i]-lo),abs(hi-x[i]))/${b('scale')});}return d;}
fn plus(x:State,k:State,h:f32)->State{var a:State;for(var i=0u;i<6u;i++){a[i]=x[i]+h*k[i];}return a;}
fn cot(l:State,q:Grad,a:f32,h:f32)->State{var z:State;for(var i=0u;i<6u;i++){z[i]=a*l[i]+h*q[i];}return z;}
fn bad(x:State,fin:bool,dm:f32,tm:f32)->EvalResult{return EvalResult(1.,false,false,fin,x,zero_state(),zero_action(),dm,tm,0.);}
fn eval_candidate(x:State,u:Action,gradient:bool)->EvalResult{
 var dm=margin(x,false);var tm=margin(x,true);let dt=model[${off.dt}u];let halfstep=dt/2.;
 let f1=flow(x,u);if(!state_finite(x)||!finite(u[0])||!finite(u[1])||!f1.ok){return bad(x,false,dm,tm);}
 if(!inside(x)||inside_target(x)||u[0]<${b('action_lower','0u')}||u[0]>${b('action_upper','0u')}||u[1]<${b('action_lower','1u')}||u[1]>${b('action_upper','1u')}){return bad(x,true,dm,tm);}
 let z2=plus(x,f1.value,halfstep);dm=min(dm,margin(z2,false));if(!inside(z2)){return bad(x,state_finite(z2),dm,tm);}
 let f2=flow(z2,u);if(!f2.ok){return bad(x,false,dm,tm);}
 let z3=plus(x,f2.value,halfstep);dm=min(dm,margin(z3,false));if(!inside(z3)){return bad(x,state_finite(z3),dm,tm);}
 let f3=flow(z3,u);if(!f3.ok){return bad(x,false,dm,tm);}
 let z4=plus(x,f3.value,dt);dm=min(dm,margin(z4,false));if(!inside(z4)){return bad(x,state_finite(z4),dm,tm);}
 let f4=flow(z4,u);if(!f4.ok){return bad(x,false,dm,tm);}
 var y:State;for(var i=0u;i<6u;i++){y[i]=x[i]+dt*(f1.value[i]/6.+f2.value[i]/3.+f3.value[i]/3.+f4.value[i]/6.);}
 dm=min(dm,margin(y,false));tm=min(tm,margin(y,true));if(!inside(y)){return bad(x,state_finite(y),dm,tm);}
 let terminal=inside_target(y);var h:array<f32,14>;var k:array<f32,14>;var kink=1e20;
 for(var j=0u;j<14u;j++){var v=model[${weights[1]}u+j];for(var i=0u;i<6u;i++){v+=((y[i]-${b('center')})/${b('scale')})*model[${weights[0]}u+i*14u+j];}if(!finite(v)){return bad(x,false,dm,tm);}h[j]=v;kink=min(kink,abs(v));}
 for(var j=0u;j<14u;j++){var v=model[${weights[3]}u+j];for(var i=0u;i<14u;i++){v+=max(0.,h[i])*model[${weights[2]}u+i*14u+j];}if(!finite(v)){return bad(x,false,dm,tm);}k[j]=v;kink=min(kink,abs(v));}
 var logit=model[${weights[5]}u];for(var i=0u;i<14u;i++){logit+=max(0.,k[i])*model[${weights[4]}u+i];}if(!finite(logit)){return bad(x,false,dm,tm);}
 let e=exp(-abs(logit));let pre=select(e/(1.+e),1./(1.+e),logit>=0.);let w=select(pre,0.,terminal);
 let c=dt*(1.-w);let value=(w+c)/(1.+c);if(!finite(value)||value<0.||value>1.){return bad(x,false,dm,tm);}
 var dx:State;var du:Action;
 if(gradient&&!terminal){
 let inv=1./(1.+c);let lout=w*(1.-w)*inv*inv;
 var dk:array<f32,14>;var dh:array<f32,14>;var endpoint_vjp:State;
 for(var j=0u;j<14u;j++){dk[j]=select(0.,lout*model[${weights[4]}u+j],k[j]>0.);}
 for(var i=0u;i<14u;i++){var acc=0.;for(var j=0u;j<14u;j++){acc+=dk[j]*model[${weights[2]}u+i*14u+j];}dh[i]=select(0.,acc,h[i]>0.);}
 for(var i=0u;i<6u;i++){var acc=0.;for(var j=0u;j<14u;j++){acc+=dh[j]*model[${weights[0]}u+i*14u+j];}endpoint_vjp[i]=acc/${b('scale')};}
 var l4:State;for(var i=0u;i<6u;i++){l4[i]=dt/6.*endpoint_vjp[i];}
 let q4=vjp(f4,l4);let q3=vjp(f3,cot(endpoint_vjp,q4,dt/3.,dt));let q2=vjp(f2,cot(endpoint_vjp,q3,dt/3.,halfstep));let q1=vjp(f1,cot(endpoint_vjp,q2,dt/6.,halfstep));
 for(var i=0u;i<6u;i++){dx[i]=endpoint_vjp[i]+(q1[i]+q2[i]+q3[i]+q4[i]);if(!finite(dx[i])){return bad(x,false,dm,tm);}}
 for(var i=0u;i<2u;i++){du[i]=q1[6u+i]+q2[6u+i]+q3[6u+i]+q4[6u+i];if(!finite(du[i])){return bad(x,false,dm,tm);}}
 }
 return EvalResult(value,true,terminal,true,y,dx,du,dm,tm,kink);
}
fn store(row:u32,r:EvalResult,u:Action,failure:bool){let o=row*${STRIDE}u;outputs_buf[o]=r.value;outputs_buf[o+1u]=select(0.,1.,r.valid);outputs_buf[o+2u]=select(0.,1.,r.terminal);outputs_buf[o+3u]=select(0.,1.,r.fin);for(var i=0u;i<6u;i++){outputs_buf[o+4u+i]=r.y[i];outputs_buf[o+10u+i]=r.dx[i];}for(var i=0u;i<2u;i++){outputs_buf[o+16u+i]=r.du[i];outputs_buf[o+21u+i]=u[i];}outputs_buf[o+18u]=r.dm;outputs_buf[o+19u]=r.tm;outputs_buf[o+20u]=r.kink;outputs_buf[o+23u]=select(0.,1.,failure);}
@compute @workgroup_size(64) fn all_vjp(@builtin(global_invocation_id) id:vec3u){let row=id.x;if(row>=u32(inputs_buf[0])){return;}let p=1u+8u*row;var x:State;var u:Action;for(var i=0u;i<6u;i++){x[i]=inputs_buf[p+i];}for(var i=0u;i<2u;i++){u[i]=inputs_buf[p+6u+i];}store(row,eval_candidate(x,u,true),u,false);}
fn same(a:Action,b:Action)->bool{return a[0]==b[0]&&a[1]==b[1];}
fn duplicate(u:Action,seen:array<Action,8>,n:u32)->bool{for(var i=0u;i<n;i++){if(same(u,seen[i])){return true;}}return false;}
@compute @workgroup_size(64) fn greedy(@builtin(global_invocation_id) id:vec3u){let row=id.x;if(row>=u32(inputs_buf[0])){return;}let p=1u+row*6u;var x:State;for(var i=0u;i<6u;i++){x[i]=inputs_buf[p+i];}
 let nom=Action(${b('nominal','0u')},${b('nominal','1u')});var best=bad(x,true,0.,0.);var best_u=nom;var seen:array<Action,8>;var n=0u;
 for(var i=0u;i<5u;i++){var u=nom;if(i>0u){let j=(i-1u)/2u;u[j]=select(${b('action_lower','j')},${b('action_upper','j')},(i-1u)%2u==1u);}if(!duplicate(u,seen,n)){seen[n]=u;n++;let v=eval_candidate(x,u,false);if(v.valid&&(!best.valid||v.value<best.value)){best=v;best_u=u;}}}
 if(!best.valid){store(row,best,best_u,false);return;}
 let initial=eval_candidate(x,best_u,true);if(!initial.valid){store(row,initial,best_u,true);return;}
 var base:Action;var direction:Action;var halfstep:Action;var mid:Action;
 for(var j=0u;j<2u;j++){halfstep[j]=${b('action_upper','j')}/2.-${b('action_lower','j')}/2.;mid[j]=${b('action_upper','j')}/2.+${b('action_lower','j')}/2.;base[j]=clamp((best_u[j]-mid[j])/halfstep[j],-1.,1.);direction[j]=-initial.du[j]*halfstep[j];}
 let scale=max(abs(direction[0]),abs(direction[1]));
 if(finite(scale)&&scale>0.){for(var i=0u;i<3u;i++){let step=select(select(.25,.5,i==1u),1.,i==2u);var u:Action;for(var j=0u;j<2u;j++){let z=clamp(base[j]+step*direction[j]/scale,-1.,1.);u[j]=clamp(mid[j]+z*halfstep[j],${b('action_lower','j')},${b('action_upper','j')});}if(!duplicate(u,seen,n)){seen[n]=u;n++;let v=eval_candidate(x,u,false);if(v.valid&&v.value<best.value){best=v;best_u=u;}}}}
 let last_eval=eval_candidate(x,best_u,true);store(row,last_eval,best_u,!last_eval.valid);
}
`;
 return {shader,buffer:new Float32Array(data)};
}
export class Resident {
 constructor(device,prepared,maxRows,capBytes=32*1024*1024){
 expect(Number.isSafeInteger(maxRows)&&maxRows>0&&maxRows<=8192,'rows');
 const bytes=(1+8*maxRows)*4+prepared.buffer.byteLength+2*STRIDE*maxRows*4;
 expect(Number.isSafeInteger(capBytes)&&capBytes>0&&bytes<=capBytes,'memory cap');
 const lim=device.limits;for(const n of [(1+8*maxRows)*4,prepared.buffer.byteLength,STRIDE*maxRows*4])expect(n<=lim.maxBufferSize&&n<=lim.maxStorageBufferBindingSize,'buffer limits');
 expect(lim.maxComputeInvocationsPerWorkgroup>=64&&lim.maxComputeWorkgroupSizeX>=64&&lim.maxStorageBuffersPerShaderStage>=3&&Math.ceil(maxRows/64)<=lim.maxComputeWorkgroupsPerDimension,'compute limits');
 this.device=device;this.maxRows=maxRows;this.capBytes=capBytes;this.allocatedBytes=bytes;this.prepared=prepared;this.closed=false;this.busy=false;this.initialized=false;this.diagnostic={stage:"buffers",compilation:null};
 this.counters={modelUploads:0,dispatches:0,readbacks:0,uploadBytes:0,downloadBytes:0,allocatedBytes:bytes,pipelineCreates:0};
 const U=globalThis.GPUBufferUsage??{STORAGE:128,COPY_DST:8,COPY_SRC:4,MAP_READ:1};
 this.buffers=[];
 try{this.buffers.push(device.createBuffer({size:(1+8*maxRows)*4,usage:U.STORAGE|U.COPY_DST}));this.buffers.push(device.createBuffer({size:prepared.buffer.byteLength,usage:U.STORAGE|U.COPY_DST}));this.buffers.push(device.createBuffer({size:STRIDE*maxRows*4,usage:U.STORAGE|U.COPY_SRC}));this.buffers.push(device.createBuffer({size:STRIDE*maxRows*4,usage:U.MAP_READ|U.COPY_DST}));device.queue.writeBuffer(this.buffers[1],0,prepared.buffer);this.counters.modelUploads++;this.counters.uploadBytes+=prepared.buffer.byteLength;}catch(e){this.close();throw e;}
 this.lost=false;device.lost.then(()=>{this.lost=true;this.close();},()=>{this.lost=true;this.close();});
 }
 async init(signal,timeoutMs=30000){expect(!this.closed&&!this.busy&&!this.initialized&&!signal?.aborted,'init state');expect(Number.isFinite(timeoutMs)&&timeoutMs>0&&timeoutMs<=120000,'timeout');let timer,listener;const interrupted=new Promise((_,reject)=>{listener=()=>reject(Error('cancelled'));signal?.addEventListener('abort',listener,{once:true});timer=setTimeout(()=>reject(Error('timeout')),timeoutMs);});const wait=p=>Promise.race([p,interrupted]);this.busy=true;const start=performance.now();let phaseStart=start;
 this.diagnostic.init_limit_ms=timeoutMs;
 this.diagnostic.init_phase_ms={};
 const finishPhase=()=>{const now=performance.now(),k=this.diagnostic.stage;this.diagnostic.init_phase_ms[k]=(this.diagnostic.init_phase_ms[k]??0)+(now-phaseStart);phaseStart=now;};
 const markPhase=k=>{finishPhase();this.diagnostic.stage=k;};
 try{markPhase('shader_module');const module=this.device.createShaderModule({code:this.prepared.shader});markPhase('compilation_info');const info=await wait(module.getCompilationInfo());const messages=info.messages;this.diagnostic.compilation={error:messages.filter(x=>x.type==='error').length,warning:messages.filter(x=>x.type==='warning').length,info:messages.filter(x=>x.type==='info').length,positions:messages.slice(0,12).map(x=>({type:['error','warning','info'].includes(x.type)?x.type:'other',line:Number.isSafeInteger(x.lineNum)&&x.lineNum>=0&&x.lineNum<=100000?x.lineNum:null,column:Number.isSafeInteger(x.linePos)&&x.linePos>=0&&x.linePos<=100000?x.linePos:null}))};expect(!messages.some(x=>x.type==='error'),'shader compilation');this.pipelines={};this.binds={};for(const name of ['all_vjp','greedy']){expect(!this.closed&&!signal?.aborted,'cancelled');markPhase(name==='all_vjp'?'pipeline_all_vjp':'pipeline_greedy');const pipeline=await wait(this.device.createComputePipelineAsync({layout:'auto',compute:{module,entryPoint:name}}));this.pipelines[name]=pipeline;markPhase('bind_group');this.binds[name]=this.device.createBindGroup({layout:pipeline.getBindGroupLayout(0),entries:this.buffers.slice(0,3).map((buffer,binding)=>({binding,resource:{buffer}}))});expect(!this.closed&&!this.lost&&!signal?.aborted,'init cancelled/device lost');this.counters.pipelineCreates++;}this.initialized=true;markPhase('initialized');}catch(e){this.close();throw e;}finally{finishPhase();this.diagnostic.init_elapsed_ms=Math.round(performance.now()-start);this.diagnostic.init_phase_ms=Object.fromEntries(Object.entries(this.diagnostic.init_phase_ms).map(([k,v])=>[k,Math.round(v)]));clearTimeout(timer);signal?.removeEventListener('abort',listener);this.busy=false;}}
 updateModel(prepared){expect(!this.closed&&!this.busy&&prepared.shader===this.prepared.shader&&prepared.buffer.byteLength===this.prepared.buffer.byteLength,'model layout');this.device.queue.writeBuffer(this.buffers[1],0,prepared.buffer);this.prepared=prepared;this.counters.modelUploads++;this.counters.uploadBytes+=prepared.buffer.byteLength;}
 async run(rows,entry='all_vjp',signal,timeoutMs=30000){expect(!this.closed&&!this.busy&&!signal?.aborted&&this.pipelines?.[entry],'not ready');expect(Number.isFinite(timeoutMs)&&timeoutMs>0&&timeoutMs<=120000,'timeout');expect(Array.isArray(rows)&&rows.length>0&&rows.length<=this.maxRows,'rows');const stride=entry==='all_vjp'?8:6;const input=new Float32Array(1+rows.length*stride);input[0]=rows.length;for(let i=0;i<rows.length;i++){expect(Array.isArray(rows[i])&&rows[i].length===stride&&rows[i].every(finite),'row shape/finiteness');input.set(rows[i],1+i*stride);}let timer;let listener;
 this.busy=true;const abort=new Promise((_,reject)=>{listener=()=>reject(Error('cancelled'));signal?.addEventListener('abort',listener,{once:true});timer=setTimeout(()=>reject(Error('timeout')),timeoutMs);});let mapped=false;
 try{this.diagnostic.stage='upload';const [a,b,c,d]=this.buffers;this.device.queue.writeBuffer(a,0,input);this.counters.uploadBytes+=input.byteLength;this.diagnostic.stage='encode';const e=this.device.createCommandEncoder(),pass=e.beginComputePass();pass.setPipeline(this.pipelines[entry]);pass.setBindGroup(0,this.binds[entry]);pass.dispatchWorkgroups(Math.ceil(rows.length/64));pass.end();const size=rows.length*STRIDE*4;e.copyBufferToBuffer(c,0,d,0,size);this.diagnostic.stage='submit';this.device.queue.submit([e.finish()]);this.counters.dispatches++;this.diagnostic.stage='map';await Promise.race([d.mapAsync(globalThis.GPUMapMode?.READ??1,0,size),abort]);mapped=true;this.diagnostic.stage='readback';expect(!this.closed&&!signal?.aborted&&!this.lost,'cancelled/device lost');const output=new Float32Array(d.getMappedRange(0,size)).slice();d.unmap();mapped=false;this.counters.readbacks++;this.counters.downloadBytes+=size;this.diagnostic.stage='readback_complete';return output;}catch(e){this.close();throw e;}finally{if(mapped)try{this.buffers[3].unmap();}catch{}clearTimeout(timer);signal?.removeEventListener('abort',listener);this.busy=false;}
 }
 close(){if(this.closed)return;this.closed=true;for(const b of this.buffers??[])try{b.destroy();}catch{}}
}
