/** Private R80 experimental kernel assembly.
 * Reuse exact accepted scalar WGSL function bodies, not a second mathematical
 * implementation. One workgroup synchronizes all parameter lanes between
 * ordered row sums, the single decision, disjoint Adam updates and advance.
 * Forward/VJP remains a separate dispatch and audit-pre remains unchanged.
 */
type StockPrograms=Readonly<Record<string,string>>;
function splitEntry(program:string,name:string,signature:string):[string,string]{
 const marker=`fn ${name}(${signature}){`;
 const start=program.indexOf(marker);
 if(start<0||program.indexOf(marker,start+marker.length)>=0||!program.trimEnd().endsWith("}"))throw Error("fused stock entry changed");
 return [program.slice(0,start),program.slice(start+marker.length,program.lastIndexOf("}"))];
}
/** Fixed R-only P338/B64. Inputs must be the actual stock shader roster from
 * prepareActorRShaders; no caller-supplied model or WGSL enters the route. */
export function prepareActorRFusedShader(stock:StockPrograms,audit:boolean):string{
 const [reduceHead,reduceBody]=splitEntry(stock.actor_reduce,"actor_reduce","@builtin(global_invocation_id) id:vec3u");
 const [,decideBody]=splitEntry(stock.actor_decide,"actor_decide","");
 const [,adamBody]=splitEntry(stock.actor_adam,"actor_adam","@builtin(global_invocation_id) id:vec3u");
 const [,advanceBody]=splitEntry(stock.actor_advance,"actor_advance","");
 const preludeAt=reduceHead.indexOf("fn count()->u32{"),preludeEnd=reduceHead.lastIndexOf("@compute ");
 if(preludeAt<0||preludeEnd<=preludeAt)throw Error("fused stock prelude changed");
 const prelude=reduceHead.slice(preludeAt,preludeEnd);
 let auditCode="";
 if(audit){
  const [head,body]=splitEntry(stock.actor_audit_post,"actor_audit_post","@builtin(global_invocation_id) id:vec3u");
  const a=head.indexOf("fn cell()->u32{"),b=head.lastIndexOf("@compute ");
  if(a<0||b<=a)throw Error("fused stock audit prelude changed");
  auditCode=head.slice(a,b)+`fn audit_post_one(id:vec3u){${body}}\n`;
 }
 return `
@group(0) @binding(0) var<storage,read> grad:array<f32>;
@group(0) @binding(1) var<storage,read_write> summed:array<f32>;
@group(0) @binding(2) var<storage,read> row_stats:array<f32>;
@group(0) @binding(3) var<storage,read_write> net:array<f32>;
@group(0) @binding(4) var<storage,read> corrections:array<f32>;
@group(0) @binding(5) var<storage,read_write> pr:array<atomic<u32>>;
${audit?"@group(0) @binding(6) var<storage,read_write> witness:array<u32>;":""}
${prelude}
fn reduce_one(id:vec3u){${reduceBody}}
fn decide_once(){${decideBody}}
fn adam_one(id:vec3u){${adamBody}}
fn advance_once(){${advanceBody}}
${auditCode}
@compute @workgroup_size(64) fn actor_fused_step(@builtin(local_invocation_index) lane:u32){
 // No invocation exits the entry point early. Sticky errors return only
 // from helper functions, so every lane reaches every uniform barrier.
 for(var i=lane;i<338u;i+=64u){reduce_one(vec3u(i,0u,0u));}
 storageBarrier();
 if(lane==0u){decide_once();}
 storageBarrier();
 for(var i=lane;i<338u;i+=64u){adam_one(vec3u(i,0u,0u));}
 storageBarrier();
 ${audit?`for(var i=lane;i<1014u;i+=64u){audit_post_one(vec3u(i,0u,0u));}
 storageBarrier();`:""}
 if(lane==0u){advance_once();}
}
`;
}
