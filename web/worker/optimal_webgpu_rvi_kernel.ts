/** Private RVI03 experimental kernel, port of accepted RVS00. No public dispatch. */
export type Model={ir:{nodes:{opcode:number;a:number;b:number;c:number}[];outputs:number[];symbols:string[]};dt:number;substeps:number;params:unknown[];[key:string]:unknown};
export type Prepared=ReturnType<typeof prepare>;
export type Limits={maxBufferSize:number;maxStorageBufferBindingSize:number;maxComputeInvocationsPerWorkgroup:number;maxComputeWorkgroupSizeX:number;maxStorageBuffersPerShaderStage:number;maxComputeWorkgroupsPerDimension:number};
export type Buffer={mapAsync(mode:number,offset:number,size:number):Promise<void>;getMappedRange(offset:number,size:number):ArrayBuffer;unmap():void;destroy():void};
type Shader={getCompilationInfo():Promise<{messages:{type:string;lineNum:number;linePos:number}[]}>};
type Pass={setPipeline(p:unknown):void;setBindGroup(index:number,group:unknown):void;dispatchWorkgroups(x:number,y:number):void;end():void};
export type Encoder={beginComputePass():Pass;copyBufferToBuffer(a:Buffer,ao:number,b:Buffer,bo:number,n:number):void;finish():unknown};
export interface Device {limits:Limits;lost:Promise<unknown>;queue:{writeBuffer(b:Buffer,offset:number,data:Float32Array|Uint32Array):void;submit(c:unknown[]):void};createBuffer(options:{size:number;usage:number}):Buffer;createShaderModule(options:{code:string}):Shader;createBindGroupLayout(options:unknown):unknown;createPipelineLayout(options:unknown):unknown;createBindGroup(options:unknown):unknown;createComputePipelineAsync(options:unknown):Promise<unknown>;createCommandEncoder():Encoder;destroy():void}
export type Reason='cancelled'|'timeout'|'device_lost'|'closed'|'invalid_readback'|'resource_limit'|'unsupported_profile'|'adapter_unavailable'|'software_refused'|'compute_failed';
export class RVIError extends Error { readonly reason:Reason; constructor(reason:Reason){super(reason);this.reason=reason;} }

const NX=6,NU=2,STRIDE=4+NX+NX+NU+3+NU+1;
export {STRIDE};
const S=6,U=2,H=14;
export const SCRATCH_WORDS=45, TELEMETRY_WORDS=4;
export const GREEDY_STAGES=Object.freeze([Object.freeze({name:'score_lanes',y:5,label:'score_initial'}),Object.freeze({name:'reduce_initial',y:1,label:'reduce_initial'}),Object.freeze({name:'selected_vjp',y:1,label:'vjp_initial'}),Object.freeze({name:'score_lanes',y:3,label:'score_descent'}),Object.freeze({name:'reduce_final',y:1,label:'reduce_final'}),Object.freeze({name:'selected_vjp',y:1,label:'vjp_final'})]);
const finite=(x:number)=>Number.isFinite(x)&&Number.isFinite(Math.fround(x));
const expect=(ok:unknown,msg:string)=>{if(!ok)throw Error(msg);};
const vector=(x:unknown,n:number):number[]=>{if(!Array.isArray(x)||x.length!==n||!x.every(v=>typeof v==='number'&&finite(v)))throw Error('vector');return x.map(Math.fround);};
export function prepare(model:Model,nominal:unknown=[0,0]){
 expect(model?.substeps===1&&finite(model.dt)&&Math.fround(model.dt)>0&&model.dt<=1,'profile');
 const ir=model.ir,nodes=ir.nodes;
 expect(Array.isArray(nodes)&&nodes.length>0&&nodes.length<=256&&ir.outputs.length===NX&&ir.symbols.length===NX+NU,'IR dimensions');
 expect(ir.outputs.every(x=>Number.isInteger(x)&&x>=0&&x<nodes.length),'IR outputs');
 const data:number[]=[],off:Record<string,number>={};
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
 const weights:number[]=[];
 model.params.forEach((v,i)=>{weights.push(data.length);let sh=shapes[i];if(sh.length===1)data.push(...vector(v,sh[0]));else{if(!Array.isArray(v)||v.length!==sh[0])throw Error('matrix');for(const row of v as unknown[])data.push(...vector(row,sh[1]));}});
 const forward=nodes.map((n,i)=>{let a='v['+n.a+'u]',b='v['+n.b+'u]';let expr=({0:'model['+i+'u]',1:n.a<NX?'x['+n.a+'u]':'u['+(n.a-NX)+'u]',2:a,3:'-'+a,4:a+'+'+b,5:a+'-'+b,6:a+'*'+b,7:a+'/'+b,9:'sin('+a+')'} as Record<number,string>)[n.opcode];return `v[${i}u]=${expr}; if(!finite(v[${i}u])){return Flow(zero_state(),v,false);}`;}).join('\n');
 const reverse=nodes.map((n,i)=>{let q='a['+i+'u]',a='a['+n.a+'u]',b='a['+n.b+'u]',va='f.tape['+n.a+'u]',vb='f.tape['+n.b+'u]';return ({0:'',1:`deriv[${n.a}u]+=${q};`,2:`${a}+=${q};`,3:`${a}-=${q};`,4:`${a}+=${q};${b}+=${q};`,5:`${a}+=${q};${b}-=${q};`,6:`${a}+=${q}*${vb};${b}+=${q}*${va};`,7:`${a}+=${q}*(1./${vb});`,9:`${a}+=${q}*cos(${va});`} as Record<number,string>)[n.opcode];}).reverse().join('\n');
 const b=(k:string,i='i')=>`model[${off[k]}u+${i}]`;
 const common=`
@group(0) @binding(0) var<storage,read> inputs_buf:array<f32>;
@group(0) @binding(1) var<storage,read> model:array<f32>;
@group(0) @binding(2) var<storage,read_write> outputs_buf:array<f32>;
@group(0) @binding(3) var<storage,read_write> scratch:array<f32>;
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
`;
 // Source specialization preserves the forward scalar expressions byte-for-byte;
 // the forward-only module omits reverse code and never returns the IR tape.
 const evalStart=common.indexOf('fn eval_candidate('),storeStart=common.indexOf('fn store(');
 const backwardStart=common.indexOf(' if(gradient&&!terminal){',evalStart),returnStart=common.indexOf(' return EvalResult(value,true,terminal,true,y,dx,du,dm,tm,kink);',backwardStart);
 expect(evalStart>0&&storeStart>returnStart&&returnStart>backwardStart&&backwardStart>evalStart,'shader split anchors');
 let scoreCommon=common.slice(0,backwardStart)+common.slice(returnStart,storeStart);
 scoreCommon=scoreCommon.replace('struct Flow{value:State,tape:Tape,ok:bool,}','struct Flow{value:State,ok:bool,}')
  .replaceAll('Flow(zero_state(),v,false)','Flow(zero_state(),false)').replace(/,v,true\);/g,',true);');
 const reverseStart=scoreCommon.indexOf('fn vjp('), reverseEnd=scoreCommon.indexOf('fn state_finite(',reverseStart);
 expect(reverseStart>0&&reverseEnd>reverseStart,'reverse split anchors');
 scoreCommon=scoreCommon.slice(0,reverseStart)+scoreCommon.slice(reverseEnd);
 const cotStart=scoreCommon.indexOf('fn cot('),cotEnd=scoreCommon.indexOf('fn bad(',cotStart);
 expect(cotStart>0&&cotEnd>cotStart,'cot split anchors');
 scoreCommon=(scoreCommon.slice(0,cotStart)+scoreCommon.slice(cotEnd)).replace('fn eval_candidate(x:State,u:Action,gradient:bool)','fn eval_score(x:State,u:Action)');
 expect(!scoreCommon.includes('fn vjp(')&&!scoreCommon.includes('gradient&&!terminal')&&!scoreCommon.includes('tape:Tape'),'forward-only score');
 // Eight slots × five words = presence, score, validity, command[2].
 // Tail words are initial winner slot, phase status, initial du[2], final winner slot.
 // Phase statuses: no valid=0, awaiting initial VJP=1, gradient ready=2,
 // awaiting final VJP=3, initial gradient failed=4. Every invocation owns its slot.
 const routing=`
fn origin_x(row:u32)->State{let p=1u+row*6u;var x:State;for(var i=0u;i<6u;i++){x[i]=inputs_buf[p+i];}return x;}
fn nominal_action()->Action{return Action(${b('nominal','0u')},${b('nominal','1u')});}
fn row_base(row:u32)->u32{return row*${SCRATCH_WORDS}u;}
fn lane_base(row:u32,lane:u32)->u32{return row_base(row)+5u*lane;}
fn lane_action(row:u32,lane:u32)->Action{let p=lane_base(row,lane);return Action(scratch[p+3u],scratch[p+4u]);}
fn lane_present(row:u32,lane:u32)->bool{return scratch[lane_base(row,lane)]==1.;}
fn lane_valid(row:u32,lane:u32)->bool{return scratch[lane_base(row,lane)+2u]==1.;}
fn lane_score(row:u32,lane:u32)->f32{return scratch[lane_base(row,lane)+1u];}
fn telemetry(row:u32,slot:u32)->u32{return u32(inputs_buf[0])*${STRIDE}u+row*${TELEMETRY_WORDS}u+slot;}
`;
 const scoring=`
fn same(a:Action,b:Action)->bool{return a[0]==b[0]&&a[1]==b[1];}
fn initial_action(i:u32)->Action{var u=nominal_action();if(i>0u){let j=(i-1u)/2u;u[j]=select(${b('action_lower','j')},${b('action_upper','j')},(i-1u)%2u==1u);}return u;}
struct Descent{base:Action,direction:Action,halfstep:Action,mid:Action,scale:f32,}
fn descent_setup(row:u32)->Descent{let p=row_base(row);let best_u=lane_action(row,u32(scratch[p+40u]));var base:Action;var direction:Action;var halfstep:Action;var mid:Action;let initial_du=Action(scratch[p+42u],scratch[p+43u]);
 for(var j=0u;j<2u;j++){halfstep[j]=${b('action_upper','j')}/2.-${b('action_lower','j')}/2.;mid[j]=${b('action_upper','j')}/2.+${b('action_lower','j')}/2.;base[j]=clamp((best_u[j]-mid[j])/halfstep[j],-1.,1.);direction[j]=-initial_du[j]*halfstep[j];}
 return Descent(base,direction,halfstep,mid,max(abs(direction[0]),abs(direction[1])));}
fn projected(d:Descent,i:u32)->Action{let step=select(select(.25,.5,i==1u),1.,i==2u);var u:Action;for(var j=0u;j<2u;j++){let z=clamp(d.base[j]+step*d.direction[j]/d.scale,-1.,1.);u[j]=clamp(d.mid[j]+z*d.halfstep[j],${b('action_lower','j')},${b('action_upper','j')});}return u;}
fn write_empty(row:u32,lane:u32){let p=lane_base(row,lane);scratch[p]=0.;scratch[p+1u]=1.;scratch[p+2u]=0.;scratch[p+3u]=0.;scratch[p+4u]=0.;}
@compute @workgroup_size(64) fn score_lanes(@builtin(global_invocation_id) id:vec3u,@builtin(num_workgroups) groups:vec3u){let row=id.x;if(row>=u32(inputs_buf[0])){return;}let i=id.y;var slot=i;var u:Action;var present=true;
 if(groups.y==5u){if(i>=5u){return;}u=initial_action(i);for(var j=0u;j<i;j++){if(same(u,initial_action(j))){present=false;}}}
 else if(groups.y==3u){if(i>=3u){return;}slot=5u+i;if(scratch[row_base(row)+41u]!=2.){write_empty(row,slot);return;}let d=descent_setup(row);if(!finite(d.scale)||d.scale<=0.){write_empty(row,slot);return;}u=projected(d,i);
 for(var j=0u;j<5u;j++){if(same(u,initial_action(j))){present=false;}}
 for(var j=0u;j<i;j++){if(same(u,projected(d,j))){present=false;}}}
 else{return;}
 if(!present){write_empty(row,slot);return;}let r=eval_score(origin_x(row),u);let p=lane_base(row,slot);scratch[p]=1.;scratch[p+1u]=r.value;scratch[p+2u]=select(0.,1.,r.valid);scratch[p+3u]=u[0];scratch[p+4u]=u[1];
}
`;
 const reduceHeader=common.slice(0,common.indexOf('struct Flow{'));
 const reductions=`
@compute @workgroup_size(64) fn reduce_initial(@builtin(global_invocation_id) id:vec3u){let row=id.x;if(row>=u32(inputs_buf[0])){return;}var winner=8u;var best=1.;var n=0u;
 for(var i=0u;i<5u;i++){if(lane_present(row,i)){n++;if(lane_valid(row,i)&&(winner==8u||lane_score(row,i)<best)){winner=i;best=lane_score(row,i);}}}
 let p=row_base(row);scratch[p+40u]=f32(winner);scratch[p+41u]=select(1.,0.,winner==8u);scratch[p+42u]=0.;scratch[p+43u]=0.;scratch[p+44u]=8.;outputs_buf[telemetry(row,0u)]=f32(n);outputs_buf[telemetry(row,1u)]=0.;outputs_buf[telemetry(row,2u)]=0.;outputs_buf[telemetry(row,3u)]=0.;}
@compute @workgroup_size(64) fn reduce_final(@builtin(global_invocation_id) id:vec3u){let row=id.x;if(row>=u32(inputs_buf[0])){return;}let p=row_base(row);if(scratch[p+41u]!=2.){return;}var winner=u32(scratch[p+40u]);var best=lane_score(row,winner);var n=0u;
 for(var i=5u;i<8u;i++){if(lane_present(row,i)){n++;if(lane_valid(row,i)&&lane_score(row,i)<best){winner=i;best=lane_score(row,i);}}}scratch[p+44u]=f32(winner);scratch[p+41u]=3.;outputs_buf[telemetry(row,1u)]=f32(n);}
`;
 const vjps=`
@compute @workgroup_size(64) fn all_vjp(@builtin(global_invocation_id) id:vec3u){let row=id.x;if(row>=u32(inputs_buf[0])){return;}let p=1u+8u*row;var x:State;var u:Action;for(var i=0u;i<6u;i++){x[i]=inputs_buf[p+i];}for(var i=0u;i<2u;i++){u[i]=inputs_buf[p+6u+i];}store(row,eval_candidate(x,u,true),u,false);}
@compute @workgroup_size(64) fn selected_vjp(@builtin(global_invocation_id) id:vec3u){let row=id.x;if(row>=u32(inputs_buf[0])){return;}let p=row_base(row);let status=scratch[p+41u];let x=origin_x(row);if(status==0.){store(row,bad(x,true,0.,0.),nominal_action(),false);return;}if(status!=1.&&status!=3.){return;}
 let initial=status==1.;let winner=u32(scratch[p+select(44u,40u,initial)]);let u=lane_action(row,winner);let r=eval_candidate(x,u,true);
 if(initial){outputs_buf[telemetry(row,2u)]=1.;if(r.valid){scratch[p+42u]=r.du[0];scratch[p+43u]=r.du[1];scratch[p+41u]=2.;}else{scratch[p+41u]=4.;store(row,r,u,true);}}
 else{outputs_buf[telemetry(row,3u)]=1.;store(row,r,u,!r.valid);}
}
`;
 const modules={vjp:common+routing+vjps,score:scoreCommon+routing+scoring,reduce:reduceHeader+routing+reductions};
 const signature=Object.values(modules).join('\n// module boundary\n');
 return {shader:modules.vjp,signature,modules,buffer:new Float32Array(data),actionLower:data.slice(off.action_lower,off.action_lower+2),actionUpper:data.slice(off.action_upper,off.action_upper+2),nominal:data.slice(off.nominal,off.nominal+2)};
}


/** Five fixed buffers. The RVI02 inventory reserves more than this kernel's bytes. */
export class Resident {
 readonly allocatedBytes:number; readonly maxRows:number;
 readonly counters:Record<string,number>={modelUploads:0,dispatches:0,readbacks:0,submits:0,copies:0,uploadBytes:0,downloadBytes:0,allocatedBytes:0,pipelineCreates:0,greedyCalls:0,greedyInitialScored:0,greedyDescentScored:0,greedyInitialVjps:0,greedyFinalVjps:0,score_initialDispatches:0,reduce_initialDispatches:0,vjp_initialDispatches:0,score_descentDispatches:0,reduce_finalDispatches:0,vjp_finalDispatches:0,all_vjpDispatches:0,score_initialLanes:0,score_descentLanes:0,all_vjpLanes:0};
 readonly diagnostic={stage:'buffers',compilation:{error:0,warning:0,info:0}};
 private readonly device:Device; private readonly buffers:Buffer[]=[]; private readonly signature:string; private readonly modelBytes:number; private readonly modules:Prepared['modules']; private actionLower:number[];private actionUpper:number[];private nominal:number[];
 private readonly pipelines:Record<string,unknown>={};private bind:unknown; private closed=false;private initialized=false;private busy=false;private lost=false;private stopPending:((reason:Reason)=>void)|undefined;
 constructor(device:Device,prepared:Prepared,maxRows:number,capBytes=32*1024*1024){
  const inputBytes=(1+8*maxRows)*4,outputBytes=(STRIDE+TELEMETRY_WORDS)*maxRows*4,scratchBytes=SCRATCH_WORDS*maxRows*4,modelBytes=prepared.buffer.byteLength;
  const bytes=inputBytes+modelBytes+2*outputBytes+scratchBytes;
  if(!Number.isSafeInteger(maxRows)||maxRows<1||maxRows>512||!Number.isSafeInteger(capBytes)||capBytes<bytes)throw new RVIError('resource_limit');
  const lim=device.limits;
  const fits=(a:number,b:number)=>Number.isSafeInteger(a)&&a>=b;
  if(![inputBytes,modelBytes,outputBytes,scratchBytes].every(n=>fits(lim.maxBufferSize,n)&&fits(lim.maxStorageBufferBindingSize,n))||!fits(lim.maxComputeInvocationsPerWorkgroup,64)||!fits(lim.maxComputeWorkgroupSizeX,64)||!fits(lim.maxStorageBuffersPerShaderStage,4)||!fits(lim.maxComputeWorkgroupsPerDimension,Math.max(5,Math.ceil(maxRows/64))))throw new RVIError('resource_limit');
  this.device=device;this.maxRows=maxRows;this.allocatedBytes=bytes;this.counters.allocatedBytes=bytes;this.signature=prepared.signature;this.modelBytes=modelBytes;this.modules={...prepared.modules};this.actionLower=prepared.actionLower.slice();this.actionUpper=prepared.actionUpper.slice();this.nominal=prepared.nominal.slice();
  try{
   for(const [size,usage] of [[inputBytes,128|8],[modelBytes,128|8],[outputBytes,128|4],[outputBytes,1|8],[scratchBytes,128]])this.buffers.push(device.createBuffer({size,usage}));
   device.queue.writeBuffer(this.buffers[1],0,prepared.buffer);this.counters.modelUploads++;this.counters.uploadBytes+=modelBytes;
  }catch{this.close();throw new RVIError('compute_failed');}
  const gone=()=>{this.lost=true;this.close();};void device.lost.then(gone,gone);
 }
 get isClosed(){return this.closed;}
 private check(signal?:AbortSignal){if(this.lost)throw new RVIError('device_lost');if(signal?.aborted)throw new RVIError('cancelled');if(this.closed)throw new RVIError('closed');}
 private async bounded<T>(signal:AbortSignal|undefined,timeoutMs:number,work:(wait:<V>(p:Promise<V>)=>Promise<V>,check:()=>void)=>Promise<T>):Promise<T>{
  this.check(signal);if(this.busy)throw new RVIError('unsupported_profile');
  if(!Number.isFinite(timeoutMs)||timeoutMs<=0||timeoutMs>75000)throw new RVIError('timeout');
  const deadline=performance.now()+timeoutMs;
  let stop!:(reason:Reason)=>void;
  const interrupted=new Promise<never>((_,reject)=>{stop=reason=>reject(new RVIError(reason));});
  this.stopPending=stop;this.busy=true;
  const cancel=()=>stop('cancelled');signal?.addEventListener('abort',cancel,{once:true});
  const timer=setTimeout(()=>stop('timeout'),timeoutMs);
  const check=()=>{this.check(signal);if(performance.now()>=deadline)throw new RVIError('timeout');};
  const wait=<V>(p:Promise<V>)=>Promise.race([p,interrupted]);
  try{check();return await work(wait,check);}catch(err){this.stopPending=undefined;this.close();throw err instanceof RVIError?err:new RVIError('compute_failed');}
  finally{this.stopPending=undefined;clearTimeout(timer);signal?.removeEventListener('abort',cancel);this.busy=false;}
 }
 async init(signal?:AbortSignal,timeoutMs=30000){
  if(this.initialized)throw new RVIError('unsupported_profile');
  await this.bounded(signal,timeoutMs,async(wait,check)=>{
   const modules:Record<string,Shader>={};
   for(const name of ['vjp','score','reduce'] as const){check();this.diagnostic.stage='shader_module_'+name;const m=this.device.createShaderModule({code:this.modules[name]});modules[name]=m;this.diagnostic.stage='compilation_info_'+name;
    const info=await wait(m.getCompilationInfo());check();
    for(const kind of ['error','warning','info'] as const)this.diagnostic.compilation[kind]+=info.messages.filter(x=>x.type===kind).length;
    if(info.messages.some(x=>x.type==='error'))throw new RVIError('compute_failed');
   }
   check();this.diagnostic.stage='bind_group';
   const layout=this.device.createBindGroupLayout({entries:['read-only-storage','read-only-storage','storage','storage'].map((type,binding)=>({binding,visibility:4,buffer:{type}}))});
   const pipelineLayout=this.device.createPipelineLayout({bindGroupLayouts:[layout]});
   this.bind=this.device.createBindGroup({layout,entries:[0,1,2,4].map((i,binding)=>({binding,resource:{buffer:this.buffers[i]}}))});
   for(const [name,moduleName] of [['all_vjp','vjp'],['score_lanes','score'],['reduce_initial','reduce'],['reduce_final','reduce'],['selected_vjp','vjp']]){check();this.diagnostic.stage='pipeline_'+name;const p=await wait(this.device.createComputePipelineAsync({layout:pipelineLayout,compute:{module:modules[moduleName],entryPoint:name}}));check();this.pipelines[name]=p;this.counters.pipelineCreates++;}
   check();this.initialized=true;this.diagnostic.stage='initialized';
  });
 }
 updateModel(prepared:Prepared){
  this.check();if(this.busy||!this.initialized||prepared.signature!==this.signature||prepared.buffer.byteLength!==this.modelBytes)throw new RVIError('unsupported_profile');
  try{this.device.queue.writeBuffer(this.buffers[1],0,prepared.buffer);this.counters.modelUploads++;this.counters.uploadBytes+=this.modelBytes;this.actionLower=prepared.actionLower.slice();this.actionUpper=prepared.actionUpper.slice();this.nominal=prepared.nominal.slice();}catch{this.close();throw new RVIError('compute_failed');}
 }
 /** Private resident-training lane; RVI03 isolated readback entry above/below remains unchanged. */
 trainingBuffers():Readonly<{input:Buffer;model:Buffer;output:Buffer;staging:Buffer}>{
  this.check();if(!this.initialized)throw new RVIError('unsupported_profile');
  return Object.freeze({input:this.buffers[0],model:this.buffers[1],output:this.buffers[2],staging:this.buffers[3]});
 }
 encodeTrainingGreedy(e:Encoder,count:number):void{
  this.check();if(!this.initialized||!this.busy||!Number.isSafeInteger(count)||count<1||count>this.maxRows)throw new RVIError('unsupported_profile');
  for(const stage of GREEDY_STAGES){const pass=e.beginComputePass();pass.setPipeline(this.pipelines[stage.name]);pass.setBindGroup(0,this.bind);pass.dispatchWorkgroups(Math.ceil(count/64),stage.y);pass.end();}
 }
 async trainingOperation<T>(signal:AbortSignal|undefined,timeoutMs:number,work:(wait:<V>(p:Promise<V>)=>Promise<V>,check:()=>void)=>Promise<T>):Promise<T>{
  return this.bounded(signal,timeoutMs,work);
 }
 async run(rows:number[][],entry:'all_vjp'|'greedy'='all_vjp',signal?:AbortSignal,timeoutMs=30000):Promise<Float32Array>{
  const greedy=entry==='greedy';if(!this.initialized||(entry!=='all_vjp'&&!greedy))throw new RVIError('unsupported_profile');if(timeoutMs>30000)throw new RVIError('timeout');
  if(!Array.isArray(rows)||rows.length<1||rows.length>this.maxRows)throw new RVIError('resource_limit');
  const stride=greedy?6:8,input=new Float32Array(1+rows.length*stride);
  input[0]=rows.length;
  for(let i=0;i<rows.length;i++){if(!Array.isArray(rows[i])||rows[i].length!==stride||!rows[i].every(v=>typeof v==='number'&&finite(v)))throw new RVIError('unsupported_profile');input.set(rows[i],1+i*stride);}
  return this.bounded(signal,timeoutMs,async(wait,check)=>{
   const [a,,c,d]=this.buffers;let mapped=false;
   try{
    check();this.diagnostic.stage='upload';this.device.queue.writeBuffer(a,0,input);this.counters.uploadBytes+=input.byteLength;
    const e=this.device.createCommandEncoder(),x=Math.ceil(rows.length/64),stages=greedy?GREEDY_STAGES:[{name:'all_vjp',y:1,label:'all_vjp'}];
    for(const stage of stages){const pass=e.beginComputePass();pass.setPipeline(this.pipelines[stage.name]);pass.setBindGroup(0,this.bind);pass.dispatchWorkgroups(x,stage.y);pass.end();}
    const resultWords=rows.length*STRIDE,size=(resultWords+(greedy?rows.length*TELEMETRY_WORDS:0))*4;
    e.copyBufferToBuffer(c,0,d,0,size);this.counters.copies++;check();this.device.queue.submit([e.finish()]);this.counters.submits++;
    for(const stage of stages){this.counters.dispatches++;this.counters[stage.label+'Dispatches']++;if(['score_initial','score_descent','all_vjp'].includes(stage.label))this.counters[stage.label+'Lanes']+=x*64*stage.y;}
    this.diagnostic.stage='map';await wait(d.mapAsync(1,0,size));mapped=true;check();
    const view=new Float32Array(d.getMappedRange(0,size)),output=view.slice(0,resultWords);
    if(view.length!==size/4||!output.every(Number.isFinite))throw new RVIError('invalid_readback');
    for(let i=0;i<rows.length;i++){
     const p=i*STRIDE,valid=output[p+1]===1,terminal=output[p+2]===1,fin=output[p+3]===1;
     const command=output.subarray(p+21,p+23);
     const cmdOk=greedy?command.every((u,j)=>u>=this.actionLower[j]&&u<=this.actionUpper[j]&&(valid||u===this.nominal[j])):command.every((u,j)=>u===input[1+i*stride+6+j]);
     const derivZero=output.subarray(p+10,p+18).every(v=>v===0);
     const invalidOk=valid||(output[p]===1&&derivZero&&!terminal&&output.subarray(p+4,p+10).every((v,j)=>v===input[1+i*stride+j]));
     if(![1,2,3,23].every(j=>output[p+j]===0||output[p+j]===1)||output[p]<0||output[p]>1||output[p+23]===1||!cmdOk||!invalidOk||(valid&&!fin)||(terminal&&(!valid||!derivZero)))throw new RVIError('invalid_readback');
    }
    if(greedy){const totals=[0,0,0,0];for(let i=0;i<rows.length;i++){const p=resultWords+i*TELEMETRY_WORDS,counts=Array.from(view.subarray(p,p+TELEMETRY_WORDS));if(!counts.every((n,j)=>Number.isInteger(n)&&n>=(j===0?1:0)&&n<=[5,3,1,1][j])||counts[3]>counts[2]||(counts[1]&&!counts[3]))throw new RVIError('invalid_readback');for(let j=0;j<4;j++)totals[j]+=counts[j];}this.counters.greedyCalls++;['greedyInitialScored','greedyDescentScored','greedyInitialVjps','greedyFinalVjps'].forEach((k,i)=>this.counters[k]+=totals[i]);}
    d.unmap();mapped=false;check();this.counters.readbacks++;this.counters.downloadBytes+=size;this.diagnostic.stage='readback_complete';return output;
   }finally{if(mapped)try{d.unmap();}catch{/* destroyed */}}
  });
 }
 close(){if(this.closed)return;this.closed=true;this.stopPending?.(this.lost?'device_lost':'closed');for(const b of this.buffers)try{b.destroy();}catch{/* cleanup */}this.bind=undefined;for(const k of Object.keys(this.pipelines))delete this.pipelines[k];}
}
