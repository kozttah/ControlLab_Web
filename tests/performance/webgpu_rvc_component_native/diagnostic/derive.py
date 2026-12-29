"""Exact one-cell diagnostic derivation, no edits to A1 Worker or producer."""

from __future__ import annotations

from pathlib import Path
import hashlib


def sha(b):
    return hashlib.sha256(b).hexdigest()


PARENT_SHA = "7a2fcfe82058ca5a320ed66cfddb4ce013c93038678859e956b775c6e2d5807d"


def derive(raw):
    if sha(raw) != PARENT_SHA:
        raise ValueError("parent_worker_pin")
    s = raw.decode()
    changes = (
        (
            "import {install,beginTrace,isSoftware,sha,need} from './native.mjs';",
            "import {install,beginTrace,isSoftware,sha,need} from './native.mjs';\nimport {classify,probe} from './classify.mjs';",
        ),
        (
            "ctl.fill(0,65);validateActorCRolloutReadback(vis,ctl,rows);",
            """const actualCtl=ctl.slice(),prOut=new Uint32Array(data.buffer,86288,56);
  const diagnostic=classify(vis,actualCtl,prOut);
  const observedNet=new Uint8Array(data.buffer,91920,4056);
  diagnostic.networkMatches=same(Array.from(observedNet),Array.from(bytes(writes.network)));
  ctl.fill(0,65);
  let validator='accepted';try{validateActorCRolloutReadback(vis,ctl,rows);}catch(e){need(reason(e)==='invalid_readback','validator_unexpected');validator='invalid_readback';}
  need((validator==='accepted')===(diagnostic.first===null),'classifier_disagreement');""",
        ),
        (
            "result={name:a.name,raw:b64(data),raw_sha256:await sha(data),native:{",
            "result={name:a.name,validator,diagnostic,raw_sha256:await sha(data),native:{",
        ),
        (
            "write_sha256:await Promise.all(trace.writes.map(w=>sha(w.bytes))),errors:trace.errors},faults};",
            """write_sha256:await Promise.all(trace.writes.map(w=>sha(w.bytes))),errors:trace.errors},faults};
  postMessage({diagnostic_phase:'probe',primary:result});
  try{need(6*(footprint+48)+2097152<=96*1024**2,'probe_cap');result.probe=await probe(device,buffs,trace,sha,need);}catch(e){
    const x=e?.message;result.probe={failed:['probe_timeout','probe_compile','probe_readback','probe_chronology','probe_cap'].includes(x)?x:'probe_error'};
  }""",
        ),
        (
            "need(trace.errors===0&&same(events(trace,'destroy').map(x=>x[1]).sort((a,b)=>a-b),Array.from({length:17},(_,i)=>i+1))&&events(trace,'device_destroy').length===1,'native_cleanup');",
            """const allocated=events(trace,'new').length;
 need((allocated===17||allocated===18||allocated===19)&&same(events(trace,'destroy').map(x=>x[1]).sort((a,b)=>a-b),Array.from({length:allocated},(_,i)=>i+1))&&events(trace,'device_destroy').length===1,'native_cleanup');
 result.probe.cleanupAllocations=allocated-17;result.probe.errors=trace.errors;""",
        ),
        (
            "self.onmessage=e=>{run(e.data).then(r=>postMessage({ok:true,result:r}),e=>{const label=e?.message;postMessage({ok:false,label:labels.has(label)?label:reason(e)==='timeout'?'timeout':reason(e)==='invalid_readback'?'readback_invalid':'unknown_worker_error'});});};",
            """let started=false;
 self.onmessage=e=>{if(started||e.data!==9){postMessage({ok:false,label:'diagnostic_roster'});return;}started=true;
 run(9).then(r=>postMessage({ok:true,result:r}),e=>{const label=e?.message;postMessage({ok:false,label:labels.has(label)||['validator_unexpected','classifier_disagreement'].includes(label)?label:reason(e)==='timeout'?'timeout':reason(e)==='invalid_readback'?'readback_invalid':'unknown_worker_error'});});};""",
        ),
    )
    for a, b in changes:
        if s.count(a) != 1:
            raise ValueError("derivation_anchor")
        s = s.replace(a, b)
    # Prove exact reverse restoration in this function, in addition to hash pin.
    reverse = s
    for a, b in reversed(changes):
        if reverse.count(b) != 1:
            raise ValueError("reverse_anchor")
        reverse = reverse.replace(b, a)
    if reverse.encode() != raw:
        raise ValueError("reverse_exact")
    return s.encode()


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    print(sha(derive((root / "worker.mjs").read_bytes())))
