/* No network submission. Numeric data transferred between same-origin ephemeral workers only. */
const $=id=>document.getElementById(id);
const now=()=>performance.now();
const status=s=>{$("status").textContent=s;};
const sha=async a=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",a)),v=>v.toString(16).padStart(2,"0")).join("");
let manifest,fixture,busy=false,current=null,interrupt=null,cancelled=false,receipt=null;
function render(){const r=receipt;
 $("save").disabled=!r;$("opening").disabled=busy||!manifest||!$("confirm").checked||r?.opening!==null;
 $("triplet").disabled=busy||!manifest||!$("confirm").checked||r?.opening?.result?.success!==true||r?.arms?.length>0;
 $("cancel").disabled=!busy;$("confirm").disabled=busy||r?.opening!==null;
 if(r)$("summary").textContent=JSON.stringify({opening:r.opening?.result?.stage??r.opening?.reason??null,
   arms:r.arms?.map(x=>({engine:x.engine,status:x.status,wall_seconds:x.wall_ms/1000,core_seconds:x.result?.times?.core_ms/1000})),quality:r.quality?.status??null,observation:r.status},null,2);
}
function request(worker,message,expected,timeoutMs=6600000){
 return new Promise((resolve,reject)=>{
  const timer=setTimeout(()=>done(reject,Error("outer_timeout")),timeoutMs);
  function done(fn,val){clearTimeout(timer);worker.removeEventListener("message",listen);worker.removeEventListener("error",failure);fn(val);}
  function failure(){done(reject,Error("worker_error"));}
  function listen(e){
   const d=e.data;
   if(d?.type==="progress"){status(`${message.engine??"Qualidade"}: ${d.stage} (${d.completed}/${d.total})`);$("progress").max=d.total||1;$("progress").value=d.completed||0;return;}
   if(d?.type==="failed"){done(reject,Error(d.reason));return;}
   if(d?.type===expected)done(resolve,d);
  }
  worker.addEventListener("message",listen);worker.addEventListener("error",failure);
  worker.postMessage(message);
 });
}
function reason(e){return ["software_refused","adapter_unavailable","unsupported_profile","resource_limit","RESOURCE_LIMIT","cancelled","timeout","device_lost","invalid_readback","numerically_uncertain","closed","outer_timeout","worker_error"].includes(e?.message)?e.message:"gate_failure";}
function newWorker(){const worker=new Worker("./worker.js",{type:"module"});current=worker;interrupt=typeof SharedArrayBuffer!=="undefined"?new Int32Array(new SharedArrayBuffer(4)):null;return worker;}
async function engineArm(engine,fixture,openingOnly=false){
 const begin=now(),worker=newWorker();
 try{
  const data=await request(worker,{type:"start",engine,fixture,interrupt:interrupt?.buffer},"complete");
  const wall=now()-begin,arm={engine,status:"complete",wall_ms:wall,result:data.result};
  if(!openingOnly){
    const snapshot=await request(worker,{type:"retrieve"},"snapshot",30000);
    return {arm,params:snapshot.params};
  }
  return {arm,params:null};
 }catch(e){
  return {arm:{engine,status:"failed",reason:reason(e),wall_ms:now()-begin},params:null};
 }finally{worker.terminate();current=null;interrupt=null;}
}
$("confirm").onchange=render;
$("cancel").onclick=()=>{cancelled=true;if(interrupt)Atomics.store(interrupt,0,1);current?.postMessage({type:"cancel"});status("Cancelamento solicitado. Aguardando ponto seguro...");};
$("opening").onclick=async()=>{
 busy=true;cancelled=false;render();
 try{const {arm}=await engineArm("opening",fixture.q01,true);receipt.opening=arm;receipt.status=arm.status==="complete"?"opening_complete":"opening_failed";status(arm.status==="complete"?"Abertura WebGPU concluída. Você pode iniciar a tripla completa.":"Abertura não admitida; salve o JSON.");}
 finally{busy=false;render();}
};
$("triplet").onclick=async()=>{
 busy=true;cancelled=false;receipt.status="running";render();
 const params={};
 try{
  for(const engine of ["python","rust","webgpu"]){
   if(cancelled){receipt.status="cancelled";break;}
   const out=await engineArm(engine,fixture.q01);receipt.arms.push(out.arm);render();
   if(out.arm.status!=="complete"){receipt.status="incomplete";continue;}
   params[engine]=out.params;
  }
  if(receipt.arms.length===3&&params.python&&params.webgpu&&!cancelled){
    const qualityWorker=newWorker();
    try {
       status("Verificando qualidade de malha fechada fora do cronômetro...");
       const q=await request(qualityWorker,{type:"quality",fixture:fixture.q01,params},"quality");
       receipt.quality={status:"complete",wall_ms:q.wall_ms,result:q.quality,cleanup:q.cleanup};
       receipt.status=params.rust?"first_triplet_observed":"incomplete";
    } catch(e){receipt.quality={status:"failed",reason:reason(e)};receipt.status="inconclusive";}
    finally{qualityWorker.terminate();current=null;interrupt=null;}
  }
  if(cancelled)receipt.status="cancelled";
  status("Teste encerrado. Baixe o JSON e compartilhe com Fuzzy.");
 }finally{for(const k of Object.keys(params))delete params[k];busy=false;render();}
};
$("save").onclick=()=>{if(!receipt)return;const url=URL.createObjectURL(new Blob([JSON.stringify(receipt,null,2)+"\n"],{type:"application/json"}));const a=document.createElement("a");a.href=url;a.download="rvtphys-q01-receipt.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
async function initialize(){
 try{
  const mr=await fetch("./bundle-manifest.json",{cache:"no-store"});if(!mr.ok)throw Error();
  const raw=await mr.arrayBuffer();manifest=JSON.parse(new TextDecoder().decode(raw));
  const expected=manifest.assets.find(x=>x.path==="fixture.json");const fr=await fetch("./fixture.json",{cache:"no-store"});const data=await fr.arrayBuffer();
  if(!expected||expected.size!==data.byteLength||expected.sha256!==await sha(data))throw Error();
  fixture=JSON.parse(new TextDecoder().decode(data));
  const browser=(navigator.userAgent.match(/(?:Edg|Chrome)\/[\d.]+/)??["unknown"])[0];
  receipt={schema:"rvtphys-observation/1",bundle_sha256:await sha(raw),source:manifest.source,fixture_sha256:expected.sha256,scope:"first_triplet_observation_not_qualification",
    browser,secure_context:isSecureContext,isolated:crossOriginIsolated,hardware_confirmation:false,opening:null,arms:[],quality:null,status:"ready"};
  $("confirm").onchange=()=>{receipt.hardware_confirmation=$("confirm").checked;render();};
  status("Pacote pronto. Confirme o dispositivo e verifique a abertura.");render();
 }catch{manifest=null;status("Falha de integridade ou inicialização do pacote.");render();}
}
initialize();
