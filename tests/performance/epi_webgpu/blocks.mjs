import {evaluate} from "./evaluation.mjs";

// Independent comparison of fixed-policy evaluation only.
// Speeds scale with the grid, keeping the number of sweeps constant.
export async function blocks(device,side,check=()=>{},repetitions=3) {
  if(![64,128,256].includes(side)) throw RangeError("Malha");
  const count=side*side, actions=new Float32Array(4*count);
  const exact=new Float32Array(2*count);
  for(let i=0;i<count;i++) for(let p=0;p<2;p++) {
    const x=i%side,y=Math.floor(i/side),speed=side/(p?8:16);
    actions.set([-Math.min(x,speed),-Math.min(y,speed)],4*i+2*p);
    const t=Math.ceil(Math.max(x,y)/speed);
    exact[2*i+p]=t/(1+t);
  }
  const U=GPUBufferUsage;
  const input=device.createBuffer({size:actions.byteLength,usage:U.COPY_DST|U.STORAGE});
  const read=device.createBuffer({size:exact.byteLength,usage:U.COPY_DST|U.MAP_READ});
  const samples=[];
  const hashes=new Set();
  try {
    device.queue.writeBuffer(input,0,actions);
    await device.queue.onSubmittedWorkDone();
    const order=[1,8,16,32];
    for(let rep=0;rep<=repetitions;rep++) {
      for(const block of order) {
        check(rep,block);
        const start=performance.now();
        const r=await evaluate(device,input,{nx:side,ny:side,origin:true,policies:2,block,
          tolerance:0,maxSweeps:37,budgetBytes:8*1024*1024});
        const ms=performance.now()-start;
        try {
          const enc=device.createCommandEncoder();
          enc.copyBufferToBuffer(r.values,0,read,0,exact.byteLength);
          device.queue.submit([enc.finish()]);
          await read.mapAsync(GPUMapMode.READ);
          const data=new Float32Array(read.getMappedRange()).slice();
          read.unmap();
          let error=0;
          for(let i=0;i<data.length;i++) error=Math.max(error,Math.abs(data[i]-exact[i]));
          const hash=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",data)),
            v=>v.toString(16).padStart(2,"0")).join("");
          hashes.add(hash);
          if(!(error<2e-6) || r.sweeps!==17 || !r.converged || r.reads!==Math.ceil(17/block))
            throw Error("Falha na referência analítica, bloco "+block);
          samples.push({rep,block,ms,error,hash,sweeps:r.sweeps,reads:r.reads,
            submitted:r.submitted,residualBytes:4*r.submitted,bufferBytes:r.required+actions.byteLength});
        } finally {r.destroy();}
      }
      order.push(order.shift());
    }
    const medians={};
    for(const b of order) {
      const a=samples.filter(r=>r.block===b && r.rep>0).map(r=>r.ms).sort((x,y)=>x-y);
      medians[b]=a[Math.floor(a.length/2)];
    }
    return {count,samples,medians,identical:hashes.size===1};
  } finally {input.destroy();read.destroy();}
}
