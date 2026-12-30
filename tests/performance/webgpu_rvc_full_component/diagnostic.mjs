// Full frozen corrected component diagnostic. No raw exception strings, payloads or adapter data.
export const ARMS = ['setup','rb','c','shared','comparison'];
export const CASES = ['none','rb_valid','c_valid','rb_revisit','c_empty','c_empty_late','c_last_tile','c_sticky','c_bad_cursor','c_bad_chunk','c_bad_count','c_nan_count','wrong_phase','rb_bad_0','rb_bad_1','rb_bad_2','rb_bad_3','rb_nan_input'];
export const STAGES = ['start','secure_worker','install','fixture','adapter','device','prepare_selective','prepare_shader','scope_push','allocate','phase_write','module','compile_info','layout','bind','pipeline','deadline','model_write','case_write','encode','dispatch','copy','submit','map','read','unmap','validate','hash','scope_pop','uncaptured','cleanup','verify_trace','phase_compare','positive_compare','reference_validator','result_hash','complete'];
const CLASSES = ['Error','TypeError','RangeError','ReferenceError','DOMException','OperationError','AbortError','InvalidStateError','GPUValidationError','GPUOutOfMemoryError','GPUInternalError','GPUPipelineError','Unknown'];
const EVENTS = ['none','device','new','destroy','device_destroy','module','compile_info','pipeline','sync_pipeline','bind','write','encoder','dispatch','indirect','copy','submit','map','range','unmap'];
const COUNTS = EVENTS.filter(x=>x!=='none');
const CLEAN = ['scope','unmap','buffer','device'];
const CODES = ['unclassified','secure_worker','native_method','software','cell','compile_info_timeout','compile_info','pipeline_timeout','init_deadline','map_timeout','actual_map','control','no_write','failed_sentinel','tail','gpu_validation','gpu_uncaptured','phase_immutable','pipeline_identity','dispatch_identity','cleanup','same_phase_positive','trace_bound','native_identity','one_device','pass','bind_index','dispatch','cleanup_scope_timeout',...CASES.slice(1).map(x=>'bitwise_'+x)];
const bounded = n => Number.isInteger(n)&&n>=0&&n<=4096?n:0;
const select=(raw,list,fallback)=>list.includes(raw)?raw:fallback;
function classify(err) {
 let name='Unknown',label='unclassified';
 // Match exact public tokens only; never copy arbitrary exception text.
 try{name=select(err?.name,CLASSES,'Unknown');}catch{}
 try{label=select(err?.message,CODES,'unclassified');}catch{}
 const category=label.endsWith('_timeout')?'timeout':label==='gpu_validation'||label==='compile_info'||name==='GPUValidationError'||name==='GPUPipelineError'?'validation':name==='GPUOutOfMemoryError'?'memory':name==='GPUInternalError'?'device':label==='unclassified'?'exception':'invariant';
 return {class:name,category,code:label};
}
export class Diagnostic {
 constructor(emit=()=>{}) {
  this.emit=emit;this.arm='setup';this.stage='start';this.case='none';this.trace=null;this.sequence=0;
  this.primary=null;this.cleanup=Object.fromEntries(CLEAN.map(k=>[k,{attempt:0,success:0,failed:0}]));
  this.finished={};
 }
 snapshot(){
  const events=this.trace?.events??[],counts=Object.fromEntries(COUNTS.map(k=>[k,bounded(events.filter(e=>e[0]===k).length)]));
  return {schema:'rvc-full-component-progress/1',sequence:++this.sequence,arm:this.arm,stage:this.stage,case:this.case,
   last_event:select(events.at(-1)?.[0],EVENTS,'none'),counts,uncaptured:bounded(this.trace?.errors??0),
   primary:this.primary,cleanup:structuredClone(this.cleanup),finished:structuredClone(this.finished)};
 }
 publish(){const s=this.snapshot();this.emit(s);return s;}
 begin(arm,trace=null){this.arm=select(arm,ARMS,'setup');this.trace=trace;this.case='none';this.stage='start';this.cleanup=Object.fromEntries(CLEAN.map(k=>[k,{attempt:0,success:0,failed:0}]));this.publish();}
 mark(stage){this.stage=select(stage,STAGES,'start');this.publish();}
 item(id){this.case=select(id,CASES,'none');}
 fail(err){if(!this.primary)this.primary={arm:this.arm,stage:this.stage,case:this.case,...classify(err)};this.publish();}
 async dispose(key,fn){
  const c=this.cleanup[key];c.attempt++;this.publish();
  try{await fn();c.success++;}catch(err){c.failed++;if(!this.primary)this.fail(err);}
  this.publish();
 }
 finish(){const s=this.snapshot();this.finished[this.arm]={counts:s.counts,uncaptured:s.uncaptured,cleanup:s.cleanup};this.publish();}
}
