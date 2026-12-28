"""Pure anchor-checked derivatives of accepted R80 native observers."""

from pathlib import Path
import importlib.util

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ANCESTOR = ROOT / "tests/performance/webgpu_rva_actor_quality"


def load_ancestor():
    spec = importlib.util.spec_from_file_location("_fused_a2_derive", ANCESTOR / "derive.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def rep(s, a, b):
    if s.count(a) != 1:
        raise ValueError("fused_exact_anchor")
    return s.replace(a, b)


def native_epoch(base):
    s = base.r2_native()
    s = rep(s, "priorClock,rows){", "priorClock,rows,fused=false){")
    old = '  if(audit)expect.push(["dispatch",enc,entries[6],7,16,1,1]);'
    s = rep(
        s,
        old,
        """  if(fused){
    if(audit)expect.push(["dispatch",enc,"actor_audit_pre",3,16,1,1]);
    expect.push(["dispatch",enc,"actor_forward_vjp",1,1,1,1],["dispatch",enc,"actor_fused_step",audit?4:3,1,1,1]);
    continue;
  }
"""
        + old,
    )
    return rep(
        s,
        'expect.push(["dispatch",enc,entries[5],6,22,1,1]);',
        'expect.push(["dispatch",enc,entries[5],fused?2:6,22,1,1]);',
    )


def compose_native(base):
    s = base.compose_native()
    s = rep(
        s,
        "function checkBindings(events,roles,actorIds,layout,audit){",
        "function checkBindings(events,roles,actorIds,layout,audit,fused){",
    )
    old = "const actorB=bindIndices.slice(0,audit?8:6).map((a,i)=>(audit&&i===0?[...a,11]:a).map((j,k)=>[k,actorIds[j-1],0,-1]));"
    s = rep(
        s,
        old,
        """const fusedIndices=[[1,2,3,4,5,7], [3,6,7,9], ...(audit?[[3,7,11]]:[]), [4,6,5,3,8,7,...(audit?[11]:[])]];
 const actorB=(fused?fusedIndices:bindIndices.slice(0,audit?8:6)).map((a,i)=>(audit&&i===0?[...a,11]:a).map((j,k)=>[k,actorIds[j-1],0,-1]));""",
    )
    s = rep(s, "expectedInit, orderHashes) {", "expectedInit, orderHashes, fused) {")
    s = rep(
        s,
        "checkBindings(events,roles,actorIds,layout,audit);",
        "checkBindings(events,roles,actorIds,layout,audit,fused);",
    )
    s = rep(
        s,
        "const pipes=[...layout.pipelines,...entries.slice(0,audit?8:6)];",
        'const pipes=[...layout.pipelines,...(fused?["actor_forward_vjp","actor_pack",...(audit?["actor_audit_pre"]:[]),"actor_fused_step"]:entries.slice(0,audit?8:6))];',
    )
    s = rep(s, "orderHashes[epoch],clock,rows);", "orderHashes[epoch],clock,rows,fused);")
    s = rep(
        s,
        'need(epoch===1&&errors===0&&roles&&writes.length===0&&reads.length===0,"r80_cancel_roster");',
        'need(epoch===2&&errors===0&&roles&&writes.length===0&&reads.length===0,"r80_cancel_roster");',
    )
    s = rep(
        s,
        'need(count(events,"device_destroy")===1,"r80_cancel_device");',
        """need(count(events,"device_destroy")===1,"r80_cancel_device");
      return {native:{...metrics,allocations:newIds.length,deviceDestroyed:1,teacherUploads:0,transferredTeacher:1},epochs};""",
    )
    return s


def worker_body(base):
    s = base.worker_body()
    s = rep(s, "expectedInit,orderHashes);", "expectedInit,orderHashes,fx.experimentalFused);")
    # The exact original opt carries audit and signals; this extra boolean is
    # only the new private F7 capability. No source-training options change.
    s = rep(
        s,
        "rows=fx.rows;witnessSize",
        'check(typeof fx.experimentalFused==="boolean","variant");rows=fx.rows;witnessSize',
    )
    s = rep(
        s,
        "const opt={capacity:C,maxBytes:CAP",
        "const opt={experimentalFusedR80:fx.experimentalFused,capacity:C,maxBytes:CAP",
    )
    s = rep(
        s,
        'onActorProgress:p=>{if(mode==="cancel"&&p.epoch===1){faultHit=true;ctl.abort();}},',
        "onActorProgress:p=>{if(p.epoch===2){faultHit=true;ctl.abort();}},",
    )
    begin = s.index(' if(["bad_pre","cancel","bad_post"].includes(mode)){')
    end = s.index("\n}\nlet lastBlockStart=", begin)
    s = s[:begin] + (HERE / "short_finish.mjs").read_text() + s[end:]
    return s
