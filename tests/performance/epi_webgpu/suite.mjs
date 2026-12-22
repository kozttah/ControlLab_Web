const raw=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0)).buffer;
const fmt=x=>x.toLocaleString("pt-BR",{maximumFractionDigits:2});
function append(id,items) {
  const row=$(id).insertRow();
  items.forEach(v=>row.insertCell().textContent=v);
  $("#progress").value++;
}
function quality(table,nx,ny,nz,p,limit) {
  let success=0,violations=0,timeouts=0,totalSteps=0;
  for(let i=0;i<nx*ny*nz;i++) {
    let x=i%nx,y=Math.floor(i/nx)%ny,z=Math.floor(i/(nx*ny)),t=0;
    while(t<limit && (x||y||z)) {
      const a=Math.floor(x),b=Math.floor(y);
      let dx=0,dy=0;
      for(let j=a;j<=Math.ceil(x);j++) for(let k=b;k<=Math.ceil(y);k++) {
        const off=((z*ny+k)*nx+j)*p*2;
        const w=(1-Math.abs(j-x))*(1-Math.abs(k-y));
        dx+=table[off]*w;
        dy+=table[off+1]*w;
      }
      x+=dx; y+=dy; z=Math.max(0,z-1); t++;
      if(!(x>=0 && y>=0 && x<=nx-1 && y<=ny-1)) break;
    }
    if(x===0 && y===0 && z===0) {success++;totalSteps+=t;}
    else if(!(x>=0 && y>=0 && x<=nx-1 && y<=ny-1)) violations++;
    else timeouts++;
  }
  return {success,violations,timeouts,totalSteps};
}
async function runEpi(device,nz,check,block) {
  const nx=17,ny=13,n=nx*ny*nz,p=16,steps=32;
  const input=new Float32Array(n*p*2);
  let state=12345;
  function step() {
    state=(Math.imul(1664525,state)+1013904223)>>>0;
    return 1+(state>>>31);
  }
  for(let i=0;i<n;i++) for(let j=0;j<p;j++) {
    input.set([-Math.min(i%nx,j?step():1),-Math.min(Math.floor(i/nx)%ny,j?step():1)],2*(i*p+j));
  }
  const U=GPUBufferUsage,size=input.byteLength;
  const b=device.createBuffer({size,usage:U.STORAGE|U.COPY_DST});
  let result,read;
  const samples=[];
  let current,t;
  function trace(event,value,stats) {
    check();
    if(event==="start") {
      $("#status").textContent="EPI "+(nz===1?"2D":"3D")+" · B"+block+" · geração "+(value+1)+" de 6";
      current={reads:0,sweeps:[],uploadBytes:16,readbackBytes:4};
      t=performance.now();
    } else if(event==="evaluation") {
      current.sweeps.push(value);
      current.uploadBytes+=20;
      current.readbackBytes+=4*stats.submitted; current.reads+=stats.reads;
    } else if(event==="pick" || event==="audit") {
      if(event==="pick") current.uploadBytes+=20;
      current.readbackBytes+=16;
    } else if(event==="end") {
      current.ms=performance.now()-t;
      samples.push(current);
    }
  }
  const opts={block,nx,ny,nz,origin:true,policies:p,seed:12345,generations:6,steps,
    rate:.15,sigma:.15,bounds:[[-2,0],[-2,0]],budgetBytes:64*1024*1024};
  try {
    const start=performance.now();
    device.queue.writeBuffer(b,0,input);
    await device.queue.onSubmittedWorkDone();
    const uploadMs=performance.now()-start;
    const before=performance.now();
    result=await evolve(device,b,{...opts,trace});
    const wallMs=performance.now()-before;
    const stamp=performance.now();
    read=device.createBuffer({size,usage:U.COPY_DST|U.MAP_READ});
    const enc=device.createCommandEncoder();
    enc.copyBufferToBuffer(result.actions,0,read,0,size);
    device.queue.submit([enc.finish()]);
    await read.mapAsync(GPUMapMode.READ);
    const table=new Float32Array(read.getMappedRange()).slice();
    read.unmap();
    const downloadMs=performance.now()-stamp;
    if(!table.every(x=>x>=-2 && x<=0)) throw Error("Controle inválido na EPI");
    const warm=samples.slice(1).map(s=>s.ms).sort((a,b)=>a-b);
    return {schema:"EPI-hardware/2",initialHash:await digest(input),finalHash:await digest(table),opts,n,samples,wallMs,firstMs:samples[0].ms,
      warmMedianMs:warm[2],solverBufferBudgetBytes:result.required+size,
      uploadMs,downloadMs,initialBytes:size,configBytes:24,finalBytes:size,
      history:result.history,quality:quality(table,nx,ny,nz,p,steps)};
  } finally {read?.destroy();result?.destroy();b.destroy();}
}

let active,report;
const statusLine=$("#status");
document.addEventListener("visibilitychange",()=>{
  if(active && document.hidden) report.backgrounded=true;
});
$("#stop").onclick=()=>{
  if(!active) return;
  active.cancelled=true;
  active.device?.destroy();
  $("#stop").disabled=true;
  statusLine.textContent="Cancelando…";
};
$("#save").onclick=()=>{
  const a=document.createElement("a");
  a.href=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}));
  a.download="ControlLab-"+report.power+"-"+report.status+"-"+Date.now()+".json";
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),5000);
};
$("#go").onclick=async()=>{
  if(active) return;
  const power=$("#power").value,mode=$("#mode").value;
  const task=active={};
  const check=()=>{
    if(task.cancelled) throw Error("Cancelado");
    if(task.lost) throw Error("Dispositivo perdido");
  };
  report={...build,power,mode,started:new Date().toISOString(),browser:navigator.userAgent,
    backgrounded:document.hidden,search:[],epi:[],diagnostics:[],grids:[],errors:[],status:"running"};
  for(const id of ["#go","#power","#mode","#save"]) $(id).disabled=true;
  $("#stop").disabled=false;
  $("#progress").max=mode==="both"?22:mode==="epi"?13:9;
  $("#progress").value=0;
  $("#searchPanel").hidden=mode==="epi";
  $("#diag").replaceChildren();$("#large").replaceChildren();
  $("#wg").replaceChildren();$("#epi").replaceChildren();
  $("#adapter").textContent="";
  statusLine.textContent="Identificando a GPU…";
  let stage="adapter";
  try {
    const adapter=await navigator.gpu?.requestAdapter(power==="default"?{}:{powerPreference:power});
    check();
    if(!adapter) throw Error("WebGPU indisponível. Abra em navegador compatível.");
    const info=adapter.info??{};
    const identity={vendor:info.vendor,architecture:info.architecture,device:info.device,
      description:info.description,fallback:info.isFallbackAdapter??adapter.isFallbackAdapter??null};
    report.adapter=identity;
    const label=[info.vendor,info.architecture,info.description].filter(Boolean).join(" ");
    report.software=identity.fallback===true || /swiftshader|llvmpipe/i.test(label);
    $("#adapter").textContent=(label||"GPU sem identificação")+(report.software?" · simulação":"");
    const device=task.device=await adapter.requestDevice();
    device.lost.then(e=>{if(!task.finished && !task.cancelled) task.lost=e.message||e.reason||"lost";});
    device.onuncapturederror=e=>{if(!task.finished) report.errors.push({stage,message:e.error.message});};
    check();
    if(mode!=="epi") {
      stage="search";
      const bytes=raw(binary),weightsBytes=raw(frozen);
      if(await digest(bytes)!==wasmHash || await digest(weightsBytes)!==build.weightHash)
        throw Error("Integridade do pacote");
      const weights=JSON.parse(new TextDecoder().decode(weightsBytes));
      for(const n of [16,256,1024]) {
        const batch={schema:"WG-search/1",n,power,wasmHash,weightHash:build.weightHash,
          browser:report.browser,...identity,profiles:[]};
        report.search.push(batch);
        for(const [d,m] of [[6,2],[12,4],[20,4]]) {
          check();
          stage="WG "+n+" · "+d+"×"+m;
          statusLine.textContent="Busca · "+stage;
          try {
            const r=await compare(device,bytes,workload(d,m,n),weights[d]);
            check();
            batch.profiles.push(r);
            append("#wg",[n,d+"×"+m,fmt(r.rustJS.medianMs),fmt(r.gpuHybrid.medianMs)]);
          } catch(e) {check();report.errors.push({stage,message:String(e)});}
        }
      }
    }
    if(mode!=="search") {
      stage="Sonda";
      check();
      report.probe=await probe(device);
      for(const nz of [1,5]) {
        const label=nz===1?"2D":"3D";
        stage="Diagnóstico "+label;
        try {
          const a=await diagnose(device,nz,(i,g)=>{
            check();
            statusLine.textContent=stage+" · rodada "+(i+1)+"/3 · geração "+g+"/6";
          });
          report.diagnostics.push(a);
          const sum=key=>a.runs.reduce((s,r)=>s+r.diagnosis[key],0);
          append("#diag",[label,a.repeatDifference<0?"Igual":"Difere",sum("mismatches"),sum("affineMismatches")]);
        } catch(e) {check();report.errors.push({stage,message:String(e)});}
        for(const block of [1,8,16,32]) {
          stage=label+" B"+block;
          check();
          try {
            const r=await runEpi(device,nz,check,block);
            check();
            const base=report.epi.find(p=>p.opts.nz===nz);
            r.sameResult=base?base.finalHash===r.finalHash &&
              JSON.stringify(base.history)===JSON.stringify(r.history):block===1;
            if(!r.sameResult) report.errors.push({stage,message:"População ou seleção divergente"});
            report.epi.push(r);
            append("#epi",[stage,fmt(r.firstMs),fmt(r.warmMedianMs),r.quality.success+"/"+r.n]);
          } catch(e) {check();report.errors.push({stage,message:String(e)});}
        }
      }
      for(const side of [64,128,256]) {
        stage="Malha "+side+"×"+side;
        try {
          const r=await blocks(device,side,(rep,b)=>{
            check();statusLine.textContent=stage+" · B"+b+(rep?" · rodada "+rep+"/3":" · aquecimento");
          });
          report.grids.push(r);
          if(!r.identical) report.errors.push({stage,message:"Divergência entre blocos"});
          append("#large",[r.count,...[1,8,16,32].map(b=>fmt(r.medians[b]))]);
        } catch(e) {check();report.errors.push({stage,message:String(e)});}
      }
    }
    await device.queue.onSubmittedWorkDone();
    check();
    report.status=report.errors.length?"partial":"complete";
  } catch(e) {
    if(!task.cancelled) report.errors.push({stage,message:String(e)});
    report.status=task.cancelled?"cancelled":"partial";
  } finally {
    if(task.lost) {report.status="lost";report.lost=task.lost;}
    task.finished=true;
    task.device?.destroy();
    report.ended=new Date().toISOString();
    active=null;
    statusLine.textContent=({complete:"Concluído. Salve o JSON abaixo.",cancelled:"Cancelado. Você pode salvar a parte concluída.",
      lost:"Conexão com a GPU perdida. Salve o arquivo parcial.",partial:"Incompleto. "+(report.errors[0]?.message??"")})[report.status];
    if(report.backgrounded) statusLine.textContent+=" A página ficou em segundo plano.";
    for(const id of ["#go","#power","#mode","#save"]) $(id).disabled=false;
    $("#stop").disabled=true;
  }
};
