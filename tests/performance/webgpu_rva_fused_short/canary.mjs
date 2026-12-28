import {prepareActorRShaders} from "./stock.js";
import {prepareActorRFusedShader} from "./fused.js";
const need=(x,l)=>{if(!x)throw Error(l);};
const same=(a,b)=>a.length===b.length&&a.every((v,i)=>v===b[i]);
const P=338,N=64,PACK=5472;
const f32=n=>new Float32Array(n);
function fixture(kind){
 const teacher=f32(9*N),order=new Uint32Array(N),net=f32(3*P),pr=new Uint32Array(16),bias=f32(48);
 for(let j=0;j<N;j++){
  order[j]=j;if(kind!=="zero"){teacher[9*j+6]=-.5;teacher[9*j+7]=.5;}
 }
 for(let i=0;i<P;i++){net[P+i]=.05;net[2*P+i]=.02;}
 if(kind!=="zero"){net[84]=2**-26;net[85]=-(2**-26);net[294]=.1;net[308]=.3;net[309]=-.2;}
 pr[0]=N;new Float32Array(pr.buffer)[10]=1e30;if(kind==="flag")pr[12]=2;
 for(let i=0;i<24;i++){bias[2*i]=1-.9**(i+1);bias[2*i+1]=1-.999**(i+1);}
 return {teacher,order,net,pr,bias};
}
async function one(device,kind,fused){
 const fx=fixture(kind), shader=prepareActorRShaders(false),storage=GPUBufferUsage.STORAGE,copySrc=GPUBufferUsage.COPY_SRC,copyDst=GPUBufferUsage.COPY_DST;
 shader.actor_fused_step=prepareActorRFusedShader(shader,false);
 const all=[],buf={},sizes={teacher:9*N*4,order:N*4,net:3*P*4,grad:N*P*4,stats:3*N*4,sum:P*4,pr:64,bias:192,pack:PACK};
 let read;const counts={dispatches:0,maps:0,pipelines:0,buffers:0,destroyed:0};
 try{
  for(const [name,size] of Object.entries(sizes)){const b=device.createBuffer({size,usage:storage|copyDst|copySrc});buf[name]=b;all.push(b);}
  read=device.createBuffer({size:PACK,usage:GPUBufferUsage.MAP_READ|copyDst});all.push(read);counts.buffers=all.length;
  for(const key of ["teacher","order","net","pr","bias"])device.queue.writeBuffer(buf[key],0,fx[key]);
  const base=[["actor_forward_vjp",["teacher","order","net","grad","stats","pr"],1]];
  const stages=fused?[["actor_fused_step",["grad","sum","stats","net","bias","pr"],1]]:[["actor_reduce",["grad","sum","pr"],6],["actor_decide",["sum","stats","pr"],1],["actor_adam",["net","sum","bias","pr"],6],["actor_advance",["pr"],1]];
  const list=[...base,...stages,["actor_pack",["net","sum","pr","pack"],22]],ops=[];
  for(const [entry,roles,count] of list){
   const mod=device.createShaderModule({code:shader[entry]}),info=await mod.getCompilationInfo();need(!info.messages.some(m=>m.type==="error"),"canary_compile");
   const pipe=await device.createComputePipelineAsync({layout:"auto",compute:{module:mod,entryPoint:entry}});counts.pipelines++;
   const bind=device.createBindGroup({layout:pipe.getBindGroupLayout(0),entries:roles.map((r,i)=>({binding:i,resource:{buffer:buf[r]}}))});
   ops.push({pipe,bind,count});
  }
  const enc=device.createCommandEncoder();for(const o of ops){const p=enc.beginComputePass();p.setPipeline(o.pipe);p.setBindGroup(0,o.bind);p.dispatchWorkgroups(o.count);p.end();counts.dispatches++;}
  enc.copyBufferToBuffer(buf.pack,0,read,0,PACK);device.queue.submit([enc.finish()]);await read.mapAsync(GPUMapMode.READ);counts.maps++;
  const bytes=new Uint8Array(read.getMappedRange()).slice();read.unmap();
  const words=new Uint32Array(bytes.buffer),p=words.slice(4*P),b=new Uint8Array(bytes.buffer,0,3*P*4),initial=new Uint8Array(fx.net.buffer);
  if(kind==="zero"){need(p[2]===0&&p[5]===1&&p[6]===0&&p[7]===1&&p[4]===0&&same(b,initial),"canary_zero");}
  if(kind==="positive"){need(p[2]===1&&p[5]===1&&p[6]===1&&p[7]===0&&p[4]===0&&!same(b,initial)&&new Float32Array(bytes.buffer,0,3*P).every(Number.isFinite),"canary_positive");}
  if(kind==="flag"){need(p[4]!==0&&p[2]===0&&p[5]===0&&same(b,initial),"canary_flag");}
  return {bytes,counts};
 }finally{for(const b of all){b.destroy();counts.destroyed++;}}
}
export async function run(){
 const adapter=await navigator.gpu.requestAdapter();
 need(adapter&&(adapter.isFallbackAdapter===true||adapter.info?.isFallbackAdapter===true||/swiftshader|llvmpipe|software rasterizer/i.test([adapter.info?.architecture,adapter.info?.device,adapter.info?.description,adapter.info?.vendor].join(" "))),"software_adapter");
 const device=await adapter.requestDevice();let errors=0;device.addEventListener("uncapturederror",()=>errors++);
 try{
  const results={};
  for(const kind of ["zero","positive","flag"]){
   const a=await one(device,kind,false),b=await one(device,kind,true);
   need(same(a.bytes,b.bytes),"canary_exact_modular_fused");
   need(a.counts.destroyed===a.counts.buffers&&b.counts.destroyed===b.counts.buffers&&a.counts.dispatches===6&&b.counts.dispatches===3&&a.counts.maps===1&&b.counts.maps===1,"canary_roster");
   const digest=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",a.bytes)),x=>x.toString(16).padStart(2,"0")).join("");
   results[kind]={actual:true,bitwise:true,sha256:digest,modular:a.counts,fused:b.counts};
  }
  need(errors===0,"canary_native_errors");return {software:true,results,cleanup:true};
 }finally{device.destroy();}
}
