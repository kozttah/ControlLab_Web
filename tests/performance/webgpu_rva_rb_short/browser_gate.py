"""One predeclared native short RB gate, software Dedicated Workers only."""

from __future__ import annotations

import importlib.util
import inspect
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OLD = ROOT / "tests/performance/webgpu_rva_actor_quality"
sys.path.insert(0, str(ROOT))
from source_gate import verify, need, sha, load_a2  # noqa:E402
import derive_rb  # noqa:E402
from rb_numeric import check_actor_epoch, critic_from_witness, r2, groups, ReferenceND  # noqa:E402
from canaries import run_canaries, CanaryDiagnostic, safe_diagnostic  # noqa:E402
from check_receipt import check_canaries, check_lane, pair, validate  # noqa:E402
from control_lab.optimization.optimal_control.webgpu_rva_rb_reference import rb_batch  # noqa:E402
from control_lab.optimization.optimal_control.webgpu_rva_reference import actor_r_adam  # noqa:E402
from control_lab.optimization.optimal_control.webgpu_rvi_reference import reference_model  # noqa:E402

ROSTER = [(s, p, m) for s in (0, 9) for p in ("B", "RB") for m in ("lean", "audit")]
FAULTS = [(0, "B", m) for m in ("cancel", "device_loss", "bad_pack")]


def emit(path, state):
    b = (json.dumps(state, allow_nan=False, sort_keys=True, separators=(",", ":")) + "\n").encode()
    need(len(b) <= 1024 * 1024, "receipt_bound")
    t = path.with_suffix(".tmp")
    t.write_bytes(b)
    t.chmod(0o600)
    t.replace(path)


def safe_failure(r):
    out = {}
    for k, choices in (
        ("stage", derive_rb.WORKER_STAGES),
        ("reason", derive_rb.COMPOSE_REASONS),
        ("check", derive_rb.COMPOSE_CHECKS),
    ):
        if k in r:
            out[k] = derive_rb.enum_value(r[k], choices)
    diagnostic = derive_rb.safe_compose_diagnostic(r.get("rbDiagnostic"))
    callback = derive_rb.safe_callback(r.get("rbCallback"))
    if diagnostic is not None:
        out["compose_diagnostic"] = diagnostic
    if callback is not None:
        out["observer_callback"] = callback
    return out


def load_base(folder):
    os.environ["RVA_QUALITY_RECEIPT"] = str(folder / "unused-a2.json")
    os.environ["RVI03_RECEIPT"] = str(folder / "unused-rvi03.json")
    if "RVA_COMPOSE_SETUP_STARTED" in os.environ:
        os.environ["RVT_SETUP_STARTED"] = os.environ["RVA_COMPOSE_SETUP_STARTED"]
    sys.path.insert(0, str(OLD))
    sys.modules["source_gate"] = load_a2()
    spec = importlib.util.spec_from_file_location("_rb_gate_a2_browser", OLD / "browser_gate.py")
    a = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = a
    spec.loader.exec_module(a)
    base = a.derive
    a.derive = types.SimpleNamespace(
        rep=base.rep,
        dynamic_layout=derive_rb.dynamic_layout,
        worker_body=derive_rb.worker_body,
        compose_native=derive_rb.compose_native,
        r2_native=derive_rb.r2_native,
    )
    return a


def actor_store(a):
    class RBStore(a.ActorStore):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.profile = a.loss_profile
            self.eligibility_failure = None

        def persist(self, source, meta, encoded):
            try:
                return self._persist_checked(source, meta, encoded)
            except Exception as e:
                bounded_meta = meta if type(meta) is dict else {}
                a._rb_failure["host_persist"] = derive_rb.safe_host(
                    dict(
                        kind=bounded_meta.get("kind"), epoch=bounded_meta.get("epoch"), label=str(e)
                    )
                )
                raise

        def _persist_checked(self, source, meta, encoded):
            if meta.get("kind") != "actor":
                return self.source.persist(source, meta, encoded)
            try:
                ref = self.final_reference()
                epoch = len(self.epochs) + 1
                need(
                    set(meta)
                    == {"ordinal", "kind", "epoch", "clock", "sha256", "proof", "checkpoint_digest"}
                    and meta["epoch"] == epoch
                    and meta["ordinal"] == 40 + epoch
                    and 1 <= epoch <= 2,
                    "rb_stream_order",
                )
                n = self.count
                w = 40 * n + 5200 if epoch == 1 else 0
                audit_size = 4 * (168 * n + 24 * (24 + 9 * 338)) if self.audit else 0
                raw = a.bounded(encoded, w + 4 * n + 8272 + audit_size)
                need(sha(raw) == meta["sha256"], "rb_stream_sha")
                if w:
                    self.pre = raw[:w]
                    need(self.pre == ref["witness"], "rb_compact_actual_pre")
                off = w
                order = raw[off : off + 4 * n]
                off += 4 * n
                pack = raw[off : off + 8272]
                off += 8272
                audit = raw[off:] if self.audit else None
                idx = self.rng.permutation(n).astype("<u4")
                need(order == idx.tobytes(), "rb_original_order")
                report = check_actor_epoch(
                    self.problem,
                    ref,
                    idx,
                    self.prior,
                    pack,
                    audit,
                    profile=self.profile,
                    epoch=epoch,
                    prior_clock=self.clock,
                )
                need(
                    report["clock"] == meta["clock"]
                    and report["pack_sha256"] == meta["proof"]["pack_sha"]
                    and (sha(audit) if audit is not None else None) == meta["proof"]["audit_sha"],
                    "rb_native_numeric_link",
                )
                # Independent stock same-label FP64 sequential replay: diagnostic
                # only; never feeds device optimization or chooses new labels.
                critic = critic_from_witness(ref)
                model = reference_model(
                    self.problem, tuple(x.astype("<f8") for x in critic), np.float64
                )
                loss = 0.0
                for j in range(24):
                    ii = idx[j * 64 : min((j + 1) * 64, n)]
                    p, m, v = groups(self.net64)
                    batch = rb_batch(
                        model,
                        ref["x"][ii].copy(),
                        ref["u"][ii].copy(),
                        ref["q"][ii].copy(),
                        p,
                        self.profile,
                    )
                    pp, mm, vv, t = actor_r_adam(p, m, v, batch["grads"], self.fp64_clock)
                    self.net64 = r2.flatten((*pp, *mm, *vv))
                    self.fp64_clock = t
                    loss += sum(term["value"] for term in batch["terms"].values()) * len(ii) / n
                self.prior = pack[:4056]
                self.clock = report["clock"]
                report.update(
                    fp64_loss=loss,
                    fp64_clock=self.fp64_clock,
                    fp64_drift=float(
                        np.max(abs(np.frombuffer(self.prior, "<f4").astype("<f8") - self.net64))
                    ),
                    checkpoint_digest=meta["checkpoint_digest"],
                    native=meta["proof"],
                )
                self.epochs.append(report)
                return True
            except ReferenceND as e:
                # The browser binding stops the lane; preserve only fixed safe
                # diagnostics. It returns no fallback labels or gradients.
                self.eligibility_failure = derive_rb.enum_value(str(e), derive_rb.COMPOSE_CHECKS)
                a._rb_failure["eligibility"] = self.eligibility_failure
                raise
            except r2.GateError as e:
                a._rb_failure["numeric"] = derive_rb.enum_value(str(e), derive_rb.COMPOSE_CHECKS)
                raise

    return RBStore


def derive_create_site(a):
    src = inspect.getsource(a.create_site)
    src = derive_rb.rep(
        src,
        '"web/worker/optimal_webgpu_rva_r80_session.ts"',
        '"web/worker/optimal_webgpu_rva_rb_session.ts"',
    )
    src = derive_rb.rep(
        src, "compose_mode=mode,", "compose_mode=mode,\n        lossProfile=loss_profile,"
    )
    src = derive_rb.rep(src, "for _ in range(80)", "for _ in range(2)")
    src = derive_rb.rep(src, "79128096 + 480 * (count - 1534)", "79914264 + 480 * (count - 1534)")
    src = derive_rb.rep(src, "84513696 + 2208 * (count - 1534)", "95816472 + 8544 * (count - 1534)")
    src = derive_rb.rep(
        src,
        "    return builds, uploads, identity",
        """    if bundle_pins is not None:
        key=f"{seed}-{loss_profile}-{mode}"
        need(builds==bundle_pins["cells"][key],"rb_bundle_and_fixture_pin")
    return builds, uploads, identity""",
    )
    exec(compile(src, str(OLD / "browser_gate.py"), "exec"), a.__dict__)


def derive_run_lane(a):
    a.ActorStore = actor_store(a)
    a._rb_failure = {}
    a.__dict__["_safe_failure"] = safe_failure
    src = inspect.getsource(a.run_lane)
    src = derive_rb.rep(
        src,
        '                result = page.evaluate(script, {"updates": 40})',
        '                result = page.evaluate(script, {"updates": 40})\n                if isinstance(result,dict) and result.get("success") is not True: _rb_failure.update(_safe_failure(result))',
    )
    start = src.index('        if mode not in ("lean", "audit"):')
    end = src.index("        # Historical full source science", start)
    src = (
        src[:start]
        + """        need(result["loss_profile"]==loss_profile and store.pre==ref["witness"] and bounded(result["raw"]["network"],4056)==store.prior,"rb_core_identity")
        actor=result["actor"]
        negative=mode not in ("lean","audit")
        if negative:
            f=result["fault"]
            expected={"cancel":"cancelled","device_loss":"device_lost","bad_pack":"invalid_readback"}[mode]
            need(f["reason"]==expected and f["mode"]==mode and f["actual"] is True and f["retained_epoch"]==1 and f["clock"]==store.clock and f["cleanup"] is True and len(store.epochs)==1 and actor["checkpoint"]["epoch"]==1,"rb_actual_fault_atomic")
        else:
            need(len(store.epochs)==2 and bounded(result["raw"]["post"],len(ref["witness"]))==store.pre and actor["checkpoint"]["epoch"]==2,"rb_final_seal")
            i=actor["identity"]
            need(i["mode"]==loss_profile and i["seed"]==seed and i["epochs"]==2 and i["rows"]==store.count and i["terms"]==list(loss_profile) and i["weights"]=={"R":float(loss_profile=="RB"),"B":1.0,"C":0.0,"D":0.0,"E":0.0} and i["teacher_hash"]==sha(ref["teacher"]) and i["witness_sha256"]==sha(ref["witness"]) and i["source_checkpoint_digest"]==result["final_digest"],"rb_identity_weights_source")
        need(actor["checkpoint"]["clock"]==store.clock and actor["checkpoint"]["network_sha256"]==sha(store.prior),"rb_actor_checkpoint")
"""
        + src[end:]
    )
    start = src.index("        capture = {}")
    end = src.index("        # Summarize per-epoch hashes/metrics", start)
    src = (
        src[:start]
        + """        if negative:
            return dict(seed=seed,profile=loss_profile,mode=mode,source_digest=result["final_digest"],source_native=result["native"],
                        teacher_sha256=sha(ref["teacher"]),witness_sha256=sha(store.pre),network_sha256=sha(store.prior),
                        clock=store.clock,epoch=store.epochs[0]["pack_sha256"],fault=result["fault"],cleanup=True)
"""
        + src[end:]
    )
    start = src.index('            source_quality=sr["quality"],')
    end = src.index("            teacher_sha256=", start)
    src = (
        src[:start]
        + """            profile=loss_profile,
            source_digest=result["final_digest"],
            admission=result["admission"],
            native_refusals=result["refusals"],
            source_closed=result["closedSourceRefused"],
"""
        + src[end:]
    )
    src = derive_rb.rep(src, "            quality_derivative=quality_hash,\n", "")
    src = derive_rb.rep(
        src,
        '                        "loss",\n',
        '                        "loss",\n                        "terms",\n                        "counts",\n                        "native",\n',
    )
    src = derive_rb.rep(
        src,
        "            metrics=stats,",
        '            audited_nontrivial_B=sum(e["science"]["nonzero_b"] for e in epochs if e["science"]),\n            audited_guards=sum(e["science"]["guards"] for e in epochs if e["science"]),\n            terminal_representation={k:sum(e["science"]["terminal_representation"][k] for e in epochs if e["science"]) for k in ("raw64","represented64","ordered32")},\n            audited_term_norms=[{k:e["science"][k] for k in ("r_norm","b_norm")} for e in epochs if e["science"]],\n            metrics=stats,',
    )
    src = derive_rb.rep(
        src, "        return summary, pack_params(store.prior), capture", "        return summary"
    )
    exec(compile(src, str(OLD / "browser_gate.py"), "exec"), a.__dict__)


def prepare_base(v, folder, pins):
    a = load_base(folder)
    derive_create_site(a)
    derive_run_lane(a)
    a.bundle_pins = pins
    legacy, old = a.setup_ancestor(v, folder)
    return a, legacy, old


def main():
    path = Path(os.environ["RVA_RB_SHORT_RECEIPT"])
    state = dict(
        schema="rva-rb-short/1",
        success=False,
        stage="source",
        hardware=False,
        qualified=False,
        full_r80=False,
        results=[],
        faults=[],
    )
    emit(path, state)
    try:
        v = verify()
        state.update(
            source=v["source"],
            prior_manifest=v["prior_manifest"],
            reverse=v["reverse"],
            a1_reverse=v["a1_reverse"],
            a2_reverse=v["a2_reverse"],
            a3_reverse=v["a3_reverse"],
            a4_reverse=v["a4_reverse"],
            paths=v["paths"],
            stage="canaries",
        )
        emit(path, state)
        pins = json.loads((HERE / "BUNDLE_PINS.json").read_text())
        with tempfile.TemporaryDirectory(prefix="rb-short-") as tmp:
            folder = Path(tmp)
            state["canary_partial"] = []

            def completed_canary(record):
                state["canary_partial"].append(record)
                emit(path, state)

            def completed_compile(record):
                state["compile_preflight"] = record
                emit(path, state)

            try:
                state["canaries"] = run_canaries(
                    folder / "canaries", pins, completed_canary, completed_compile
                )
            except CanaryDiagnostic as e:
                state["failure"] = {
                    "disposition": "ND",
                    "label": "canary_diagnostic",
                    "diagnostic": safe_diagnostic(e.diagnostic),
                }
                raise
            del state["canary_partial"]
            check_canaries(state["canaries"])
            emit(path, state)
            a, legacy, old = prepare_base(v, folder, pins)
            for seed, profile, mode in (*ROSTER, *FAULTS):
                state["stage"] = f"{seed}-{profile}-{mode}"
                emit(path, state)
                a.loss_profile = profile
                a._rb_failure.clear()
                p = folder / f"profile-{profile}-{mode}"
                p.mkdir(exist_ok=True)
                try:
                    lane = a.run_lane(v, legacy, old, p, seed, mode)
                except Exception as e:
                    failure = {**a._rb_failure}
                    failure["label"] = derive_rb.enum_value(str(e), derive_rb.COMPOSE_CHECKS)
                    failure["disposition"] = (
                        "ND"
                        if "eligibility" in failure
                        or failure.get("reason") == "numerically_uncertain"
                        else "changes_requested"
                        if "numeric" in failure
                        else "ND"
                    )
                    state["failure"] = failure
                    emit(path, state)
                    raise
                if mode in ("lean", "audit"):
                    check_lane(lane)
                    state["results"].append(lane)
                    if mode == "audit":
                        pair(*state["results"][-2:])
                else:
                    state["faults"].append(lane)
                emit(path, state)
            state.update(stage="complete", success=True)
            need(validate(state, v) == "accepted", "independent_receipt")
            emit(path, state)
    except Exception:
        if "failure" not in state:
            state["failure"] = {"disposition": "ND", "label": "preflight_or_receipt"}
        state["success"] = False
        emit(path, state)
        raise


if __name__ == "__main__":
    main()
