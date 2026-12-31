/** RVC04 private C term at detached native visits. No optimizer or ownership:
 * all buffers are borrowed; no CPU value, gradient, denominator or fallback. */
import {RVIError,type Buffer,type Device,type Encoder,type Reason} from "./optimal_webgpu_rvi_kernel.ts";
import {prepareActorRShaders,ACTOR_R_PARAMS as P} from "./optimal_webgpu_actor_r.ts";
import {ACTOR_C_TANH_WGSL} from "./optimal_webgpu_actor_c_tanh.ts";
import {prepareActorVIScoreShader} from "./optimal_webgpu_actor_vi_score.ts";
import {C_ROLLOUT_LAYOUT as L} from "./optimal_webgpu_actor_c_rollout.ts";

const B=L.batch,H=L.horizon,MAX=L.maxVisits,V=L.visitWords,W=L.progressWords,ROW=168,VW=V+ROW,BAT=48+10*P;
const BLOCK=B*ROW+MAX*VW+BAT,AUDIT=2*BLOCK*4,STORAGE=128;
export const ACTOR_C_TERM_LAYOUT=Object.freeze({batch:B,chunks:H,params:P,progressWords:W,visitAuditWords:VW,rowAuditWords:ROW,batchAuditWords:BAT,blockWords:BLOCK,auditBytes:AUDIT,
 cGradientOffset:3*P,total:L.total,chunk:L.chunk,loss:L.loss,processed:L.reserved,emptyError:256,uncertainError:128});
function ensure(v:unknown,reason:Reason="unsupported_profile"):asserts v{if(!v)throw new RVIError(reason);}
const rowsOK=(n:number)=>Number.isSafeInteger(n)&&((n>=1&&n<=B)||n===1534||n===1535);
type SizedBuffer=Buffer&{readonly size:number;readonly usage:number};
export type ActorCTermResources=Readonly<{
 graphNodes:number;rows:number;vjp:string;audit?:Buffer;
 progress:Buffer;rolloutControl:Buffer;rollout:Buffer;network:Buffer;rowGB:Buffer;rowStats:Buffer;
 cAccumulator:Buffer;reduced:Buffer;scoreInput:Buffer;scoreOut:Buffer;guardMeta:Buffer;model:Buffer;physics:Buffer;
}>;
export type ActorCTermOptions=Readonly<{maxBytes?:number;signal?:AbortSignal;timeoutMs?:number;check?:()=>void}>;
export function actorCTermReservation(graphNodes:number,rows:number,audit=false){
 ensure(Number.isSafeInteger(graphNodes)&&graphNodes>=1&&graphNodes<=256&&rowsOK(rows)&&typeof audit==="boolean");
 const resources=[
  ["progress",4*W],["rolloutControl",4*(B+4)],["rollout",4*MAX*V],["network",12*P],
  ["rowGB",4*B*P],["rowStats",4*B*12],["cAccumulator",4*P],["reduced",16*P],
  ["scoreInput",4*(1+8*B)],["scoreOut",4*24*B],["guardMeta",4*100*B],
  ["model",4*(graphNodes+366)],["physics",8*(graphNodes+46)],...(audit?[["audit",AUDIT]]:[])
 ] as [Exclude<keyof ActorCTermResources,"graphNodes"|"rows"|"vjp">,number][];
 return Object.freeze({resources:Object.freeze(resources.map(([name,size])=>Object.freeze({name,size}))),totalBytes:resources.reduce((n,r)=>n+r[1],0),newBytes:0});
}
const storage=(binding:number,name:string,mode:"read"|"read_write",scalar="f32")=>`@group(0) @binding(${binding}) var<storage,${mode}> ${name}:array<${scalar}>;`;
const progress=(binding=0)=>`@group(0) @binding(${binding}) var<storage,read_write> pr:array<atomic<u32>>;`;
const finite="fn finite(v:f32)->bool{return (bitcast<u32>(v)&0x7f800000u)!=0x7f800000u;}";
const helpers=`
fn count()->u32{let n=atomicLoad(&pr[0]);let off=atomicLoad(&pr[1]);if(off>=n){return 0u;}return min(64u,n-off);}
fn tile_count()->u32{let total=ctl[64];let base=ctl[65]*64u;if(base>=total){return 0u;}return min(64u,total-base);}
fn fail_c(){atomicOr(&pr[4],1u);}
${finite}
`;
const auditBase=`fn visit_cell(rank:u32)->u32{return (atomicLoad(&pr[5])%2u)*${BLOCK}u+${B*ROW}u+rank*${VW}u;}`;
function between(s:string,a:string,b:string){ensure(s.split(a).length===2&&s.split(b).length===2&&s.indexOf(a)<s.indexOf(b));return s.slice(s.indexOf(a),s.indexOf(b));}
function replaceOnce(s:string,a:string,b:string){ensure(s.split(a).length===2);return s.replace(a,b);}

/** Compile same accepted arbitrary-action evaluator, unchanged mathematics,
 * with only private tile admission (zero tile is no-op; sticky error skips). */
export function prepareActorCScoreShader(vjp:string,graphNodes:number){
 let shader=prepareActorVIScoreShader(vjp,graphNodes);
 shader=replaceOnce(shader,"@compute @workgroup_size(64) fn actor_vi_score",progress(3)+storage(6,"c_ctl","read","u32")+"\n@compute @workgroup_size(64) fn actor_c_score");
 shader=replaceOnce(shader,"let row=id.x;if(row>=64u){return;}let n=inputs_buf[0];let o=row*100u;",
  "let row=id.x;if(row>=64u||atomicLoad(&pr[4])!=0u){return;}let n=inputs_buf[0];if(!finite(n)){atomicOr(&pr[4],1u);return;}let base=c_ctl[65]*64u;let expected=min(64u,c_ctl[64]-min(base,c_ctl[64]));if(c_ctl[65]>=16u||c_ctl[67]!=min(base,c_ctl[64])||n!=f32(expected)){atomicOr(&pr[4],1u);return;}if(n==0.){return;}let o=row*100u;");
 return shader;
}

/** Fixed resident tiles, detached rank lookup and separate C gradient.
 * The accepted actor forward/VJP loop bodies are source-derived. */
export function prepareActorCTermShaders(vjp:string,graphNodes:number,rows:number,audit=false){
 actorCTermReservation(graphNodes,rows,audit);
 const old=prepareActorRShaders(true).actor_forward_vjp;
 let forwardBody=between(old," var x:array<f32,6>;"," var loss=0.;");
 forwardBody=replaceOnce(forwardBody,"x[i]=teacher[9u*row+i];",`x[i]=(physical_x[i]-model[${graphNodes+24}u+i])/model[${graphNodes+30}u+i];`);
 const yHead=replaceOnce(between(old,"  var raw=net[336u+k];","let target_u=teacher"),"y[k]=tanh(raw);","raw_y[k]=raw;y[k]=actor_c_tanh(raw);");
 const vjpBody=between(old," for(var k=0u;k<14u;k++){var v=0.;for(var i=0u;i<2u;i++)"," if(!ok||!finite(loss)");
 const ctl=(mode:"read"|"read_write")=>storage(1,"ctl",mode,"u32");
 const init=`
${progress()}${ctl("read")}${storage(2,"acc","read_write")}${helpers}
@compute @workgroup_size(64) fn actor_c_init(@builtin(global_invocation_id) id:vec3u){
 let i=id.x;if(i>=${P}u||atomicLoad(&pr[4])!=0u){return;}let n=count();let total=ctl[64];let mode=atomicLoad(&pr[38]);
 if(n==0u||atomicLoad(&pr[0])!=${rows}u||(mode!=3u&&mode!=4u)||atomicLoad(&pr[1])!=64u*atomicLoad(&pr[5])||ctl[65]!=0u||ctl[66]!=0u||ctl[67]!=0u||total>16u*n||total>1024u){fail_c();return;}
 if(total==0u){atomicOr(&pr[4],256u);return;}acc[i]=0.;
}
`;
 const forward=`
${progress()}${ctl("read")}${storage(2,"rollout","read","u32")}${storage(3,"net","read")}${storage(4,"grad","read_write")}${storage(5,"score_in","read_write")}${storage(6,"model","read")}
${audit?storage(7,"witness","read_write","u32"):""}
${helpers}${ACTOR_C_TANH_WGSL}${audit?auditBase:""}
@compute @workgroup_size(64) fn actor_c_forward(@builtin(global_invocation_id) id:vec3u){
 let j=id.x;let n=tile_count();if(atomicLoad(&pr[4])!=0u){return;}
 if(ctl[65]>=16u||ctl[67]!=min(ctl[65]*64u,ctl[64])){fail_c();return;}
 if(j==0u){score_in[0]=f32(n);}if(j>=n){return;}
 let rank=64u*ctl[65]+j;var remaining=rank;var origin=0u;var found=false;let origins=count();
 for(var i=0u;i<origins;i++){let size=ctl[i]&255u;if(remaining<size){origin=i;found=true;break;}remaining-=size;}
 if(!found||remaining>=16u){fail_c();return;}
 let slot=(origin*16u+remaining)*21u;let flags=rollout[slot+17u];let stop=rollout[slot+16u];let code=ctl[origin];let last=remaining+1u==(code&255u);
 if(rollout[slot+14u]!=origin||rollout[slot+15u]!=remaining||stop!=select(0u,code>>8u,last)||flags!=select(select(1u,3u,stop==3u),0u,stop==2u)){fail_c();return;}
 var physical_x:array<f32,6>;for(var k=0u;k<6u;k++){physical_x[k]=bitcast<f32>(rollout[slot+k]);}
 ${forwardBody}
 var raw_y:array<f32,2>;
 for(var k=0u;k<2u;k++){${yHead}ok=ok&&finite(raw_y[k])&&finite(y[k])&&y[k]>=-1.&&y[k]<=1.;}
 var cache:array<f32,56>;let off=j*${P}u;
 for(var k=0u;k<6u;k++){cache[k]=x[k];cache[42u+k]=physical_x[k];ok=ok&&finite(physical_x[k]);}
 for(var k=0u;k<14u;k++){cache[6u+k]=hraw[k];cache[20u+k]=zraw[k];}
 for(var k=0u;k<2u;k++){cache[34u+k]=raw_y[k];cache[36u+k]=y[k];}
 cache[38]=f32(hm);cache[39]=f32(zm);cache[40]=min_margin;cache[41]=f32(kink_count);
 cache[52]=f32(flags);cache[53]=f32(rank);cache[54]=f32(origin);cache[55]=f32(remaining);
 for(var k=0u;k<2u;k++){let low=model[${graphNodes+36}u+k];let high=model[${graphNodes+38}u+k];let scale=(high-low)/2.;let center=low/2.+high/2.;
  let physical=select(select(center+scale*y[k],high,y[k]==1.),low,y[k]==-1.);
  ok=ok&&finite(scale)&&scale>0.&&finite(physical)&&physical>=low&&physical<=high&&bitcast<u32>(physical)==rollout[slot+12u+k];
  cache[48u+k]=physical;cache[50u+k]=scale;
 }
 ok=ok&&finite(min_margin)&&bitcast<u32>(min_margin)==rollout[slot+20u];
 if(!ok){fail_c();return;}
 for(var k=0u;k<56u;k++){grad[off+k]=cache[k];}
 for(var k=0u;k<6u;k++){score_in[1u+8u*j+k]=physical_x[k];}
 for(var k=0u;k<2u;k++){score_in[7u+8u*j+k]=cache[48u+k];}
 ${audit?`let a=visit_cell(rank);for(var k=0u;k<21u;k++){witness[a+k]=rollout[slot+k];}`:""}
}
`;
 const vjpC=`
${progress()}${ctl("read")}${storage(2,"net","read")}${storage(3,"grad","read_write")}${storage(4,"stats","read_write")}${storage(5,"score_out","read")}${storage(6,"guard_meta","read")}
${audit?storage(7,"witness","read_write","u32"):""}${helpers}${audit?auditBase:""}
@compute @workgroup_size(64) fn actor_c_vjp(@builtin(global_invocation_id) id:vec3u){
 let j=id.x;let n=tile_count();if(j>=n||atomicLoad(&pr[4])!=0u){return;}
 let off=j*${P}u;var cache:array<f32,56>;for(var k=0u;k<56u;k++){cache[k]=grad[off+k];}
 var x:array<f32,6>;var h:array<f32,14>;var z:array<f32,14>;var dh:array<f32,14>;var dz:array<f32,14>;var y:array<f32,2>;var delta:array<f32,2>;
 var ok=true;for(var k=0u;k<6u;k++){x[k]=cache[k];}for(var k=0u;k<14u;k++){h[k]=max(0.,cache[6u+k]);z[k]=max(0.,cache[20u+k]);}
 for(var k=0u;k<2u;k++){y[k]=cache[36u+k];}
 let min_margin=cache[40];let kink_count=cache[41];let rank=u32(cache[53]);let flags=u32(cache[52]);
 let q=j*24u;let m=j*100u;let st=guard_meta[m];let s=score_out[q];let valid=score_out[q+1u];let terminal=score_out[q+2u];let fin=score_out[q+3u];
 for(var k=0u;k<24u;k++){ok=ok&&finite(score_out[q+k]);}
 for(var k=0u;k<100u;k++){ok=ok&&finite(guard_meta[m+k]);}
 ok=ok&&rank==64u*ctl[65]+j&&score_out[q+21u]==cache[48]&&score_out[q+22u]==cache[49]&&guard_meta[m+97u]==0.&&guard_meta[m+98u]==0.&&guard_meta[m+99u]==0.;
 if(st==4.){
  ok=ok&&score_out[q+23u]==1.&&valid==0.&&terminal==0.&&fin==1.&&s==1.;
  for(var k=0u;k<6u;k++){ok=ok&&score_out[q+4u+k]==cache[42u+k];}
  for(var k=10u;k<18u;k++){ok=ok&&score_out[q+k]==0.;}
  if(ok){atomicAdd(&pr[51],1u);atomicOr(&pr[4],128u);}else{fail_c();}return;
 }
 let endpoint=st==1.;let recovered=st==3.;
 // Target origins are excluded by the rollout. A disagreement is a failed
 // packet, not a change of the visitation distribution or sentinel.
 ok=ok&&st>=0.&&st<=3.&&floor(st)==st&&s>=0.&&s<=1.&&(valid==0.||valid==1.)&&(terminal==0.||terminal==1.)&&(fin==0.||fin==1.)
  &&(valid==0.||fin==1.)&&terminal==select(0.,1.,endpoint)&&valid==select(0.,1.,st!=0.)
  &&score_out[q+23u]==0.&&flags==u32(valid)+2u*u32(terminal);
 if(valid==0.||endpoint){for(var k=10u;k<18u;k++){ok=ok&&score_out[q+k]==0.;}}
 if(valid==0.){ok=ok&&s==1.;for(var k=0u;k<6u;k++){ok=ok&&score_out[q+4u+k]==cache[42u+k];}
  for(var k=1u;k<100u;k++){ok=ok&&guard_meta[m+k]==0.;}}
 else{
  ok=ok&&guard_meta[m+1u]==score_out[q+20u]&&guard_meta[m+2u]==s&&guard_meta[m+3u]==cache[48]&&guard_meta[m+4u]==cache[49]&&guard_meta[m+7u]==score_out[q+16u]&&guard_meta[m+8u]==score_out[q+17u];
  var hm=0u;var km=0u;var dhm=0u;var dkm=0u;var margin=1e20;
  for(var k=0u;k<14u;k++){
   let hv=guard_meta[m+13u+k];let kv=guard_meta[m+27u+k];margin=min(margin,min(abs(hv),abs(kv)));
   if(hv>0.){hm|=1u<<k;}if(kv>0.){km|=1u<<k;}
   let hh=guard_meta[m+41u+k];let hl=guard_meta[m+69u+k];let kh=guard_meta[m+55u+k];let kl=guard_meta[m+83u+k];
   if(hh>0.||(hh==0.&&hl>0.)){dhm|=1u<<k;}if(kh>0.||(kh==0.&&kl>0.)){dkm|=1u<<k;}
  }
  ok=ok&&guard_meta[m+1u]==margin&&guard_meta[m+9u]==f32(hm)&&guard_meta[m+10u]==f32(km);
  if(recovered){ok=ok&&margin<=0.0001&&guard_meta[m+11u]==f32(dhm)&&guard_meta[m+12u]==f32(dkm);}
  else{
   ok=ok&&guard_meta[m+11u]==f32(hm)&&guard_meta[m+12u]==f32(km)&&guard_meta[m+5u]==guard_meta[m+7u]&&guard_meta[m+6u]==guard_meta[m+8u]&&(st!=2.||margin>0.0001);
   for(var k=41u;k<97u;k++){ok=ok&&guard_meta[m+k]==0.;}
  }
 }
 // Entire detached distribution denominator, not tile size. No hinge,
 // teacher label, score gap, rollout derivative or trajectory adjoint.
 let total=ctl[64];ok=ok&&total>0u&&total<=1024u;
 for(var k=0u;k<2u;k++){delta[k]=(score_out[q+16u+k]*cache[50u+k]/f32(total))*(1.-y[k]*y[k]);}
 ${vjpBody}
 if(!ok||!finite(s)||!finite(min_margin)){fail_c();return;}
 let a=j*12u;stats[a]=s;stats[a+1u]=min_margin;stats[a+2u]=kink_count;stats[a+3u]=valid;stats[a+4u]=terminal;stats[a+5u]=st;stats[a+6u]=f32(rank);
 for(var k=7u;k<12u;k++){stats[a+k]=0.;}
 ${audit?`let w=visit_cell(rank)+21u;
 witness[w]=rank;for(var k=0u;k<2u;k++){witness[w+1u+k]=bitcast<u32>(y[k]);witness[w+3u+k]=bitcast<u32>(cache[34u+k]);}
 witness[w+5u]=u32(cache[38]);witness[w+6u]=u32(cache[39]);witness[w+7u]=bitcast<u32>(min_margin);witness[w+8u]=u32(kink_count);witness[w+9u]=bitcast<u32>(s);
 for(var k=10u;k<14u;k++){witness[w+k]=0u;}
 for(var k=0u;k<28u;k++){witness[w+14u+k]=bitcast<u32>(cache[6u+k]);}
 for(var k=0u;k<24u;k++){witness[w+42u+k]=bitcast<u32>(score_out[q+k]);}
 for(var k=0u;k<100u;k++){witness[w+66u+k]=bitcast<u32>(guard_meta[m+k]);}
 witness[w+166u]=0u;witness[w+167u]=0u;`:""}
}
`;
 const accumulate=`
${progress()}${ctl("read")}${storage(2,"grad","read")}${storage(3,"acc","read_write")}${helpers}
@compute @workgroup_size(64) fn actor_c_accumulate(@builtin(global_invocation_id) id:vec3u){
 let i=id.x;let n=tile_count();if(i>=${P}u||n==0u||atomicLoad(&pr[4])!=0u){return;}
 // Start from the previous visit, not a separately reduced tile subtotal.
 var g=acc[i];for(var j=0u;j<n;j++){g+=grad[j*${P}u+i];}
 if(!finite(g)){fail_c();return;}acc[i]=g;
}
`;
 const stats=`
${progress()}${ctl("read_write")}${storage(2,"stats","read")}${helpers}
@compute @workgroup_size(1) fn actor_c_stats(){
 if(atomicLoad(&pr[4])!=0u){return;}let chunk=ctl[65];let n=tile_count();
 if(chunk>=16u||ctl[67]!=min(chunk*64u,ctl[64])){fail_c();return;}
 if(n==0u){ctl[65]=chunk+1u;return;}
 var q=bitcast<f32>(ctl[66]);var mm=bitcast<f32>(atomicLoad(&pr[10]));var nk=0u;var invalid=0u;var terminal=0u;var recovered=0u;var ok=true;
 for(var j=0u;j<n;j++){let a=12u*j;let v=stats[a];let m=stats[a+1u];let k=stats[a+2u];let good=stats[a+3u];let goal=stats[a+4u];let st=stats[a+5u];
  ok=ok&&finite(v)&&v>=0.&&v<=1.&&finite(m)&&m>=0.&&finite(k)&&k>=0.&&k<=28.&&floor(k)==k&&(good==0.||good==1.)&&(goal==0.||goal==1.)&&st>=0.&&st<=3.&&floor(st)==st&&good==select(0.,1.,st!=0.)&&goal==select(0.,1.,st==1.)&&stats[a+6u]==f32(chunk*64u+j);
  for(var k=7u;k<12u;k++){ok=ok&&stats[a+k]==0.;}
  q+=v;mm=min(mm,m);nk+=u32(k);invalid+=1u-u32(good);terminal+=u32(goal);recovered+=select(0u,1u,st==3.);
 }
 if(!ok||!finite(q)||!finite(mm)){fail_c();return;}
 ctl[66]=bitcast<u32>(q);ctl[67]+=n;ctl[65]=chunk+1u;
 atomicStore(&pr[10],bitcast<u32>(mm));atomicAdd(&pr[11],nk);atomicAdd(&pr[48],invalid);atomicAdd(&pr[49],terminal);atomicAdd(&pr[50],recovered);
}
`;
 const finish=`
${progress()}${ctl("read")}${storage(2,"acc","read")}${storage(3,"reduced","read_write")}${helpers}
@compute @workgroup_size(1) fn actor_c_finish(){
 if(atomicLoad(&pr[4])!=0u){return;}let n=count();let total=ctl[64];let batches=atomicLoad(&pr[5]);
 if(n==0u||total==0u||total>16u*n||ctl[65]!=16u||ctl[67]!=total||atomicLoad(&pr[51])!=0u){fail_c();return;}
 var stop:array<u32,4>;var seen=0u;
 for(var j=0u;j<n;j++){let code=ctl[j];let size=code&255u;let s=code>>8u;if(!((size==0u&&s==1u)||(size>0u&&size<=16u&&(s==2u||s==3u||(s==4u&&size==16u))))){fail_c();return;}stop[s-1u]+=1u;seen+=size;}
 if(seen!=total){fail_c();return;}
 var norm2=0.;for(var i=0u;i<${P}u;i++){let g=acc[i];if(!finite(g)){fail_c();return;}norm2+=g*g;}
 let value=bitcast<f32>(ctl[66])/f32(total);let norm=sqrt(norm2);let frac=f32(n)/f32(atomicLoad(&pr[0]));
 let ev=bitcast<f32>(atomicLoad(&pr[40]))+value*frac;let en=bitcast<f32>(atomicLoad(&pr[41]))+norm*frac;
 if(!finite(value)||value<0.||value>1.00001||!finite(norm)||!finite(ev)||!finite(en)){fail_c();return;}
 for(var i=0u;i<${P}u;i++){reduced[${3*P}u+i]=acc[i];}
 atomicStore(&pr[40],bitcast<u32>(ev));atomicStore(&pr[41],bitcast<u32>(en));atomicStore(&pr[42],bitcast<u32>(value));atomicStore(&pr[43],bitcast<u32>(norm));
 atomicAdd(&pr[44],total);atomicStore(&pr[45],select(min(atomicLoad(&pr[45]),total),total,batches==0u));atomicStore(&pr[46],max(atomicLoad(&pr[46]),total));atomicStore(&pr[47],total);
 for(var k=0u;k<4u;k++){atomicAdd(&pr[52u+k],stop[k]);}
}
`;
 return Object.freeze({actor_c_init:init,actor_c_forward:forward,actor_c_score:prepareActorCScoreShader(vjp,graphNodes),actor_c_vjp:vjpC,actor_c_accumulate:accumulate,actor_c_stats:stats,actor_c_finish:finish});
}

type Key=Exclude<keyof ActorCTermResources,"graphNodes"|"rows"|"vjp">;
type Binding=Readonly<{name:Key;binding:number;access:"read-only-storage"|"storage"}>;
const spec=(names:Key[],modes:("r"|"w")[]):Binding[]=>names.map((name,binding)=>({name,binding,access:modes[binding]==="r"?"read-only-storage":"storage"}));
export function actorCTermBindings(audit=false){
 ensure(typeof audit==="boolean");
 return Object.freeze({
  actor_c_init:spec(["progress","rolloutControl","cAccumulator"],["w","r","w"]),
  actor_c_forward:spec(["progress","rolloutControl","rollout","network","rowGB","scoreInput","model",...(audit?["audit" as const]:[])],["w","r","r","r","w","w","r",...(audit?["w" as const]:[])]),
  // Same sparse binding roster as accepted arbitrary score, plus sticky status.
  actor_c_score:spec(["scoreInput","model","scoreOut","progress","physics","guardMeta","rolloutControl"],["r","r","w","w","r","w","r"]),
  actor_c_vjp:spec(["progress","rolloutControl","network","rowGB","rowStats","scoreOut","guardMeta",...(audit?["audit" as const]:[])],["w","r","r","w","w","r","r",...(audit?["w" as const]:[])]),
  actor_c_accumulate:spec(["progress","rolloutControl","rowGB","cAccumulator"],["w","r","r","w"]),
  actor_c_stats:spec(["progress","rolloutControl","rowStats"],["w","w","r"]),
  actor_c_finish:spec(["progress","rolloutControl","cAccumulator","reduced"],["w","r","r","w"])
 });
}
export async function createActorCTerm(device:Device,resources:ActorCTermResources,opt:ActorCTermOptions={}){
 ensure(resources!==null&&typeof resources==="object"&&opt!==null&&typeof opt==="object");
 const audit=resources.audit!==undefined,reservation=actorCTermReservation(resources.graphNodes,resources.rows,audit),limits=device.limits;
 ensure(Number.isSafeInteger(opt.maxBytes??reservation.totalBytes)&&(opt.maxBytes??reservation.totalBytes)>=reservation.totalBytes,"resource_limit");
 ensure([limits.maxBufferSize,limits.maxStorageBufferBindingSize,limits.maxStorageBuffersPerShaderStage,limits.maxComputeInvocationsPerWorkgroup,limits.maxComputeWorkgroupSizeX,limits.maxComputeWorkgroupsPerDimension].every(Number.isSafeInteger)
  &&limits.maxStorageBuffersPerShaderStage>=(audit?8:7)&&limits.maxComputeInvocationsPerWorkgroup>=64&&limits.maxComputeWorkgroupSizeX>=64&&limits.maxComputeWorkgroupsPerDimension>=Math.ceil(P/64)
  &&reservation.resources.every(r=>r.size%4===0&&r.size<=limits.maxBufferSize&&r.size<=limits.maxStorageBufferBindingSize),"resource_limit");
 const buffers=reservation.resources.map(r=>resources[r.name] as SizedBuffer);
 ensure(new Set(buffers).size===buffers.length&&buffers.every((b,i)=>b&&b.size===reservation.resources[i].size&&Number.isSafeInteger(b.usage)&&(b.usage&STORAGE)!==0),"resource_limit");
 const timeout=opt.timeoutMs??30000;ensure(Number.isFinite(timeout)&&timeout>0&&timeout<=75000,"timeout");
 let closed=false,lost=false;const ops=new Map<string,{pipeline:unknown;bind:unknown}>();
 const counters={pipelineCreates:0,dispatches:0,allocatedBytes:0,uploads:0,submits:0,maps:0,copies:0};
 const check=()=>{ensure(!lost,"device_lost");ensure(!opt.signal?.aborted,"cancelled");ensure(!closed,"closed");opt.check?.();};
 check();const deadline=performance.now()+timeout;let stop!:(reason:Reason)=>void;
 const interrupted=new Promise<never>((_,reject)=>{stop=reason=>reject(new RVIError(reason));});void interrupted.catch(()=>{});
 const gone=()=>{lost=true;stop("device_lost");};void device.lost.then(gone,gone);
 const abort=()=>stop("cancelled");opt.signal?.addEventListener("abort",abort,{once:true});
 const timer=setTimeout(()=>stop("timeout"),timeout);
 const compiling=()=>{check();ensure(performance.now()<deadline,"timeout");};
 const wait=<T>(p:Promise<T>)=>Promise.race([p,interrupted]);
 const close=()=>{closed=true;ops.clear();opt.signal?.removeEventListener("abort",abort);};
 try{
  const shaders=prepareActorCTermShaders(resources.vjp,resources.graphNodes,resources.rows,audit),specs=actorCTermBindings(audit);
  for(const entry of Object.keys(shaders) as (keyof typeof shaders)[]){
   const module=device.createShaderModule({code:shaders[entry]});const info=await wait(module.getCompilationInfo());compiling();ensure(!info.messages.some(m=>m.type==="error"),"compute_failed");
   const spec=specs[entry],layout=device.createBindGroupLayout({entries:spec.map(r=>({binding:r.binding,visibility:4,buffer:{type:r.access}}))});
   const pipelineLayout=device.createPipelineLayout({bindGroupLayouts:[layout]});
   const bind=device.createBindGroup({layout,entries:spec.map(r=>({binding:r.binding,resource:{buffer:resources[r.name]}}))});
   const pipeline=await wait(device.createComputePipelineAsync({layout:pipelineLayout,compute:{module,entryPoint:entry}}));compiling();
   ops.set(entry,{pipeline,bind});counters.pipelineCreates++;
  }
  return {reservation,counters,close,encode(encoder:Encoder){
   const pass=(entry:string,n:number)=>{check();const op=ops.get(entry);ensure(op,"closed");const p=encoder.beginComputePass();p.setPipeline(op.pipeline);p.setBindGroup(0,op.bind);p.dispatchWorkgroups(n,1);p.end();counters.dispatches++;};
   pass("actor_c_init",Math.ceil(P/64));
   for(let tile=0;tile<H;tile++){
    pass("actor_c_forward",1);pass("actor_c_score",1);pass("actor_c_vjp",1);pass("actor_c_accumulate",Math.ceil(P/64));pass("actor_c_stats",1);
   }
   pass("actor_c_finish",1);check();
  }};
 }catch(e){close();throw e instanceof RVIError?e:new RVIError("compute_failed");}
 finally{clearTimeout(timer);opt.signal?.removeEventListener("abort",abort);}
}
