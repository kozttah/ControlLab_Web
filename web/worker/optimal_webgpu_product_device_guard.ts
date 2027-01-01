/** Guard the actual training device after the independent probe has released
 * its own scopes. No uncaptured or scoped native error can publish a result.
 */
import type { Device } from "./optimal_webgpu_rvi_kernel.ts";
import { RVIError } from "./optimal_webgpu_rvi_kernel.ts";

type ScopedDevice=Device & {
 pushErrorScope(filter:"internal"|"out-of-memory"|"validation"):void;
 popErrorScope():Promise<unknown>;
 addEventListener(type:"uncapturederror",callback:(event:{preventDefault?:()=>void})=>void):void;
 removeEventListener(type:"uncapturederror",callback:(event:{preventDefault?:()=>void})=>void):void;
};
export function guardProductTrainingDevice(device:Device,signal:AbortSignal,onError:()=>void){
 const gpu=device as ScopedDevice;
 let closed=false,remaining=0,reason:"device_lost"|"compute_failed"|undefined;
 let rejectPending:((error:RVIError)=>void)|undefined;
 const mark=(code:typeof reason)=>{
   if(closed||reason||!code)return;
   reason=code;rejectPending?.(new RVIError(code));onError();
 };
 const uncaptured=(event:{preventDefault?:()=>void})=>{event.preventDefault?.();mark("compute_failed");};
 const lost=()=>mark("device_lost");
 const cancel=()=>rejectPending?.(new RVIError("cancelled"));
 const check=()=>{if(reason)throw new RVIError(reason);if(signal.aborted)throw new RVIError("cancelled");};
 const close=()=>{
   if(closed)return;
   closed=true;
   gpu.removeEventListener("uncapturederror",uncaptured);
   signal.removeEventListener("abort",cancel);
   while(remaining>0){remaining--;try{void gpu.popErrorScope().catch(()=>undefined);}catch{/* lost */}}
 };
 if(typeof gpu.addEventListener!=="function"||typeof gpu.removeEventListener!=="function"||
   typeof gpu.pushErrorScope!=="function"||typeof gpu.popErrorScope!=="function")throw new RVIError("compute_failed");
 try{
   gpu.addEventListener("uncapturederror",uncaptured);
   signal.addEventListener("abort",cancel,{once:true});
   void gpu.lost.then(lost,lost);
   check();
   for(const filter of ["internal","out-of-memory","validation"] as const){gpu.pushErrorScope(filter);remaining++;}
 }catch(error){close();throw error;}
 return {
   get reason(){return reason;},
   check,
   async finish(){
     check();
     while(remaining>0){
       const aborted=new Promise<never>((_r,reject)=>{rejectPending=reject;});
       void aborted.catch(()=>undefined);
       let timer:ReturnType<typeof setTimeout>|undefined;
       try{
         remaining--;
         const pending=gpu.popErrorScope();
         const timeout=new Promise<never>((_r,reject)=>{timer=setTimeout(()=>reject(new RVIError("timeout")),5000);});
         if(await Promise.race([pending,aborted,timeout]))mark("compute_failed");
         check();
       }finally{rejectPending=undefined;if(timer!==undefined)clearTimeout(timer);}
     }
     // Allow a queued uncaptured error/device-lost event to be observed
     // before sealing a public result.
     await new Promise<void>(resolve=>setTimeout(resolve,0));
     check();
   },
   close,
 };
}
