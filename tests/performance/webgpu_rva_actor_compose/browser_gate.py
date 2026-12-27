"""Prospective RVA06 actual software composition gate; no product or speed claim."""

from __future__ import annotations

import base64
import functools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright

from source_gate import ROOT, HERE, RVT, RVA, sha, need, verify, replace_exact
from compose_numeric import compact_reference, compact_validate, replay
from legacy_regression import derive_browser, load_derived, COUNTS

OUTPUT = Path(os.environ["RVA_COMPOSE_RECEIPT"])
LEGACY = Path(os.environ.get("RVA_LEGACY_RECEIPT", "/tmp/wg-rva-legacy-receipt.json"))
BROWSER = "151.0.7922.34"
MODES = (
    "lean",
    "audit",
    "bad_pre",
    "bad_post",
    "bad_pack",
    "cancel",
    "timeout",
    "device_loss",
)


def emit(state):
    b = (
        json.dumps(state, allow_nan=False, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()
    need(len(b) <= 512 * 1024, "composed_receipt_bound")
    tmp = OUTPUT.with_suffix(".tmp")
    tmp.write_bytes(b)
    tmp.chmod(0o600)
    tmp.replace(OUTPUT)


def bounded(value, n):
    need(type(value) is str and len(value) <= 4 * ((n + 2) // 3), "raw_packet_bound")
    b = base64.b64decode(value, validate=True)
    need(len(b) == n, "raw_packet_length")
    return b


def derivative_validation(gate):
    """Only supplemental old mini/negative roster omitted here: old-path ran it."""
    raw = (ROOT / RVT / "browser_gate.py").read_text()
    start = raw.index("    expected = (\n        FAULTS[(PROFILE, SEED)]")
    end = raw.index("    return {\n        k: v\n        for k, v in r.items()", start)
    replaced = raw[start:end]
    prefix = "def validated(r, store, uploads, identity):"
    function = raw[raw.index(prefix) : raw.index("\ndef main():", end)]
    derived = replace_exact(
        function,
        replaced,
        '    check(r["incomplete"] is True, "actual incomplete source refusal")\n'
        '    check(sum(x.stat().st_size for x in PRIVATE.iterdir()) <= MAX_PRIVATE, "private aggregate capture cap")\n',
    )
    ns = dict(gate.__dict__)
    exec(compile(derived, "<prospective_compose_critic_validate>", "exec"), ns)
    return ns["validated"], sha(derived.encode())


def derivative_quality():
    """Use all historical numerical/quality science; mini separately passed in legacy."""
    path = ROOT / RVT / "quality_check.py"
    source = path.read_text()
    text = replace_exact(
        source,
        '        roster.add("diagnostic.json")',
        "        # Composed lane does not repeat the separately verified legacy mini.",
    )
    a = text.index("        diagnostic = old.diagnostic(\n")
    z = text.index("        witness_result = None", a)
    text = replace_exact(
        text, text[a:z], '        diagnostic = {"scope": "legacy_mini_separate"}\n'
    )
    return load_derived(path, "_rva_composed_critic_quality", text, {}), sha(
        text.encode()
    )


def make_site(gate, site, mode):
    builds, uploads, identity = gate.make_site(site)
    worker = site / "gate/worker.mjs"
    stock = worker.read_text()
    cut = "async function positive(py,fx,opt){"
    need(stock.count(cut) == 1, "compose_worker_anchor")
    body = stock[: stock.index(cut)] + "\n" + (HERE / "compose_worker.mjs").read_text()
    worker.write_text(body)
    for name, source in (
        ("compose_native.mjs", HERE / "compose_native.mjs"),
        ("r2_native.mjs", ROOT / RVA / "native.mjs"),
        ("COMPOSE_LAYOUT.json", HERE / "COMPOSE_LAYOUT.json"),
    ):
        shutil.copyfile(source, site / "gate" / name)
    dest = site / "gate/compose.js"
    subprocess.run(
        [
            str(ROOT / "web/node_modules/.bin/esbuild"),
            str(ROOT / "web/worker/optimal_webgpu_rva_actor_session.ts"),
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
    need(
        fx["profile"] == "q01" and fx["seed"] == 0 and fx["updates"] == 40,
        "compose_fixture",
    )
    fx["compose_mode"] = mode
    fp.write_bytes(gate.jsbytes(fx))
    builds.update(
        compose_worker=sha(worker.read_bytes()),
        compose_bundle=sha(dest.read_bytes()),
        compose_observer=sha((site / "gate/compose_native.mjs").read_bytes()),
        compose_layout=sha((site / "gate/COMPOSE_LAYOUT.json").read_bytes()),
        compose_fixture=sha(fp.read_bytes()),
    )
    return builds, uploads, identity


def source_reference(gate, private):
    import quality_check as quality
    from control_lab.optimization.optimal_control.meshless_model import MeshlessModel

    problem, updates = quality.problem_for("u40", "q01", 0)
    need(updates == 40, "reference_problem")
    split = MeshlessModel.from_problem(problem).sample_splits(1536, 96, 1, 0)
    d, p, m, v, _, _, _, _, _, _ = quality.packet(private, 39, 40)
    final, _, _, _, _, _, rows, tele, meta, wit = quality.packet(private, 40, 40)
    need(
        d["checkpoint"]["digest"]
        == final["checkpoint"]["digest"]
        == final["checkpoint"]["prior"]
        and d["checkpoint"]["clock"] == final["checkpoint"]["clock"] == 960,
        "source_final_packet",
    )
    # Independently validate the final GPU teacher actual source even for
    # negative actor arms; exact old full critic science for both positives.
    _, valid, science = quality.teacher(
        problem,
        p,
        split["train"].astype("<f4"),
        rows,
        tele,
        meta,
        wit,
        profile="q01",
        seed=0,
        ordinal=40,
        split="train",
    )
    need(int(valid.sum()) == 1534, "source_final_active")
    x = np.asarray(split["train"], dtype="<f8", order="C")
    return compact_reference(x, rows, p, m, v), science


def check_worker_base(r, store):
    need(
        r["success"] is True
        and r["software"] is True
        and r["stage"] == "complete"
        and r["mode"] in MODES
        and (r["profile"], r["seed"], r["workload"]) == ("q01", 0, "u40")
        and r["cleanup"] is True
        and store.ordinal == 41
        and r["incomplete"] is True
        and r["closedSourceRefused"] is True,
        "compose_worker_identity",
    )
    need(
        len(r["boundaries"]) == 41
        and [b["sha256"] for b in r["boundaries"]] == store.packets
        and r["final_clock"] == 960
        and len(r["blocks"]) == 20
        and all(r["native"][k] == value for k, value in COUNTS.items()),
        "exact_src_roster",
    )
    need(
        sum(b["progress"]["processed"] for b in r["boundaries"]) == 66816
        and sum(
            b["progress"]["initial"] + b["progress"]["descent"] for b in r["boundaries"]
        )
        == 469422,
        "actual_source_origins_candidates",
    )
    need(
        r["remaining_python"] == r["proxies"] == r["liveProxyAtNative"] == 0,
        "actual_proxy_cleanup",
    )
    need(
        r["final_digest"]
        == r["sourceFinal"]["digest"]
        == r["boundaries"][-1]["digest"]
        == r["boundaries"][-2]["digest"],
        "frozen_final_source",
    )


def positive(r, store, reference, gate, private, receipt, uploads, identity):
    raw = r.pop("raw")
    need(
        set(raw) == {"pre", "post", "packets"} and len(raw["packets"]) == 2,
        "actual_actor_packets",
    )
    pre, post = (bounded(raw[k], 66560) for k in ("pre", "post"))
    proof = compact_validate(reference, pre, post)
    actor = r["actor"]
    identity_actor = actor["identity"]
    need(
        identity_actor["witness_sha256"] == proof["witness_sha256"]
        and identity_actor["teacher_hash"] == proof["teacher_sha256"]
        and identity_actor["critic_hash"] == proof["model_sha256"]
        and identity_actor["source_checkpoint_digest"] == r["final_digest"],
        "actual_witness_structural_pin",
    )
    packets = []
    audit = r["mode"] == "audit"
    for p in raw["packets"]:
        need(set(p) == {"order", "pack", "audit"}, "actor_packet_shape")
        packets.append(
            (
                bounded(p["order"], 6136),
                bounded(p["pack"], 5472),
                bounded(p["audit"], 448800) if audit else None,
            )
        )
        need(audit or p["audit"] is None, "lean_audit_absent")
    reports = replay(reference, packets, audit)
    for i, p in enumerate(actor["epochs"]):
        need(
            p["pack_sha"] == reports[i]["pack_sha256"]
            and p["audit_sha"] == reports[i]["audit_sha256"],
            "native_actor_numeric_link",
        )
    need(
        actor["checkpoint"]["network_sha256"] == reports[-1]["network_sha256"],
        "actor_final_network",
    )
    # Reuse old validated source roster and complete scientific validator, not
    # the old supplemental mini/negative runs already passed in legacy.
    f, derive_hash = derivative_validation(gate)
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
    record = {k: v for k, v in r.items() if k in keep}
    critic = f(record, store, uploads, identity)
    critic.pop("incomplete", None)
    # Historical quality validator expects this exact bounded receipt shape.
    gate.receipt(
        "browser_complete",
        success=False,
        functional=True,
        software=True,
        browser=BROWSER,
        source_manifest=store.pin,
        release=store.release,
        builds=store.builds,
        **critic,
    )
    quality, qhash = derivative_quality()
    quality.main()
    critic_result = json.loads(receipt.read_text())
    need(
        critic_result["success"] is True
        and critic_result["science"] is True
        and critic_result["quality"]["status"] == "accepted",
        "composed_critic_science",
    )
    # All private data discarded; only sanitized actor/report summaries.
    return dict(
        source=critic_result,
        teacher=proof,
        actor_epochs=reports,
        actor=actor,
        native=actor["native"],
        refusals=r["refusals"],
        admission=r["admission"],
        validator_derivative=derive_hash,
        quality_derivative=qhash,
        cleanup=True,
    )


def negative(r, reference, science):
    raw = r.pop("raw")
    b = bounded(raw["pre"], 66560)
    mode = r["mode"]
    if mode == "bad_pre":
        expected = bytearray(reference["witness"])
        expected[66528 + 5 * 4 : 66528 + 6 * 4] = (1).to_bytes(4, "little")
        need(b == bytes(expected), "actual_mutated_preseal")
    else:
        need(b == reference["witness"], "fault_source_witness")
    if mode == "bad_post":
        changed = bytearray(reference["witness"])
        changed[66528 + 5 * 4 : 66528 + 6 * 4] = (1).to_bytes(4, "little")
        need(
            bounded(raw["fault_packet"], 66560) == bytes(changed),
            "actual_mutated_postseal",
        )
    elif mode == "bad_pack":
        altered = bounded(raw["fault_packet"], 5472)
        need(np.isnan(np.frombuffer(altered, "<f4")[0]), "actual_mutated_actor_pack")
    else:
        need(raw["fault_packet"] is None, "no_unexpected_fault_packet")
    f = r["fault"]
    expected = {
        "bad_pre": "invalid_readback",
        "bad_post": "invalid_readback",
        "bad_pack": "invalid_readback",
        "cancel": "cancelled",
        "timeout": "timeout",
        "device_loss": "device_lost",
    }[mode]
    need(
        f["reason"] == expected
        and f["actual_fault"] is True
        and f["cleanup"] is True
        and f["retained_epoch"] == (0 if mode == "bad_pre" else 1)
        and f["clock"] == (0 if mode == "bad_pre" else 24),
        "actual_fault_atomicity",
    )
    return dict(
        fault=f,
        source_native=r["native"],
        source_final=science,
        source_teacher_sha256=sha(reference["teacher"]),
        actual_pre_sha256=sha(b),
        incomplete=r["incomplete"],
        refusals=r["refusals"],
        cleanup=True,
    )


def run_lane(v, folder, mode, state):
    p = folder / mode
    p.mkdir()
    private = p / "private"
    receipt = p / "critic-receipt.json"
    os.environ.update(
        RVT_STAGE="u40",
        RVT_PROFILE="q01",
        RVT_SEED="0",
        RVT_RECEIPT=str(receipt),
        RVT_PRIVATE=str(private),
        RVT_SOURCE_MANIFEST="bc51509095284b575df1f3307d8862cae713185f6e1b26b3590deec2a7af91e6",
    )
    gate, _ = derive_browser(v)
    pin = gate.verify_sources()
    os.environ["RVI03_RECEIPT"] = "/tmp/rva-compose-unused.json"
    release = gate.load_module(
        gate.OLD / "browser_gate.py", "_rva_compose_release_verifier"
    ).verify_dist()
    private.mkdir(mode=0o700)
    site = p / "site"
    site.mkdir()
    builds, uploads, identity = make_site(gate, site, mode)
    store = gate.Store(pin, release, builds)
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(gate.Quiet, directory=site)
    )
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
                need(browser.version == BROWSER, "actual_browser_version")
                page = browser.new_page()
                errors = []
                page.on("pageerror", lambda _: errors.append(1))
                page.expose_binding("persistBoundary", store.persist)
                page.expose_binding("reportProgress", store.report)
                page.goto(f"http://127.0.0.1:{server.server_port}/index.html")
                result = page.evaluate(gate.PAGE_SCRIPT, {"updates": 40})
                if not isinstance(result, dict) or result.get("success") is not True:
                    rr = result if isinstance(result, dict) else {}
                    state["failure"] = {
                        k: rr[k]
                        for k in ("stage", "reason", "check")
                        if isinstance(rr.get(k), str)
                        and re.fullmatch(r"[a-zA-Z0-9 _/-]{1,80}", rr[k])
                    }
                    state["failure"]["stored_boundaries"] = store.ordinal
                    state["failure"]["progress"] = store.progress
                    emit(state)
                    raise ValueError("actual_worker_failure")
                need(not errors, "page_errors")
            finally:
                browser.close()
        check_worker_base(result, store)
        reference, science = source_reference(gate, private)
        if mode in ("lean", "audit"):
            a = positive(
                result, store, reference, gate, private, receipt, uploads, identity
            )
            a["source_final"] = science
            return a
        return negative(result, reference, science)
    except Exception:
        if receipt.is_file() and receipt.stat().st_size <= 128 * 1024:
            # The historical receipt contains no raw arrays.
            state["critic_failure"] = json.loads(receipt.read_text())
            emit(state)
        raise
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
        if private.is_dir():
            shutil.rmtree(private)


def main():
    v = verify()
    old = json.loads(LEGACY.read_text())
    need(
        old["success"] is True
        and old["stage"] == "complete_legacy"
        and old["source"] == v["source"],
        "required_old_path_first",
    )
    state = dict(
        stage="compose_start",
        success=False,
        software=True,
        hardware=False,
        qualified=False,
        scope="actual_software_u40_r2_composed_science_not_quality",
        source=v["source"],
        legacy_sha256=sha(LEGACY.read_bytes()),
        reverse=v["reverse"],
        results={},
    )
    emit(state)
    with tempfile.TemporaryDirectory(prefix="rva06-compose-") as tmp:
        folder = Path(tmp)
        for mode in MODES:
            state["stage"] = mode
            emit(state)
            state["results"][mode] = run_lane(v, folder, mode, state)
            emit(state)
        lean, audit = (state["results"][k] for k in ("lean", "audit"))
        need(lean["teacher"] == audit["teacher"], "fresh_teachers_differ_inconclusive")
        need(
            [(p["pack_sha256"], p["network_sha256"]) for p in lean["actor_epochs"]]
            == [(p["pack_sha256"], p["network_sha256"]) for p in audit["actor_epochs"]],
            "fresh_lean_audit_bit_equal",
        )
        need(
            all(a["science"] is not None for a in audit["actor_epochs"])
            and all(a["science"] is None for a in lean["actor_epochs"]),
            "actor_science_modes",
        )
    state.update(
        stage="complete_compose", success=True, actor_quality="ND", physical_speed="ND"
    )
    emit(state)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("RVA06 composition failure:", type(error).__name__, flush=True)
        sys.exit(1)
