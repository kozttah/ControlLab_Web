"""Anchor-checked, additive RVC07 derivatives of frozen RB witness observer."""

from pathlib import Path
import importlib.util
import json
import re

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OLD = ROOT / "tests/performance/webgpu_rva_rb_short"


def ancestor():
    spec = importlib.util.spec_from_file_location("_c_derive_ancestor", OLD / "derive_rb.py")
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
    s = ancestor().compose_native()
    start = s.index("// F9 independent native composition observer.")
    return s[:start] + (HERE / "c_native_stream.mjs").read_text()


def worker_body():
    s = ancestor().worker_body()
    a = s.index("  onActorBoundary:async e=>{")
    z = s.index(" });\n check(seen===41", a)
    s = s[:a] + (HERE / "actor_boundary.mjs").read_text() + s[z:]
    a = s.index(' if(["cancel","device_loss","bad_pack"].includes(mode)){')
    z = s.index("\n}\nlet lastBlockStart=", a)
    s = s[:a] + (HERE / "actor_finish.mjs").read_text() + s[z:]
    s = s.replace("trainPrivateRVARB as diagnosedRB", "trainPrivateRVAC as diagnosedRB")
    s = s.replace("createRBObserver", "createCObserver")
    s = s.replace(
        "optimal_webgpu_rva_actor_terms_session as _f9c", "optimal_webgpu_rva_c_session as _f9c"
    )
    s = (
        s.replace("begin_rva_terms(", "begin_rva_c(")
        .replace("rva_terms_status(", "rva_c_status(")
        .replace("rva_terms_order_bytes(", "rva_c_order_bytes(")
    )
    s = s.replace('["B","RB"].includes(fx.lossProfile)', '["C","RBC"].includes(fx.lossProfile)')
    s = s.replace("8272", "9688")
    s = rep(s, "auditBytes=4*(168*rows+24*(24+9*338))", "auditBytes=1661728")
    s = rep(
        s,
        "{...opt,...extra}",
        "{...opt,...extra,...(extra.audit?{onAuditBlock:async()=>{throw Error('unexpected_admission_audit');}}:{})}",
    )
    # Only static observer labels; no uncontrolled exception strings in receipts.
    labels = sorted(set(re.findall(r'"(c_[a-z_]+)"', (HERE / "c_native_stream.mjs").read_text())))
    anchor = "const rbChecks=new Set(["
    s = rep(s, anchor, anchor + ",".join(json.dumps(x) for x in labels) + ",")
    return s
