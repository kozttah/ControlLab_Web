"""Offline prereg, schema and reverse/source tests, not native evidence."""

from __future__ import annotations
import json
from pathlib import Path
import sys
import tempfile
import subprocess
import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
from canaries import build, expected, preflight, wire, score_fixture, upload_hashes  # noqa:E402
from rb_numeric import (  # noqa: E402
    ReferenceND,
    compare_oracle_branches,
    compare_score_branch,
    check_critic_ds,
    pack_header,
    P,
    PACK_WORDS,
    bits,
    r2,
)  # noqa:E402
from source_gate import verify, verify_prior  # noqa:E402
from check_receipt import ROSTER, FAULTS, check_epoch  # noqa:E402
import derive_rb  # noqa:E402


@pytest.fixture(scope="module")
def cells():
    return build()


def test_fixed_synthetic_canaries_and_fd(cells):
    assert [(c["name"], c["profile"], len(c["x"])) for c in cells] == [
        ("zero", "B", 4),
        ("nonunit_b", "B", 4),
        ("nonunit_rb", "RB", 4),
    ]
    assert (
        r2.sha(score_fixture.canonical(wire(cells)))
        == "020eef1c6e1535acb07fb661c247e7d8b637ff87810953d9395cf28ad1cb0ae3"
    )
    reports = [preflight(c) for c in cells]
    assert sum(n for n, _ in reports) == 4 and max(v for _, v in reports) <= 1e-8
    for c in cells:
        assert len(upload_hashes(c)) == 7 and all(len(h) == 64 for h in upload_hashes(c))
    e = expected(cells[0])["raw64"]
    assert e["clock"] == 3 and np.any(cells[0]["m"][0]) and np.any(cells[0]["v"][0])


def test_roster_exact():
    assert ROSTER == [
        (0, "B", "lean"),
        (0, "B", "audit"),
        (0, "RB", "lean"),
        (0, "RB", "audit"),
        (9, "B", "lean"),
        (9, "B", "audit"),
        (9, "RB", "lean"),
        (9, "RB", "audit"),
    ]
    assert FAULTS == [(0, "B", "cancel"), (0, "B", "device_loss"), (0, "B", "bad_pack")]
    assert len(ROSTER) * 2 * 24 == 384 and sum(m == "audit" for _, _, m in ROSTER) * 2 * 24 == 192


def make_reference(terminal, gap, value):
    return dict(
        hold=dict(
            valid=np.array([True]),
            finite=np.array([True]),
            terminal=np.array([terminal]),
            terminal_origin=np.array([False]),
            dx=np.zeros((1, 6)),
            du=np.zeros((1, 2)),
            dm=np.ones(1),
            tm=np.ones(1),
            value=np.array([value]),
        ),
        gap=np.array([gap]),
    )


def test_endpoint_only_exact_representation_exception():
    q = np.float32(0.18 / 1.18)
    raw = make_reference(True, np.float64(0.18 / 1.18) - np.float64(q), 0.18 / 1.18)
    rep = make_reference(True, np.float64(0.18 / 1.18) - np.float64(q), 0.18 / 1.18)
    ordered = make_reference(True, 0.0, q)
    native = dict(
        score=np.zeros((1, 24), dtype="<f4"),
        meta=np.zeros((1, 100), dtype="<f4"),
        gap=np.zeros(1, dtype="<f4"),
    )
    native["score"][0, :4] = [q, 1, 1, 1]
    native["meta"][0, 0] = 1
    o = {"raw64": raw, "represented64": rep, "ordered32": ordered}
    endpoint = compare_oracle_branches(o)
    assert endpoint.tolist() == [True]
    assert compare_score_branch(native, raw, "raw64", endpoint, ordered) == 1
    assert compare_score_branch(native, ordered, "ordered32", endpoint, ordered) == 0
    native["score"][0, 0] = np.nextafter(q, np.float32(1))
    with pytest.raises(ValueError):
        compare_score_branch(native, raw, "raw64", endpoint, ordered)


def test_active_hinge_difference_is_not_relaxed():
    a = make_reference(False, 2e-8, 0.3)
    b = make_reference(False, 0.0, 0.3)
    with pytest.raises(ReferenceND):
        compare_oracle_branches({"raw64": a, "represented64": a, "ordered32": b})
    native = dict(
        score=np.zeros((1, 24), dtype="<f4"),
        meta=np.zeros((1, 100), dtype="<f4"),
        gap=np.array([0.0], dtype="<f4"),
    )
    native["score"][0, :4] = [0.3, 1, 0, 1]
    native["meta"][0, 0] = 2
    with pytest.raises(ReferenceND):
        compare_score_branch(native, a, "raw64", np.array([False]), b)
    with pytest.raises(ValueError):
        compare_score_branch(native, make_reference(False, 0.3, 0.6), "raw64", np.array([False]), b)


def make_pack():
    n = 1534
    w = np.zeros(PACK_WORDS, dtype="<u4")
    f = w.view("<f4")
    f[P : 2 * P] = 0.2
    f[2 * P : 3 * P] = 0.3
    p = w[6 * P :]
    p[0] = p[1] = n
    f[6 * P + 10] = 1.0
    p[2] = p[3] = 3
    p[5] = 24
    p[7] = 24
    p[23] = n
    p[28] = n
    p[32] = n
    p[33] = p[36] = n % 64
    p[38] = 1
    return w, w[: 3 * P].tobytes()


def test_structural_zero_and_term_sum_refusals():
    w, prior = make_pack()
    pack_header(w.tobytes(), prior, 3, 1534, "B")
    for k, v in (
        (6 * P + 3, 9),
        (6 * P + 31, 1),
        (P, bits(np.array([0.21], dtype="<f4"))[0]),
        (4 * P, 1),
        (3 * P, 1),
    ):
        q = w.copy()
        q[k] = v
        with pytest.raises(ValueError):
            pack_header(q.tobytes(), prior, 3, 1534, "B")


def test_receipt_counter_refuses_false_partition():
    e = dict(
        epoch=1,
        clock=24,
        updates=24,
        skipped=0,
        counts=[1534, 0, 0, 0, 1000, 0, 534, 0, 0, 0],
        terms={"R": 0.0, "B": 0.2},
        loss=0.2,
        fp64_loss=0.2,
        fp64_drift=0.0,
        pack_sha256="0" * 64,
        network_sha256="1" * 64,
        native={"pack_sha": "0" * 64},
    )
    assert check_epoch(e, 1534, 1, 0) == 24
    with pytest.raises(ValueError):
        check_epoch({**e, "counts": [1535, 0, 0, 0, 1000, 0, 534, 0, 0, 0]}, 1534, 1, 0)


def test_source_prior_and_new_manifest():
    old, reverse = verify_prior()
    assert len(old) == 252 and len(reverse) == 18
    r = verify(environment=False)
    assert r["paths"] == 273 and len(r["reverse"]) == 18
    assert len(r["a1_reverse"]) == 8 and len(r["a2_reverse"]) == 10 and len(r["a3_reverse"]) == 11
    assert len(r["a4_reverse"]) == 7


def test_exact_derived_anchors_and_js_parse():
    p = json.loads((HERE / "BUNDLE_PINS.json").read_text())
    worker = derive_rb.worker_body()
    observer = derive_rb.compose_native()
    assert (
        "trainPrivateRVARB" in worker
        and "createRBObserver" in worker
        and "rb_published_after_seal" in worker
    )
    assert "rb_exact_epoch_chronology" in observer and "rb_negative_cleanup" in observer
    assert r2.sha(worker.encode()) == p["worker_body_derived"]
    assert r2.sha(observer.encode()) == p["observer_derived"]
    with tempfile.TemporaryDirectory(prefix="rb-offline-") as t:
        for name, s in (
            ("worker", worker),
            ("observer", observer),
            ("canary", (HERE / "canary.mjs").read_text()),
        ):
            f = Path(t) / (name + ".mjs")
            f.write_text(s)
            subprocess.run(["node", "--check", str(f)], check=True, capture_output=True)


def test_zero_canary_checker_on_offline_oracle_packet(cells):
    """A fabricated CPU oracle packet checks the verifier only, not GPU."""
    from canaries import verify as verify_canary
    from rb_numeric import ROW, CELL, MODE, flags

    c = cells[0]
    r = expected(c)["ordered32"]
    n = len(c["x"])
    a = np.zeros(n * ROW + CELL, dtype="<u4")
    rows = a[: n * ROW].reshape(n, ROW)
    f = rows.view("<f4")
    rows[:, 0] = np.arange(n, dtype="<u4")
    f[:, 1:3] = r["y"]
    f[:, 3:5] = r["raw"]
    rows[:, 5] = flags(r["h"])
    rows[:, 6] = flags(r["z"])
    f[:, 7] = np.minimum(np.min(abs(r["h"]), axis=1), np.min(abs(r["z"]), axis=1))
    rows[:, 8] = (abs(r["h"]) <= np.float32(1e-4)).sum(axis=1) + (
        abs(r["z"]) <= np.float32(1e-4)
    ).sum(axis=1)
    f[:, 10] = np.maximum(r["gap"], np.float32(0))
    f[:, 11] = c["q"]
    f[:, 12] = r["gap"]
    rows[:, 13] = np.where(r["gap"] > 0, 2, np.where(r["gap"] < 0, 0, 1))
    f[:, 14:28] = r["h"]
    f[:, 28:42] = r["z"]
    q = f[:, 42:66]
    q[:, 0] = r["hold"]["value"]
    q[:, 1] = r["hold"]["valid"]
    q[:, 2] = r["hold"]["terminal"]
    q[:, 3] = r["hold"]["finite"]
    q[:, 4:10] = c["x32"]
    q[:, 21:23] = r["commands"]
    f[:, 66] = np.where(r["hold"]["terminal_origin"], 5, 0)
    cell = a[n * ROW :]
    cf = cell.view("<f4")
    cell[[0, 1, 2]] = [3, 3, n]
    cf[9] = r["terms"]["B"]["value"]
    cf[5] = cf[9]
    initial = r2.flatten((*c["p"], *c["m"], *c["v"]))
    cf[24 : 24 + 3 * P] = initial
    cf[24 + 3 * P : 24 + 6 * P] = initial
    w = np.zeros(PACK_WORDS, dtype="<u4")
    w[: 3 * P] = bits(initial)
    p = w[6 * P :]
    p[[0, 1, 2, 3, 5, 7, 38]] = [n, n, 3, 3, 1, 1, MODE["B"]]
    result = verify_canary(c, w.tobytes(), a.tobytes())
    assert (
        result["exact_skip"]
        and result["clock"] == 3
        and result["counts"] == [2, 2, 2, 0, 1, 2, 1, 0, 0]
    )
    bad = a.copy()
    bad[13] = 2
    with pytest.raises(ValueError):
        verify_canary(c, w.tobytes(), bad.tobytes())


def test_a2_diagnostic_enum_and_redaction():
    from canaries import safe_diagnostic, CanaryDiagnostic

    good = dict(
        stage="shader_compile", cell="nonunit_b", entry="actor_rb_forward", check="canary_compile"
    )
    assert safe_diagnostic(good) == good
    hostile = dict(
        stage="private text",
        cell="serial",
        entry="phone label",
        check="https://private.test",
        secret="raw",
    )
    assert safe_diagnostic(hostile) == dict(
        stage="worker_transport", cell="none", entry="none", check="python_error_other"
    )
    assert str(CanaryDiagnostic(hostile)) == "canary_diagnostic"
    assert safe_diagnostic({"check": "raw64_gB_tolerance"})["check"] == "raw64_gB_tolerance"
    assert safe_diagnostic({"check": ["canary_compile"]})["check"] == "python_error_other"


def test_a2_propagation_and_safe_partial_callback(monkeypatch):
    import canaries

    calls = []

    def failure(folder, pins, callback, mark, on_preflight):
        callback({"offline": True})
        mark("compare", "nonunit_b")
        raise ValueError("canary_strict_hinge")

    monkeypatch.setattr(canaries, "_run_canaries", failure)
    with pytest.raises(canaries.CanaryDiagnostic) as e:
        canaries.run_canaries(None, None, calls.append)
    assert calls == [{"offline": True}]
    assert e.value.diagnostic == dict(
        stage="compare", cell="nonunit_b", entry="none", check="canary_strict_hinge"
    )

    def opaque(folder, pins, callback, mark, on_preflight):
        mark("browser_launch")
        raise RuntimeError("arbitrary raw exception")

    monkeypatch.setattr(canaries, "_run_canaries", opaque)
    with pytest.raises(canaries.CanaryDiagnostic) as e:
        canaries.run_canaries(None, None, calls.append)
    assert e.value.diagnostic["check"] == "python_error_other"

    def typed(folder, pins, callback, mark, on_preflight):
        raise canaries.CanaryDiagnostic(
            dict(stage="pipeline", cell="zero", entry="actor_rb_b_vjp", check="compute_failed")
        )

    monkeypatch.setattr(canaries, "_run_canaries", typed)
    with pytest.raises(canaries.CanaryDiagnostic) as e:
        canaries.run_canaries(None, None)
    assert e.value.diagnostic == dict(
        stage="pipeline", cell="zero", entry="actor_rb_b_vjp", check="compute_failed"
    )


def test_a2_worker_labels_offline_only():
    source = (HERE / "canary.mjs").read_text()
    start, end = source.index("const LABELS="), source.index("async function cell")
    js = (
        source[start:end]
        + """
diagnostic={stage:"worker_init",cell:"zero",entry:"none"};mark("shader_compile","actor_rb_r_vjp");
console.log(JSON.stringify(failure(new Error("canary_compile"))));
mark("pipeline","arbitrary raw entry");
console.log(JSON.stringify(failure(new Error("private arbitrary text"))));
console.log(JSON.stringify(failure({reason:"resource_limit",message:"hidden raw text"})));
"""
    )
    out = subprocess.check_output(["node", "-e", js], text=True)
    a, b, c = map(json.loads, out.splitlines())
    assert a == dict(
        stage="shader_compile", cell="zero", entry="actor_rb_r_vjp", check="canary_compile"
    )
    assert b == dict(stage="pipeline", cell="zero", entry="none", check="worker_error_other")
    assert c["check"] == "resource_limit"


def test_a2_nd_receipt_rejects_bad_labels_or_prefix():
    from check_receipt import validate

    v = verify(environment=False)
    receipt = dict(
        schema="rva-rb-short/1",
        source=v["source"],
        prior_manifest=v["prior_manifest"],
        reverse=v["reverse"],
        a1_reverse=v["a1_reverse"],
        a2_reverse=v["a2_reverse"],
        a3_reverse=v["a3_reverse"],
        a4_reverse=v["a4_reverse"],
        paths=v["paths"],
        hardware=False,
        qualified=False,
        full_r80=False,
        success=False,
        stage="canaries",
        results=[],
        faults=[],
        canary_partial=[],
        failure=dict(
            disposition="ND",
            label="canary_diagnostic",
            diagnostic=dict(
                stage="pipeline", cell="zero", entry="actor_rb_b_vjp", check="compute_failed"
            ),
        ),
    )
    assert validate(receipt, v) == "ND"
    import copy

    bad = copy.deepcopy(receipt)
    bad["failure"]["diagnostic"]["check"] = "arbitrary text"
    with pytest.raises(ValueError):
        validate(bad, v)
    bad = copy.deepcopy(receipt)
    bad["canary_partial"] = [dict(name="nonunit_b", profile="B")]
    with pytest.raises(ValueError):
        validate(bad, v)


def test_a3_compile_preflight_exact_roster():
    from check_receipt import check_compile_preflight
    import copy

    pins = json.loads((HERE / "BUNDLE_PINS.json").read_text())
    good = dict(
        software=True,
        cleanup=True,
        modules=copy.deepcopy(pins["compile_preflight"]),
        events=38,
        buffers=0,
        dispatches=0,
        submits=0,
        maps=0,
        pipelines=0,
    )
    check_compile_preflight(good, pins)
    for changed in (
        dict(events=37),
        dict(buffers=1),
        dict(dispatches=1),
        dict(cleanup=False),
        dict(modules=good["modules"][:-1]),
        dict(modules=list(reversed(good["modules"]))),
        dict(modules=[{**good["modules"][0], "errors": 1}, *good["modules"][1:]]),
        dict(modules=[{**good["modules"][0], "sha256": "0" * 64}, *good["modules"][1:]]),
    ):
        with pytest.raises(ValueError, match="compile_preflight_proof"):
            check_compile_preflight({**good, **changed}, pins)


def diagnostic_fixture():
    return dict(
        stage="actor_init",
        actorEpoch=0,
        status="failed",
        reason="timeout",
        actorState="aborted",
        committed=0,
        trainedEpochs=0,
        handoffs=dict(started=1, completed=1),
        actorBoundaries=dict(started=0, completed=0),
        actorProgress=dict(started=0, completed=0),
        cleanupFailed=False,
    )


def test_a4_closed_compose_diagnostic():
    from browser_gate import safe_failure

    good = diagnostic_fixture()
    result = dict(
        stage="compose",
        reason="gate_failure",
        check="rb_success_state",
        rbDiagnostic=good,
        rbCallback=dict(name="onActorBoundary", label="rb_native_clock"),
    )
    assert safe_failure(result) == dict(
        stage="compose",
        reason="gate_failure",
        check="rb_success_state",
        compose_diagnostic=good,
        observer_callback=dict(name="onActorBoundary", label="rb_native_clock"),
    )
    hostile = {
        **good,
        "stage": "untrusted text",
        "reason": ["timeout"],
        "actorEpoch": True,
        "committed": 3,
        "handoffs": {"started": 1, "completed": 2},
        "cleanupFailed": 0,
        "secret": "untrusted details",
    }
    bad = safe_failure(
        {
            **result,
            "check": "arbitrary_reason",
            "rbDiagnostic": hostile,
            "rbCallback": {"name": "other callback", "label": "raw text", "secret": "raw"},
        }
    )
    assert bad["check"] == "other"
    d = bad["compose_diagnostic"]
    assert d["stage"] == d["reason"] == "other"
    assert d["actorEpoch"] is d["committed"] is d["handoffs"] is d["cleanupFailed"] is None
    assert "secret" not in d and "untrusted" not in json.dumps(bad)
    assert bad["observer_callback"] == dict(name="other", label="other")
    assert derive_rb.safe_host(
        {"kind": "actor", "epoch": 1, "label": "rb_native_numeric_link"}
    ) == dict(kind="actor", epoch=1, label="rb_native_numeric_link")


def test_a4_worker_callback_exact_propagation_without_gpu():
    body = derive_rb.worker_body()
    start = body.index('import {trainPrivateRVARB as diagnosedRB} from "/gate/compose.js";')
    end = body.index("import {createRBObserver}", start)
    section = body[start:end].replace(
        'import {trainPrivateRVARB as diagnosedRB} from "/gate/compose.js";',
        """class GateError extends Error {constructor(label){super("gate");this.label=label;}}
const diagnosedRB=async(py,registry,raw,opt)=>{
 if(raw==="admission")return {diagnostic:opt.diagnostic??null};
 let syncReturn=opt.onHandoff(),asyncError=null;
 try{await opt.onActorBoundary()}catch(e){asyncError=e===wanted;}
 let syncError=null;
 try{opt.onActorProgress()}catch(e){syncError=e===wanted;}
 return {diagnostic:opt.diagnostic,asyncError,syncError,syncReturn};
};""",
    )
    js = (
        section
        + r"""
const wanted=new GateError("rb_native_clock");
const assert=(x)=>{if(!x)throw Error("test")};
(async()=>{
 let a=await trainPrivateRVACompose(null,null,"admission",{});
 assert(a.diagnostic===null);
 let b=await trainPrivateRVACompose(null,null,"compose",{
    onHandoff:()=>7,
    onActorBoundary:async()=>{throw wanted},
    onActorProgress:()=>{throw wanted},
 });
 assert(b.diagnostic===true&&b.asyncError&&b.syncError&&b.syncReturn===7);
 assert(rbDiagnostic===true);
 assert(rbCallback.name==="onActorProgress"&&rbCallback.label==="rb_native_clock");
 assert(rbFailLabel(new GateError("arbitrary raw"))==="other");
})().catch(e=>{console.error("wrapper test failed");process.exitCode=1;});
"""
    )
    subprocess.run(["node", "-e", js], check=True, capture_output=True)


def test_a4_receipt_canonical_diagnostic_only_nd():
    import copy
    from check_receipt import validate

    v = verify(environment=False)
    rec = dict(
        schema="rva-rb-short/1",
        source=v["source"],
        prior_manifest=v["prior_manifest"],
        reverse=v["reverse"],
        a1_reverse=v["a1_reverse"],
        a2_reverse=v["a2_reverse"],
        a3_reverse=v["a3_reverse"],
        a4_reverse=v["a4_reverse"],
        paths=v["paths"],
        hardware=False,
        qualified=False,
        full_r80=False,
        success=False,
        stage="0-B-lean",
        results=[],
        faults=[],
        failure=dict(
            disposition="ND", label="worker_result", compose_diagnostic=diagnostic_fixture()
        ),
    )
    assert validate(rec, v) == "ND"
    for bad in (
        {"stage": "arbitrary raw"},
        {**diagnostic_fixture(), "actorEpoch": 3},
        {**diagnostic_fixture(), "handoffs": dict(started=0, completed=1)},
        {**diagnostic_fixture(), "secret": "raw"},
        {**diagnostic_fixture(), "cleanupFailed": "true"},
    ):
        x = copy.deepcopy(rec)
        x["failure"]["compose_diagnostic"] = bad
        with pytest.raises(ValueError, match="compose_diagnostic_enums"):
            validate(x, v)
    x = copy.deepcopy(rec)
    x["failure"]["raw_untrusted"] = "arbitrary details"
    with pytest.raises(ValueError, match="compose_diagnostic_enums"):
        validate(x, v)
    x = copy.deepcopy(rec)
    x["failure"]["reason"] = "arbitrary private"
    with pytest.raises(ValueError, match="compose_diagnostic_enums"):
        validate(x, v)
    x = copy.deepcopy(rec)
    x["a3_reverse"] = {}
    with pytest.raises(ValueError, match="receipt_source"):
        validate(x, v)


def test_a5_ds_same_input_identification_and_strict_refusals():
    """Synthetic historical fixture: exact hi/lo of actual state, not GPU evidence."""
    from control_lab.optimization.optimal_control.webgpu_rvi_selective_precision import (
        represented64,
        masked_evaluate,
    )

    problem, params, raw = score_fixture.historical()
    m32, m64, _ = score_fixture.physical(problem, params)
    x = np.asarray(raw[7:8], dtype="<f8")
    x32 = x.astype("<f4")
    command = np.array([[-0.25, 0.125]], dtype="<f4")
    h_raw = masked_evaluate(m64, x, command.astype("<f8"))
    h_rep = masked_evaluate(represented64(m32), x32.astype("<f8"), command.astype("<f8"))
    h_hybrid = masked_evaluate(m64, x32.astype("<f8"), command.astype("<f8"))
    h_ordered = masked_evaluate(m32, x32, command)
    for h in (h_raw, h_rep, h_hybrid, h_ordered):
        assert h["valid"].all() and not h["terminal"].any()

    def hk(h):
        return np.r_[h["hidden_h"][0], h["hidden_k"][0]]

    hs, rs, hybrid, ordinary = (hk(h) for h in (h_raw, h_rep, h_hybrid, h_ordered))
    assert np.min(abs(ordinary)) <= 1e-4
    raw_mask = hs > 0
    assert np.array_equal(raw_mask, rs > 0) and np.array_equal(raw_mask, hybrid > 0)
    m = np.zeros(100, dtype="<f4")
    m[41:69] = hybrid.astype("<f4")
    m[69:97] = (hybrid - m[41:69].astype("<f8")).astype("<f4")
    ds = m[41:69].astype("<f8") + m[69:97].astype("<f8")
    assert np.array_equal(ds > 0, raw_mask)
    assert np.max(abs(ds - hs)) > 1e-9  # old incorrect input-identification gate
    assert np.max(abs(ds - hybrid)) <= 1e-9
    check_critic_ds(m64, x32, command, raw_mask, raw_mask, m)
    # Hybrid sign disagreement with original FP64 remains ineligible.
    bad_mask = raw_mask.copy()
    j = int(np.argmax(abs(hybrid)))
    bad_mask[j] = ~bad_mask[j]
    with pytest.raises(ReferenceND, match="critic_DS_hybrid_mask"):
        check_critic_ds(m64, x32, command, bad_mask, bad_mask, m)
    # False native used mask / corrupted DS sign fail the structural check.
    with pytest.raises(r2.GateError, match="critic_DS_mask"):
        check_critic_ds(m64, x32, command, raw_mask, bad_mask, m)
    bad = m.copy()
    bad[41 + j] *= -1
    bad[69 + j] *= -1
    with pytest.raises(r2.GateError, match="critic_DS_mask"):
        check_critic_ds(m64, x32, command, raw_mask, raw_mask, bad)
    # A magnitude violation with unchanged masks still fails at 1e-9.
    bad = m.copy()
    bad[69 + j] += np.float32(2e-9 * np.sign(hybrid[j]))
    assert np.array_equal((bad[41:69].astype("<f8") + bad[69:97].astype("<f8")) > 0, raw_mask)
    with pytest.raises(r2.GateError, match="critic_DS_magnitude"):
        check_critic_ds(m64, x32, command, raw_mask, raw_mask, bad)


def test_a5_numeric_vocabulary_covers_finite_call_families():
    """All literal and constructed labels on the RB audit path are closed."""
    import ast

    literal, close_names = {"parameter_count", "parameter_layout"}, set()
    for node in ast.walk(ast.parse((HERE / "rb_numeric.py").read_text())):
        if not isinstance(node, ast.Call):
            continue
        function = ast.unparse(node.func)
        positions = {"need": 1, "eligible": 1, "close": 2, "r2.words": 2, "r2.array": 3}
        if function not in positions or len(node.args) <= positions[function]:
            continue
        arg = node.args[positions[function]]
        if not isinstance(arg, ast.Constant) or type(arg.value) is not str:
            continue
        label = arg.value
        if function == "close":
            close_names.add(label)
        elif function == "r2.words":
            literal.add(label + "_length")
        elif function == "r2.array":
            literal.update((label + "_shape", label + "_finite"))
        else:
            literal.add(label)
    for oracle in ("raw64", "represented64", "ordered32"):
        literal.update(
            oracle + "_" + s
            for s in (
                "score_branch_far",
                "score_branch_precision",
                "finite_branch",
                "gap_far",
                "gap_precision",
                "hinge_reference_branch",
                "score_reference_branch",
                "adam_clock",
                "actor_mask_far",
                "actor_mask_precision",
            )
        )
        close_names.update(
            oracle + "_" + s
            for s in (
                "actor_y",
                "actor_raw",
                "actor_h",
                "actor_z",
                "command",
                "q",
                "gap",
                "endpoint",
                "score_grad",
                "g",
                "post_p",
                "post_m",
                "post_v",
                "gB",
                "loss_B",
                "gR",
                "loss_R",
            )
        )
    for term in "RB":
        for suffix in ("loss", "grad"):
            base = f"stock_{term}_{suffix}"
            literal.add(base + "_TOL64")
            close_names.add(base)
    close_names.update(f"epoch_metric_{k}" for k in (8, 9, 15, 16, 17, 18))
    close_names.update(f"batch_norm_{k}" for k in (6, 10, 11))
    literal.update(
        f"{name}_{suffix}" for name in close_names for suffix in ("shape", "finite", "tolerance")
    )
    assert literal <= derive_rb.COMPOSE_CHECKS
    assert all(derive_rb.enum_value(label, derive_rb.COMPOSE_CHECKS) == label for label in literal)
    for arbitrary in (
        "raw64_unknown_tolerance",
        "raw64_q_tolerance_secret",
        "secret message: foo",
        "critic_DS magnitude: 1.2e-9",
    ):
        assert derive_rb.enum_value(arbitrary, derive_rb.COMPOSE_CHECKS) == "other"


def test_a5_historical_a4_bundle_and_receipt_reversal():
    import subprocess
    from check_receipt import validate
    from source_gate import A4_COMMIT, A4_MANIFEST, A5_CHANGED

    def old(name):
        return subprocess.check_output(["git", "show", f"{A4_COMMIT}:{name}"], cwd=ROOT)

    manifest = str(HERE.relative_to(ROOT) / "SOURCE_SHA256.txt")
    bundles = str(HERE.relative_to(ROOT) / "BUNDLE_PINS.json")
    assert r2.sha(old(manifest)) == A4_MANIFEST
    assert old(bundles) == (ROOT / bundles).read_bytes()
    pins = json.loads(old(bundles))
    assert r2.sha(derive_rb.worker_body().encode()) == pins["worker_body_derived"]
    assert derive_rb.A4_COMPOSE_CHECKS < derive_rb.COMPOSE_CHECKS
    v = verify(environment=False)
    assert set(v["a4_reverse"]) == A5_CHANGED
    assert all(r2.sha(old(name)) == h for name, h in v["a4_reverse"].items())
    r = dict(
        schema="rva-rb-short/1",
        source=v["source"],
        prior_manifest=v["prior_manifest"],
        reverse=v["reverse"],
        a1_reverse=v["a1_reverse"],
        a2_reverse=v["a2_reverse"],
        a3_reverse=v["a3_reverse"],
        a4_reverse=v["a4_reverse"],
        paths=v["paths"],
        stage="0-B-audit",
        success=False,
        hardware=False,
        qualified=False,
        full_r80=False,
        results=[],
        faults=[],
        failure={
            "disposition": "changes_requested",
            "numeric": "critic_DS_magnitude",
            "host_persist": {"epoch": 1, "kind": "actor", "label": "critic_DS_magnitude"},
        },
    )
    assert validate(r, v) == "ND"
    with pytest.raises(ValueError, match="receipt_source"):
        validate(dict(r, a4_reverse={}), v)
