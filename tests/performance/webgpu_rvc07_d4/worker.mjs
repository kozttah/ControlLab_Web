import {capture,replay} from './d4_compile.mjs';
const software=a=>!!a&&/swiftshader/i.test([a.info?.architecture,a.info?.device,a.info?.description,a.info?.vendor].join(' '));
const hash=async s=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(s))),x=>x.toString(16).padStart(2,'0')).join('');
self.onmessage=async({data:mode})=>{let d;try{
 if(!['baseline','omission'].includes(mode)||!isSecureContext||!crossOriginIsolated)throw Error('context');
 const fixture=await (await fetch('/fixture.json',{cache:'no-store'})).json();
 const plan=await capture(fixture,hash,mode);
 const a=await navigator.gpu.requestAdapter();if(!software(a))throw Error('adapter');
 d=await a.requestDevice();let errors=0;d.addEventListener('uncapturederror',()=>errors++);
 const result=await replay(d,plan,mode,r=>postMessage({progress:r}));d.destroy();d=null;
 postMessage({result:{...result,uncaptured:errors}});
 }catch(e){d?.destroy();postMessage({error:['context','adapter'].includes(e?.message)?e.message:'other'});}
};
