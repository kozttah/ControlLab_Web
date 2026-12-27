"""F9 software-only real dedicated Worker gate with bounded post-commit audit stream."""

from __future__ import annotations

import base64
import functools
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright

from quality_check import (
    ROOT,
    HERE,
    N,
    P,
    S,
    MAX_PACKET,
    MAX_PRIVATE,
    problem_for,
    bridge_json_identity,
    GateError,
    load_module,
    atomic_receipt,
    hex64,
)

DIST = ROOT / "web/dist"
OLD = ROOT / "tests/performance/webgpu_rvi_worker"
SELECTIVE = ROOT / "tests/performance/webgpu_rvi_selective"
TRAIN_OLD = ROOT / "tests/performance/webgpu_rvi_train_worker"
OUTPUT = Path(os.environ["RVT_RECEIPT"])
PRIVATE = Path(os.environ["RVT_PRIVATE"])
STAGE, PROFILE, SEED = (
    os.environ["RVT_STAGE"],
    os.environ["RVT_PROFILE"],
    int(os.environ["RVT_SEED"]),
)
U = 2 if STAGE == "u2" else 40
BROWSER = "151.0.7922.34"
PREFLIGHT = HERE.parent / "scan_split_preflight/SOURCE_SHA256.txt"
PREFLIGHT_SHA = "4135172dbb6a4e1b1ae26b2a25d9f0a7181ac94c4587a0f33ef7bae17457e34e"
BASE_SOURCES = {
    str((HERE / n).relative_to(ROOT))
    for n in ("PREREG.md", "browser_gate.py", "quality_check.py", "worker.mjs", "native_check.mjs")
} | {
    str(PREFLIGHT.relative_to(ROOT)),
    ".github/workflows/wg-rvt-train-u2-a2.yml",
    ".github/workflows/wg-rvt-quality-u40-a2.yml",
}
FAULTS = {
    ("ring", 0): {"nan_second_pack"},
    ("ring", 9): {"timeout_progress", "unresolved"},
    ("ring", 17): {"loss_commit", "unknown_status"},
    ("vant", 0): {"cancel_chunks", "progress_corrupt"},
    ("vant", 9): {
        "lane_witness",
        "cap0",
        "capInsufficient",
        "softwareRefused",
        "stale",
        "foreign",
        "parallel",
        "storageLimitStructural",
        "groupsLimitStructural",
        "bindingLimitStructural",
    },
    ("vant", 17): {"teacher_command", "teacher_mask", "guard_meta"},
}
FAULT_REASONS = {
    "nan_second_pack": "invalid_readback",
    "timeout_progress": "timeout",
    "unresolved": "numerically_uncertain",
    "loss_commit": "device_lost",
    "cancel_chunks": "cancelled",
    "progress_corrupt": "invalid_readback",
    "lane_witness": "invalid_readback",
    "teacher_command": "invalid_readback",
    "teacher_mask": "invalid_readback",
    "guard_meta": "invalid_readback",
    "unknown_status": "invalid_readback",
}
PROGRESS_PHASES = {
    "adapter",
    "block_start",
    "block_done",
    "boundary_ack",
    "isolated_minibatch",
    "witness_start",
    "witness_case",
    "continuation_fault_start",
    "continuation_fault_block_done",
    "fault_q01_refusals",
    "complete",
    *("fault_" + x for x in FAULT_REASONS),
}
FAILURE_STAGES = {
    "fault_continuation_cancel",
    "fault_q01_refusals",
    "bootstrap",
    "adapter",
    "pyodide",
    "resident_training",
    "isolated_minibatch",
    "witness",
    "complete",
    "browser_timeout",
    "block_timeout",
    "worker_event",
    "transport",
    *("fault_" + x for x in FAULT_REASONS),
}
FAILURE_REASONS = {
    "gate_failure",
    "unsupported_profile",
    "resource_limit",
    "RESOURCE_LIMIT",
    "adapter_unavailable",
    "software_refused",
    "timeout",
    "cancelled",
    "device_lost",
    "invalid_readback",
    "closed",
    "compute_failed",
    "numerically_uncertain",
}


def check(cond, label):
    if not cond:
        raise RuntimeError(label)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def jsbytes(value):
    return json.dumps(value, allow_nan=False, separators=(",", ":")).encode() + b"\n"


def receipt(stage, **data):
    atomic_receipt(
        OUTPUT,
        dict(
            stage=stage,
            scope="private_integrated_selective_resident_software_only",
            workload=STAGE,
            profile=PROFILE,
            seed=SEED,
            **data,
        ),
    )


def preflight_roster():
    check(sha(PREFLIGHT) == PREFLIGHT_SHA, "accepted correction preflight manifest")
    rows = {}
    for line in PREFLIGHT.read_text().splitlines():
        digest, path = line.split("  ", 1)
        check(
            path not in rows and hex64(digest) and sha(ROOT / path) == digest,
            "accepted correction source exact",
        )
        rows[path] = digest
    check(len(rows) == 77, "accepted correction source roster")
    return rows


def source_paths():
    return set(BASE_SOURCES) | set(preflight_roster())


def verify_sources():
    manifest = HERE / "SOURCE_SHA256.txt"
    pin = sha(manifest)
    check(pin == os.environ["RVT_SOURCE_MANIFEST"], "source manifest pin")
    paths = source_paths()
    seen = set()
    for line in manifest.read_text().splitlines():
        expected, name = line.split("  ", 1)
        check(name in paths and name not in seen and hex64(expected), "source roster")
        check(sha(ROOT / name) == expected, "source hash")
        seen.add(name)
    check(seen == paths, "source roster complete")
    # Native API observer and release verifier must be the accepted independent
    # historical source, not a rewritten instrumenter generated by the product.
    check(
        sha(OLD / "worker.mjs")
        == "28cf9272006d1aa134cc38a07053488eac8e35f6f0e55a416008209be15b7992",
        "native observer pin",
    )
    check(
        sha(OLD / "browser_gate.py")
        == "f653d02bc6ad2e8465939e7b7066f11b4ae3b285241f82778909dfdc0210f75a",
        "release observer pin",
    )
    return pin


def between(s, a, b):
    check(s.count(a) == s.count(b) == 1, "historical source anchors")
    return s[s.index(a) : s.index(b)]


def preflight_bridge_roster():
    from control_lab.optimization.optimal_control.webgpu_rvi_selective_train_reference import (
        reference_inputs,
    )

    roster = [("u2", profile, seed) for profile in ("ring", "vant") for seed in (0, 9, 17)] + [
        ("u40", "q01", seed) for seed in (0, 9, 17, 7, 23, 41)
    ]
    records = []
    for stage, profile, seed in roster:
        problem, _ = problem_for(stage, profile, seed)
        typed = reference_inputs(problem)["identity"]
        bridge = reference_inputs(problem, raw=bridge_json_identity(problem.to_dict()))["identity"]
        check(
            bridge["raw_hash"] != typed["raw_hash"]
            and all(bridge[k] == typed[k] for k in typed if k != "raw_hash"),
            "all12 bridge raw typed distinction",
        )
        records.append(
            dict(
                profile=profile,
                seed=seed,
                typed=typed["typed_hash"],
                bridge_raw=bridge["raw_hash"],
            )
        )
    check(
        records[0]["typed"] == "99130bf2297e45bcea0bd544618800f74fda8d0e51483289af1fd5eeafc9c423"
        and records[0]["bridge_raw"]
        == "41e6bf147c66f37d9141bc22f09a4564ab5a0cc0246efafe906d017efdd6ec81",
        "locked Pyodide bridge witness",
    )
    try:
        bridge_json_identity(-0.0)
    except GateError:
        pass
    else:
        raise RuntimeError("negative zero raw bridge accepted")
    return dict(count=len(records), sha256=hashlib.sha256(jsbytes(records)).hexdigest())


def make_site(site):
    from control_lab.optimization.optimal_control.webgpu_rvi_selective_train_reference import (
        reference_inputs,
    )
    from control_lab.optimization.optimal_control.webgpu_rvi_reference import (
        reference_model,
        greedy_reference,
    )

    (site / "dist").symlink_to(DIST, target_is_directory=True)
    (site / "gate").mkdir()
    (site / "index.html").write_text("<!doctype html><title>RVT F9 resident software gate</title>")
    old = (OLD / "worker.mjs").read_text()
    # Includes exact native wrapper and independent RVI03A verifyCall.
    pre = between(old, "class GateError extends Error", "async function fixtureGate(){")
    selective = (SELECTIVE / "worker.mjs").read_text()
    # Accepted P04 auxiliary standalone witness route. This is not training.
    witness_helpers = between(selective, "function selectiveInit(t,k){", "function noProxy(py){")
    witness_gate = between(
        selective, "async function witnessGate(f){", "let rejectionDiagnostic=null;"
    )
    built = site / "gate/worker.mjs"
    built.write_text(
        pre
        + "\n"
        + (HERE / "worker.mjs").read_text()
        + "\n"
        + witness_helpers
        + "\n"
        + witness_gate
    )
    shutil.copyfile(HERE / "native_check.mjs", site / "gate/native_check.mjs")
    hashes = dict(
        worker=sha(built),
        worker_body=sha(HERE / "worker.mjs"),
        native_prelude=hashlib.sha256(pre.encode()).hexdigest(),
        native_check=sha(HERE / "native_check.mjs"),
        witness_aux=hashlib.sha256((witness_helpers + witness_gate).encode()).hexdigest(),
    )
    for label, path in (
        ("session", "optimal_webgpu_rvi_selective_train_session.ts"),
        ("registry", "pyproxy_guard.ts"),
        ("kernel", "optimal_webgpu_rvi_kernel.ts"),
        ("selective", "optimal_webgpu_rvi_selective.ts"),
    ):
        dest = site / "gate" / (label + ".js")
        subprocess.run(
            [
                str(ROOT / "web/node_modules/.bin/esbuild"),
                str(ROOT / "web/worker" / path),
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
        hashes[label] = sha(dest)
    check(
        hashes["session"] == "19c2f744a74acca339210cbd8c0844e3ac6bc53af782e3728a902ecc17ea6e42",
        "accepted correction exact session bundle",
    )
    problem, updates = problem_for(STAGE, PROFILE, SEED)
    inp = reference_inputs(problem)
    k = inp["identity"]["graph_nodes"]
    reserve = {79: 67003184, 70: 63333592, 90: 71437752}[k]
    split = np.concatenate([inp["split32"]["train"], inp["split32"]["validation"]]).astype("<f4")
    p = inp["initial32"]
    pbytes = b"".join(a.tobytes() for a in p)
    hi_lo = inp["hi_lo"].astype("<f4")

    def hashb(b):
        return hashlib.sha256(b).hexdigest()

    expected_uploads = dict(
        model_physics=hashb(hi_lo[0, : k + 43].tobytes()),
        model_params=hashb(pbytes),
        physics=hashb(hi_lo.tobytes()),
        split=hashb(split.tobytes()),
        network=hashb(pbytes + bytes((2 * P + 64) * 4)),
    )
    rng = np.random.default_rng(np.random.SeedSequence(SEED).spawn(2)[0])
    from control_lab.optimization.optimal_control.webgpu_rvi_reference import (
        initial_parameters,
    )

    a = initial_parameters(rng, np.float32)
    check(
        all(x.tobytes() == y.tobytes() for x, y in zip(a, p, strict=True)),
        "independent mini initial",
    )
    tr = greedy_reference(
        reference_model(problem, p, np.float32), split[:N], np.zeros(2, np.float32)
    )
    active = np.flatnonzero(tr["admissible"])
    ix = active[rng.permutation(len(active))[:64]]
    check(len(ix) == 64, "mini fixed rows")
    data = dict(
        profile=PROFILE,
        seed=SEED,
        raw=problem.to_dict(),
        updates=updates,
        graph=k,
        reserve=reserve,
        upload_hashes=expected_uploads,
        bridge_raw_hash=reference_inputs(problem, raw=bridge_json_identity(problem.to_dict()))[
            "identity"
        ]["raw_hash"],
        typed_hash=inp["identity"]["typed_hash"],
        diagnostic=dict(rows=ix.tolist(), scores=tr["scores"][ix].tolist()),
    )
    if STAGE == "u2" and PROFILE == "ring":
        w = load_module(SELECTIVE / "fixtures.py", "rvt_witness")
        chosen = list(w.witnesses())[{0: slice(0, 2), 9: slice(2, 4), 17: slice(4, 6)}[SEED]]
        data["witnesses"] = []
        for layer, side, pw, params, x in chosen:
            m, _, _, pair = w.physical(pw, params)
            data["witnesses"].append(
                dict(
                    layer=layer,
                    side=side,
                    model=w.fields(m),
                    physics=pair.tolist(),
                    states=x.tolist(),
                )
            )
    target = site / "session_fixture.json"
    target.write_bytes(jsbytes(data))
    hashes["session_fixture"] = sha(target)
    return hashes, expected_uploads, inp["identity"]


class Quiet(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
        else:
            super().do_GET()

    def log_message(self, *_args):
        pass


def private_write(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


class Store:
    def __init__(self, pin, release, builds):
        self.ordinal = 0
        self.total = 0
        self.packets = []
        self.progress = None
        self.pin = pin
        self.release = release
        self.builds = builds

    def persist(self, _source, metadata, encoded):
        # Binding runs with the browser event loop blocked until persisted. It
        # returns only ACK, never target, weights, reference or policy.
        check(
            isinstance(metadata, dict)
            and set(metadata)
            == {
                "ordinal",
                "kind",
                "checkpoint",
                "permutation_hash",
                "permutation_count",
                "progress",
                "sha256",
            },
            "boundary message schema",
        )
        o = self.ordinal
        check(
            o <= U
            and metadata["ordinal"] == o
            and metadata["kind"] == ("final" if o == U else "update"),
            "boundary stream order",
        )
        check(
            type(encoded) is str and len(encoded) <= 4 * ((MAX_PACKET + 2) // 3),
            "boundary transport bound",
        )
        raw = base64.b64decode(encoded, validate=True)
        n = N if o == U else S
        p = metadata["permutation_count"]
        check(
            type(p) is int and (p == 0 if o == U else P < p <= N),
            "boundary permutation count",
        )
        size = 137 * n * 4 + (0 if o == U else 16936 + p * 4)
        cp = metadata["checkpoint"]
        check(
            set(cp)
            == {
                "identity",
                "digest",
                "prior",
                "update",
                "clock",
                "history_entry",
                "history_sha",
            }
            and "owner" not in cp["identity"]
            and "token" not in cp["identity"],
            "boundary redaction",
        )
        check(
            len(raw) == size
            and len(raw) <= MAX_PACKET
            and hashlib.sha256(raw).hexdigest() == metadata["sha256"],
            "boundary binary exact SHA",
        )
        desc = jsbytes(metadata)
        self.total += len(raw) + len(desc)
        check(
            len(desc) <= 16 * 1024 and self.total <= MAX_PRIVATE,
            "boundary modeled private cap",
        )
        private_write(PRIVATE / f"boundary-{o:02d}.bin", raw)
        private_write(PRIVATE / f"boundary-{o:02d}.json", desc)
        self.packets.append(metadata["sha256"])
        self.ordinal += 1
        return True

    def report(self, _source, value):
        # Bounded allowlisted progress only, no payload or private paths.
        check(
            isinstance(value, dict)
            and set(value)
            == {
                "kind",
                "seq",
                "phase",
                "ordinal",
                "block",
                "committed",
                "extra",
                "events",
            }
            and value["kind"] == "progress",
            "progress schema",
        )
        check(
            type(value["seq"]) is int
            and 1 <= value["seq"] <= 2048
            and (self.progress is None or value["seq"] > self.progress["seq"]),
            "progress order",
        )
        check(
            value["phase"] in PROGRESS_PHASES
            and all(
                type(value[k]) is int for k in ("ordinal", "block", "committed", "extra", "events")
            ),
            "progress fields",
        )
        check(
            -1 <= value["ordinal"] <= U + 1
            and 0 <= value["block"] <= 19
            and 0 <= value["committed"] <= U
            and 0 <= value["extra"] <= 8
            and 0 <= value["events"] <= 4096,
            "progress bounds",
        )
        self.progress = value
        receipt(
            "browser_progress",
            success=False,
            software=True,
            source_manifest=self.pin,
            release=self.release,
            builds=self.builds,
            progress=value,
            stored_boundaries=self.ordinal,
        )
        return True


PAGE_SCRIPT = """({updates})=>new Promise(resolve=>{
 const worker=new Worker('/gate/worker.mjs',{type:'module'});
 let current=null,done=false,blockTimer,progress=null,block=-1,expectedCommit=0;
 const terminate=value=>{if(done)return;done=true;clearTimeout(globalTimer);clearTimeout(blockTimer);worker.terminate();resolve({...value,last_progress:progress});};
 const globalTimer=setTimeout(()=>terminate({success:false,stage:'browser_timeout'}),updates===2?285000:6570000);
 if(updates===40)blockTimer=setTimeout(()=>terminate({success:false,stage:'block_timeout'}),300000);
 function b64(u){const a=new Uint8Array(u.buffer,u.byteOffset,u.byteLength),parts=[];for(let j=0;j<a.length;j+=8192)parts.push(String.fromCharCode(...a.subarray(j,j+8192)));return btoa(parts.join(''));}
 worker.onerror=()=>terminate({success:false,stage:'worker_event'});
 worker.onmessage=async e=>{
  if(done)return;
  const a=e.data;
  if(a?.kind==='progress'){
   progress=a;
   if(updates===40&&a.phase==='block_start'){
    if(a.block!==block+1||a.committed!==expectedCommit){terminate({success:false,stage:'transport'});return;}
    block=a.block;clearTimeout(blockTimer);blockTimer=setTimeout(()=>terminate({success:false,stage:'block_timeout'}),300000);
   }
   if(updates===40&&(a.phase==='continuation_fault_start'||a.phase==='continuation_fault_block_done')){
    if(expectedCommit!==40){terminate({success:false,stage:'transport'});return;}
    clearTimeout(blockTimer);blockTimer=setTimeout(()=>terminate({success:false,stage:'block_timeout'}),300000);
   }
   if(updates===40&&a.phase==='block_done'){
    if(a.block!==block||a.committed!==expectedCommit+2){terminate({success:false,stage:'transport'});return;}
    expectedCommit=a.committed;clearTimeout(blockTimer);blockTimer=setTimeout(()=>terminate({success:false,stage:'block_timeout'}),300000);
   }
   void window.reportProgress(a).catch(()=>terminate({success:false,stage:'transport'}));return;
  }
  if(a?.kind==='boundary'){
   if(current!==null||!(a.bytes instanceof Uint8Array)){terminate({success:false,stage:'transport'});return;}
   current=a.meta.ordinal;
   try{const ok=await window.persistBoundary(a.meta,b64(a.bytes));if(ok!==true)throw Error('persist');
    worker.postMessage({kind:'ack',ordinal:current,persisted:true});current=null;
   }catch{terminate({success:false,stage:'transport'});}
   return;
  }
  if(a?.kind==='complete'&&current===null){terminate(a);return;}
  terminate({success:false,stage:'transport'});
 };
 worker.postMessage('rvt-gate');
})"""


def validated(r, store, uploads, identity):
    check(
        r.get("success") is True
        and r.get("stage") == "complete"
        and r.get("software") is True
        and (r.get("workload"), r.get("profile"), r.get("seed")) == (STAGE, PROFILE, SEED),
        "worker cell identity",
    )
    check(
        r["remaining_python"] == r["proxies"] == r["native_errors"] == r["liveProxyAtNative"] == 0,
        "worker cleanup",
    )
    check(
        store.ordinal == U + 1
        and len(r["boundaries"]) == U + 1
        and [d["sha256"] for d in r["boundaries"]] == store.packets,
        "all native boundaries persisted",
    )
    check(
        r["uploads"] == uploads and r["identity"]["typed_hash"] == identity["typed_hash"],
        "actual initial identity",
    )
    check(
        r["reservation"]
        == {
            ("u2", "ring"): 67003184,
            ("u2", "vant"): 63333592,
            ("u40", "q01"): 71437752,
        }[(STAGE, PROFILE)],
        "native reserve",
    )
    n = r["native"]
    rows = U * S + N
    chunks = 7 * U + 6
    clock = 960 if U == 40 else 48 if PROFILE == "ring" else 26
    check(
        n["buffers"] == 21
        and n["pipelines"] == 10
        and n["teacherChunks"] == chunks
        and n["teacherDispatches"] == 6 * chunks
        and n["witnessDispatches"] == chunks
        and n["validatorDispatches"] == 2 * (U + 1)
        and n["checkpointReads"] == U
        and n["checkpointBytes"] == 16936 * U,
        "complete native work",
    )
    check(
        n["minibatches"] == r["final_clock"] == clock
        and n["frozenCopies"] == U + 1
        and n["teacherRetentions"] == U,
        "actual full optimizer/clock",
    )
    check(
        n["diagnosticReads"] == n["witnessDiagnosticReads"] == chunks
        and n["diagnosticBytes"] == 512 * rows
        and n["witnessDiagnosticBytes"] == 36 * rows,
        "actual postcommit native readbacks",
    )
    counts = [v["native"] for v in r["boundaries"]]
    for k in counts[0]:
        check(sum(v[k] for v in counts) == n[k], "native cumulative " + k)
    check(
        n["dispatch"] == 7 * chunks + 4 * (U + 1) + 2 * clock + U
        and n["maps"] == n["progressPackets"] + U + 2 * chunks
        and n["progressBytes"] == n["progressPackets"] * 128
        and n["downloadBytes"]
        == n["progressBytes"]
        + n["checkpointBytes"]
        + n["diagnosticBytes"]
        + n["witnessDiagnosticBytes"],
        "native exact totals",
    )
    check(
        len(r["blocks"]) == U // 2
        and all(
            x["completed"] == 2 * (j + 1)
            and x["block"] == j
            and x["digest"] == r["boundaries"][2 * j + 1]["digest"]
            for j, x in enumerate(r["blocks"])
        ),
        "continuation boundaries",
    )
    check(
        r["final_digest"] == r["boundaries"][-1]["digest"] == r["boundaries"][-2]["digest"],
        "final unchanged committed digest",
    )
    expected = (
        FAULTS[(PROFILE, SEED)]
        if U == 2
        else {
            0: {"continuation_cancel"},
            9: {"q01CapInsufficient", "q01SoftwareRefused"},
        }.get(SEED, set())
    )
    check(set(r["neg"]) == expected, "fault roster")
    for k, v in r["neg"].items():
        if k == "continuation_cancel":
            check(
                v
                == dict(
                    reason="cancelled",
                    last_update=2,
                    clock=48,
                    teacher_chunks=19,
                    validator_dispatches=5,
                    minibatches=48,
                    checkpoint_reads=2,
                    hit=True,
                ),
                "supplemental actual continuation rollback",
            )
        elif k in FAULT_REASONS:
            check(
                v["reason"] == FAULT_REASONS[k]
                and v["last_update"] == int(k == "nan_second_pack")
                and v["hit"] is True,
                "actual typed negative",
            )
            if k == "unresolved":
                check(
                    v["scan"]["error"] == 8
                    and v["scan"]["unresolved"] > 0
                    and v["scan"]["batches"] == v["scan"]["clock"] == 0,
                    "actual unresolved scan",
                )
            if k == "unknown_status":
                check(
                    v["scan"]["error"] == 16
                    and v["scan"]["processed"] == 1280
                    and v["scan"]["batches"] == v["scan"]["clock"] == 0
                    and v["status_copy_bytes"] == 4,
                    "actual noncanonical status rejection",
                )
        else:
            allowed = {
                "cap0": {"resource_limit"},
                "q01CapInsufficient": {"resource_limit", "RESOURCE_LIMIT"},
                "q01SoftwareRefused": {"software_refused"},
                "capInsufficient": {"resource_limit", "RESOURCE_LIMIT"},
                "softwareRefused": {"software_refused"},
                "parallel": {"unsupported_profile"},
                "stale": {True},
                "foreign": {True},
                "storageLimitStructural": {True},
                "groupsLimitStructural": {True},
                "bindingLimitStructural": {True},
            }
            check(v in allowed[k], "actual typed refusal")
    check(
        r["actualDiag"] == {"dispatch": ["regression", "adam"], "maps": 3, "bytes": 5296},
        "actual isolated mini",
    )
    raw = jsbytes(r["privateDiag"])
    check(len(raw) <= 32768, "mini private cap")
    private_write(PRIVATE / "diagnostic.json", raw)
    if U == 2 and PROFILE == "ring":
        check(
            len(r["privateWitness"]) == len(r["witnessNative"]) == 2,
            "supplemental witness roster",
        )
        private_write(PRIVATE / "witness.json", jsbytes(r["privateWitness"]))
    else:
        check(r["privateWitness"] is r["witnessNative"] is None, "no supplemental witness")
    check(
        sum(x.stat().st_size for x in PRIVATE.iterdir()) <= MAX_PRIVATE,
        "private aggregate capture cap",
    )
    return {
        k: v
        for k, v in r.items()
        if k
        not in {
            "kind",
            "success",
            "software",
            "stage",
            "profile",
            "seed",
            "workload",
            "privateDiag",
            "privateWitness",
            "last_progress",
        }
    }


def main():
    check(
        (STAGE == "u2" and (PROFILE, SEED) in FAULTS)
        or (STAGE == "u40" and PROFILE == "q01" and SEED in (0, 9, 17, 7, 23, 41)),
        "frozen matrix",
    )
    receipt("source", success=False)
    # Includes install/setup and literal build, checked before any WebGPU native
    # work. u40 gets the prospectively fixed 45-min setup/build cap.
    started = int(os.environ["RVT_SETUP_STARTED"])
    check(
        0 <= time.time() - started <= (2700 if U == 40 else 3600),
        "prospective setup build timeout",
    )
    pin = verify_sources()
    bridge_preflight = preflight_bridge_roster()
    os.environ["RVI03_RECEIPT"] = "/tmp/rvt-unused-old.json"
    release = load_module(OLD / "browser_gate.py", "rvt_release_verifier").verify_dist()
    check(not PRIVATE.exists(), "private path existing")
    PRIVATE.mkdir(mode=0o700)
    ok = False
    try:
        with tempfile.TemporaryDirectory(prefix="rvt-f9-") as tmp:
            site = Path(tmp)
            builds, uploads, identity = make_site(site)
            builds["bridge_roster_preflight"] = bridge_preflight
            store = Store(pin, release, builds)
            server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=site))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                receipt(
                    "browser",
                    success=False,
                    source_manifest=pin,
                    release=release,
                    builds=builds,
                )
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
                        check(browser.version == BROWSER, "browser version")
                        page = browser.new_page()
                        errors = []
                        page.on("pageerror", lambda _: errors.append(1))
                        page.on(
                            "console",
                            lambda m: errors.append(1) if m.type == "error" else None,
                        )
                        page.expose_binding("persistBoundary", store.persist)
                        page.expose_binding("reportProgress", store.report)
                        page.goto(f"http://127.0.0.1:{server.server_port}/index.html")
                        result = page.evaluate(PAGE_SCRIPT, {"updates": U})
                        if not isinstance(result, dict) or result.get("success") is not True:
                            r = result if isinstance(result, dict) else {}
                            label = r.get("check")
                            receipt(
                                "worker_failure",
                                success=False,
                                software=r.get("software") is True,
                                worker_stage=r.get("stage")
                                if r.get("stage") in FAILURE_STAGES
                                else "other",
                                reason=r.get("reason")
                                if r.get("reason") in FAILURE_REASONS
                                else "other",
                                check_label=label
                                if isinstance(label, str)
                                and re.fullmatch(r"[A-Za-z0-9 _/-]{1,64}", label)
                                else None,
                                source_manifest=pin,
                                release=release,
                                builds=builds,
                                progress=store.progress,
                                stored_boundaries=store.ordinal,
                                page_errors=len(errors),
                            )
                            raise RuntimeError("worker gate failed")
                        check(not errors, "page/console errors")
                        clean = validated(result, store, uploads, identity)
                        receipt(
                            "browser_complete",
                            success=False,
                            functional=True,
                            software=True,
                            browser=BROWSER,
                            source_manifest=pin,
                            release=release,
                            builds=builds,
                            **clean,
                        )
                        ok = True
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)
    finally:
        if not ok and PRIVATE.is_dir():
            shutil.rmtree(PRIVATE)


if __name__ == "__main__":
    main()
