// Independent diagnostic vocabulary for one synthetic packet. This does not
// replace/relax the exact producer validator or feed anything to GPU work.
export const bounded=(v,max)=>Number.isSafeInteger(v)&&v>=0&&v<=max?v:'out_of_range';
export function classify(vis,ctl,pr){
 const f=new Float32Array(vis.buffer,vis.byteOffset,vis.length);
 let first=null;const fail=(label,j=null,t=null)=>{if(first===null)first={label,origin:j,step:t};};
 const shape=vis.length===21504&&ctl.length===68&&pr.length===56;
 if(!shape)return {first:{label:'shape',origin:null,step:null}};
 let visits=0,nonzero=0,finiteActions=0,nonfiniteActions=0,physicalOutside=0;
 const stops=[0,0,0,0,0],flagCounts=[0,0,0,0,0],margins={finite:0,negative:0,nonfinite:0};
 const marginRanges=[{min:null,max:null},{min:null,max:null},{min:null,max:null}];
 for(let j=0;j<64;j++){
  const code=ctl[j],size=code&255,stop=code>>>8;
  if(j>=1){if(code!==0)fail('tail_control',j,null);}
  else if(!((size===0&&stop===1)||(size>=1&&size<=16&&(stop===2||stop===3||(stop===4&&size===16)))))fail('count_stop',j,null);
  for(let t=0;t<16;t++){
   const p=(j*16+t)*21,row=vis.subarray(p,p+21);
   if(row.some(v=>v!==0))nonzero++;
   if(t>=size){if(row.some(v=>v!==0))fail('padding',j,t);continue;}
   const last=t===size-1,flag=vis[p+17],s=vis[p+16];flagCounts[Math.min(flag,4)]++;
   if(!(vis[p+14]===j&&vis[p+15]===t&&s===(last?stop:0)&&flag===(s===2?0:s===3?3:1)))fail('identity_flags',j,t);
   if(!f.subarray(p,p+6).every(Number.isFinite))fail('nonfinite_state',j,t);
   if(!f.subarray(p+6,p+12).every(Number.isFinite))fail('nonfinite_successor',j,t);
   if(!f.subarray(p+12,p+14).every(Number.isFinite)){nonfiniteActions++;fail('nonfinite_action',j,t);}
   else {finiteActions++;if(f[p+12]<-1||f[p+12]>1||f[p+13]<-1||f[p+13]>1)physicalOutside++;}
   for(let k=0;k<3;k++){const v=f[p+18+k],r=marginRanges[k];
    if(!Number.isFinite(v)){margins.nonfinite++;fail('nonfinite_margin',j,t);}
    else if(v<0){margins.negative++;fail('negative_margin',j,t);}
    else{margins.finite++;r.min=r.min===null?v:Math.min(r.min,v);r.max=r.max===null?v:Math.max(r.max,v);}
   }
   if(s===2&&!vis.subarray(p,p+6).every((v,k)=>v===vis[p+6+k]))fail('invalid_sentinel',j,t);
   if(t>0&&!vis.subarray(p,p+6).every((v,k)=>v===vis[p-21+6+k]))fail('continuity',j,t);
  }
  if(j===0){visits+=size;if(stop<=4)stops[stop]++;}
 }
 if(ctl[64]!==visits||visits>16)fail('total');
 // ctl65..67 are intentionally normalized in A1's validator call. Keep
 // actual values (bounded typed summaries) separate, do not test them as zeros.
 const sticky=[0,1,128,256].includes(pr[4])?pr[4]:'other';
 const fctl=new Float32Array(ctl.buffer,ctl.byteOffset,ctl.length);
 const loss=fctl[66],lossClass=!Number.isFinite(loss)?'nonfinite':loss<0||loss>16?'out_of_range':'finite_in_range';
 const safeRanges=marginRanges.map(r=>({min:r.min===null||r.min>1e30?null:r.min,max:r.max===null||r.max>1e30?null:r.max}));
 return {first,sticky,ctl0:bounded(ctl[0],1040),count0:bounded(ctl[0]&255,16),stop0:bounded(ctl[0]>>>8,4),
  total:bounded(ctl[64],1024),tile:bounded(ctl[65],16),lossClass,lossValue:lossClass==='finite_in_range'?loss:null,processed:bounded(ctl[67],1024),
  nonzero,visits:bounded(visits,16),stops,flagCounts,finiteActions,nonfiniteActions,physicalOutside,margins,marginRanges:safeRanges,
  progressRows:bounded(pr[0],64),progressConsumed:bounded(pr[1],64),progressBatches:bounded(pr[5],24),mode:bounded(pr[38],4)};
}
export const PROBE_SHADER=`
@group(0) @binding(0) var<storage,read> net:array<f32>;
@group(0) @binding(1) var<storage,read> model:array<f32>;
@group(0) @binding(2) var<storage,read_write> result:array<u32>;
@compute @workgroup_size(1) fn diagnostic_command(){
 for(var k=0u;k<2u;k++){
  let raw=net[336u+k];let y=tanh(raw);
  let low=model[41u+k];let high=model[43u+k];
  let scale=(high-low)/2.;let center=low/2.+high/2.;
  let u=select(select(center+scale*y,high,y==1.),low,y==-1.);
  result[k]=bitcast<u32>(raw);result[2u+k]=bitcast<u32>(y);result[4u+k]=bitcast<u32>(u);
 }
}
`;
const eq=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const categorize=v=>!Number.isFinite(v)?'nonfinite':v===-1?'minus_one':v===0?'zero':v===1?'one':v<-1?'below':v>1?'above':'interior';
export async function probe(device,buffs,trace,sha,need){
 const begin=trace.events.length,readAt=trace.reads.length;
 let out=null,map=null,timer;
 const wait=(promise,ms)=>{let t;return Promise.race([promise,new Promise((_,reject)=>{t=setTimeout(()=>reject(new Error('probe_timeout')),ms);})]).finally(()=>clearTimeout(t));};
 try{
  out=device.createBuffer({size:24,usage:132});map=device.createBuffer({size:24,usage:9});
  const module=device.createShaderModule({code:PROBE_SHADER});
  const info=await wait(module.getCompilationInfo(),5000);need(!info.messages.some(m=>m.type==='error'),'probe_compile');
  const layout=device.createBindGroupLayout({entries:[{binding:0,visibility:4,buffer:{type:'read-only-storage'}},{binding:1,visibility:4,buffer:{type:'read-only-storage'}},{binding:2,visibility:4,buffer:{type:'storage'}}]});
  const bind=device.createBindGroup({layout,entries:[{binding:0,resource:{buffer:buffs.network}},{binding:1,resource:{buffer:buffs.physics}},{binding:2,resource:{buffer:out}}]});
  const pipeline=await wait(device.createComputePipelineAsync({layout:device.createPipelineLayout({bindGroupLayouts:[layout]}),compute:{module,entryPoint:'diagnostic_command'}}),5000);
  const enc=device.createCommandEncoder(),p=enc.beginComputePass();p.setPipeline(pipeline);p.setBindGroup(0,bind);p.dispatchWorkgroups(1,1);p.end();
  enc.copyBufferToBuffer(out,0,map,0,24);device.queue.submit([enc.finish()]);
  await wait(map.mapAsync(GPUMapMode.READ,0,24),5000);
  const data=new Uint8Array(map.getMappedRange(0,24)).slice();map.unmap();
  const f=new Float32Array(data.buffer);
  need(trace.reads.length===readAt+1&&eq(Array.from(trace.reads[readAt].bytes),Array.from(data)),'probe_readback');
  const events=trace.events.slice(begin);const exact=[['new',18,24,132,false],['new',19,24,9,false],['module'],['compile_info'],['bind',10,[[0,3,0,-1],[1,4,0,-1],[2,18,0,-1]]],['pipeline','diagnostic_command'],['encoder',2],['dispatch',2,'diagnostic_command',10,1,1,1],['copy',2,18,0,19,0,24],['submit',2],['map',19,1,0,24],['range',19,0,24],['unmap',19]];
  need(eq(events,exact),'probe_chronology');
  return {rawMatches:f[0]===-100&&f[1]===0,y:[categorize(f[2]),categorize(f[3])],u:[categorize(f[4]),categorize(f[5])],
   sha256:await sha(data),shaderSha256:await sha(new TextEncoder().encode(PROBE_SHADER)),dispatches:1,maps:1,copies:1,submits:1,bytes:24};
 }finally{clearTimeout(timer);out?.destroy();map?.destroy();}
}
