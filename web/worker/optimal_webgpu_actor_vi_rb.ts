/** RVB05 private frozen-critic resident B/R+B actor. Experimental only.
 * GPU holds the actual compact teacher, actor parameters, moments and variance.
 * Only bounded confirmed epoch packs (and opt-in witnesses) leave the device.
 */
import {RVIError,type Buffer,type Device,type Encoder,type Reason} from "./optimal_webgpu_rvi_kernel.ts";
import {RVSPUncertain} from "./optimal_webgpu_rvi_selective.ts";
import {createActorVIScore} from "./optimal_webgpu_actor_vi_score.ts";
import {prepareActorRShaders,ACTOR_R_PARAMS as P} from "./optimal_webgpu_actor_r.ts";
import {r80Roster} from "./optimal_webgpu_rvi_selective_train.ts";
import {claimNativeTeacher,ResidentTeacherHandoff,type NativeTeacherTransfer} from "./optimal_webgpu_rva_actor_handoff.ts";

const B=64,W=40,PACK=6*P+W, ROW=168, BAT=24+9*P, STORAGE=128,COPY_SRC=4,COPY_DST=8,MAP_READ=1;
const CAP=96*1024**2, EPOCHS=2;
export type RBMode="B"|"RB";
const tag=(mode:RBMode)=>mode==="B"?1:2;
function ensure(ok:unknown,reason:Reason="unsupported_profile"):asserts ok{if(!ok)throw new RVIError(reason);}
const digest=(x:unknown):x is string=>typeof x==="string"&&/^[0-9a-f]{64}$/.test(x);
/** RVB05 distinct private typed transfer. The old R80 handoff implementation
 * is reused internally, but neither its lease tag nor its ticket is exposed to
 * an RB consumer. Both claims share the original underlying one-shot move.
 */
declare const rbTransferBrand:unique symbol;
export type NativeRBTeacherTransfer=Readonly<{[rbTransferBrand]:true}>;
type RBClaim={lease:import("./optimal_webgpu_rvi_selective_train.ts").FinalTeacherRBLease;inner:NativeTeacherTransfer;criticHash:string;teacherHash:string};
const rbClaims=new WeakMap<object,RBClaim>();
function claimNativeRBTeacher(ticket:NativeRBTeacherTransfer,device:Device,seed:number,criticHash:string,teacherHash:string){
 ensure(ticket!==null&&typeof ticket==="object");const c=rbClaims.get(ticket);
 ensure(c!==undefined&&c.lease.rbSeed===seed&&c.lease.device===device&&c.criticHash===criticHash&&c.teacherHash===teacherHash);
 c.lease.check();const own=claimNativeTeacher(c.inner,device,criticHash,teacherHash,seed);rbClaims.delete(ticket);
 return {...own,physics:c.lease.physics,model:c.lease.model,vjp:c.lease.vjp,graphNodes:c.lease.graphNodes,check:c.lease.check};
}
export class ResidentRBHandoff {
 private readonly inner:ResidentTeacherHandoff;
 private readonly lease:import("./optimal_webgpu_rvi_selective_train.ts").FinalTeacherRBLease;
 private ticket?:NativeRBTeacherTransfer;
 constructor(lease:import("./optimal_webgpu_rvi_selective_train.ts").FinalTeacherRBLease,seed:number,maxBytes:number,audit:boolean){
  lease.check();ensure([0,9].includes(seed)&&lease.rbSeed===seed&&lease.graphNodes===90&&!("r80Seed" in lease)&&lease.physics!==lease.model&&typeof lease.vjp==="string");
  // Exact prospective RVB02 reservation, also independently cross-checked
  // against named inventory and actual device limits by the composition session.
  const minimum=audit?(seed===0?95816472:95825016):(seed===0?79914264:79914744);
  ensure(typeof audit==="boolean"&&Number.isSafeInteger(maxBytes)&&maxBytes>=minimum&&maxBytes<=96*1024**2,"resource_limit");
  this.lease=lease;
  const {rbSeed:_seed,graphNodes:_nodes,physics:_physics,vjp:_vjp,...rest}=lease;
  this.inner=new ResidentTeacherHandoff(Object.freeze({...rest,r80Seed:seed}),maxBytes,audit,seed);
 }
 get counters(){return this.inner.counters;}
 async init(){await this.inner.init();}
 async preseal(){return this.inner.preseal();}
 transfer(criticHash:string,teacherHash:string):NativeRBTeacherTransfer{
  this.lease.check();ensure(!this.ticket);
  const inner=this.inner.transfer(criticHash,teacherHash),ticket=Object.freeze({}) as NativeRBTeacherTransfer;
  rbClaims.set(ticket,{lease:this.lease,inner,criticHash,teacherHash});this.ticket=ticket;return ticket;
 }
 async postseal(){return this.inner.postseal();}
 close(){if(this.ticket)rbClaims.delete(this.ticket);this.inner.close();}
}

type Inventory=Readonly<{name:string;size:number;usage:number}>;
type Work={pipeline:unknown;bind:unknown};
export const ACTOR_RB_LAYOUT=Object.freeze({progressWords:W,packWords:PACK,packBytes:PACK*4,rowAuditWords:ROW,batchAuditWords:BAT,packProgress:6*P});
export function actorRBReservation(seed:number,audit=false){
 ensure([0,9].includes(seed)&&typeof audit==="boolean");const [rows]=r80Roster(seed),auditWords=audit?ROW*rows+24*BAT:0;
 const buffers:Inventory[]=[
  {name:"teacher",size:36*rows,usage:STORAGE|COPY_SRC},
  {name:"permutation",size:4*rows,usage:STORAGE|COPY_DST},
  {name:"network",size:12*P,usage:STORAGE|COPY_DST},
  {name:"rowGR",size:4*B*P,usage:STORAGE},{name:"rowGB",size:4*B*P,usage:STORAGE},
  {name:"rowStats",size:4*B*12,usage:STORAGE},{name:"reduced",size:12*P,usage:STORAGE},
  {name:"progress",size:4*W,usage:STORAGE|COPY_DST},{name:"corrections",size:8*24,usage:STORAGE|COPY_DST},
  {name:"pack",size:4*PACK,usage:STORAGE|COPY_SRC},{name:"packMap",size:4*PACK,usage:MAP_READ|COPY_DST},
  {name:"scoreInput",size:4*(1+8*B),usage:STORAGE|COPY_DST},
  {name:"scoreOut",size:4*24*B,usage:STORAGE},{name:"guardMeta",size:4*100*B,usage:STORAGE}
 ];
 if(audit)buffers.push({name:"audit",size:4*auditWords,usage:STORAGE|COPY_SRC},{name:"auditMap",size:4*auditWords,usage:MAP_READ|COPY_DST});
 const deviceBytes=buffers.reduce((n,b)=>n+b.size,0),hostBytes=4*deviceBytes+2*1024**2;
 return Object.freeze({rows,deviceBytes,hostBytes,totalBytes:2*deviceBytes+hostBytes,buffers:Object.freeze(buffers.map(v=>Object.freeze(v))),auditWords});
}
const finite="fn finite(v:f32)->bool{return (bitcast<u32>(v)&0x7f800000u)!=0x7f800000u;}";
const progress="@group(0) @binding(0) var<storage,read_write> pr:array<atomic<u32>>;";
const common=`
fn count()->u32{let n=atomicLoad(&pr[0]);let base=atomicLoad(&pr[1]);if(base>=n){return 0u;}return min(64u,n-base);}
fn audit_cell()->u32{return atomicLoad(&pr[0])*168u+atomicLoad(&pr[5])*${BAT}u;}
${finite}`;
const storage=(binding:number,name:string,mode:"read"|"read_write",scalar="f32")=>`@group(0) @binding(${binding}) var<storage,${mode}> ${name}:array<${scalar}>;`;
function between(s:string,a:string,b:string){ensure(s.split(a).length===2&&s.split(b).length===2&&s.indexOf(a)<s.indexOf(b));return s.slice(s.indexOf(a),s.indexOf(b));}

/** Use the accepted stock MLP forward and reverse loop bodies, not a second
 * implementation of its architecture/layout. Cached preactivations occupy the
 * already-reserved row gradient scratch, overwritten by each term's VJP.
 */
export function prepareActorRBShaders(audit=false,graphNodes=90){
 ensure(typeof audit==="boolean"&&Number.isSafeInteger(graphNodes)&&graphNodes>=1&&graphNodes<=256);const old=prepareActorRShaders(true),f=old.actor_forward_vjp;
 const forwardBody=between(f," var x:array<f32,6>;"," var loss=0.;");
 const yHead=between(f,"  var raw=net[336u+k];","let target_u=teacher").replace("y[k]=tanh(raw);","raw_y[k]=raw;y[k]=tanh(raw);");
 const rTerm=between(f,"let target_u=teacher","\n }\n loss/=2.;").replace("teacher[9u*row+6u+k]","targets[k]");
 const vjpBody=between(f," for(var k=0u;k<14u;k++){var v=0.;for(var i=0u;i<2u;i++)"," if(!ok||!finite(loss)");
 const forward=`
${progress}${storage(1,"teacher","read")}${storage(2,"perms","read","u32")}${storage(3,"net","read")}${storage(4,"row_r","read_write")}${storage(5,"row_b","read_write")}${storage(6,"score_in","read_write")}${storage(7,"model","read")}
${common}
@compute @workgroup_size(64) fn actor_rb_forward(@builtin(global_invocation_id) id:vec3u){
 let j=id.x;let n=count();if(j>=n||atomicLoad(&pr[4])!=0u){return;}
 let position=atomicLoad(&pr[1])+j;let row=perms[position];if(row>=atomicLoad(&pr[0])){atomicOr(&pr[4],1u);return;}
 ${forwardBody}
 var raw_y:array<f32,2>;
 for(var k=0u;k<2u;k++){${yHead}ok=ok&&finite(raw_y[k])&&finite(y[k])&&y[k]>=-1.&&y[k]<=1.;}
 let score=teacher[9u*row+8u];let u0=teacher[9u*row+6u];let u1=teacher[9u*row+7u];
 ok=ok&&finite(score)&&score>=0.&&score<=1.&&finite(u0)&&finite(u1)&&abs(u0)<=1.&&abs(u1)<=1.;
 if(!ok||!finite(min_margin)){atomicOr(&pr[4],1u);return;}
 let off=j*${P}u;var cache:array<f32,50>;
 for(var k=0u;k<6u;k++){cache[k]=x[k];}
 for(var k=0u;k<14u;k++){cache[6u+k]=hraw[k];cache[20u+k]=zraw[k];}
 for(var k=0u;k<2u;k++){cache[34u+k]=raw_y[k];cache[36u+k]=y[k];}
 cache[38]=f32(hm);cache[39]=f32(zm);cache[40]=min_margin;cache[41]=f32(kink_count);
 cache[42]=u0;cache[43]=u1;cache[44]=score;cache[45]=f32(row);
 for(var k=0u;k<2u;k++){let low=model[${graphNodes+36}u+k];let high=model[${graphNodes+38}u+k];let scale=(high-low)/2.;let center=low/2.+high/2.;
  let physical=select(select(center+scale*y[k],high,y[k]==1.),low,y[k]==-1.);
  if(!finite(scale)||scale<=0.||!finite(physical)||physical<low||physical>high){atomicOr(&pr[4],1u);return;}
  cache[46u+k]=physical;cache[48u+k]=scale;
 }
 for(var k=0u;k<50u;k++){row_r[off+k]=cache[k];row_b[off+k]=cache[k];}
 if(j==0u){score_in[0]=f32(n);}
 for(var k=0u;k<6u;k++){score_in[1u+8u*j+k]=x[k];}
 for(var k=0u;k<2u;k++){score_in[7u+8u*j+k]=cache[46u+k];}
}`;
 const cacheRead=`
 let j=id.x;let n=count();if(j>=n||atomicLoad(&pr[4])!=0u){return;}
 let off=j*${P}u;let position=atomicLoad(&pr[1])+j;
 var cache:array<f32,50>;for(var k=0u;k<50u;k++){cache[k]=grad[off+k];}
 var x:array<f32,6>;var h:array<f32,14>;var z:array<f32,14>;var dh:array<f32,14>;var dz:array<f32,14>;var y:array<f32,2>;var delta:array<f32,2>;var raw_y:array<f32,2>;var targets:array<f32,2>;
 var ok=true;for(var k=0u;k<6u;k++){x[k]=cache[k];}for(var k=0u;k<14u;k++){h[k]=max(0.,cache[6u+k]);z[k]=max(0.,cache[20u+k]);}
 for(var k=0u;k<2u;k++){y[k]=cache[36u+k];raw_y[k]=cache[34u+k];targets[k]=cache[42u+k];}
 let min_margin=cache[40];let kink_count=cache[41];let score=cache[44];let row=u32(cache[45]);
 `;
 const rVjp=`
${progress}${storage(1,"net","read")}${storage(2,"grad","read_write")}${storage(3,"stats","read_write")}${audit?storage(4,"witness","read_write","u32"):""}
${common}
@compute @workgroup_size(64) fn actor_rb_r_vjp(@builtin(global_invocation_id) id:vec3u){
 ${cacheRead}var loss=0.;
 let mode=atomicLoad(&pr[38]);if(mode==2u){
  for(var k=0u;k<2u;k++){let raw=raw_y[k];${rTerm}}
  loss/=2.;
  ${vjpBody}
 }else if(mode==1u){for(var k=0u;k<${P}u;k++){grad[off+k]=0.;}}
 else{ok=false;}
 if(!ok||!finite(loss)){atomicOr(&pr[4],1u);return;}
 stats[12u*j]=loss;stats[12u*j+2u]=min_margin;stats[12u*j+3u]=kink_count;
 ${audit?`let a=position*168u;witness[a]=row;
 for(var k=0u;k<2u;k++){witness[a+1u+k]=bitcast<u32>(y[k]);witness[a+3u+k]=bitcast<u32>(raw_y[k]);}
 witness[a+5u]=u32(cache[38]);witness[a+6u]=u32(cache[39]);witness[a+7u]=bitcast<u32>(min_margin);witness[a+8u]=u32(kink_count);witness[a+9u]=bitcast<u32>(loss);witness[a+11u]=bitcast<u32>(score);
 for(var k=0u;k<28u;k++){witness[a+14u+k]=bitcast<u32>(cache[6u+k]);}`:""}
}`;
 const bVjp=`
${progress}${storage(1,"net","read")}${storage(2,"grad","read_write")}${storage(3,"stats","read_write")}${storage(4,"score_out","read")}${storage(5,"guard_meta","read")}${audit?storage(6,"witness","read_write","u32"):""}
${common}
@compute @workgroup_size(64) fn actor_rb_b_vjp(@builtin(global_invocation_id) id:vec3u){
 ${cacheRead}
 let q=j*24u;let m=j*100u;let st=guard_meta[m];let s=score_out[q];let valid=score_out[q+1u];let terminal=score_out[q+2u];let fin=score_out[q+3u];
 for(var k=0u;k<24u;k++){ok=ok&&finite(score_out[q+k]);}
 for(var k=0u;k<100u;k++){ok=ok&&finite(guard_meta[m+k]);}
 if(st==4.){
  ok=ok&&score_out[q+23u]==1.&&valid==0.&&terminal==0.&&fin==1.&&s==1.&&score_out[q+21u]==cache[46]&&score_out[q+22u]==cache[47]
   &&guard_meta[m+97u]==0.&&guard_meta[m+98u]==0.&&guard_meta[m+99u]==0.;
  for(var k=0u;k<6u;k++){ok=ok&&score_out[q+4u+k]==x[k];}
  for(var k=10u;k<18u;k++){ok=ok&&score_out[q+k]==0.;}
  if(ok){atomicAdd(&pr[31],1u);atomicOr(&pr[4],128u);}else{atomicOr(&pr[4],1u);}return;
 }
 let origin=st==5.;let endpoint=st==1.;let recovered=st==3.;
 ok=ok&&st>=0.&&st<=5.&&floor(st)==st&&s>=0.&&s<=1.&&(valid==0.||valid==1.)&&(terminal==0.||terminal==1.)&&(fin==0.||fin==1.)
  &&(valid==0.||fin==1.)&&terminal==select(0.,1.,origin||endpoint)&&valid==select(0.,1.,st!=0.)
  &&score_out[q+23u]==0.&&score_out[q+21u]==cache[46]&&score_out[q+22u]==cache[47]
  &&guard_meta[m+97u]==0.&&guard_meta[m+98u]==0.&&guard_meta[m+99u]==0.;
 if(valid==0.||origin||endpoint){for(var k=10u;k<18u;k++){ok=ok&&score_out[q+k]==0.;}}
 if(valid==0.||origin){ok=ok&&s==select(1.,0.,origin);for(var k=0u;k<6u;k++){ok=ok&&score_out[q+4u+k]==x[k];}
  for(var k=1u;k<100u;k++){ok=ok&&guard_meta[m+k]==0.;}}
 else{ok=ok&&guard_meta[m+2u]==s&&guard_meta[m+3u]==cache[46]&&guard_meta[m+4u]==cache[47]&&guard_meta[m+7u]==score_out[q+16u]&&guard_meta[m+8u]==score_out[q+17u];}
 let gap=s-score;let hinge=gap>0.;let loss=max(gap,0.);
 // Physical du to normalized output derivative; Q01 scale is one.
 for(var k=0u;k<2u;k++){delta[k]=select(0.,score_out[q+16u+k]*cache[48u+k]/f32(n),hinge)*(1.-y[k]*y[k]);}
 ${vjpBody}
 if(!ok||!finite(loss)||!finite(gap)){atomicOr(&pr[4],1u);return;}
 let gap_code=select(select(0.,1.,gap==0.),2.,hinge);
 stats[12u*j+1u]=loss;stats[12u*j+4u]=valid;stats[12u*j+5u]=select(0.,1.,origin);stats[12u*j+6u]=select(0.,1.,endpoint);
 stats[12u*j+7u]=gap_code;stats[12u*j+8u]=st;stats[12u*j+9u]=select(0.,1.,abs(gap)<=0.0001);stats[12u*j+10u]=gap;stats[12u*j+11u]=0.;
 ${audit?`let a=position*168u;witness[a+10u]=bitcast<u32>(loss);witness[a+12u]=bitcast<u32>(gap);witness[a+13u]=u32(gap_code);
 for(var k=0u;k<24u;k++){witness[a+42u+k]=bitcast<u32>(score_out[q+k]);}
 for(var k=0u;k<100u;k++){witness[a+66u+k]=bitcast<u32>(guard_meta[m+k]);}
 witness[a+166u]=0u;witness[a+167u]=0u;`:""}
}`;
 const reduce=`
${progress}${storage(1,"row_r","read")}${storage(2,"row_b","read")}${storage(3,"summed","read_write")}${common}
@compute @workgroup_size(64) fn actor_rb_reduce(@builtin(global_invocation_id) id:vec3u){
 let i=id.x;if(i>=${P}u||atomicLoad(&pr[4])!=0u){return;}let n=count();if(n==0u){atomicOr(&pr[4],2u);return;}
 var gr=0.;var gb=0.;for(var j=0u;j<n;j++){gr+=row_r[j*${P}u+i];gb+=row_b[j*${P}u+i];}
 let g=gr+gb;if(!finite(gr)||!finite(gb)||!finite(g)){atomicOr(&pr[4],2u);return;}
 summed[i]=g;summed[${P}u+i]=gr;summed[${2*P}u+i]=gb;if(g!=0.){atomicOr(&pr[12],1u);}
}`;
 const scanRows=`
 var ctr:array<u32,10>;var rl=0.;var bl=0.;var mm=1e30;var nk=0u;var row_ok=true;
 for(var i=0u;i<n;i++){let a=12u*i;let r=stats[a];let b=stats[a+1u];let margin=stats[a+2u];let k=stats[a+3u];let v=stats[a+4u];let origin=stats[a+5u];let endpoint=stats[a+6u];
  let code=stats[a+7u];let st=stats[a+8u];let near=stats[a+9u];let gap=stats[a+10u];let reserved=stats[a+11u];
  row_ok=row_ok&&finite(r)&&r>=0.&&r<=4.&&finite(b)&&b>=0.&&b<=1.&&finite(margin)&&margin>=0.&&finite(k)&&k>=0.&&k<=28.&&floor(k)==k
   &&(v==0.||v==1.)&&(origin==0.||origin==1.)&&(endpoint==0.||endpoint==1.)&&origin+endpoint<=v&&(near==0.||near==1.)&&finite(gap)&&abs(gap)<=1.&&reserved==0.
   &&code==select(select(0.,1.,gap==0.),2.,gap>0.)&&b==max(gap,0.)&&near==select(0.,1.,abs(gap)<=0.0001)&&st!=4.;
  rl+=r;bl+=b;mm=min(mm,margin);nk+=u32(k);
  ctr[0]+=u32(v);ctr[1]+=1u-u32(v);ctr[2]+=u32(origin);ctr[3]+=u32(endpoint);ctr[4]+=select(0u,1u,code==2.);ctr[5]+=select(0u,1u,code==1.);ctr[6]+=select(0u,1u,code==0.);ctr[7]+=select(0u,1u,st==3.);ctr[9]+=u32(near);
 }`;
 const decide=`
${progress}${storage(1,"summed","read")}${storage(2,"stats","read")}${common}
@compute @workgroup_size(1) fn actor_rb_decide(){
 if(atomicLoad(&pr[4])!=0u){return;}let n=count();let flag=atomicLoad(&pr[12]);let batches=atomicLoad(&pr[5]);let accepted=atomicLoad(&pr[6]);let mode=atomicLoad(&pr[38]);
 var ok=n>0u&&flag<=1u&&atomicLoad(&pr[1])==batches*64u&&accepted+atomicLoad(&pr[7])==batches&&atomicLoad(&pr[2])==atomicLoad(&pr[3])+accepted&&(mode==1u||mode==2u)&&atomicLoad(&pr[39])==0u;
 ${scanRows}
 var norm2=0.;var rn2=0.;var bn2=0.;var actual_nonzero=false;
 for(var i=0u;i<${P}u;i++){let g=summed[i];let gr=summed[${P}u+i];let gb=summed[${2*P}u+i];
  ok=ok&&finite(g)&&finite(gr)&&finite(gb)&&bitcast<u32>(g)==bitcast<u32>(gr+gb)&&(mode!=1u||bitcast<u32>(gr)==0u);actual_nonzero=actual_nonzero||g!=0.;norm2+=g*g;rn2+=gr*gr;bn2+=gb*gb;
 }
 rl/=f32(n);bl/=f32(n);let loss=rl+bl;let norm=sqrt(norm2);let rn=sqrt(rn2);let bn=sqrt(bn2);let frac=f32(n)/f32(atomicLoad(&pr[0]));
 ok=ok&&row_ok&&flag==select(0u,1u,actual_nonzero)&&finite(loss)&&finite(norm)&&finite(rn)&&finite(bn)&&(mode!=1u||(rl==0.&&rn==0.));
 let v=array<f32,6>(loss,norm,rl,rn,bl,bn);let eidx=array<u32,6>(8u,9u,15u,16u,17u,18u);let lidx=array<u32,6>(13u,14u,19u,20u,21u,22u);
 for(var k=0u;k<6u;k++){let e=bitcast<f32>(atomicLoad(&pr[eidx[k]]))+v[k]*frac;if(!finite(e)){ok=false;}}
 if(!ok){atomicOr(&pr[4],4u);return;}
 for(var k=0u;k<6u;k++){let e=bitcast<f32>(atomicLoad(&pr[eidx[k]]))+v[k]*frac;atomicStore(&pr[eidx[k]],bitcast<u32>(e));atomicStore(&pr[lidx[k]],bitcast<u32>(v[k]));}
 atomicStore(&pr[10],bitcast<u32>(min(mm,bitcast<f32>(atomicLoad(&pr[10])))));atomicAdd(&pr[11],nk);
 for(var k=0u;k<10u;k++){atomicAdd(&pr[23u+k],ctr[k]);}
 atomicStore(&pr[33],ctr[0]);atomicStore(&pr[34],ctr[1]);atomicStore(&pr[35],ctr[4]);atomicStore(&pr[36],ctr[5]);atomicStore(&pr[37],ctr[6]);
 if(flag==1u){atomicAdd(&pr[2],1u);}
}`;
 const pack=`
${progress}${storage(1,"net","read")}${storage(2,"summed","read")}${storage(3,"packed_out","read_write","u32")}
@compute @workgroup_size(64) fn actor_rb_pack(@builtin(global_invocation_id) id:vec3u){
 let i=id.x;if(i<${3*P}u){packed_out[i]=bitcast<u32>(net[i]);}
 else if(i<${6*P}u){packed_out[i]=bitcast<u32>(summed[i-${3*P}u]);}
 else if(i<${PACK}u){packed_out[i]=atomicLoad(&pr[i-${6*P}u]);}
}`;
 const pre=`
${progress}${storage(1,"net","read")}${storage(2,"witness","read_write","u32")}${common}
@compute @workgroup_size(64) fn actor_rb_audit_pre(@builtin(global_invocation_id) id:vec3u){
 let i=id.x;if(atomicLoad(&pr[4])!=0u){return;}let a=audit_cell();if(i<${3*P}u){witness[a+24u+i]=bitcast<u32>(net[i]);}
 if(i==0u){witness[a]=atomicLoad(&pr[2]);}
}`;
 const post=`
${progress}${storage(1,"net","read")}${storage(2,"summed","read")}${storage(3,"stats","read")}${storage(4,"witness","read_write","u32")}${common}
@compute @workgroup_size(64) fn actor_rb_audit_post(@builtin(global_invocation_id) id:vec3u){
 let i=id.x;if(atomicLoad(&pr[4])!=0u){return;}let a=audit_cell();
 if(i<${3*P}u){witness[a+24u+${3*P}u+i]=bitcast<u32>(net[i]);witness[a+24u+${6*P}u+i]=bitcast<u32>(summed[i]);}
 if(i==0u){let n=count();${scanRows}if(!row_ok){atomicOr(&pr[4],4u);return;}
  witness[a+1u]=atomicLoad(&pr[2]);witness[a+2u]=n;witness[a+3u]=atomicLoad(&pr[1]);witness[a+4u]=atomicLoad(&pr[12]);witness[a+5u]=atomicLoad(&pr[13]);witness[a+6u]=atomicLoad(&pr[14]);witness[a+7u]=atomicLoad(&pr[4]);
  witness[a+8u]=atomicLoad(&pr[19]);witness[a+9u]=atomicLoad(&pr[21]);witness[a+10u]=atomicLoad(&pr[20]);witness[a+11u]=atomicLoad(&pr[22]);
  for(var k=0u;k<7u;k++){witness[a+12u+k]=ctr[k];}witness[a+19u]=ctr[8];witness[a+20u]=ctr[7];witness[a+21u]=bitcast<u32>(mm);witness[a+22u]=nk;witness[a+23u]=ctr[9];
 }
}`;
 return {actor_rb_forward:forward,actor_rb_r_vjp:rVjp,actor_rb_b_vjp:bVjp,actor_rb_reduce:reduce,actor_rb_decide:decide,actor_adam:old.actor_adam,actor_advance:old.actor_advance,actor_rb_pack:pack,...(audit?{actor_rb_audit_pre:pre,actor_rb_audit_post:post}:{})};
}

export type RBInputs=Readonly<{rows:number;params:Float32Array;moments:Float32Array;variances:Float32Array;clock:number;criticHash:string;teacherHash:string}>;
// Separate the already-admitted software initialization envelope from each
// epoch's runtime deadline; do not grant more runtime because compilation is slow.
type RBOptions=Readonly<{maxBytes:number;audit:boolean;signal?:AbortSignal;timeoutMs?:number;initTimeoutMs?:number;softwareDiagnostic?:boolean}>;
export type ActorRBCheckpoint={epoch:number;clock:number;batches:number;updates:number;skipped:number;value:number;weighted:number;gradientNorm:number;minMargin:number;nearKinks:number;
 params:Float32Array;moments:Float32Array;variances:Float32Array;lastGradient:Float32Array;rGradient:Float32Array;bGradient:Float32Array;
 criticHash:string;teacherHash:string;bytes:Uint8Array;audit?:Uint32Array};
const good=(v:unknown,n:number):v is Float32Array=>v instanceof Float32Array&&v.length===n&&v.every(Number.isFinite);
const positiveZero=(a:Uint32Array)=>a.every(v=>v===0);
const floatBits=(x:number)=>new Uint32Array(Float32Array.of(x).buffer)[0];
const metric=(x:number)=>Number.isFinite(x)&&x>=0;
const closeMetric=(a:number,b:number)=>Math.abs(a-b)<=1e-5+1e-4*Math.max(Math.abs(a),Math.abs(b));

/** Trust only exact complete native epoch packets. F1 independently validates
 * the same bytes; F9 compares raw audited math independently. */
export function validateRBPack(u:Uint32Array,rows:number,mode:RBMode,clock:number,prior:Uint32Array){
 const reject=(v:unknown)=>ensure(v,"invalid_readback");reject(u.length===PACK);
 const f=new Float32Array(u.buffer,u.byteOffset,u.length),o=6*P,tail=rows%64;
 if(u[o+4]===128&&u[o+31]>0&&u[o+31]<=rows)throw new RVSPUncertain();
 reject(u[o]===rows&&u[o+1]===rows&&u[o+3]===clock&&u[o+4]===0&&u[o+5]===24&&u[o+6]+u[o+7]===24&&u[o+2]===clock+u[o+6]&&u[o+2]<=48
  &&u[o+11]<=28*rows&&u[o+12]===0&&u[o+31]===0&&u[o+38]===tag(mode)&&u[o+39]===0
  &&f.subarray(0,o).every(Number.isFinite)&&f.subarray(2*P,3*P).every(v=>v>=0)&&[8,9,10,13,14,15,16,17,18,19,20,21,22].every(i=>metric(f[o+i])));
 reject(u[o+23]+u[o+24]===rows&&u[o+25]+u[o+26]<=u[o+23]&&u[o+30]<=u[o+23]-u[o+25]-u[o+26]
  &&u[o+27]+u[o+28]+u[o+29]===rows&&u[o+29]<=u[o+23]&&u[o+27]<=rows-u[o+25]&&u[o+28]<=u[o+32]&&u[o+32]<=rows
  &&u[o+33]+u[o+34]===tail&&u[o+35]+u[o+36]+u[o+37]===tail&&u[o+37]<=u[o+33]
  &&[33,34,35,36,37].every((k,i)=>u[o+k]<=u[o+[23,24,27,28,29][i]]));
 reject(u[o+13]===floatBits(Math.fround(f[o+19]+f[o+21]))&&closeMetric(f[o+8],f[o+15]+f[o+17]));
 for(let i=0;i<P;i++)reject(u[3*P+i]===floatBits(Math.fround(f[4*P+i]+f[5*P+i])));
 if(mode==="B")reject(positiveZero(u.subarray(4*P,5*P))&&[15,16,19,20].every(i=>u[o+i]===0));
 if(u[o+6]===0)reject(u.subarray(0,3*P).every((v,i)=>v===prior[i])&&f.subarray(3*P,4*P).every(v=>v===0));
 const norm=(a:Float32Array)=>Math.sqrt(a.reduce((s,v)=>s+v*v,0));
 for(const [i,k] of [[3,14],[4,20],[5,22]]){const n=norm(f.subarray(i*P,(i+1)*P));reject((n===0)===(f[o+k]===0)&&closeMetric(n,f[o+k]));}
 return {u,f,o};
}

export class ResidentActorRB {
 readonly reservation:ReturnType<typeof actorRBReservation>;readonly rows:number;readonly mode:RBMode;readonly criticHash:string;readonly teacherHash:string;
 readonly counters={allocatedBytes:0,buffersCreated:0,buffersDestroyed:0,pipelineCreates:0,writes:0,uploadBytes:0,submits:0,dispatches:0,copies:0,copyBytes:0,maps:0,checkpointReads:0,checkpointBytes:0,auditReads:0,auditBytes:0,batches:0,updates:0,skipped:0,epochs:0,teacherUploads:0};
 private readonly device:Device;private readonly audit:boolean;private readonly signal?:AbortSignal;private readonly timeoutMs:number;private readonly initTimeoutMs:number;
 private readonly buffers=new Map<string,Buffer>();private readonly ops=new Map<string,Work>();private readonly source:ReturnType<typeof claimNativeRBTeacher>;
 private score?:Awaited<ReturnType<typeof createActorVIScore>>;private initialized=false;private closed=false;private lost=false;private busy=false;private stopPending?:(reason:Reason)=>void;
 private clock=0;private epoch=0;private lastState:Uint32Array;private readonly abort=()=>this.close();
 readonly teacherTransferred=true;
 static fromResidentTeacher(seed:number,mode:RBMode,device:Device,input:RBInputs,opt:RBOptions,ticket:NativeRBTeacherTransfer){
  return new ResidentActorRB(seed,mode,device,input,opt,ticket);
 }
 private constructor(seed:number,mode:RBMode,device:Device,input:RBInputs,opt:RBOptions,ticket:NativeRBTeacherTransfer){
  ensure((mode==="B"||mode==="RB")&&[0,9].includes(seed)&&input!==null&&typeof input==="object"&&opt!==null&&typeof opt==="object"&&typeof opt.audit==="boolean");
  this.device=device;this.signal=opt.signal;this.timeoutMs=opt.timeoutMs??30000;this.initTimeoutMs=opt.initTimeoutMs??30000;this.audit=opt.audit;this.mode=mode;
  this.reservation=actorRBReservation(seed,this.audit);this.rows=this.reservation.rows;
  ensure(!this.signal?.aborted,"cancelled");ensure(Number.isFinite(this.timeoutMs)&&this.timeoutMs>0&&this.timeoutMs<=30000
   &&Number.isFinite(this.initTimeoutMs)&&this.initTimeoutMs>0&&this.initTimeoutMs<=(opt.softwareDiagnostic===true?75000:30000),"timeout");
  const l=device.limits;ensure(Number.isSafeInteger(opt.maxBytes)&&opt.maxBytes<=CAP&&opt.maxBytes>=this.reservation.totalBytes
   &&[l.maxBufferSize,l.maxStorageBufferBindingSize,l.maxStorageBuffersPerShaderStage,l.maxComputeInvocationsPerWorkgroup,l.maxComputeWorkgroupSizeX,l.maxComputeWorkgroupsPerDimension].every(Number.isSafeInteger)
   &&this.reservation.buffers.every(b=>b.size<=Math.min(l.maxBufferSize,l.maxStorageBufferBindingSize))&&l.maxStorageBuffersPerShaderStage>=8
   &&l.maxComputeInvocationsPerWorkgroup>=64&&l.maxComputeWorkgroupSizeX>=64&&l.maxComputeWorkgroupsPerDimension>=Math.ceil(PACK/64),"resource_limit");
  ensure(input.rows===this.rows&&input.clock===0&&digest(input.criticHash)&&digest(input.teacherHash)&&good(input.params,P)&&good(input.moments,P)&&good(input.variances,P)&&input.variances.every(v=>v>=0));
  this.criticHash=input.criticHash;this.teacherHash=input.teacherHash;
  const network=new Float32Array(3*P);network.set(input.params);network.set(input.moments,P);network.set(input.variances,2*P);this.lastState=new Uint32Array(network.buffer.slice(0));
  this.source=claimNativeRBTeacher(ticket,device,seed,this.criticHash,this.teacherHash);
  this.buffers.set("teacher",this.source.buffer);
  try{
   ensure(this.source.graphNodes===90&&good(this.source.scores,this.rows)&&this.source.scores.every(v=>v>=0&&v<=1));
   for(const spec of this.reservation.buffers){
    if(spec.name==="teacher")continue;
    this.buffers.set(spec.name,device.createBuffer({size:spec.size,usage:spec.usage}));this.counters.buffersCreated++;this.counters.allocatedBytes+=spec.size;
   }
   this.write("network",network);
  }catch(e){this.close();throw e instanceof RVIError?e:new RVIError("compute_failed");}
  const gone=()=>{this.lost=true;this.close();};void device.lost.then(gone,gone);this.signal?.addEventListener("abort",this.abort,{once:true});
 }
 get isClosed(){return this.closed;}
 private check(){if(this.lost)throw new RVIError("device_lost");if(this.signal?.aborted)throw new RVIError("cancelled");ensure(!this.closed,"closed");this.source.check();}
 private buffer(n:string){const b=this.buffers.get(n);ensure(b);return b;}
 private write(n:string,data:Float32Array|Uint32Array){this.device.queue.writeBuffer(this.buffer(n),0,data);this.counters.writes++;this.counters.uploadBytes+=data.byteLength;}
 private pass(e:Encoder,n:string,x:number){const op=this.ops.get(n);ensure(op);const p=e.beginComputePass();p.setPipeline(op.pipeline);p.setBindGroup(0,op.bind);p.dispatchWorkgroups(x,1);p.end();this.counters.dispatches++;}
 private copy(e:Encoder,from:string,to:string,n:number){e.copyBufferToBuffer(this.buffer(from),0,this.buffer(to),0,n);this.counters.copies++;this.counters.copyBytes+=n;}
 private submit(e:Encoder){this.device.queue.submit([e.finish()]);this.counters.submits++;}
 private async bounded<T>(timeoutMs:number,work:(wait:<V>(p:Promise<V>)=>Promise<V>,check:()=>void)=>Promise<T>):Promise<T>{
  this.check();ensure(!this.busy);this.busy=true;
  let stop!:(reason:Reason)=>void;const interrupted=new Promise<never>((_,reject)=>{stop=reason=>reject(new RVIError(reason));});void interrupted.catch(()=>{});
  this.stopPending=stop;const cancel=()=>stop("cancelled");this.signal?.addEventListener("abort",cancel,{once:true});const deadline=performance.now()+timeoutMs,timer=setTimeout(()=>stop("timeout"),timeoutMs);
  const check=()=>{this.check();ensure(performance.now()<deadline,"timeout");},wait=<V>(p:Promise<V>)=>Promise.race([p,interrupted]);
  try{check();return await work(wait,check);}
  catch(e){this.stopPending=undefined;this.close();throw e instanceof RVIError||e instanceof RVSPUncertain?e:new RVIError("compute_failed");}
  finally{this.stopPending=undefined;clearTimeout(timer);this.signal?.removeEventListener("abort",cancel);this.busy=false;}
 }
 async init(){
  this.check();ensure(!this.initialized);await this.bounded(this.initTimeoutMs,async(wait,check)=>{
   const shaders:Record<string,string>=prepareActorRBShaders(this.audit,90);
   const specs:[string,string[],string[]][]=[
    ["actor_rb_forward",["progress","teacher","permutation","network","rowGR","rowGB","scoreInput","model"],["w","r","r","r","w","w","w","r"]],
    ["actor_rb_r_vjp",["progress","network","rowGR","rowStats",...(this.audit?["audit"]:[])],["w","r","w","w",...(this.audit?["w"]:[])]],
    ["actor_rb_b_vjp",["progress","network","rowGB","rowStats","scoreOut","guardMeta",...(this.audit?["audit"]:[])],["w","r","w","w","r","r",...(this.audit?["w"]:[])]],
    ["actor_rb_reduce",["progress","rowGR","rowGB","reduced"],["w","r","r","w"]],
    ["actor_rb_decide",["progress","reduced","rowStats"],["w","r","r"]],
    ["actor_adam",["network","reduced","corrections","progress"],["w","r","r","w"]],
    ["actor_advance",["progress"],["w"]],["actor_rb_pack",["progress","network","reduced","pack"],["w","r","r","w"]]
   ];
   if(this.audit)specs.push(["actor_rb_audit_pre",["progress","network","audit"],["w","r","w"]],["actor_rb_audit_post",["progress","network","reduced","rowStats","audit"],["w","r","r","r","w"]]);
   for(const [entry,names,access] of specs){
    check();const module=this.device.createShaderModule({code:shaders[entry]});
    const info=await wait(module.getCompilationInfo());check();ensure(!info.messages.some(m=>m.type==="error"),"compute_failed");
    const layout=this.device.createBindGroupLayout({entries:access.map((a,binding)=>({binding,visibility:4,buffer:{type:a==="r"?"read-only-storage":"storage"}}))});
    const pipelineLayout=this.device.createPipelineLayout({bindGroupLayouts:[layout]});
    const bind=this.device.createBindGroup({layout,entries:names.map((name,binding)=>({binding,resource:{buffer:name==="model"?this.source.model:this.buffer(name)}}))});
    const pipeline=await wait(this.device.createComputePipelineAsync({layout:pipelineLayout,compute:{module,entryPoint:entry}}));check();this.ops.set(entry,{pipeline,bind});this.counters.pipelineCreates++;
   }
   const score=await wait(createActorVIScore(this.device,{graphNodes:90,vjp:this.source.vjp,model:this.source.model,physics:this.source.physics,input:this.buffer("scoreInput"),output:this.buffer("scoreOut"),guard:this.buffer("guardMeta")},{signal:this.signal,timeoutMs:this.initTimeoutMs,check:()=>this.check()}));
   this.score=score;check();this.counters.pipelineCreates+=score.counters.pipelineCreates;this.initialized=true;
  });
 }
 private async map(wait:<T>(p:Promise<T>)=>Promise<T>,check:()=>void,name:string,n:number):Promise<ArrayBuffer>{
  const b=this.buffer(name);let mapped=false;
  try{
   const pending=b.mapAsync(1,0,n);
   try{await wait(pending);}catch(e){if(e instanceof RVIError)throw e;
    try{await wait(this.device.lost);}catch(error){if(error instanceof RVIError&&error.reason!=="timeout")throw error;throw new RVIError("compute_failed");}throw new RVIError("device_lost");}
   mapped=true;check();const r=b.getMappedRange(0,n);ensure(r.byteLength===n,"invalid_readback");const result=r.slice(0);b.unmap();mapped=false;check();this.counters.maps++;return result;
  }finally{if(mapped)try{b.unmap();}catch{/* device unavailable */}}
 }
 private validateAudit(a:Uint32Array,u:Uint32Array,order:Uint32Array){
  const f=new Float32Array(a.buffer,a.byteOffset,a.length),reject=(v:unknown)=>ensure(v,"invalid_readback");reject(a.length===this.reservation.auditWords);
  let previous=this.lastState,clock=this.clock;const sums=new Uint32Array(10);let min=Infinity,near=0;
  for(let b=0;b<24;b++){
   const pos=this.rows*ROW+b*BAT,off=pos+24,n=Math.min(B,this.rows-b*B),pre=a.subarray(off,off+3*P),post=a.subarray(off+3*P,off+6*P),g=f.subarray(off+6*P,off+7*P),nonzero=Number(g.some(v=>v!==0));
   reject(a[pos]===clock&&a[pos+1]===clock+nonzero&&a[pos+2]===n&&a[pos+3]===b*B&&a[pos+4]===nonzero&&a[pos+7]===0&&pre.every((v,i)=>v===previous[i])
    &&f.subarray(off+3*P,off+9*P).every(Number.isFinite)&&f.subarray(off+5*P,off+6*P).every(v=>v>=0)&&[5,6,8,9,10,11,21].every(k=>metric(f[pos+k])));
   if(nonzero===0)reject(post.every((v,i)=>v===pre[i]));
   const rowCounts=new Uint32Array(10);let bm=Infinity,bk=0;
   for(let j=0;j<n;j++){
    const r=(b*B+j)*ROW,ix=order[b*B+j];const y=f.subarray(r+1,r+3),score=f[r+11],q=f[r+42],valid=f[r+43],st=f[r+66],gap=f[r+12];
    reject(a[r]===ix&&score===this.source.scores[ix]&&y.every(v=>Number.isFinite(v)&&Math.abs(v)<=1)&&f.subarray(r+3,r+5).every(Number.isFinite)&&f.subarray(r+14,r+166).every(Number.isFinite)
     &&a[r+166]===0&&a[r+167]===0&&[0,1,2,3,5].includes(st)&&[0,1].includes(valid)&&f[r+65]===0&&q>=0&&q<=1&&gap===Math.fround(q-score)&&a[r+13]===(gap>0?2:gap===0?1:0)&&f[r+10]===Math.max(gap,0)&&metric(f[r+9]));
    if(this.mode==="B")reject(a[r+9]===0);
    let hm=0,zm=0,rm=Infinity,rk=0;for(let k=0;k<14;k++){
     const h=f[r+14+k],z=f[r+28+k];if(h>0)hm|=1<<k;if(z>0)zm|=1<<k;rm=Math.min(rm,Math.abs(h),Math.abs(z));rk+=Number(Math.abs(h)<=Math.fround(1e-4))+Number(Math.abs(z)<=Math.fround(1e-4));
    }
    reject(a[r+5]===hm&&a[r+6]===zm&&f[r+7]===rm&&a[r+8]===rk);bm=Math.min(bm,rm);bk+=rk;
    rowCounts[0]+=valid;rowCounts[1]+=1-valid;rowCounts[2]+=Number(st===5);rowCounts[3]+=Number(st===1);rowCounts[4]+=Number(gap>0);rowCounts[5]+=Number(gap===0);rowCounts[6]+=Number(gap<0);rowCounts[7]+=Number(st===3);rowCounts[9]+=Number(Math.abs(gap)<=Math.fround(1e-4));
   }
   reject([0,1,2,3,4,5,6,8,7].every((ix,k)=>a[pos+12+k]===rowCounts[ix])&&a[pos+21]===floatBits(bm)&&a[pos+22]===bk&&a[pos+23]===rowCounts[9]);
   min=Math.min(min,bm);near+=bk;rowCounts.forEach((v,i)=>sums[i]+=v);
   for(let i=0;i<P;i++)reject(a[off+6*P+i]===floatBits(Math.fround(f[off+7*P+i]+f[off+8*P+i])));
   if(this.mode==="B")reject(positiveZero(a.subarray(off+7*P,off+8*P)));
   clock+=nonzero;previous=post;
  }
  const o=6*P;reject(clock===u[o+2]&&previous.every((v,i)=>v===u[i])&&a.subarray(a.length-3*P).every((v,i)=>v===u[3*P+i])&&sums.every((v,i)=>v===u[o+23+i])&&floatBits(min)===u[o+10]&&near===u[o+11]);
 }
 async trainEpoch(order:Uint32Array):Promise<ActorRBCheckpoint>{
  this.check();ensure(this.initialized&&!this.busy&&this.score&&order instanceof Uint32Array&&order.length===this.rows&&order.every(v=>v<this.rows)&&new Set(order).size===this.rows);
  ensure(this.clock+24<=48&&this.epoch<EPOCHS);const permutation=order.slice();
  return this.bounded(this.timeoutMs,async(wait,check)=>{
   const p=new Uint32Array(W),f=new Float32Array(p.buffer);p[0]=this.rows;p[2]=p[3]=this.clock;f[10]=1e30;p[38]=tag(this.mode);
   const corrections=new Float32Array(48);for(let i=0;i<24;i++){const t=this.clock+i+1;corrections[2*i]=1-.9**t;corrections[2*i+1]=1-.999**t;}
   check();this.write("permutation",permutation);this.write("progress",p);this.write("corrections",corrections);
   const e=this.device.createCommandEncoder();for(let b=0;b<24;b++){
    check();if(this.audit)this.pass(e,"actor_rb_audit_pre",Math.ceil(3*P/64));
    this.pass(e,"actor_rb_forward",1);this.score!.encode(e,Math.min(B,this.rows-b*B));this.counters.dispatches++;
    this.pass(e,"actor_rb_r_vjp",1);this.pass(e,"actor_rb_b_vjp",1);this.pass(e,"actor_rb_reduce",Math.ceil(P/64));this.pass(e,"actor_rb_decide",1);this.pass(e,"actor_adam",Math.ceil(P/64));
    if(this.audit)this.pass(e,"actor_rb_audit_post",Math.ceil(3*P/64));this.pass(e,"actor_advance",1);
   }
   this.pass(e,"actor_rb_pack",Math.ceil(PACK/64));this.copy(e,"pack","packMap",4*PACK);this.submit(e);
   const bytes=await this.map(wait,check,"packMap",4*PACK),{u,f:v,o}=validateRBPack(new Uint32Array(bytes),this.rows,this.mode,this.clock,this.lastState);
   let audit:Uint32Array|undefined;if(this.audit){
    check();const n=4*this.reservation.auditWords,ae=this.device.createCommandEncoder();this.copy(ae,"audit","auditMap",n);this.submit(ae);
    audit=new Uint32Array(await this.map(wait,check,"auditMap",n));this.validateAudit(audit,u,permutation);this.counters.auditReads++;this.counters.auditBytes+=n;
   }
   check();this.clock=u[o+2];this.epoch++;this.lastState=u.slice(0,3*P);this.counters.checkpointReads++;this.counters.checkpointBytes+=bytes.byteLength;
   this.counters.batches+=24;this.counters.updates+=u[o+6];this.counters.skipped+=u[o+7];this.counters.epochs++;
   return {epoch:this.epoch,clock:this.clock,batches:24,updates:u[o+6],skipped:u[o+7],value:v[o+8],weighted:v[o+8],gradientNorm:v[o+9],minMargin:v[o+10],nearKinks:u[o+11],
    params:v.slice(0,P),moments:v.slice(P,2*P),variances:v.slice(2*P,3*P),lastGradient:v.slice(3*P,4*P),rGradient:v.slice(4*P,5*P),bGradient:v.slice(5*P,6*P),
    criticHash:this.criticHash,teacherHash:this.teacherHash,bytes:new Uint8Array(bytes),...(audit?{audit}:{})};
  });
 }
 close(){if(this.closed)return;this.closed=true;this.stopPending?.(this.lost?"device_lost":this.signal?.aborted?"cancelled":"closed");this.signal?.removeEventListener("abort",this.abort);this.score?.close();this.score=undefined;
  for(const b of this.buffers.values())try{b.destroy();this.counters.buffersDestroyed++;}catch{/* device loss */}this.buffers.clear();this.ops.clear();
 }
}
