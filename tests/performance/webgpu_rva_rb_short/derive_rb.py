"""Anchor-checked reuse of accepted R80 source prelude and composition handoff."""

from pathlib import Path
import importlib.util

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OLD = ROOT / "tests/performance/webgpu_rva_actor_quality"


def ancestor():
    spec = importlib.util.spec_from_file_location("_rb_derive_ancestor", OLD / "derive.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def rep(s, a, b):
    return ancestor().rep(s, a, b)


def dynamic_layout(rows):
    return ancestor().dynamic_layout(rows)


def r2_native():
    return ancestor().r2_native()


def compose_native():
    base = ancestor().compose_native()
    base = base[: base.index("export function createR80Observer(")]
    # Reuse only handoff seal checks and source role names; the actor-specific
    # dispatch/bind inventory is independent and compared exactly in RB code.
    return base + (HERE / "rb_native_stream.mjs").read_text()


def worker_body():
    s = ancestor().worker_body()
    s = rep(
        s,
        'import {trainPrivateRVAR80 as trainPrivateRVACompose} from "/gate/compose.js";',
        'import {trainPrivateRVARB as trainPrivateRVACompose} from "/gate/compose.js";',
    )
    s = s.replace("createR80Observer(", "createRBObserver(").replace(
        "import {createR80Observer}", "import {createRBObserver}"
    )
    s = rep(
        s,
        'let composeTrace=false,actualWrites=[],actualReads=[],mode="lean",faultHit=false,actorFirst=false,layout=null,rows=1534,witnessSize=66560,auditBytes=448800,observer=null,expectedInit=null,orderHashes=null,witnessSeen=0;',
        'let composeTrace=false,actualWrites=[],actualReads=[],mode="lean",faultHit=false,actorFirst=false,layout=null,rows=1534,witnessSize=66560,auditBytes=0,observer=null,expectedInit=null,orderHashes=null,witnessSeen=0;',
    )
    s = s.replace(
        "optimal_webgpu_rva_r80_session as _f9c", "optimal_webgpu_rva_actor_terms_session as _f9c"
    )
    s = (
        s.replace("begin_rva_r80(", "begin_rva_terms(")
        .replace("rva_r80_status(", "rva_terms_status(")
        .replace("rva_r80_order_bytes(", "rva_terms_order_bytes(")
    )
    s = rep(s, "function setupPrivate(py){", "function setupPrivate(py,profile){")
    s = rep(
        s, "import json as _f9json\nfrom", 'import json as _f9json\n_f9_profile="${profile}"\nfrom'
    )
    s = s.replace("seed=_f9_seed,**_kwargs", "seed=_f9_seed,mode=_f9_profile,**_kwargs")
    s = rep(
        s, "registry=new PyProxyRegistry();setupPrivate(py);", "registry=new PyProxyRegistry();"
    )
    s = rep(
        s,
        'const fx=await fetch("/session_fixture.json").then(r=>r.json());mode=fx.compose_mode;',
        'const fx=await fetch("/session_fixture.json").then(r=>r.json());check(["B","RB"].includes(fx.lossProfile),"loss_profile");setupPrivate(py,fx.lossProfile);mode=fx.compose_mode;',
    )
    s = rep(
        s,
        "rows=fx.rows;witnessSize=40*rows+5200;auditBytes=448800+144*(rows-1534);",
        "rows=fx.rows;witnessSize=40*rows+5200;auditBytes=4*(168*rows+24*(24+9*338));",
    )
    s = rep(
        s,
        "const opt={capacity:C,maxBytes:CAP",
        "const opt={mode:fx.lossProfile,capacity:C,maxBytes:CAP",
    )
    s = s.replace("5472", "8272")
    s = rep(
        s,
        "createRBObserver(rows,layout,opt.audit,sourceIds,expectedInit,orderHashes);",
        "createRBObserver(rows,layout,opt.audit,sourceIds,expectedInit,orderHashes,fx.lossProfile);",
    )
    a = s.index("  onActorBoundary:async e=>{")
    z = s.index(" });\n check(seen===41", a)
    s = s[:a] + (HERE / "actor_boundary.mjs").read_text() + s[z:]
    a = s.index(' if(["bad_pre","cancel","bad_post"].includes(mode)){')
    z = s.index("\n}\nlet lastBlockStart=", a)
    s = s[:a] + (HERE / "actor_finish.mjs").read_text() + s[z:]
    # Distinct negative lanes are not part of the eight natural positive cells.
    s = rep(
        s,
        '["lean","audit","bad_pre","cancel","bad_post"].includes(mode)',
        '["lean","audit","cancel","device_loss","bad_pack"].includes(mode)',
    )
    s = rep(s, "[0,9,17,7,23,41].includes(fx.seed)", "[0,9].includes(fx.seed)")
    return s
