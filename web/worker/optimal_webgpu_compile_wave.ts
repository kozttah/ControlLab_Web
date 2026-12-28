/** Private Q01 opening experiment. At most two native compile waits in flight.
 * The owner supplies its existing bounded wait/check; an expired native promise
 * can settle after device destruction but never returns a publishable result.
 */
export async function compileWaves<T,U>(entries:readonly T[],job:(entry:T)=>Promise<U>,publish:(entry:T,result:U)=>void,check:()=>void):Promise<void>{
 const width=2,results:U[]=[];
 for(let i=0;i<entries.length;i+=width){
  check();const wave=entries.slice(i,i+width);
  const settled=await Promise.allSettled(wave.map(async entry=>{check();return job(entry);}));
  const failure=settled.find((r):r is PromiseRejectedResult=>r.status==="rejected");
  if(failure)throw failure.reason;
  check();for(const value of settled)results.push((value as PromiseFulfilledResult<U>).value);
 }
 // Publish the entire group in original order only after every wave succeeds.
 // No await or externally supplied hook between check and these assignments.
 check();for(let i=0;i<entries.length;i++)publish(entries[i],results[i]);
}
export type PrivateSetupMode="serial"|"width2";
export type PrivateSetupProfile=Readonly<{mode:PrivateSetupMode;marks:Readonly<Record<string,number>>}>;
/** Only stage-boundary marks, no mutable callback or timing inside kernels. */
export function privateSetupTimer(mode:PrivateSetupMode|undefined){
 if(mode===undefined)return {mark:(_tag:string)=>{},finish:():PrivateSetupProfile|undefined=>undefined};
 const start=performance.now(),marks:Record<string,number>={start:0};
 return {mark:(tag:string)=>{marks[tag]=performance.now()-start;},
  finish:():PrivateSetupProfile|undefined=>{marks.end=performance.now()-start;return Object.freeze({mode,marks:Object.freeze({...marks})});}};
}
