import {prepare,Resident,STRIDE} from './resident.mjs';
const F=Math.fround;
const assert=(ok,msg)=>{if(!ok)throw Error(msg);};
const maxAbs=(a,b)=>Math.max(...a.map((v,i)=>Math.abs(v-b[i])));
const norm=a=>Math.hypot(...a);
const near=(a,b,t)=>maxAbs(a,b)<=t;
const decode=(raw,i)=>{const r=Array.from(raw.subarray(i*STRIDE,(i+1)*STRIDE));return {value:r[0],valid:r[1]===1,terminal:r[2]===1,finite:r[3]===1,y:r.slice(4,10),dx:r.slice(10,16),du:r.slice(16,18),dm:r[18],tm:r[19],kink:r[20],u:r.slice(21,23),failure:r[23]===1,flagBits:r.slice(1,4).concat(r[23])};};
const percentile=(x,p)=>x.length?x.slice().sort((a,b)=>a-b)[Math.min(x.length-1,Math.ceil(p*x.length)-1)]:0;
function compareFixture(fixture,output){
 const f=fixture.reference32,d=fixture.reference64;let maxScore=0,maxEndpoint=0,maxGradient=0,validCandidates=0,excluded=0;const rel=[],regret=[],rows=new Map();
 for(let i=0;i<d.length;i++){const r=decode(output,i);assert(r.flagBits.every(x=>x===0||x===1)&&!r.failure&&r.u.every((x,j)=>x===F(fixture.descriptor.commands[i][j])),'flags/command');assert(r.valid===f.valid[i]&&r.valid===d[i].valid,'valid mask');assert(r.terminal===f.terminal[i]&&r.terminal===d[i].terminal,'terminal mask');
  if(r.valid){validCandidates++;assert(r.finite&&[r.value,...r.y,...r.dx,...r.du].every(Number.isFinite),'valid finite');maxScore=Math.max(maxScore,Math.abs(r.value-f.value[i]),Math.abs(r.value-d[i].value));maxEndpoint=Math.max(maxEndpoint,maxAbs(r.y,f.y[i]),maxAbs(r.y,d[i].y));
  if(Math.min(f.dm[i],f.tm[i],f.kink[i])>1e-4){const g=[...r.dx,...r.du],g32=[...f.dx[i],...f.du[i]],g64=[...d[i].dx,...d[i].du];maxGradient=Math.max(maxGradient,maxAbs(g,g32),maxAbs(g,g64));rel.push(norm(g.map((x,j)=>x-g64[j]))/Math.max(1e-3,norm(g64)));}else excluded++;
  const row=fixture.descriptor.row_ids[i];const prev=rows.get(row);if(!prev)rows.set(row,{gpu:i,exact:i});else{if(r.value<decode(output,prev.gpu).value)prev.gpu=i;if(d[i].value<d[prev.exact].value)prev.exact=i;}}
  else{assert(r.value===1&&r.dx.every(x=>x===0)&&r.du.every(x=>x===0),'invalid payload');}
 }
 for(const r of rows.values())regret.push(Math.max(0,d[r.gpu].value-d[r.exact].value));
 assert(maxScore<=1e-4&&maxEndpoint<=1e-4&&maxGradient<=1e-4&&percentile(rel,.95)<=1e-4,'fixture tolerance');
 assert(Math.max(0,...regret)<=1e-4&&percentile(regret,.95)<=1e-5,'regret');
 return {rows:d.length,validCandidates,validOrigins:rows.size,gradientExcluded:excluded,regretScope:'stage_local_no_incumbent',maxScore,maxEndpoint,maxGradient,rel95:percentile(rel,.95),regretMax:Math.max(0,...regret),regret95:percentile(regret,.95)};
}
const clamp=(x,l,h)=>Math.max(l,Math.min(h,x));
const same=(a,b)=>a.every((v,i)=>v===b[i]);
function candidateList(nom,lo,hi){let a=[nom.map(F)];for(let j=0;j<2;j++)for(const edge of [lo[j],hi[j]]){const u=nom.map(F);u[j]=F(edge);if(!a.some(v=>same(v,u)))a.push(u);}return a;}
function descendants(u,du,lo,hi,seen){
 const half=hi.map((v,i)=>F(F(v/2)-F(lo[i]/2))),mid=hi.map((v,i)=>F(F(v/2)+F(lo[i]/2)));
 const base=u.map((v,i)=>clamp(F(F(v-mid[i])/half[i]),-1,1));const direction=du.map((v,i)=>F(-v*half[i]));const den=Math.max(...direction.map(Math.abs));const out=[];
 if(Number.isFinite(den)&&den>0)for(const step of [.25,.5,1]){const action=base.map((v,i)=>F(clamp(F(mid[i]+F(clamp(F(v+F(F(step*direction[i])/den)),-1,1)*half[i])),lo[i],hi[i])));if(!seen.some(v=>same(v,action))&&!out.some(v=>same(v,action)))out.push(action);}
 return out;
}
async function compareGreedy(resident,fixture,signal){
 const m=fixture.descriptor.model,unique=new Map();fixture.descriptor.row_ids.forEach((id,i)=>{if(!unique.has(id))unique.set(id,fixture.descriptor.states[i]);});const origins=[...unique.values()],lo=m.action_lower,hi=m.action_upper,nom=[0,0];
 const before={...resident.counters},actual=await resident.run(origins,'greedy',signal),after={...resident.counters};
 const initial=candidateList(nom,lo,hi),rows=origins.flatMap(x=>initial.map(u=>[...x,...u]));
 const all=await resident.run(rows,'all_vjp',signal);let best=origins.map((x,i)=>{let pick=null;let tied=false;for(let j=0;j<initial.length;j++){const q=decode(all,i*initial.length+j);if(q.valid){if(!pick||q.value<pick.value){pick=q;tied=false;}else if(q.value===pick.value){tied=true;}}}return {pick,tied,initialTie:tied};});
 const validOrigins=best.filter(r=>r.pick).length;
 const desc=[],id=[];best.forEach((entry,i)=>{const r=entry.pick;if(r)for(const u of descendants(r.u,r.du,lo,hi,initial)){desc.push([...origins[i],...u]);id.push(i);}});
 if(desc.length){const d=await resident.run(desc,'all_vjp',signal);id.forEach((i,j)=>{const r=decode(d,j),entry=best[i];if(r.valid){if(r.value<entry.pick.value){entry.pick=r;entry.tied=false;}else if(r.value===entry.pick.value){entry.tied=true;}}});}
 const initialScored=after.greedyInitialScored-before.greedyInitialScored,descentScored=after.greedyDescentScored-before.greedyDescentScored,initialVjpAttempts=after.greedyInitialVjps-before.greedyInitialVjps,finalVjpAttempts=after.greedyFinalVjps-before.greedyFinalVjps;
 assert(initialScored===rows.length&&descentScored===desc.length&&initialVjpAttempts===validOrigins&&finalVjpAttempts===validOrigins,'greedy telemetry');
 let actionErr=0,scoreErr=0,gradientErr=0,tieOrigins=0,initialTieOrigins=best.filter(r=>r.initialTie).length;best.forEach((entry,i)=>{const r=entry.pick,g=decode(actual,i);assert(g.flagBits.every(x=>x===0||x===1)&&!g.failure,'winner VJP failure');assert(Boolean(r)===g.valid,'greedy valid');if(r){actionErr=Math.max(actionErr,maxAbs(g.u,r.u));scoreErr=Math.max(scoreErr,Math.abs(g.value-r.value));gradientErr=Math.max(gradientErr,maxAbs([...g.dx,...g.du],[...r.dx,...r.du]));assert(g.terminal===r.terminal,'greedy terminal');if(entry.tied){tieOrigins++;assert(same(g.u,r.u),'greedy tie order');}}
 else{assert(g.value===1&&g.finite&&!g.terminal&&g.dx.every(x=>x===0)&&g.du.every(x=>x===0)&&same(g.y,origins[i].map(F))&&same(g.u,nom.map(F))&&g.dm===0&&g.tm===0&&g.kink===0,'greedy no proposal');}});
 assert(actionErr<=2e-6&&scoreErr<=1e-6&&gradientErr<=1e-4,'greedy winner-only vs all-vjp');return {origins:origins.length,initialCandidates:rows.length,descentCandidates:desc.length,validOrigins,initialScored,descentScored,initialVjpAttempts,finalVjpAttempts,initialTieOrigins,tieOrigins,actionErr,scoreErr,gradientErr};
}
// Bounded, allowlisted failure receipt; never expose shader/error text.
function failureClass(e,resident,signal){
 if(resident?.lost)return 'device_loss';
 if(signal?.aborted)return 'cancelled';
 const msg=e instanceof Error?e.message:'';
 const reasons={'timeout':'timeout','cancelled':'cancelled','cancelled/device lost':'device_loss_or_cancelled','init cancelled/device lost':'device_loss_or_cancelled','shader compilation':'shader_compilation','flags/command':'flags_command','valid mask':'valid_mask','terminal mask':'terminal_mask','valid finite':'valid_finite','invalid payload':'invalid_payload','fixture tolerance':'fixture_tolerance','regret':'regret','winner VJP failure':'winner_vjp_failure','greedy valid':'greedy_valid','greedy telemetry':'greedy_telemetry','stage telemetry':'stage_telemetry','greedy tie order':'greedy_tie_order','greedy no proposal':'greedy_no_proposal','greedy terminal':'greedy_terminal','greedy winner-only vs all-vjp':'greedy_numerical','memory cap':'memory_cap','buffer limits':'buffer_limits','compute limits':'compute_limits','row shape/finiteness':'invalid_rows','init state':'init_state'};
 return Object.hasOwn(reasons,msg)?reasons[msg]: (['OperationError','GPUValidationError','TypeError','RangeError','AbortError','Error'].includes(e?.name)?e.name:'other');
}
export async function runFixtures(fixtures,{signal,allowSoftwareDiagnostic=false}={}){
 let stage='adapter',fixtureIndex=null,resident=null,device=null;const reports=[];
 try{
  if(!globalThis.isSecureContext||!navigator.gpu)return {status:'unavailable',gpu:false};
  const adapter=await navigator.gpu.requestAdapter();if(!adapter)return {status:'adapter_unavailable',gpu:false};
  const info=adapter.info??{},software=info.isFallbackAdapter===true||/swiftshader|llvmpipe|software|lavapipe|warp/i.test([info.vendor,info.architecture,info.description].join(' '));const hardware=info.isFallbackAdapter===false&&/arm|mali|apple|qualcomm|adreno|intel|amd|nvidia/i.test([info.vendor,info.architecture].join(' '));
  if(!hardware&&!(software&&allowSoftwareDiagnostic))return {status:'adapter_unqualified',gpu:false};
  stage='device';device=await adapter.requestDevice();
  for(let i=0;i<fixtures.length;i++){const f=fixtures[i];fixtureIndex=i;stage='prepare';
   const p=prepare(f.descriptor.model);if(resident&&resident.prepared.signature===p.signature){stage='model_update';resident.updateModel(p);}else{resident?.close();stage='resident_buffers';resident=new Resident(device,p,4096);stage='resident_init';await resident.init(signal,software&&allowSoftwareDiagnostic?75000:30000);}
   stage='all_vjp';const rows=f.descriptor.states.map((x,i)=>[...x,...f.descriptor.commands[i]]);
   const observations=await resident.run(rows,'all_vjp',signal);
   stage='fixture_compare';const all=compareFixture(f,observations);
   stage='greedy_compare';const greedy=f.stage==='initial'?await compareGreedy(resident,f,signal):null;
   reports.push({fixture:f.fixture_label,all,greedy,counters:{...resident.counters},compiler:resident.diagnostic.compilation,init_diagnostic:{limit_ms:resident.diagnostic.init_limit_ms,elapsed_ms:resident.diagnostic.init_elapsed_ms,phase_ms:resident.diagnostic.init_phase_ms}});
  }return {status:'complete',gpu:true,adapter:software?'software_diagnostic':'hardware_candidate',scope:'isolated_fp32_functional_only_not_qualified',reports};
 }catch(e){return {status:'inconclusive',gpu:false,reports,failure:{stage,fixture_index:Number.isInteger(fixtureIndex)&&fixtureIndex>=0&&fixtureIndex<=3?fixtureIndex:null,reason:failureClass(e,resident,signal),resident_stage:resident?.diagnostic?.stage??null,compiler:resident?.diagnostic?.compilation??null,init_diagnostic:resident?.diagnostic?.init_limit_ms?{limit_ms:resident.diagnostic.init_limit_ms,elapsed_ms:resident.diagnostic.init_elapsed_ms,phase_ms:resident.diagnostic.init_phase_ms}:null}};}finally{resident?.close();device?.destroy();}
}
