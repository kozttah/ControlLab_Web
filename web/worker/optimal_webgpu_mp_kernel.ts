import type { WebGpuProbeEnvironment } from "./optimal_webgpu_capability.ts";
type Adapter=NonNullable<Awaited<ReturnType<NonNullable<WebGpuProbeEnvironment["gpu"]>["requestAdapter"]>>>;
type Device=Awaited<ReturnType<Adapter["requestDevice"]>>;
type Buffer=ReturnType<Device["createBuffer"]>;
type Pipeline=Awaited<ReturnType<Device["createComputePipelineAsync"]>>;
export type MPReason="adapter_unavailable"|"unsupported_profile"|"resource_limit"|"device_lost"|"timeout"|"invalid_readback";
const MAX_BYTES=256*1024**2, MAX_ROWS=1<<20;
type Node={opcode:number;a:number;b:number;c:number;op:string};
type Descriptor={states:unknown;commands:unknown;critic_hash:string;model:{ir:{nodes:Node[];outputs:number[];symbols:string[];digest:string};dt:number;substeps:number;params:unknown[];[key:string]:unknown}};
function vector(value:unknown,n:number):Float32Array {
  const arr=ArrayBuffer.isView(value)||Array.isArray(value)?Array.from(value as ArrayLike<unknown>):[];
  if(arr.length!==n||!arr.every(x=>typeof x==="number"&&Number.isFinite(x)&&Number.isFinite(Math.fround(x))))throw Error("shape");
  return Float32Array.from(arr as number[]);
}
function matrix(value:unknown,cols:number):Float32Array {
  if(!Array.isArray(value)||value.length===0||value.length>MAX_ROWS)throw Error("matrix");
  const result=new Float32Array(value.length*cols);
  value.forEach((row,i)=>result.set(vector(row,cols),i*cols));return result;
}
const expr=(op:Node,i:number,previous:Node[],nx:number,nu:number)=>{
  const ref=(j:number)=>{if(!Number.isInteger(j)||j<0||j>=i)throw Error("node");return "v"+j;};
  switch(op.opcode){
  case 0:if(!Number.isFinite(op.c)||!Number.isFinite(Math.fround(op.c)))throw Error("const");return "model["+i+"u]";
  case 1:if(!Number.isInteger(op.a)||op.a<0||op.a>=nx+nu)throw Error("symbol");return op.a<nx?"x["+op.a+"u]":"u["+ (op.a-nx)+"u]";
  case 2:return ref(op.a);
  case 3:return "-"+ref(op.a);
  case 4:return ref(op.a)+"+"+ref(op.b);
  case 5:return ref(op.a)+"-"+ref(op.b);
  case 6:return ref(op.a)+"*"+ref(op.b);
  case 7:if(previous[op.b]?.opcode!==0||Math.fround(previous[op.b].c)===0)throw Error("division");return ref(op.a)+"/"+ref(op.b);
  case 9:return "sin("+ref(op.a)+")";
  default:throw Error("op");
  }
};
export function prepareMP(desc:Descriptor) {
  const nx=desc.model.ir.outputs.length,nu=desc.model.ir.symbols.length-nx;
  if(![[6,2],[12,4],[20,8]].some(([a,b])=>nx===a&&nu===b)||desc.model.substeps!==1||!Number.isFinite(desc.model.dt)||desc.model.dt<=0||desc.model.dt>1)throw Error("profile");
  const nodes=desc.model.ir.nodes; if(!Array.isArray(nodes)||!nodes.length||nodes.length>512)throw Error("nodes");
  // Large expression graphs produced hundreds of inlined early exits in RK4.
  // For the 20-state profile only, retain *every* node's finite check while
  // accumulating an integer invalid flag and sanitizing an invalid value
  // before downstream nodes consume it. The final guard rejects the stage.
  // Finite values, including signed zero, are passed through unchanged.
  const deferredGuard=nx===20;
  const flow=nodes.map((node,i)=>{
    const rhs=expr(node,i,nodes,nx,nu);
    if(!deferredGuard)return "let v"+i+"="+rhs+"; if(!finite(v"+i+")){ return bad_state(); }";
    return `let raw${i}=${rhs}; let ok${i}=finite(raw${i}); invalid=invalid|select(1u,0u,ok${i}); let v${i}=select(0.,raw${i},ok${i});`;
  }).join("\n");
  const outputs=desc.model.ir.outputs.map(o=>{if(!Number.isInteger(o)||o<0||o>=nodes.length)throw Error("output");return "v"+o;});
  // Validate the same row vectors, but write directly to the final interleaved
  // input instead of materializing two full temporary flattened matrices.
  const states=desc.states,commands=desc.commands;
  if(!Array.isArray(states)||states.length===0||states.length>MAX_ROWS)throw Error("matrix");
  if(!Array.isArray(commands)||commands.length!==states.length)throw Error("commands");
  const rows=states.length,input=new Float32Array(rows*(nx+nu)+2);input[0]=rows;
  states.forEach((row,r)=>input.set(vector(row,nx),2+r*(nx+nu)));
  commands.forEach((row,r)=>input.set(vector(row,nu),2+r*(nx+nu)+nx));
  let offset=nodes.length;const bounds:Record<string,number>={};
  const modelData:number[]=nodes.map(n=>n.opcode===0?n.c:0);
  for(const k of ["state_lower","state_upper","target_lower","target_upper","center","scale","action_lower","action_upper"]){bounds[k]=offset;const val=vector(desc.model[k],k.startsWith("action")?nu:nx);modelData.push(...val);offset+=val.length;}
  for(let i=0;i<nx;i++)if(!(modelData[bounds.scale+i]>0))throw Error("scale");
  const dt=offset++;modelData.push(desc.model.dt);
  const layers=[nx,14,14,1], w:number[]=[],b:number[]=[];
  if(!Array.isArray(desc.model.params)||desc.model.params.length!==6)throw Error("params");
  for(let l=0;l<3;l++){w.push(offset);const p=matrix(desc.model.params[2*l],layers[l+1]);if(p.length!==layers[l]*layers[l+1])throw Error("weights");modelData.push(...p);offset+=p.length;b.push(offset);const q=vector(desc.model.params[2*l+1],layers[l+1]);modelData.push(...q);offset+=q.length;}
  const bd=(k:string)=>"model["+bounds[k]+"u+i]";
  const shader=`
@group(0) @binding(0) var<storage,read> data:array<f32>;
@group(0) @binding(1) var<storage,read> model:array<f32>;
@group(0) @binding(2) var<storage,read_write> result:array<f32>;
alias State=array<f32,${nx}>; alias Action=array<f32,${nu}>;
struct FlowResult { value:State, valid:bool, }
struct TailResult { value:f32, valid:bool, }
fn finite(v:f32)->bool{return (bitcast<u32>(v)&0x7f800000u)!=0x7f800000u;}
// Invalid arithmetic is carried explicitly, never by a constant NaN/Inf.
fn bad_state()->FlowResult {var a:State;return FlowResult(a,false);}
fn flow(x:State,u:Action)->FlowResult{${deferredGuard?"var invalid=0u;\n":""}${flow}\n${deferredGuard?"if(invalid!=0u){return bad_state();}\n":""}return FlowResult(State(${outputs.join(",")}),true);}
fn advance(x:State,k:State,h:f32)->State{var z:State;for(var i=0u;i<${nx}u;i++){z[i]=x[i]+h*k[i];}return z;}
fn distance(x:State)->f32{var d=1e20;for(var i=0u;i<${nx}u;i++){if(!finite(x[i])){return -1e20;}d=min(d,min(x[i]-${bd("state_lower")},${bd("state_upper")}-x[i])/${bd("scale")});}return d;}
fn state_margin(x:State)->f32{var d=1e20;for(var i=0u;i<${nx}u;i++){if(!finite(x[i])){return 0.;}d=min(d,min(abs(x[i]-${bd("state_lower")}),abs(${bd("state_upper")}-x[i]))/${bd("scale")});}return d;}
fn target_margin(x:State)->f32{var d=1e20;for(var i=0u;i<${nx}u;i++){d=min(d,min(abs(x[i]-${bd("target_lower")}),abs(${bd("target_upper")}-x[i]))/${bd("scale")});}return d;}
fn target_dist(x:State)->f32{var d=1e20;for(var i=0u;i<${nx}u;i++){d=min(d,min(x[i]-${bd("target_lower")},${bd("target_upper")}-x[i])/${bd("scale")});}return d;}
fn tail(y:State)->TailResult{var h:array<f32,14>;var k:array<f32,14>;
for(var j=0u;j<14u;j++){var v=model[${b[0]}u+j];for(var i=0u;i<${nx}u;i++){v+=((y[i]-${bd("center")})/${bd("scale")})*model[${w[0]}u+i*14u+j];}if(!finite(v)){return TailResult(0.,false);}h[j]=max(0.,v);}
for(var j=0u;j<14u;j++){var v=model[${b[1]}u+j];for(var i=0u;i<14u;i++){v+=h[i]*model[${w[1]}u+i*14u+j];}if(!finite(v)){return TailResult(0.,false);}k[j]=max(0.,v);}
var v=model[${b[2]}u];for(var i=0u;i<14u;i++){v+=k[i]*model[${w[2]}u+i];}if(!finite(v)){return TailResult(0.,false);}let t=exp(-abs(v));return TailResult(select(t/(1.+t),1./(1.+t),v>=0.),true);}
@compute @workgroup_size(64) fn main(@builtin(global_invocation_id) id:vec3u){
let r=id.x;if(r>=u32(data[0])){return;}let p=2u+r*${nx+nu}u;let o=r*${8+nx}u;
var x:State;var u:Action;var good=true;for(var i=0u;i<${nx}u;i++){x[i]=data[p+i];}for(var i=0u;i<${nu}u;i++){u[i]=data[p+${nx}u+i];good=good&&u[i]>=${bd("action_lower")}&&u[i]<=${bd("action_upper")};}
var y=x;var dm=state_margin(x);var tm=target_margin(x);var ok=good&&distance(x)>=0.;var f=true;let t=model[${dt}u];
if(ok&&target_dist(x)<0.){
 let a=flow(x,u);
 if(!a.valid){ok=false;f=false;}else{
  let s2=advance(x,a.value,t/2.);let d2=distance(s2);dm=min(dm,state_margin(s2));ok=d2>=0.;f=d2!=-1e20;
  if(ok){let b=flow(s2,u);
   if(!b.valid){ok=false;f=false;}else{
    let s3=advance(x,b.value,t/2.);let d3=distance(s3);dm=min(dm,state_margin(s3));ok=d3>=0.;f=d3!=-1e20;
    if(ok){let c=flow(s3,u);
     if(!c.valid){ok=false;f=false;}else{
      let s4=advance(x,c.value,t);let d4=distance(s4);dm=min(dm,state_margin(s4));ok=d4>=0.;f=d4!=-1e20;
      if(ok){let d=flow(s4,u);
       if(!d.valid){ok=false;f=false;}else{
        for(var i=0u;i<${nx}u;i++){y[i]=x[i]+t*(a.value[i]/6.+b.value[i]/3.+c.value[i]/3.+d.value[i]/6.);}let dy=distance(y);dm=min(dm,state_margin(y));ok=dy>=0.;f=dy!=-1e20;
       }
      }
     }
    }
   }
  }
 }
}
var g=0.;var wv=0.;var score=1.;
if(ok){let td=target_dist(y);tm=min(tm,target_margin(y));if(target_dist(x)>=0.){ok=false;f=false;}else{
 g=t;
 if(td<0.){let tv=tail(y);wv=tv.value;if(!tv.valid||!finite(wv)){ok=false;f=false;}}
 if(ok){let c=g*(1.-wv);score=(wv+c)/(1.+c);}
}}
if(!ok){y=x;g=0.;wv=0.;score=1.;} if(!f){dm=0.;tm=0.;}
result[o]=score;result[o+1u]=dm;result[o+2u]=tm;result[o+3u]=select(0.,1.,ok);result[o+4u]=select(0.,1.,f);result[o+5u]=f32(r^u32(data[1u]));result[o+6u]=g;result[o+7u]=wv;for(var i=0u;i<${nx}u;i++){result[o+8u+i]=y[i];}
}`;
  const model=new Float32Array(modelData);
  return {shader,input,model,rows,nx,outputBytes:rows*(8+nx)*4, modelKey:desc.model.ir.digest+":"+desc.critic_hash+":"+Array.from(model).join(",")};
}
function quiet(f:()=>void){try{f();}catch{/* cleanup */}}
export class MPGpu {
  private device?:Device;private pipeline?:Pipeline;private code="";private key="";
  // Bind-group layout and buffers remain valid across sequential submissions.
  // Drop this reference before replacing any constituent GPU object.
  private bindGroup:unknown=undefined;
  private input?:Buffer;private output?:Buffer;private staging?:Buffer;private weights?:Buffer;
  private inputCap=0;private outputCap=0;private weightCap=0;private lost=false;private stopped=false;private activeLoss?:()=>void;private serial=0;
  public counters={submissions:0,readbacks:0,rows:0,uploadBytes:0,downloadBytes:0,prepareMs:0,submitMapMs:0,setupMs:0,peakBufferBytes:0,pipelineCreates:0,pipelineReuses:0,bindGroupCreates:0,bindGroupReuses:0,modelUploads:0,modelReuses:0};
  constructor(privateEnv?:WebGpuProbeEnvironment){this.env=privateEnv;}
  private env?:WebGpuProbeEnvironment;
  close(){if(this.stopped)return;this.stopped=true;this.bindGroup=undefined;for(const buf of [this.input,this.output,this.staging,this.weights])quiet(()=>buf?.destroy());quiet(()=>this.device?.destroy());this.input=this.output=this.staging=this.weights=undefined;this.device=undefined;this.pipeline=undefined;this.inputCap=this.outputCap=this.weightCap=0;}
  async run(desc:Descriptor,signal:AbortSignal,maxBytes:number,timeoutMs=10000):Promise<{reason:MPReason|null;observation:Float32Array|null;submitted:boolean;readback:boolean}>{
    const fail=(reason:MPReason)=>({reason,observation:null,submitted,readback});
    let submitted=false,readback=false, mapped=false,scopes=0;let phase:MPReason="unsupported_profile";
    if(this.stopped||this.lost)return fail("device_lost");
    let timer:ReturnType<typeof setTimeout>|undefined;let abort=()=>{};
    let stopReason:MPReason|undefined;
    const termination=new Promise<never>((_,reject)=>{abort=()=>{stopReason="timeout";reject(Error("abort"));};timer=setTimeout(abort,timeoutMs);});
    void termination.catch(()=>undefined);signal.addEventListener("abort",abort,{once:true});
    const wait=async<T>(p:Promise<T>)=>Promise.race([p,termination]);
    const setup=()=>performance.now();
    try{
      if(signal.aborted)return fail("timeout");
      const start=setup();const estimatedRows=Array.isArray(desc.states)?desc.states.length:0;const nx=desc.model?.ir?.outputs?.length??0;const nu=(desc.model?.ir?.symbols?.length??0)-nx;
      if(!Number.isSafeInteger(maxBytes)||maxBytes<1||maxBytes>MAX_BYTES||estimatedRows<1||estimatedRows>MAX_ROWS||estimatedRows*4*(nx+nu+8+nx)*8>maxBytes)return fail("resource_limit");
      const p=prepareMP(desc);this.counters.prepareMs+=setup()-start;
      if(!Number.isSafeInteger(maxBytes)||maxBytes<1||maxBytes>MAX_BYTES||8*(p.input.byteLength+p.model.byteLength+p.outputBytes)>maxBytes)return fail("resource_limit");
      phase="adapter_unavailable";const st=setup();
      if(!this.device){if(this.env&&(!this.env.dedicatedWorker||!this.env.secureContext))return fail(phase);const gpu=this.env?this.env.gpu:(typeof navigator==="undefined"?undefined:(navigator as unknown as {gpu?:WebGpuProbeEnvironment["gpu"]}).gpu);if(!gpu)return fail(phase);const adapter=await wait(gpu.requestAdapter());if(!adapter)return fail(phase);
        const d=await wait(adapter.requestDevice().then(v=>{if(this.stopped)quiet(()=>v.destroy());return v;}));this.device=d;const onLoss=()=>{this.lost=true;this.activeLoss?.();};void d.lost.then(onLoss,onLoss);}
      const d=this.device,limits=d.limits;this.activeLoss=abort;phase="resource_limit";
      const cap=Math.max(p.input.byteLength,p.outputBytes,p.model.byteLength);
      if(cap>limits.maxBufferSize||cap>limits.maxStorageBufferBindingSize||Math.ceil(p.rows/64)>limits.maxComputeWorkgroupsPerDimension||limits.maxStorageBuffersPerShaderStage<3||limits.maxComputeInvocationsPerWorkgroup<64||limits.maxComputeWorkgroupSizeX<64)return fail(phase);
      const futureInput=Math.max(this.inputCap,p.input.byteLength),futureOutput=Math.max(this.outputCap,p.outputBytes),futureWeight=Math.max(this.weightCap,p.model.byteLength);
      if(futureInput+2*futureOutput+futureWeight+4*(p.input.byteLength+p.model.byteLength+p.outputBytes)>maxBytes)return fail("resource_limit");
      phase="invalid_readback";for(const scope of ["internal","out-of-memory","validation"] as const){d.pushErrorScope(scope);scopes++;}
      if(!this.pipeline||this.code!==p.shader){this.bindGroup=undefined;this.pipeline=await wait(d.createComputePipelineAsync({layout:"auto",compute:{module:d.createShaderModule({code:p.shader}),entryPoint:"main"}}));this.code=p.shader;this.counters.pipelineCreates++;}
      else this.counters.pipelineReuses++;
      const q=d.queue as Device["queue"]&{writeBuffer(b:Buffer,o:number,data:ArrayBuffer):void};
      if(p.input.byteLength>this.inputCap){this.bindGroup=undefined;quiet(()=>this.input?.destroy());this.input=d.createBuffer({size:p.input.byteLength,usage:0x80|8});this.inputCap=p.input.byteLength;}
      if(p.outputBytes>this.outputCap){this.bindGroup=undefined;quiet(()=>this.output?.destroy());quiet(()=>this.staging?.destroy());this.output=d.createBuffer({size:p.outputBytes,usage:0x80|4});this.staging=d.createBuffer({size:p.outputBytes,usage:1|8});this.outputCap=p.outputBytes;}
      if(p.model.byteLength>this.weightCap){this.bindGroup=undefined;quiet(()=>this.weights?.destroy());this.weights=d.createBuffer({size:p.model.byteLength,usage:0x80|8});this.weightCap=p.model.byteLength;this.key="";}
      this.counters.peakBufferBytes=Math.max(this.counters.peakBufferBytes,this.inputCap+2*this.outputCap+this.weightCap);
      if(this.counters.peakBufferBytes+4*(p.input.byteLength+p.model.byteLength+p.outputBytes)>maxBytes)return fail("resource_limit");
      if(this.key!==p.modelKey){q.writeBuffer(this.weights!,0,p.model.buffer as ArrayBuffer);this.counters.uploadBytes+=p.model.byteLength;this.key=p.modelKey;this.counters.modelUploads++;}
      else this.counters.modelReuses++;
      if(++this.serial>=1<<24)return fail("resource_limit");p.input[1]=this.serial;
      q.writeBuffer(this.input!,0,p.input.buffer as ArrayBuffer);this.counters.uploadBytes+=p.input.byteLength;
      if(this.bindGroup===undefined){
        this.bindGroup=d.createBindGroup({layout:this.pipeline.getBindGroupLayout(0),entries:[this.input!,this.weights!,this.output!].map((buffer,binding)=>({binding,resource:{buffer}}))});
        this.counters.bindGroupCreates++;
      }else this.counters.bindGroupReuses++;
      const bind=this.bindGroup;
      const encoder=d.createCommandEncoder(),pass=encoder.beginComputePass();pass.setPipeline(this.pipeline);pass.setBindGroup(0,bind);pass.dispatchWorkgroups(Math.ceil(p.rows/64));pass.end();encoder.copyBufferToBuffer(this.output!,0,this.staging!,0,p.outputBytes);
      this.counters.setupMs+=setup()-st;const time=setup();d.queue.submit([encoder.finish()]);submitted=true;this.counters.submissions++;
      await wait(this.staging!.mapAsync(1,0,p.outputBytes));mapped=true;this.counters.submitMapMs+=setup()-time;
      const observed=new Float32Array(this.staging!.getMappedRange(0,p.outputBytes)).slice();this.staging!.unmap();mapped=false;this.counters.downloadBytes+=observed.byteLength;
      while(scopes){scopes--;if(await wait(d.popErrorScope()))return fail(phase);}
      if(signal.aborted||this.lost||observed.byteLength!==p.outputBytes)return fail(this.lost?"device_lost":"timeout");
      for(let r=0;r<p.rows;r++){const i=r*(8+p.nx);if(observed[i+5]!== (r^this.serial)||![0,1].includes(observed[i+3])||![0,1].includes(observed[i+4]))return fail(phase);}
      if(!observed.every(Number.isFinite))return fail(phase);
      for(let r=0;r<p.rows;r++)observed[r*(8+p.nx)+5]=r;
      readback=true;this.counters.readbacks++;this.counters.rows+=p.rows;return {reason:null,observation:observed,submitted,readback};
    }catch{phase=this.lost?"device_lost":stopReason??phase;return fail(phase);}
    finally{this.activeLoss=undefined;if(timer)clearTimeout(timer);signal.removeEventListener("abort",abort);if(mapped)quiet(()=>this.staging?.unmap());while(scopes){scopes--;quiet(()=>{void this.device?.popErrorScope().catch(()=>undefined);});}if(!readback){this.bindGroup=undefined;if(submitted||phase==="device_lost"||stopReason!==undefined)this.close();}}
  }
}
