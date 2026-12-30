"""Prospective native short C/RBC validation. Raw witness spool is temporary
and separate from sanitized receipt. No host result feeds the numerical loop.
"""

from __future__ import annotations
import importlib.util
import inspect
import json
import os
from pathlib import Path
import sys
import tempfile
import types

# Literal script execution has only its own directory on sys.path; unlike
# pytest it does not expose the checkout root. Import the exact pinned source,
# not an optionally installed host package.
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from source_gate import ROOT, HERE, verify, need, sha  # noqa:E402
from check_receipt import ROSTER, FAULTS, check_lane, pair, validate  # noqa:E402
import derive_c  # noqa:E402
from c_numeric import check_actor_epoch, GateError, ReferenceND  # noqa:E402

OLD = ROOT / "tests/performance/webgpu_rva_actor_quality"
RB = ROOT / "tests/performance/webgpu_rva_rb_short"
PACK = 9688
BLOCK = 1661728
SPOOL_CAP = 24 * BLOCK


def emit(path, state):
    data = (
        json.dumps(state, allow_nan=False, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()
    need(len(data) <= 1024 * 1024, "receipt_bound")
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.chmod(0o600)
    tmp.replace(path)


def load_base(folder):
    os.environ["RVA_QUALITY_RECEIPT"] = str(folder / "unused-a2.json")
    os.environ["RVI03_RECEIPT"] = str(folder / "unused-rvi03.json")
    if "RVA_COMPOSE_SETUP_STARTED" in os.environ:
        os.environ["RVT_SETUP_STARTED"] = os.environ["RVA_COMPOSE_SETUP_STARTED"]
    sys.path.insert(0, str(OLD))
    spec = importlib.util.spec_from_file_location("_rvc07_prior_source", OLD / "source_gate.py")
    source = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(source)
    sys.modules["source_gate"] = source
    spec = importlib.util.spec_from_file_location("_rvc07_prior_browser", OLD / "browser_gate.py")
    a = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = a
    spec.loader.exec_module(a)
    base = a.derive
    a.derive = types.SimpleNamespace(
        rep=base.rep,
        dynamic_layout=derive_c.dynamic_layout,
        worker_body=derive_c.worker_body,
        compose_native=derive_c.compose_native,
        r2_native=derive_c.r2_native,
    )
    return a


def store_cls(a):
    class CStore(a.ActorStore):
        """Separate transport ACK from heavy independent CPU verification."""

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.profile = a.loss_profile
            self.packets = []
            self.blocks = []
            self.spooled = 0
            self.spool = self.private / "actor-audit"
            self.spool.mkdir(mode=0o700)

        def persist(self, source, meta, encoded):
            kind = meta.get("kind")
            if kind not in ("actor", "actor_audit"):
                return self.source.persist(source, meta, encoded)
            epoch = len(self.packets) + 1
            need(
                self.source.ordinal == 41 and 1 <= epoch <= 2 and meta["epoch"] == epoch,
                "stream_epoch",
            )
            if kind == "actor_audit":
                need(
                    self.audit and set(meta) == {"ordinal", "kind", "epoch", "block", "sha256"},
                    "audit_meta",
                )
                b = len(self.blocks)
                need(
                    0 <= b < 12
                    and meta["block"] == b
                    and meta["ordinal"] == 43 + (epoch - 1) * 12 + b,
                    "audit_order",
                )
                raw = a.bounded(encoded, BLOCK)
                need(
                    sha(raw) == meta["sha256"] and self.spooled + BLOCK <= SPOOL_CAP,
                    "audit_hash_cap",
                )
                file = self.spool / f"epoch{epoch}-block{b:02}.bin"
                with file.open("xb") as f:
                    f.write(raw)
                file.chmod(0o600)
                self.spooled += BLOCK
                self.blocks.append((file, meta["sha256"]))
                return True
            need(
                set(meta)
                == {"ordinal", "kind", "epoch", "clock", "sha256", "proof", "checkpoint_digest"}
                and meta["ordinal"] == 40 + epoch,
                "actor_meta",
            )
            need(len(self.blocks) == (12 if self.audit else 0), "audit_block_count")
            hashes = [h for _, h in self.blocks] if self.audit else None
            proof = meta["proof"]
            need(proof["audit_hashes"] == hashes, "native_audit_hashes")
            w = 40 * self.count + 5200 if epoch == 1 else 0
            raw = a.bounded(encoded, w + 4 * self.count + PACK)
            need(sha(raw) == meta["sha256"], "actor_stream_hash")
            if w:
                self.pre = raw[:w]
            order = raw[w : w + 4 * self.count]
            pack = raw[w + 4 * self.count :]
            need(sha(pack) == proof["pack_sha"], "native_pack_hash")
            self.packets.append((meta, order, pack, self.blocks))
            self.blocks = []
            return True

        def verify_epochs(self):
            ref = self.final_reference()
            need(self.pre == ref["witness"] and not self.blocks, "source_preseal")
            self.epochs = []
            for meta, order, pack, blocks in self.packets:
                idx = self.rng.permutation(self.count).astype("<u4")
                need(order == idx.tobytes(), "independent_actor_order")
                paths = []
                for p, h in blocks:
                    need(p.stat().st_size == BLOCK and sha(p.read_bytes()) == h, "spool_integrity")
                    paths.append(p)
                report = check_actor_epoch(
                    self.problem,
                    ref,
                    idx,
                    self.prior,
                    pack,
                    paths if self.audit else None,
                    profile=self.profile,
                    epoch=meta["epoch"],
                    prior_clock=self.clock,
                )
                need(
                    report["clock"] == meta["clock"]
                    and report["pack_sha256"] == meta["proof"]["pack_sha"],
                    "native_numeric_link",
                )
                self.prior = pack[:4056]
                self.clock = report["clock"]
                report.update(checkpoint_digest=meta["checkpoint_digest"], native=meta["proof"])
                self.epochs.append(report)
                for p in paths:
                    p.unlink()
            need(
                self.spooled == (len(self.epochs) * 12 * BLOCK if self.audit else 0), "spool_total"
            )
            need(not any(self.spool.iterdir()), "spool_cleanup")
            return ref

    return CStore


def derive_create_site(a):
    src = inspect.getsource(a.create_site)
    src = derive_c.rep(
        src,
        '"web/worker/optimal_webgpu_rva_r80_session.ts"',
        '"web/worker/optimal_webgpu_rva_c_session.ts"',
    )
    src = derive_c.rep(
        src, "compose_mode=mode,", "compose_mode=mode,\n        lossProfile=loss_profile,"
    )
    src = derive_c.rep(src, "for _ in range(80)", "for _ in range(2)")
    src = derive_c.rep(
        src,
        "79128096 + 480 * (count - 1534)",
        "80465592 + 480 * (count - 1534) + 48 * (loss_profile == 'RBC')",
    )
    src = derive_c.rep(
        src,
        "84513696 + 2208 * (count - 1534)",
        "100406328 + 480 * (count - 1534) + 48 * (loss_profile == 'RBC')",
    )
    src = derive_c.rep(
        src,
        "    return builds, uploads, identity",
        """    builds.update(c_r2_native=sha((site/"gate/r2_native.mjs").read_bytes()), c_layout=sha((site/"gate/COMPOSE_LAYOUT.json").read_bytes()))
    if bundle_pins is not None:
        key=f"{seed}-{loss_profile}-{mode}"
        need(builds==bundle_pins["cells"][key],"c_exact_bundle_fixture")
    return builds, uploads, identity""",
    )
    exec(compile(src, str(OLD / "browser_gate.py"), "exec"), a.__dict__)


def derive_run_lane(a):
    a.ActorStore = store_cls(a)
    src = inspect.getsource(a.run_lane)
    src = derive_c.rep(
        src, "        ref = store.final_reference()", "        ref = store.verify_epochs()"
    )
    start = src.index('        if mode not in ("lean", "audit"):')
    end = src.index("        # Historical full source science", start)
    src = (
        src[:start]
        + """        need(result["loss_profile"]==loss_profile and store.pre==ref["witness"] and bounded(result["raw"]["network"],4056)==store.prior,"c_core_identity")
        actor=result["actor"]
        negative=mode not in ("lean","audit")
        if negative:
            f=result["fault"]
            expected={"cancel":"cancelled","device_loss":"device_lost","bad_pack":"invalid_readback"}[mode]
            need(f["reason"]==expected and f["mode"]==mode and f["actual"] is True and f["retained_epoch"]==1 and f["clock"]==store.clock and f["cleanup"] is True and len(store.epochs)==1 and actor["checkpoint"]["epoch"]==1,"c_actual_fault_atomic")
        else:
            need(len(store.epochs)==2 and bounded(result["raw"]["post"],len(ref["witness"]))==store.pre and actor["checkpoint"]["epoch"]==2,"c_final_seal")
            i=actor["identity"]
            rb=float(loss_profile=="RBC")
            need(i["mode"]==loss_profile and i["seed"]==seed and i["epochs"]==2 and i["rows"]==store.count and i["terms"]==list(loss_profile) and i["weights"]=={"R":rb,"B":rb,"C":1.0,"D":0.0,"E":0.0} and i["teacher_hash"]==sha(ref["teacher"]) and i["witness_sha256"]==sha(ref["witness"]) and i["source_checkpoint_digest"]==result["final_digest"],"c_identity_weights_source")
        need(actor["checkpoint"]["clock"]==store.clock and actor["checkpoint"]["network_sha256"]==sha(store.prior),"c_actor_checkpoint")
"""
        + src[end:]
    )
    start = src.index("        capture = {}")
    # Preserve historical validator/quality pass for both positive and negative source.
    end = src.index("        # Summarize per-epoch", start)
    # Historical quality verification is independent from actors, keep it.
    head = src[start:end]
    src = (
        src[:start]
        + head
        + """        if negative:
            return dict(seed=seed,profile=loss_profile,mode=mode,source_digest=result["final_digest"],source_native=result["native"],
                        teacher_sha256=sha(ref["teacher"]),witness_sha256=sha(store.pre),network_sha256=sha(store.prior),
                        clock=store.clock,epoch=store.epochs[0]["pack_sha256"],fault=result["fault"],cleanup=True)
        return dict(seed=seed,profile=loss_profile,mode=mode,source_digest=result["final_digest"],source_native=result["native"],
                    source_final=store.source_science,source_quality=sr["quality"],teacher_sha256=sha(ref["teacher"]),
                    witness_sha256=sha(store.pre),network_sha256=sha(store.prior),clock=store.clock,epochs=store.epochs,
                    admission=result["admission"],native_refusals=result["refusals"],source_closed=result["closedSourceRefused"],
                    native_actor=actor["native"],counters=actor["counters"],handoff=actor["handoffCounters"],
                    reserve=actor["reservation"]["total_bytes"],spool=store.spooled,cleanup=True)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
        if private.is_dir():
            shutil.rmtree(private)
"""
    )
    # Boundary ordinal need not be monotone on actor audit blocks, but each ACK
    # is matched and the independent host checks the exact chronological sequence.
    src = src.replace(
        "if(a.meta.kind==='actor')", "if(a.meta.kind==='actor'||a.meta.kind==='actor_audit')"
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
    path = Path(os.environ["RVC_SHORT_RECEIPT"])
    state = dict(
        schema="rvc-short-shared/1",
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
            paths=v["paths"],
            component=v["a2_component"],
            historical_short=v["historical_short"],
            finite_component=v["finite_component"],
            stage="prepare",
        )
        emit(path, state)
        pins = json.loads((HERE / "BUNDLE_PINS.json").read_text())
        with tempfile.TemporaryDirectory(prefix="rvc-short-") as tmp:
            folder = Path(tmp)
            a, legacy, old = prepare_base(v, folder, pins)
            for seed, profile, mode in (*ROSTER, *FAULTS):
                state["stage"] = f"{seed}-{profile}-{mode}"
                emit(path, state)
                a.loss_profile = profile
                p = folder / f"seed{seed}-{profile}-{mode}"
                p.mkdir()
                lane = a.run_lane(v, legacy, old, p, seed, mode)
                if mode in ("lean", "audit"):
                    check_lane(lane)
                    state["results"].append(lane)
                    if mode == "audit":
                        pair(*state["results"][-2:])
                else:
                    state["faults"].append(lane)
                emit(path, state)
            state.update(stage="complete", success=True)
            need(validate(state, v) == "accepted", "receipt")
            emit(path, state)
    except Exception as exc:
        # Do not publish arbitrary exceptions/paths, device identifiers or raw
        # values. Failure evidence stays local and no additional run is implied.
        state.update(
            success=False,
            failure={
                "disposition": "changes_requested"
                if isinstance(exc, GateError) and not isinstance(exc, ReferenceND)
                else "ND",
                "label": "numeric_mismatch"
                if isinstance(exc, GateError) and not isinstance(exc, ReferenceND)
                else "preflight_or_receipt",
            },
        )
        emit(path, state)
        raise


if __name__ == "__main__":
    # The import-only route exercises the exact CLI bootstrap without
    # loading the browser, starting a worker, or creating a gate receipt.
    if sys.argv[1:] == ["--import-only"]:
        print("rvc07-shared-import-ok")
    elif not sys.argv[1:]:
        main()
    else:
        raise SystemExit("unsupported RVC07 command arguments")
