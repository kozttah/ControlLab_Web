import {wasmHash,digest,corpus,rust,wgsl,summary} from "./rk4.mjs";
const $=s=>document.querySelector(s);
const bound=[-2,2,-0.125,0.125], tolerance=2e-6;
const encoder=new TextEncoder();

function workload(d,m,n) {
  const data=corpus(d,m,n), count=3**m;
  // Entire state groups, including an initial target, a possible arrival,
  // partial loss of actions and a state with no admissible continuation.
  for(let r=0;r<5*count;r++){
    const i=r*d;
    data.x.fill(0,i,i+d);
    if(r<count) continue;
    if(r<2*count) data.x[i+data.chain-1]=0.15;
    else if(r<3*count) data.x[i+data.chain-1]=1.94;
    else if(r>=4*count) {
      // At zero second input, -0.125 - 1e-9 rounds to the target in f32.
      data.x[i+data.chain-1]=0.15;
      data.x[i+data.chain]=-0.125;
      data.x[i+data.chain+1]=-1e-8;
    }
    else { data.x[i]=1.99; data.x[i+1]=1; }
  }
  return {...data,count,n};
}

// Layout: parameters W[d,16], b[16], V[16], c[1]. The CPU retains f64.
function cpuScores(raw,d,w,debug=false) {
  const rows=raw.length/(d+3), scores=new Float64Array(rows);
  const audit=debug ? new Float64Array(rows*20) : null;
  for(let r=0;r<rows;r++){
    const i=r*(d+3), valid=raw[i+d+1], terminal=raw[i+d+2];
    let value=w[16*d+32];
    if(valid && !terminal){
      for(let j=0;j<16;j++){
        let h=w[16*d+j];
        for(let k=0;k<d;k++) h+=raw[i+k]*0.5*w[k*16+j];
        h=Math.max(0,h);
        if(debug) audit[20*r+j]=h;
        value+=h*w[16*d+16+j];
      }
    }
    const z=(!valid||terminal)?0:1/(1+Math.exp(-value));
    const c=valid?raw[i+d]*(1-z):0;
    scores[r]=valid?(z+c)/(1+c):2;
    if(debug) audit.set([z,valid,terminal,scores[r]],r*20+16);
  }
  return {scores,audit};
}
function choose(scores,count) {
  const output=new Int32Array(scores.length/count).fill(-1);
  for(let i=0;i<output.length;i++){
    let best=2;
    for(let k=0;k<count;k++){
      const v=scores[i*count+k];
      if(!Number.isFinite(v)) throw Error("Custo inválido");
      if(v<best){best=v;output[i]=k;}
    }
  }
  return output;
}

function scoreShader({d,m,chain},debug){
  const finish=`
  let start=inside(x,-0.125,0.125);
  let valid=inside(x,-2,2)&&(start||(inside(s2,-2,2)&&inside(s3,-2,2)&&inside(s4,-2,2)&&inside(y,-2,2)));
  let terminal=valid&&(start||inside(y,-0.125,0.125));
  var z=0.0;
  if(valid&&!terminal){
    var raw=w[${16*d+32}];
    for(var j=0u;j<16u;j++){
      var h=w[${16*d}u+j];
      for(var t=0u;t<${d}u;t++){h+=0.5*y[t]*w[16u*t+j];}
      h=max(0.0,h);
      ${debug?'output[21u*r+j]=h;':''}
      raw+=h*w[${16*d+16}u+j];
    }
    z=1.0/(1.0+exp(-raw));
  }
  let edge=near(x,0.125)||near(y,0.125)||near(x,2.0)||near(s2,2.0)||near(s3,2.0)||near(s4,2.0)||near(y,2.0);
  let cost=select(0.1,0.0,start)*(1.0-z);
  let score=select(2.0,(z+cost)/(1.0+cost),valid);
  ${debug?`output[21u*r+16u]=z;
  output[21u*r+17u]=select(0.,1.,valid);
  output[21u*r+18u]=select(0.,1.,terminal);
  output[21u*r+19u]=score;
  output[21u*r+20u]=select(0.,1.,edge);`:'output[2u*r]=score;output[2u*r+1u]=select(0.,1.,edge);'}`;
  const guard=`fn near(v:State, radius:f32)->bool {
    var peak=0.0;
    ${Array.from({length:d},(_,j)=>`peak=max(peak,abs(v[${j}]));`).join('\n')}
    return abs(peak-radius)<=0.000002;
  }`;
  return '@group(0) @binding(3) var<storage,read> w: array<f32>;\n'+wgsl(d,m,chain,finish)+guard;
}

function reduction(count){
  return `
@group(0) @binding(0) var<storage,read> scores:array<f32>;
@group(0) @binding(1) var<storage,read_write> result:array<f32>;
@compute @workgroup_size(64)
fn main(@builtin(global_invocation_id) id:vec3u) {
  let i=id.x;
  if(i>=arrayLength(&result)/4u){return;}
  var guard=0.0;
  var best=2.0;
  var second=2.0;
  var action=-1.0;
  for(var j=0u;j<${count}u;j++){
    let slot=2u*(i*${count}u+j);
    let v=scores[slot];
    guard=max(guard,scores[slot+1u]);
    if(v<best){second=best;best=v;action=f32(j);}
    else {second=min(second,v);}
  }
  result[4u*i]=action;
  result[4u*i+1u]=best;
  result[4u*i+2u]=second-best;
  result[4u*i+3u]=guard;
}`;
}

async function setup(device,data,w){
  const {x,u,rows,n,count}=data, B=GPUBufferUsage, buffers=[];
  function alloc(size,usage=B.STORAGE|B.COPY_DST){
    const buf=device.createBuffer({size,usage});
    buffers.push(buf);
    return buf;
  }
  const X=alloc(x.byteLength),U=alloc(u.byteLength),W=alloc(w.length*4);
  device.queue.writeBuffer(W,0,Float32Array.from(w));
  const score=alloc(8*rows), reduced=alloc(16*n,B.STORAGE|B.COPY_SRC);
  const audit=alloc(84*rows,B.STORAGE|B.COPY_SRC);
  const read=alloc(audit.size,B.MAP_READ|B.COPY_DST);
  const hashes=[];
  async function kernel(code,bindings,items){
    hashes.push(await digest(encoder.encode(code)));
    const pipeline=await device.createComputePipelineAsync({layout:"auto",
      compute:{module:device.createShaderModule({code}),entryPoint:"main"}});
    const group=device.createBindGroup({layout:pipeline.getBindGroupLayout(0),
      entries:bindings.map((buffer,binding)=>({binding,resource:{buffer}}))});
    return command=>{
      const pass=command.beginComputePass();
      pass.setPipeline(pipeline);pass.setBindGroup(0,group);
      pass.dispatchWorkgroups(Math.ceil(items/64));pass.end();
    };
  }
  const inspect=await kernel(scoreShader(data,true),[X,U,audit,W],rows);
  const predict=await kernel(scoreShader(data,false),[X,U,score,W],rows);
  const reduce=await kernel(reduction(count),[score,reduced],n);
  async function run(debug=false){
    device.queue.writeBuffer(X,0,x);
    device.queue.writeBuffer(U,0,u);
    const command=device.createCommandEncoder();
    if(debug) inspect(command);
    else {predict(command);reduce(command);}
    const src=debug?audit:reduced;
    command.copyBufferToBuffer(src,0,read,0,src.size);
    device.queue.submit([command.finish()]);
    await read.mapAsync(GPUMapMode.READ,0,src.size);
    const out=new Float32Array(read.getMappedRange(0,src.size).slice(0));
    read.unmap();
    return out;
  }
  return {run,hashes,release:()=>buffers.forEach(b=>b.destroy())};
}

async function compare(device,bytes,data,w){
  const {x,u,n,rows,d,m,count}=data;
  const wasm=await rust(bytes,data,bound);
  const single={...data,rows:count,x:x.slice(0,count*d),u:u.slice(0,count*m)};
  const replay=await rust(bytes,single,bound);
  device.pushErrorScope("validation");
  const gpu=await setup(device,data,w);
  try{
    const {scores,audit}=cpuScores(wasm().result,d,w,true);
    const truth=choose(scores,count);
    const test=await gpu.run(true);
    let hiddenError=0,criticError=0,scoreError=0,invalid=0,terminal=0;
    let edgeCases=0, flagChanges=0;
    for(let row=0;row<rows;row++){
      const edge=test[row*21+20];
      if(edge!==0 && edge!==1) throw Error("Indicador de fronteira inválido");
      const changed=test[row*21+17]!==audit[row*20+17]||test[row*21+18]!==audit[row*20+18];
      if(edge) edgeCases++;
      if(changed && edge){flagChanges++;continue;}
      for(let k=0;k<20;k++){
        const value=test[21*row+k];
        const error=Math.abs(value-audit[20*row+k]);
        if(!Number.isFinite(error)||error>((k===17||k===18)?0:tolerance))
          throw Error(`Paridade falhou na linha ${row}, canal ${k}, erro ${error}`);
        if(k<16) hiddenError=Math.max(hiddenError,error);
        if(k===16) criticError=Math.max(criticError,error);
        if(k===17 && !value) invalid++;
        if(k===18 && value) terminal++;
        if(k===19) scoreError=Math.max(scoreError,error);
      }
    }
    if(!edgeCases||!invalid||!terminal||truth[0]!==0||truth[3]!==-1)
      throw Error("Cobertura de eventos incompleta");
    const cpu=[],times=[],rechecks=[],changed=[];
    function measureCpu(){
      const t=performance.now();
      const picks=choose(cpuScores(wasm().result,d,w).scores,count);
      cpu.push(performance.now()-t);
      if(picks.some((v,i)=>v!==truth[i])) throw Error("Rust/JS não repetível");
    }
    async function measureGpu(){
      const t=performance.now(), out=await gpu.run();
      let checked=0,changes=0;
      const picks=new Int32Array(n);
      for(let i=0;i<n;i++){
        let k=out[i*4];
        const gap=out[i*4+2];
        if(!Number.isInteger(k)||k< -1||k>=count||!Number.isFinite(gap)||gap<0)
          throw Error("Índice ou separação inválidos");
        if(out[i*4+3]||gap<=2*tolerance){
          single.x.set(x.subarray(i*count*d,(i+1)*count*d));
          const rerun=cpuScores(replay().result,d,w).scores;
          const actual=choose(rerun,count)[0];
          out[i*4+1]=actual===-1?2:rerun[actual];
          checked++;
          if(k!==actual) changes++;
          k=actual;
        }
        picks[i]=k;
      }
      times.push(performance.now()-t);rechecks.push(checked);changed.push(changes);
      for(let i=0;i<n;i++){
        const best=truth[i]===-1?2:scores[i*count+truth[i]];
        if(picks[i]!==truth[i]||!(Math.abs(out[4*i+1]-best)<=tolerance))
          throw Error(`Decisão híbrida divergente no estado ${i}`);
      }
    }
    for(let i=0;i<10;i++){
      if(i%2===0){measureCpu();await measureGpu();}
      else{await measureGpu();measureCpu();}
    }
    const error=await device.popErrorScope();
    if(error) throw Error(error.message);
    return {d,m,n,rows,edgeCases,flagChanges,invalid,terminal,hiddenError,criticError,scoreError,rechecks,changed,
      hybridMismatches:0,shaderHashes:gpu.hashes,xHash:await digest(x),uHash:await digest(u),
      uploadBytes:x.byteLength+u.byteLength,readbackBytes:n*16,
      rustJS:summary(cpu),gpuHybrid:summary(times)};
  } finally {gpu.release();}
}
async function start(){
  const n=Number($("#size").value), power=$("#power").value;
  let device;
  const run=$("#start"),save=$("#save"),report=$("#report"),status=$("#status");
  run.disabled=save.disabled=true;
  delete document.body.dataset.done;
  report.textContent="";
  $("tbody").replaceChildren();
  try {
    if(![16,256,1024].includes(n)) throw Error("Tamanho inválido");
    status.textContent="Identificando adaptador…";
    const adapter=await navigator.gpu?.requestAdapter(power==="default"?{}:{powerPreference:power});
    if(!adapter) throw Error("WebGPU indisponível para esta preferência.");
    const info=adapter.info??{};
    device=await adapter.requestDevice();
    const bytes=await (await fetch("./optimal_control_rust.wasm")).arrayBuffer();
    if(await digest(bytes)!==wasmHash) throw Error("Binário inesperado");
    const frozen=await (await fetch("./critics.json")).arrayBuffer();
    const weights=JSON.parse(new TextDecoder().decode(frozen));
    const weightHash=await digest(frozen);
    if(weightHash!=="6f307c39d7fd7ff83e8fea83a8eab7e603ac1758c98422d473880001afab8b31")
      throw Error("Pesos inesperados");
    const results={schema:"WG-search/1",n,power,wasmHash,weightHash,browser:navigator.userAgent,
      vendor:info.vendor,architecture:info.architecture,device:info.device,description:info.description,
      fallback:info.isFallbackAdapter??adapter.isFallbackAdapter??null,profiles:[]};
    const label=[info.vendor,info.architecture,info.description].filter(Boolean).join(" ")||"Adaptador não identificado";
    $("#adapter").textContent=label;
    const order=[[6,2],[12,4],[20,4]];
    if($("#reverse").checked) order.reverse();
    for(const [d,m] of order){
      status.textContent=`Validando o perfil ${d} × ${m}…`;
      const p=await compare(device,bytes,workload(d,m,n),weights[d]);
      results.profiles.push(p);
      const row=$("tbody").insertRow(),a=p.rustJS.medianMs,b=p.gpuHybrid.medianMs;
      const fmt=x=>x.toLocaleString("pt-BR",{maximumFractionDigits:2});
      for(const v of [d+"×"+m,fmt(a),fmt(b),!a||!b||results.fallback||/swiftshader|llvmpipe/i.test(label)?"—":fmt(a/b)+"×",p.rechecks[1]+"/"+n])
        row.insertCell().textContent=v;
    }
    report.textContent=JSON.stringify(results,null,2);
    status.textContent="Concluído. As decisões híbridas coincidiram com a referência.";
    save.disabled=false;
  } catch(e){status.textContent="Ensaio incompleto"; report.textContent=String(e);$("details").open=true;}
  finally{device?.destroy();run.disabled=false;document.body.dataset.done="yes";}
}
$("#start").onclick=start;
$("#save").onclick=()=>{
  const link=document.createElement("a"), json=$("#report").textContent;
  const {power,n}=JSON.parse(json);
  link.href=URL.createObjectURL(new Blob([json],{type:"application/json"}));
  link.download=`wg-busca-${n}-${power}-${Date.now()}.json`;
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),1500);
};
