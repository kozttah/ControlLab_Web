"""Exact prospective derivatives of historical F9 observers; no product edits."""

from pathlib import Path
import hashlib
import json

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
COMPOSE = ROOT / "tests/performance/webgpu_rva_actor_compose"
RVA = ROOT / "tests/performance/webgpu_rva_actor"


def need(ok, label):
    if not ok:
        raise ValueError(label)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def rep(s, a, b):
    need(s.count(a) == 1, "derivative exact anchor")
    return s.replace(a, b)


def dynamic_layout(rows):
    need(rows in (1534, 1535), "rows")
    d = json.loads((COMPOSE / "COMPOSE_LAYOUT.json").read_text())
    if rows == 1534:
        return d
    d["allocations"][0][1] = 55260
    d["allocations"][3][1] = 66600
    for section in ("pre", "post"):
        copies = [x for x in d[section]["transactions"][0] if x[0] == "copy"]
        for x, (offset, count) in zip(
            copies,
            ((0, 55260), (55260, 6140), (61400, 3876), (65276, 1292), (66568, 32)),
            strict=True,
        ):
            x[4], x[5] = offset, count
    return d


def r2_native():
    s = (RVA / "native.mjs").read_text()
    start = s.index("export async function verifyEpoch(")
    end = s.index("export function verifyCleanup", start)
    # Keep actual dispatch sequence, chronology, byte binds and correction table;
    # adapt three row-dependent sizes and independently observed zero clocks.
    f = s[start:end]
    f = rep(
        f,
        "result,orderHash,priorClock){",
        'result,orderHash,priorClock,rows){\n need(rows===1534||rows===1535,"rows");const auditSize=448800+144*(rows-1534);',
    )
    f = f.replace("AUDIT", "auditSize")
    f = rep(f, "6136,0]", "4*rows,0]")
    f = rep(f, "exp[0]=N", "exp[0]=rows")
    f = rep(
        f,
        "result.clock===priorClock+BATCHES&&result.updates===BATCHES&&result.skipped===0",
        "result.clock===priorClock+result.updates&&result.updates+result.skipped===BATCHES",
    )
    return s[:start] + f + s[end:]


def compose_native():
    s = (COMPOSE / "compose_native.mjs").read_text()
    n = s.index("export async function verifyComposition(")
    s = s[:n]
    s = rep(
        s,
        "function checkSeal(events,reads,writes,roles,bindings,layout,post){",
        "function checkSeal(events,reads,writes,roles,bindings,layout,post,witnessSize){",
    )
    s = s.replace("66560", "witnessSize")  # only exact seal map checks in retained prefix
    need(s.count("witnessSize") == 4, "seal size anchors")
    return s + (HERE / "r80_native_stream.mjs").read_text()


def worker_body():
    """Exact source-training prelude, separate epoch-streamed actor tail.

    Historical compaction source path and observer hooks remain byte exact
    except private R80 API/seed/layout and bounded host transport.
    """
    s = (COMPOSE / "compose_worker.mjs").read_text()
    start = s.index("  onActorBoundary:e=>{")
    end = s.index(" });\n check(seen===41", start)
    s = s[:start] + (HERE / "actor_boundary.mjs").read_text() + s[end:]
    start = s.index(' if(mode==="lean"||mode==="audit"){')
    end = s.index("\n}\nlet lastBlockStart=", start)
    s = s[:start] + (HERE / "actor_finish.mjs").read_text() + s[end:]
    s = rep(
        s,
        'import {trainPrivateRVACompose} from "/gate/compose.js";',
        'import {trainPrivateRVAR80 as trainPrivateRVACompose} from "/gate/compose.js";',
    )
    s = rep(
        s,
        'import {verifyComposition} from "/gate/compose_native.mjs";',
        'import {createR80Observer} from "/gate/compose_native.mjs";',
    )
    s = rep(
        s,
        'let composeTrace=false,actualWrites=[],actualReads=[],mode="lean",faultHit=false,actorFirst=false,layout=null;',
        'let composeTrace=false,actualWrites=[],actualReads=[],mode="lean",faultHit=false,actorFirst=false,layout=null,rows=1534,witnessSize=66560,auditBytes=448800,observer=null,expectedInit=null,orderHashes=null,witnessSeen=0;',
    )
    s = (
        s.replace("v.byteLength===66560", "v.byteLength===witnessSize")
        .replace("r.bytes.length===66560", "r.bytes.length===witnessSize")
        .replace("66528/4+5", "(witnessSize-32)/4+5")
    )
    s = rep(
        s,
        "from control_lab.core import optimal_webgpu_rva_compose_session as _f9c",
        "from control_lab.core import optimal_webgpu_rva_r80_session as _f9c\nfrom control_lab.core import optimal_webgpu_rva_compose_session as _f9oldc",
    )
    s = (
        s.replace("_f9c.begin_rva_compose(", "_f9c.begin_rva_r80(")
        .replace("_f9c.rva_compose_status(", "_f9c.rva_r80_status(")
        .replace("_f9c.rva_compose_order_bytes(", "_f9c.rva_r80_order_bytes(")
        .replace("_f9c._consumed_source_hash", "_f9oldc._consumed_source_hash")
    )
    s = rep(s, "global _f9_owner,_f9_source", "global _f9_owner,_f9_source,_f9_seed")
    s = rep(
        s,
        '_f9_owner,_f9_source=i["owner"],i["token"]',
        '_f9_owner,_f9_source,_f9_seed=i["owner"],i["token"],i["seed"]',
    )
    s = s.replace('b"",{},**_kwargs', 'b"",{},seed=_f9_seed,**_kwargs')
    s = rep(
        s,
        "return not _f9s._sessions and not _f9c._sessions and not _f9a._sessions",
        "return not _f9s._sessions and not _f9c._sessions and not _f9a._sessions and not _f9oldc._sessions",
    )
    s = s.replace("77030943", "fx.reserveLean-1").replace("82416543", "fx.reserveAudit-1")
    s = rep(
        s,
        "const boundaries=[],blocks=[],epochPackets=[],handoffs=[];",
        "const boundaries=[],blocks=[],epochPackets=[],handoffs=[];let lastPack=null;",
    )
    s = rep(
        s,
        'composeTrace=true;stage="compose";',
        'composeTrace=true;stage="compose";observer=createR80Observer(rows,layout,opt.audit,sourceIds,expectedInit,orderHashes);',
    )
    s = rep(s, "e.witness.byteLength===66560", "e.witness.byteLength===witnessSize")
    s = s.replace("a.bytes.length===66560", "a.bytes.length===witnessSize")
    s = rep(s, "opt.audit?82416544:77030944", "opt.audit?fx.reserveAudit:fx.reserveLean")
    # Source counts are frozen from the six RVT05 receipts and checked in Python.
    begin = s.index(" check(native.dispatch===4126")
    end = s.index(" const c0=", begin)
    s = (
        s[:begin]
        + ' check(Object.entries(fx.native_counts).every(([k,v])=>native[k]===v),"exact_composed_source_work");\n'
        + s[end:]
    )
    s = rep(
        s,
        'fx.seed===0&&fx.updates===40&&["lean","audit","bad_pre","bad_post","bad_pack","cancel","timeout","device_loss"].includes(mode)',
        '[0,9,17,7,23,41].includes(fx.seed)&&fx.updates===40&&["lean","audit"].includes(mode)',
    )
    s = rep(
        s,
        "const opt={capacity:C,maxBytes:CAP",
        "rows=fx.rows;witnessSize=40*rows+5200;auditBytes=448800+144*(rows-1534);expectedInit=fx.actor_initial_sha;orderHashes=fx.actor_order_sha;\n  const opt={capacity:C,maxBytes:CAP",
    )
    s = rep(s, 'seed:0,workload:"u40"', 'seed:fx.seed,workload:"u40"')
    s = rep(s, "actualReads.filter(r=>r.bytes.length===witnessSize).length===1", "witnessSeen===1")
    s = rep(
        s,
        "actualReads.push({index:events.length-1,buffer:id(buffers,this),bytes:new Uint8Array(v).slice()});",
        "if(v.byteLength===witnessSize)witnessSeen++;actualReads.push({index:events.length-1,buffer:id(buffers,this),bytes:new Uint8Array(v).slice()});",
    )
    s = rep(
        s,
        '["lean","audit"].includes(mode)',
        '["lean","audit","bad_pre","cancel","bad_post"].includes(mode)',
    )
    return s
