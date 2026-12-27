import { test } from "node:test";
import assert from "node:assert/strict";
import { splitLeanTrace, verifyLeanTotals } from "./native_observer.mjs";
test("retained boundary separates block and final teacher",()=>{
  const retain=["copy",1,8,0,9,0,28*1632*4];
  const trace=[["new"],retain,["submit",1],["dispatch"],retain,["submit",2],["map"]];
  assert.deepEqual(splitLeanTrace(trace,2,true).map(x=>x.length),[3,3,1]);
  assert.throws(()=>splitLeanTrace(trace,2,false),/extra/);
  assert.throws(()=>splitLeanTrace(trace.slice(0,-1),2,true),/missing/);
  assert.throws(()=>splitLeanTrace(trace,3,true),/retention/);
  assert.throws(()=>splitLeanTrace([retain,retain],1,false),/duplicate/);
});
test("short software no diagnostic readback",()=>{
 const r={teacherChunks:20,teacherDispatches:120,witnessDispatches:20,validatorDispatches:6,minibatches:48,checkpointReads:2,maps:18,diagnosticReads:0,witnessDiagnosticReads:0,buffers:21};
 assert.equal(verifyLeanTotals(r,2),r);
 assert.throws(()=>verifyLeanTotals({...r,diagnosticReads:1},2));
});
