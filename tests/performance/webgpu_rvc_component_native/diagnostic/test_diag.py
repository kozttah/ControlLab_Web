"""Offline exact source/derivation, classifier negatives and sanitized schema."""

from __future__ import annotations
import copy
from pathlib import Path
import subprocess
import sys
import tempfile
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(1, str(HERE.parent))
from derive import derive, sha  # noqa:E402
from browser import pack, safe  # noqa:E402
from check import check_result, check_partial, pins  # noqa:E402
from check_receipt import roster, expected_native  # noqa:E402
from source_gate_diag import verify  # noqa:E402


def test_exact_parent_and_derived_bundles():
    s = verify(environment=False)
    assert s["paths"] >= 299 and s["history"] == [18, 8, 10, 11, 7]
    with tempfile.TemporaryDirectory() as t:
        pack(Path(t), roster())
        raw = (Path(t) / "worker.mjs").read_bytes()
        assert (
            sha(raw) == pins()["derived_worker"]
            and b"run(9)" in raw
            and b"raw:b64(data)" not in raw
        )
        subprocess.run(["node", "--check", str(Path(t) / "worker.mjs")], check=True)
    p = (HERE.parent / "worker.mjs").read_bytes()
    assert sha(derive(p)) == pins()["derived_worker"]
    with pytest.raises(ValueError, match="parent_worker_pin"):
        derive(p + b" ")


def test_classifier_and_stock_validator():
    # Synthetic stationary oracle packet. Every mutation is a separate
    # counterexample; no browser/device APIs are called.
    root = HERE.parents[3]
    code = f"""
import {{classify}} from {str(HERE / "classify.mjs")!r};
import {{validateActorCRolloutReadback as validate}} from {str(root / "web/worker/optimal_webgpu_actor_c_rollout.ts")!r};
const make=()=>{{let v=new Uint32Array(21504),f=new Float32Array(v.buffer),ctl=new Uint32Array(68),pr=new Uint32Array(56);ctl[0]=1040;ctl[64]=16;pr[0]=1;pr[38]=3;
 for(let t=0;t<16;t++){{let o=t*21;f.set([.5,.5,.5,0,0,0,.5,.5,.5,0,0,0,-1,0],o);v.set([0,t,t===15?4:0,1],o+14);f.set([.5,Math.fround(.5-Math.fround(.3)),0],o+18);}}return {{v,f,ctl,pr}};}};
const a=make();if(classify(a.v,a.ctl,a.pr).first!==null||validate(a.v,a.ctl,1).visits!==16)throw Error('stationary');
for(const [label,mut] of [
 ['count_stop',({{ctl}})=>ctl[0]=0],['total',({{ctl}})=>ctl[64]=0],
 ['tail_control',({{ctl}})=>ctl[1]=256],['padding',({{v}})=>v[336]=1],
 ['identity_flags',({{v}})=>v[17]=0],['continuity',({{f}})=>f[21]=.501],
 ['nonfinite_action',({{f}})=>f[12]=NaN],['nonfinite_state',({{f}})=>f[0]=NaN],
 ['nonfinite_successor',({{f}})=>f[6]=NaN],['nonfinite_margin',({{f}})=>f[18]=NaN],['negative_margin',({{f}})=>f[18]=-1],
 ['invalid_sentinel',({{v,ctl,f}})=>{{ctl[0]=513;ctl[64]=1;v.fill(0,21);v[16]=2;v[17]=0;f[6]=.4;}}]]){{
 const p=make();mut(p);const d=classify(p.v,p.ctl,p.pr);if(d.first?.label!==label)throw Error(label+':'+d.first?.label);
 let got=false;try{{validate(p.v,p.ctl,1);}}catch(e){{got=e.reason==='invalid_readback';}}if(!got)throw Error(label+' stock');
}}
"""
    subprocess.run(
        ["node", "--input-type=module", "-"], input=code, text=True, check=True, cwd=root
    )


def test_bounded_receipt_refuses_raw_or_false_counters():
    c = roster()[9]
    # Structural example; not native proof. Exact expected_native is only
    # used to verify receipt checker rejection of mutations.
    d = dict(
        first={"label": "count_stop", "origin": 0, "step": None},
        sticky=1,
        ctl0=0,
        count0=0,
        stop0=0,
        total=0,
        tile=0,
        lossClass="finite_in_range",
        lossValue=0.0,
        networkMatches=True,
        processed=0,
        nonzero=0,
        visits=0,
        stops=[1, 0, 0, 0, 0],
        flagCounts=[0, 0, 0, 0, 0],
        finiteActions=0,
        nonfiniteActions=0,
        physicalOutside=0,
        margins={"finite": 0, "negative": 0, "nonfinite": 0},
        marginRanges=[{"min": None, "max": None}] * 3,
        progressRows=1,
        progressConsumed=0,
        progressBatches=0,
        mode=3,
    )
    p = dict(failed="probe_timeout", cleanupAllocations=2, errors=0)
    r = dict(
        name=c["name"],
        validator="invalid_readback",
        diagnostic=d,
        raw_sha256="0" * 64,
        native=expected_native(c),
        faults={},
        probe=p,
    )
    assert check_result(r)
    partial = copy.deepcopy(r)
    partial.pop("probe")
    partial["native"].pop("destroyed")
    partial["native"].pop("device_destroy")
    assert check_partial(partial)
    with pytest.raises(ValueError):
        check_result(partial)
    partial["native"]["destroyed"] = 17
    with pytest.raises(ValueError):
        check_partial(partial)
    for change in ("raw", "counter", "label", "slot", "mask"):
        q = copy.deepcopy(r)
        if change == "raw":
            q["raw"] = [1, 2]
        if change == "counter":
            q["native"]["dispatches"] += 1
        if change == "label":
            q["diagnostic"]["first"]["label"] = "private data"
        if change == "slot":
            q["diagnostic"]["first"]["step"] = 16
        if change == "mask":
            q["diagnostic"]["sticky"] = 9
        with pytest.raises(ValueError):
            check_result(q)
    assert safe("private data") == "unknown" and safe("probe_timeout") == "probe_timeout"
