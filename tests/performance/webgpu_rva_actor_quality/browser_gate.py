"""RVA07 actual software-only actor quality gate; fail-stop pilots before heldouts."""

from __future__ import annotations

import ast
import base64
import functools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright

from source_gate import ROOT, HERE, verify, need, sha
import derive
from r80_numeric import initial, verify_epoch, r2
from reference import source_reference, derived_quality, load

COMPOSE = ROOT / "tests/performance/webgpu_rva_actor_compose"
RVT = ROOT / "tests/performance/webgpu_rvi_selective_train/scan_split_a2"
OUTPUT = Path(os.environ["RVA_QUALITY_RECEIPT"])
ROSTER = json.loads((HERE / "SOURCE_ROSTER.json").read_text())
PILOTS = (0, 9, 17)
HELDOUTS = (7, 23, 41)
BROWSER = "151.0.7922.34"


def emit(state):
    raw = (
        json.dumps(state, allow_nan=False, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()
    need(len(raw) <= 1024 * 1024, "receipt_bound")
    tmp = OUTPUT.with_suffix(".tmp")
    tmp.write_bytes(raw)
    tmp.chmod(0o600)
    tmp.replace(OUTPUT)


def bounded(encoded, size):
    need(type(encoded) is str and len(encoded) <= 4 * ((size + 2) // 3), "bounded_packet")
    raw = base64.b64decode(encoded, validate=True)
    need(len(raw) == size, "packet_size")
    return raw


def pack_params(net):
    need(type(net) is bytes and len(net) == 4056, "actor_network")
    return tuple(r2.unflat(np.frombuffer(net, "<f4")[:338].copy()))


def setup_ancestor(v, folder):
    # Exact A3 published harness with only source verification callable adapted
    # to independently reconstructed historical pins and current bundle.
    os.environ.update(
        RVA_LEGACY_RECEIPT=str(folder / "legacy.json"),
        RVA_COMPOSE_RECEIPT=str(folder / "old-compose.json"),
        RVT_RECEIPT=str(folder / "unused.json"),
        RVT_PRIVATE=str(folder / "unused"),
        RVT_STAGE="u40",
        RVT_PROFILE="q01",
        RVT_SEED="0",
        RVT_SOURCE_MANIFEST="bc51509095284b575df1f3307d8862cae713185f6e1b26b3590deec2a7af91e6",
    )
    old_source = load(COMPOSE / "source_gate.py", "_r80_old_source_gate")
    old_source.verify = lambda *a, **kw: v
    sys.modules["source_gate"] = old_source
    sys.path.insert(0, str(COMPOSE))
    sys.path.insert(0, str(RVT))
    legacy = load(COMPOSE / "legacy_regression.py", "_r80_old_legacy")
    old = load(COMPOSE / "browser_gate.py", "_r80_old_compose")
    return legacy, old


def legacy_diagnostic(v, legacy, old, folder, state):
    """Only expose bounded fixed stage/exception labels; keep old call order."""
    proof = {"stages": []}
    state["legacy_diagnostic"] = proof
    allowed = set()
    for source in (
        COMPOSE / "legacy_regression.py",
        COMPOSE / "browser_gate.py",
        COMPOSE / "source_gate.py",
        RVT / "browser_gate.py",
        RVT / "quality_check.py",
        HERE / "browser_gate.py",
    ):
        for node in ast.walk(ast.parse(source.read_text())):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "need"
            ):
                if (
                    len(node.args) == 2
                    and isinstance(node.args[1], ast.Constant)
                    and type(node.args[1].value) is str
                ):
                    label = node.args[1].value
                    if (
                        0 < len(label) <= 80
                        and label.isascii()
                        and label.replace("_", "").isalnum()
                    ):
                        allowed.add(label)

    roster = (
        "legacy_start",
        "physical_and_ring",
        "legacy_q01",
        "complete_legacy",
        "r2_lean",
        "r2_audit",
        "old_compare",
        "complete",
    )

    def mark(stage):
        need(stage in roster, "legacy_diagnostic_stage")
        stages = proof["stages"]
        if not stages or stages[-1] != stage:
            need(
                not stages or roster.index(stage) > roster.index(stages[-1]),
                "legacy_diagnostic_order",
            )
            stages.append(stage)
        emit(state)

    original_emit, original_lane = legacy.emit, old.run_lane

    def recorded_emit(value):
        mark(value["stage"])
        original_emit(value)

    def recorded_lane(*args, **kwargs):
        mode = args[2]
        mark("r2_" + mode)
        result = original_lane(*args, **kwargs)
        if mode == "audit":
            mark("old_compare")
        return result

    legacy.emit, old.run_lane = recorded_emit, recorded_lane
    try:
        result = old_regression(v, legacy, old, folder)
        mark("complete")
        return result
    except Exception as error:
        permitted = {
            "ValueError",
            "KeyError",
            "TypeError",
            "AssertionError",
            "RuntimeError",
            "CalledProcessError",
            "TimeoutError",
            "ModuleNotFoundError",
            "FileNotFoundError",
            "ImportError",
            "OSError",
            "Error",
        }
        kind = type(error).__name__
        proof["failure"] = {"exception": kind if kind in permitted else "Other"}
        if (
            type(error) is ValueError
            and len(error.args) == 1
            and type(error.args[0]) is str
            and error.args[0] in allowed
        ):
            proof["failure"]["label"] = error.args[0]
        emit(state)
        raise
    finally:
        legacy.emit, old.run_lane = original_emit, original_lane


def old_regression(v, legacy, old, folder):
    legacy.main()
    receipt = json.loads((folder / "legacy.json").read_text())
    need(receipt["success"] and receipt["source"] == v["source"], "old_legacy")
    state = {}
    replay = folder / "r2-regression"
    replay.mkdir()
    arms = {mode: old.run_lane(v, replay, mode, state) for mode in ("lean", "audit")}
    need(arms["lean"]["teacher"] == arms["audit"]["teacher"], "old_r2_teacher")
    need(
        [e["pack_sha256"] for e in arms["lean"]["actor_epochs"]]
        == [e["pack_sha256"] for e in arms["audit"]["actor_epochs"]],
        "old_r2_bitwise",
    )
    # The original accepted A3 pack identity is an independent historical pin.
    need(
        arms["audit"]["actor"]["checkpoint"]["network_sha256"]
        == "10c4ab0938b911378a6cab88da879a5c8b1ddb52f0b6cdf06af0e1cdf78f2080",
        "old_r2_historic_network",
    )
    return dict(
        legacy_sha256=sha((folder / "legacy.json").read_bytes()),
        legacy_success=True,
        r2_lean_audit=True,
        r2_network_sha256=arms["audit"]["actor"]["checkpoint"]["network_sha256"],
    )


class ActorStore:
    """Receives at most one epoch's raw bytes, compares, discards before ACK."""

    def __init__(self, oldstore, quality, private, seed, audit, count):
        self.source = oldstore
        self.quality = quality
        self.private = private
        self.seed = seed
        self.audit = audit
        self.count = count
        self.reference = None
        self.pre = None
        self.final = None
        self.net64, self.prior, self.rng = initial(seed, count)
        self.clock = 0
        self.fp64_clock = 0
        self.epochs = []
        self.source_science = None
        self.problem = None

    def final_reference(self):
        if self.reference is None:
            need(self.source.ordinal == 41, "source_before_actor")
            self.problem, self.reference, self.source_science = source_reference(
                self.quality, self.private, self.seed, self.count
            )
        return self.reference

    def persist(self, source, meta, encoded):
        if meta.get("kind") != "actor":
            return self.source.persist(source, meta, encoded)
        ref = self.final_reference()
        epoch = len(self.epochs) + 1
        need(
            set(meta)
            == {"ordinal", "kind", "epoch", "clock", "sha256", "proof", "checkpoint_digest"}
            and meta["epoch"] == epoch
            and meta["ordinal"] == 40 + epoch
            and 1 <= epoch <= 80,
            "actor_stream_order",
        )
        w = 40 * self.count + 5200 if epoch == 1 else 0
        a = (448800 + 144 * (self.count - 1534)) if self.audit else 0
        raw = bounded(encoded, w + 4 * self.count + 5472 + a)
        need(sha(raw) == meta["sha256"], "actor_stream_sha")
        if w:
            self.pre = raw[:w]
            need(self.pre == ref["witness"], "actual_compact_pre")
        off = w
        order = raw[off : off + 4 * self.count]
        off += 4 * self.count
        pack = raw[off : off + 5472]
        off += 5472
        audit = raw[off:] if self.audit else None
        idx = self.rng.permutation(self.count).astype("<u4")
        need(order == idx.tobytes(), "independent_actor_order")
        report = verify_epoch(
            ref, idx, self.prior, pack, audit, epoch=epoch, prior_clock=self.clock
        )
        need(
            report["clock"] == meta["clock"]
            and report["pack_sha256"] == meta["proof"]["pack_sha"]
            and (sha(audit) if audit is not None else None) == meta["proof"]["audit_sha"],
            "actor_native_numeric_link",
        )
        # Independent CPU same-label replay; diagnostic only, no feedback.
        loss = 0.0
        for j in range(24):
            ii = idx[j * 64 : min((j + 1) * 64, self.count)]
            r = r2.direct(
                ref["x"][ii], ref["u"][ii], self.net64, self.fp64_clock, dtype=np.dtype("<f8")
            )
            self.net64 = r["post"]
            self.fp64_clock = r["clock"]
            loss += float(r["loss"]) * len(ii) / self.count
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
        # Store hashes/scalars only, one raw packet in scope. Never accumulate audit.
        self.epochs.append(report)
        return True


def create_site(gate, site, seed, mode):
    builds, uploads, identity = gate.make_site(site)
    worker = site / "gate/worker.mjs"
    stock = worker.read_text()
    cut = "async function positive(py,fx,opt){"
    need(stock.count(cut) == 1, "worker_anchor")
    worker.write_text(stock[: stock.index(cut)] + "\n" + derive.worker_body())
    (site / "gate/compose_native.mjs").write_text(derive.compose_native())
    (site / "gate/r2_native.mjs").write_text(derive.r2_native())
    count = ROSTER[str(seed)]["final_progress"]["active"]
    (site / "gate/COMPOSE_LAYOUT.json").write_text(json.dumps(derive.dynamic_layout(count)))
    dest = site / "gate/compose.js"
    subprocess.run(
        [
            str(ROOT / "web/node_modules/.bin/esbuild"),
            str(ROOT / "web/worker/optimal_webgpu_rva_r80_session.ts"),
            "--bundle",
            "--format=esm",
            "--platform=browser",
            "--target=es2022",
            "--legal-comments=none",
            f"--outfile={dest}",
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    fp = site / "session_fixture.json"
    fx = json.loads(fp.read_text())
    need(fx["profile"] == "q01" and fx["seed"] == seed and fx["updates"] == 40, "fixture")
    _, raw, rng = initial(seed, count)
    fx.update(
        compose_mode=mode,
        rows=count,
        actor_initial_sha=sha(raw),
        actor_order_sha=[sha(rng.permutation(count).astype("<u4").tobytes()) for _ in range(80)],
        native_counts=ROSTER[str(seed)]["native"],
        reserveLean=79128096 + 480 * (count - 1534),
        reserveAudit=84513696 + 2208 * (count - 1534),
    )
    fp.write_bytes(gate.jsbytes(fx))
    builds.update(
        r80_worker=sha(worker.read_bytes()),
        r80_bundle=sha(dest.read_bytes()),
        r80_observer=sha((site / "gate/compose_native.mjs").read_bytes()),
        r80_fixture=sha(fp.read_bytes()),
    )
    return builds, uploads, identity


def run_lane(v, legacy, old, folder, seed, mode):
    p = folder / f"{seed}-{mode}"
    p.mkdir()
    private = p / "private"
    private.mkdir(mode=0o700)
    receipt = p / "critic.json"
    os.environ.update(
        RVT_STAGE="u40",
        RVT_PROFILE="q01",
        RVT_SEED=str(seed),
        RVT_RECEIPT=str(receipt),
        RVT_PRIVATE=str(private),
        RVT_SOURCE_MANIFEST="bc51509095284b575df1f3307d8862cae713185f6e1b26b3590deec2a7af91e6",
    )
    # The accepted historical module reads env at import; ensure per-lane source module.
    q = load(RVT / "quality_check.py", "_r80_packet_quality")
    sys.modules["quality_check"] = q
    gate, _ = legacy.derive_browser(v)
    pin = gate.verify_sources()
    release = gate.load_module(gate.OLD / "browser_gate.py", "_r80_release").verify_dist()
    site = p / "site"
    site.mkdir()
    builds, uploads, identity = create_site(gate, site, seed, mode)
    source = gate.Store(pin, release, builds)
    store = ActorStore(
        source, q, private, seed, mode == "audit", ROSTER[str(seed)]["final_progress"]["active"]
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(gate.Quiet, directory=site))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                args=[
                    "--enable-unsafe-webgpu",
                    "--use-angle=swiftshader",
                    "--enable-unsafe-swiftshader",
                    "--enable-dawn-features=allow_unsafe_apis",
                ]
            )
            try:
                need(browser.version == BROWSER, "browser_version")
                page = browser.new_page()
                errors = []
                page.on("pageerror", lambda _: errors.append(1))
                page.expose_binding("persistBoundary", store.persist)
                page.expose_binding("reportProgress", source.report)
                page.goto(f"http://127.0.0.1:{server.server_port}/index.html")
                script = derive.rep(
                    gate.PAGE_SCRIPT,
                    "current=a.meta.ordinal;",
                    "current=a.meta.ordinal;\n   if(a.meta.kind==='actor'){clearTimeout(blockTimer);blockTimer=setTimeout(()=>terminate({success:false,stage:'actor_epoch_timeout'}),75000);}",
                )
                result = page.evaluate(script, {"updates": 40})
                need(
                    isinstance(result, dict) and result.get("success") is True and not errors,
                    "worker_result",
                )
            finally:
                browser.close()
        need(
            result["software"] is True
            and result["profile"] == "q01"
            and result["seed"] == seed
            and result["cleanup"] is True
            and result["mode"] == mode
            and source.ordinal == 41
            and result["native"] == ROSTER[str(seed)]["native"],
            "r80_source_actual",
        )
        ref = store.final_reference()
        need(
            result["final_clock"] == 960
            and len(result["boundaries"]) == 41
            and result["sourceFinal"]["progress"] == ROSTER[str(seed)]["final_progress"],
            "historical_final_source",
        )
        if mode not in ("lean", "audit"):
            f = result["fault"]
            expected = {
                "bad_pre": ("invalid_readback", 0, 0),
                "cancel": ("cancelled", 1, 1),
                "bad_post": ("invalid_readback", 79, 80),
            }[mode]
            need(
                (f["reason"], f["retained_epoch"], f["epochs"]) == expected
                and f["actual"]
                and f["cleanup"]
                and len(store.epochs) == expected[2],
                "actual_fault",
            )
            fault = result["raw"]["faultWitness"]
            if mode != "cancel":
                changed = bytearray(ref["witness"])
                changed[-12:-8] = (1).to_bytes(4, "little")
                need(bounded(fault, len(changed)) == bytes(changed), "actual_fault_witness")
            else:
                need(fault is None, "cancel_no_fault_witness")
            return (
                dict(
                    fault=f, teacher_sha256=sha(ref["teacher"]), source_final=store.source_science
                ),
                None,
                None,
            )
        need(
            len(store.epochs) == 80
            and store.pre == ref["witness"]
            and bounded(result["raw"]["post"], len(ref["witness"])) == store.pre
            and bounded(result["raw"]["network"], 4056) == store.prior,
            "atomic_final_native",
        )
        actor = result["actor"]
        need(
            actor["checkpoint"]["clock"] == store.clock
            and actor["checkpoint"]["epoch"] == 80
            and actor["checkpoint"]["network_sha256"] == sha(store.prior),
            "actor_final_identity",
        )
        # Historical full source science, independent from actor supervision.
        validator, derivative = old.derivative_validation(gate)
        keep = {
            "kind",
            "success",
            "software",
            "stage",
            "profile",
            "seed",
            "workload",
            "remaining_python",
            "proxies",
            "native_errors",
            "liveProxyAtNative",
            "boundaries",
            "uploads",
            "identity",
            "reservation",
            "native",
            "final_clock",
            "blocks",
            "final_digest",
            "first_pack_sha",
            "first_clock",
            "initial_checkpoint",
            "incomplete",
        }
        actual = validator(
            {k: t for k, t in result.items() if k in keep}, source, uploads, identity
        )
        actual.pop("incomplete", None)
        gate.receipt(
            "browser_complete",
            success=False,
            functional=True,
            software=True,
            browser=BROWSER,
            source_manifest=source.pin,
            release=source.release,
            builds=source.builds,
            **actual,
        )
        capture = {}
        quality, quality_hash = derived_quality(seed, capture)
        quality.main()
        sr = json.loads(receipt.read_text())
        need(
            sr["success"] and sr["science"] and sr["quality"]["status"] == "accepted",
            "source_science",
        )
        # Summarize per-epoch hashes/metrics; cap public result (audit aggregate).
        epochs = store.epochs
        stats = {}
        mask_counts = {}
        for e in epochs:
            if e["science"]:
                for k, counts in e["science"]["masks"].items():
                    slot = mask_counts.setdefault(k, {x: 0 for x in counts})
                    for x, val in counts.items():
                        slot[x] += val
                for label, measures in e["science"]["metrics"].items():
                    slot = stats.setdefault(label, {k: 0.0 for k in measures})
                    for k, val in measures.items():
                        slot[k] = max(slot[k], val)
        summary = dict(
            seed=seed,
            mode=mode,
            source_native=result["native"],
            source_final=store.source_science,
            source_quality=sr["quality"],
            runtime_stock={
                k: x
                for k, x in sr["runtime_stock_reference"].items()
                if k not in ("cpu", "gpu_fresh")
            },
            teacher_sha256=sha(ref["teacher"]),
            witness_sha256=sha(store.pre),
            network_sha256=sha(store.prior),
            clock=store.clock,
            epochs=[
                {
                    k: e[k]
                    for k in (
                        "epoch",
                        "clock",
                        "updates",
                        "skipped",
                        "loss",
                        "fp64_loss",
                        "fp64_drift",
                        "pack_sha256",
                        "network_sha256",
                    )
                }
                for e in epochs
            ],
            metrics=stats,
            mask_counts=mask_counts,
            audit_sha256=[e["science"]["audit_sha256"] for e in epochs if e["science"]],
            native_actor=actor["native"],
            counters=actor["counters"],
            handoff=actor["handoffCounters"],
            reserve=actor["reservation"]["total_bytes"],
            validator_derivative=derivative,
            quality_derivative=quality_hash,
            cleanup=True,
        )
        return summary, pack_params(store.prior), capture
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
        if private.is_dir():
            shutil.rmtree(private)


def main():
    v = verify()
    state = dict(
        source=v["source"],
        reverse=v["reverse"],
        a3_reverse=v["a3_reverse"],
        stage="old_regression",
        success=False,
        scope="actual_software_r80_actor_quality_not_hardware",
        hardware=False,
        qualified=False,
        results={},
        negatives={},
        completed_seeds=[],
    )
    emit(state)
    with tempfile.TemporaryDirectory(prefix="r80-f9-") as d:
        folder = Path(d)
        legacy, old = setup_ancestor(v, folder)
        state["old_regression"] = legacy_diagnostic(v, legacy, old, folder, state)
        emit(state)
        for mode in ("bad_pre", "cancel", "bad_post"):
            state["stage"] = mode
            emit(state)
            state["negatives"][mode] = run_lane(v, legacy, old, folder, 0, mode)[0]
            emit(state)
        from control_lab.optimization.optimal_control.webgpu_rva_r80_reference import (
            r80_stock_reference,
            r80_actor_quality,
        )

        for seeds in (PILOTS, HELDOUTS):
            for seed in seeds:
                state["stage"] = f"seed-{seed}"
                emit(state)
                lean, lp, _ = run_lane(v, legacy, old, folder, seed, "lean")
                audit, ap, cap = run_lane(v, legacy, old, folder, seed, "audit")
                need(
                    lean["teacher_sha256"] == audit["teacher_sha256"]
                    and lean["witness_sha256"] == audit["witness_sha256"]
                    and lean["network_sha256"] == audit["network_sha256"]
                    and [e["pack_sha256"] for e in lean["epochs"]]
                    == [e["pack_sha256"] for e in audit["epochs"]],
                    "same_device_lean_audit",
                )
                q = load(RVT / "quality_check.py", "_r80_actor_quality_problem")
                problem, _ = q.problem_for("u40", "q01", seed)
                stock = r80_stock_reference(problem, cap["actual"], cap["historical"])
                # Actual stock actor weights, never use critic enumeration.
                w = stock["actor"]
                params = tuple(
                    np.asarray(z, dtype="<f8")
                    for pair in zip(w["weights"], w["biases"], strict=True)
                    for z in pair
                )
                quality = r80_actor_quality(problem, {"fp64": params, "candidate": ap})
                state["results"][str(seed)] = dict(lean=lean, audit=audit, quality=quality)
                state["completed_seeds"].append(seed)
                emit(state)
                if quality["status"] != "accepted":
                    state.update(stage="quality_stop", success=False, quality=quality["status"])
                    emit(state)
                    return
        state.update(stage="complete", success=True, quality="accepted")
        emit(state)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("R80 gate failure:", type(e).__name__, flush=True)
        sys.exit(1)
