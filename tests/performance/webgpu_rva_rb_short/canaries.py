"""Frozen prospective synthetic one-batch native RB canaries, not lease profiles."""

from __future__ import annotations
import importlib.util
import json
from pathlib import Path
import numpy as np
from control_lab.optimization.optimal_control.webgpu_rva_rb_reference import rb_batch
from control_lab.optimization.optimal_control.webgpu_rva_reference import actor_r_adam, ACTOR_SHAPES
from control_lab.optimization.optimal_control.webgpu_rvi_selective_precision import represented64
from rb_numeric import r2, need, bits, close, native_rows, ROW, CELL, P, PACK_WORDS, MODE

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
s = importlib.util.spec_from_file_location(
    "_rb_short_score_fixture",
    ROOT / "tests/performance/webgpu_rvb_score_native/rvb_score_fixtures.py",
)
assert s and s.loader
score_fixture = importlib.util.module_from_spec(s)
s.loader.exec_module(score_fixture)


def build():
    cases = score_fixture.build_cases()
    a = cases[1]
    rng = np.random.default_rng(573)
    p = tuple(
        np.ascontiguousarray(rng.normal(0, 0.1, size=shape).astype("<f4")) for shape in ACTOR_SHAPES
    )
    m = tuple(np.full_like(t, 0.2) for t in p)
    v = tuple(np.full_like(t, 0.3) for t in p)
    start = 3
    u = np.array([[-0.8, 0.25], [0.125, -0.5], [0.45, -0.25], [-0.25, 0.45]], dtype="<f4")
    q = np.array([0, 1, 0, 1], dtype="<f4")
    x = a["x"].copy()
    z = np.zeros_like(x)
    z[2:, 0] = 1.01
    zq = np.array([0, 2**-24, 1, 1 - 2**-24], dtype="<f4")
    out = []
    for name, mode, states, teacher in (
        ("zero", "B", z, zq),
        ("nonunit_b", "B", x, q),
        ("nonunit_rb", "RB", x, q),
    ):
        out.append(
            dict(
                name=name,
                profile=mode,
                x=states,
                x32=states.astype("<f4"),
                u=u,
                q=teacher,
                p=p,
                m=m,
                v=v,
                clock=start,
                model=a["model32"],
                raw_model=a["raw_model"],
                physics=a["physics"],
            )
        )
    return out


def expected(c):
    raw = c["raw_model"]
    m32 = c["model"]
    rep = represented64(m32)
    out = {}
    for name, model, x, dtype in (
        ("raw64", raw, c["x"], "<f8"),
        ("represented64", rep, c["x32"], "<f8"),
        ("ordered32", m32, c["x32"], "<f4"),
    ):
        p, m, v = (tuple(a.astype(dtype, order="C") for a in c[g]) for g in ("p", "m", "v"))
        r = rb_batch(
            model,
            x.astype(dtype, order="C"),
            c["u"].astype(dtype),
            c["q"].astype(dtype),
            p,
            c["profile"],
        )
        pp, mm, vv, t = actor_r_adam(p, m, v, r["grads"], c["clock"])
        out[name] = dict(r, post=r2.flatten((*pp, *mm, *vv)), clock=t)
    return out


def preflight(c):
    e = expected(c)
    r = e["raw64"]
    g = r2.flatten(r["grads"])
    for x in e.values():
        need(np.array_equal(np.sign(x["gap"]), np.sign(r["gap"])), "canary_ref_hinge")
        need(np.array_equal(x["hold"]["valid"], r["hold"]["valid"]), "canary_ref_valid")
        need(np.array_equal(x["hold"]["terminal"], r["hold"]["terminal"]), "canary_ref_terminal")
    if c["name"] == "zero":
        need(
            np.array_equal(np.sign(r["gap"]), [0, -1, 0, 1]) and not np.any(g) and r["clock"] == 3,
            "canary_zero_nonzero_m",
        )
        return 0, 0.0
    need(np.any(g) and r["clock"] == 4 and min(abs(r["gap"])) > 1e-4, "canary_nonzero_gradient")
    need(
        np.all(r["hold"]["valid"])
        and not np.any(r["hold"]["terminal"])
        and np.all(abs(r["hold"]["du"]) > 1e-9),
        "canary_physical_du_both",
    )
    need(
        min(np.min(abs(r["h"])), np.min(abs(r["z"])), np.min(r["hold"]["kink"])) > 1e-4,
        "canary_smooth",
    )
    p = tuple(a.astype("<f8") for a in c["p"])
    x = c["x"]
    u = c["u"].astype("<f8")
    q = c["q"].astype("<f8")
    err = 0.0
    for i in range(2):
        plus = [a.copy() for a in p]
        minus = [a.copy() for a in p]
        plus[-1][i] += 1e-6
        minus[-1][i] -= 1e-6
        hi = rb_batch(c["raw_model"], x, u, q, tuple(plus), c["profile"])
        lo = rb_batch(c["raw_model"], x, u, q, tuple(minus), c["profile"])
        need(
            np.array_equal(np.sign(hi["gap"]), np.sign(lo["gap"]))
            and np.array_equal(hi["h"] > 0, lo["h"] > 0)
            and np.array_equal(hi["z"] > 0, lo["z"] > 0),
            "canary_fd_branch",
        )
        fd = (
            sum(t["value"] for t in hi["terms"].values())
            - sum(t["value"] for t in lo["terms"].values())
        ) / 2e-6
        target = r["grads"][-1][i]
        need(np.allclose(fd, target, atol=1e-8, rtol=1e-5), "canary_fd")
        err = max(err, abs(float(fd - target)))
    return 2, err


def wire(cases):
    return score_fixture.plain(
        [
            dict(
                name=c["name"],
                profile=c["profile"],
                teacher=np.column_stack((c["x32"], c["u"], c["q"])),
                model=c["model"],
                physics=c["physics"],
                network=r2.flatten((*c["p"], *c["m"], *c["v"])),
                clock=c["clock"],
            )
            for c in cases
        ]
    )


def verify(c, pack, audit):
    e = expected(c)
    n = len(c["x"])
    w = r2.words(pack, PACK_WORDS, "canary_pack")
    p = w[6 * P :]
    a = r2.words(audit, n * ROW + CELL, "canary_audit")
    rows = a[: n * ROW].reshape(n, ROW)
    fs = rows.view("<f4")
    nv = native_rows(rows, fs, c["q"], c["profile"], c["model"], c["x32"])
    need(np.array_equal(rows[:, 0], np.arange(n, dtype="<u4")), "canary_order")
    cell = a[n * ROW :]
    cf = cell.view("<f4")
    pre = r2.flatten((*c["p"], *c["m"], *c["v"]))
    need(np.array_equal(cell[24 : 24 + 3 * P], bits(pre)), "canary_pre")
    post = cf[24 + 3 * P : 24 + 6 * P]
    g = cf[24 + 6 * P : 24 + 7 * P]
    gr = cf[24 + 7 * P : 24 + 8 * P]
    gb = cf[24 + 8 * P :]
    nz = int(np.any(g != 0))
    clock = c["clock"]
    need(
        np.array_equal(cell[[0, 1, 2, 3, 4, 7]], [clock, clock + nz, n, 0, nz, 0]),
        "canary_adam_clock",
    )
    need(
        np.array_equal(
            p[[0, 1, 2, 3, 4, 5, 6, 7, 12, 31, 38, 39]],
            [n, n, clock + nz, clock, 0, 1, nz, 1 - nz, 0, 0, MODE[c["profile"]], 0],
        ),
        "canary_pack_progress",
    )
    need(
        np.array_equal(w[: 3 * P], bits(post))
        and np.array_equal(w[3 * P : 6 * P], bits(cf[24 + 6 * P :])),
        "canary_final_pack",
    )
    need((gr + gb).tobytes() == g.tobytes(), "canary_grad_combine")
    if not nz:
        need(np.array_equal(bits(pre), bits(post)), "canary_exact_skip")
    if c["profile"] == "B":
        need(not np.any(bits(gr)), "canary_absent_R")
    stats = {}
    for name, r in e.items():
        need(np.array_equal(np.sign(nv["gap"]), np.sign(r["gap"])), "canary_strict_hinge")
        need(
            np.array_equal(nv["score"][:, 1] == 1, r["hold"]["valid"])
            and np.array_equal(nv["score"][:, 2] == 1, r["hold"]["terminal"]),
            "canary_branch",
        )
        for label, actual, want in (
            ("y", fs[:, 1:3], r["y"]),
            ("q", nv["score"][:, 0], r["hold"]["value"]),
            ("du", nv["score"][:, 16:18], r["hold"]["du"]),
            ("g", g, r2.flatten(r["grads"])),
            ("post", post, r["post"]),
            ("gB", gb, r2.flatten(r["terms"]["B"]["grads"])),
        ):
            close(actual, want, name + "_" + label, stats)
        close(cf[9], r["terms"]["B"]["value"], name + "_lossB", stats)
        if c["profile"] == "RB":
            close(gr, r2.flatten(r["terms"]["R"]["grads"]), name + "_gR", stats)
            close(cf[8], r["terms"]["R"]["value"], name + "_lossR", stats)
        need(r["clock"] == clock + nz, "canary_oracle_clock")
    count, fd = preflight(c)
    return dict(
        name=c["name"],
        profile=c["profile"],
        clock=clock + nz,
        nonzero=nz,
        exact_skip=not nz,
        counts=nv["counts"].tolist(),
        fd_count=count,
        fd_error=fd,
        metrics=stats,
        pack_sha256=r2.sha(pack),
        audit_sha256=r2.sha(audit),
    )


if __name__ == "__main__":
    cases = build()
    print(r2.sha(score_fixture.canonical(wire(cases))))
    for c in cases:
        print(c["name"], preflight(c))


def upload_hashes(c):
    m = c["model"]
    data = np.asarray(
        [float(n["c"]) if n["opcode"] == 0 else 0.0 for n in m["ir"]["nodes"]], dtype="<f4"
    )
    geometry = tuple(
        m[k]
        for k in (
            "state_lower",
            "state_upper",
            "target_lower",
            "target_upper",
            "center",
            "scale",
            "action_lower",
            "action_upper",
        )
    )
    model = np.concatenate(
        (
            data,
            *geometry,
            np.asarray([0, 0, m["dt"]], dtype="<f4"),
            *(p.reshape(-1) for p in m["params"]),
        )
    ).astype("<f4")
    n = len(c["x"])
    teacher = np.column_stack((c["x32"], c["u"], c["q"])).astype("<f4")
    order = np.arange(n, dtype="<u4")
    network = r2.flatten((*c["p"], *c["m"], *c["v"]))
    progress = np.zeros(40, dtype="<u4")
    progress[0] = n
    progress[2] = progress[3] = c["clock"]
    progress[38] = MODE[c["profile"]]
    progress.view("<f4")[10] = np.float32(1e30)
    bc = np.asarray(
        [1 - (0.999 if i % 2 else 0.9) ** (c["clock"] + i // 2 + 1) for i in range(48)], dtype="<f4"
    )
    return [
        r2.sha(x.tobytes()) for x in (model, c["physics"], teacher, order, network, progress, bc)
    ]


# A2 diagnostic enums are deliberately closed. Never publish exception text.
CANARY_CHECKS = frozenset(
    [
        "actor_counters",
        "actor_margin_native",
        "actor_masks_native",
        "actor_range",
        "actor_readback",
        "actor_transfer",
        "b_only_row_regression",
        "bind_index",
        "canary_actual_bytes",
        "canary_actual_native",
        "canary_adam_clock",
        "canary_audit",
        "canary_bind_roster",
        "canary_branch",
        "canary_branches",
        "canary_browser_pin",
        "canary_buffer_roster",
        "canary_bundle_pins",
        "canary_byte_link",
        "canary_chronology",
        "canary_cleanup",
        "canary_clock_skip",
        "canary_compile",
        "compile_preflight_trace",
        "compile_preflight_roster",
        "compile_preflight_nodes",
        "compile_preflight_proof",
        "canary_device_close",
        "canary_exact_skip",
        "canary_fd",
        "canary_fd_branch",
        "canary_final_pack",
        "canary_fixed_rows",
        "canary_fixture_fetch",
        "canary_fixture_pin",
        "canary_grad_combine",
        "canary_independent_upload_hashes",
        "canary_native_hash",
        "canary_native_roster",
        "canary_nonzero_gradient",
        "canary_numeric",
        "canary_oracle_clock",
        "canary_order",
        "canary_pack",
        "canary_pack_progress",
        "canary_physical_du_both",
        "canary_pipeline_roster",
        "canary_pre",
        "canary_ref_hinge",
        "canary_ref_terminal",
        "canary_ref_valid",
        "canary_roster",
        "canary_secure",
        "canary_size",
        "canary_smooth",
        "canary_software_device",
        "canary_strict_hinge",
        "canary_upload_hashes",
        "canary_work",
        "canary_zero_nonzero_m",
        "dispatch",
        "endpoint_constant_exact",
        "endpoint_guard_canonical",
        "exact_endpoints",
        "native_admissions",
        "native_branch_flags",
        "native_finite_flag",
        "native_guard_value_du",
        "native_held_sentinel",
        "native_identity",
        "native_invalid",
        "native_method",
        "native_refusals",
        "native_tail_counts",
        "native_teacher_score",
        "native_terminal",
        "no_unresolved",
        "nonunit_physical_bounds",
        "nonunit_physical_command",
        "one_device",
        "ordered32_du",
        "ordered32_g",
        "ordered32_gB",
        "ordered32_gR",
        "ordered32_lossB",
        "ordered32_lossR",
        "ordered32_post",
        "ordered32_q",
        "ordered32_y",
        "pass",
        "physical_command",
        "python_error_other",
        "raw64_du",
        "raw64_g",
        "raw64_gB",
        "raw64_gR",
        "raw64_lossB",
        "raw64_lossR",
        "raw64_post",
        "raw64_q",
        "raw64_y",
        "represented64_du",
        "represented64_g",
        "represented64_gB",
        "represented64_gR",
        "represented64_lossB",
        "represented64_lossR",
        "represented64_post",
        "represented64_q",
        "represented64_y",
        "row_finite_reserved",
        "score_flags",
        "strict_hinge",
        "trace_bound",
        "worker_bad_progress",
        "worker_error",
        "worker_error_other",
        "worker_timeout",
        "compute_failed",
        "resource_limit",
        "timeout",
        "cancelled",
        "device_lost",
        "unsupported_profile",
        "invalid_readback",
        "canaries_worker",
    ]
)
CANARY_CHECKS = (
    CANARY_CHECKS
    | frozenset(
        f"{prefix}_{metric}_{suffix}"
        for prefix in ("raw64", "represented64", "ordered32")
        for metric in ("y", "q", "du", "g", "post", "gB", "lossB", "gR", "lossR")
        for suffix in ("shape", "finite", "tolerance")
    )
    | frozenset(("canary_pack_length", "canary_audit_length"))
)
CANARY_STAGES = frozenset(
    [
        "prepare",
        "preflight_source",
        "preflight_adapter",
        "preflight_device",
        "preflight_lean",
        "preflight_audit",
        "preflight_cleanup",
        "preflight_verify",
        "fixture_hash",
        "bundle",
        "browser_launch",
        "browser_identity",
        "worker_transport",
        "worker_init",
        "fixture_fetch",
        "fixture_cell",
        "adapter",
        "device",
        "allocate",
        "shader_source",
        "shader_compile",
        "bind",
        "pipeline",
        "score_setup",
        "upload",
        "encode",
        "submit_pack",
        "map_pack",
        "submit_audit",
        "map_audit",
        "observe",
        "cleanup",
        "compare",
        "receipt",
    ]
)
CANARY_ENTRIES = frozenset(
    [
        "none",
        "actor_rb_forward",
        "actor_rb_r_vjp",
        "actor_rb_b_vjp",
        "actor_rb_reduce",
        "actor_rb_decide",
        "actor_adam",
        "actor_advance",
        "actor_rb_pack",
        "actor_rb_audit_pre",
        "actor_rb_audit_post",
        "actor_vi_score",
    ]
)
CANARY_CELLS = frozenset(("none", "zero", "nonunit_b", "nonunit_rb"))


def safe_diagnostic(value):
    if type(value) is not dict:
        value = {}
    out = {}
    for field, allowed, default in (
        ("stage", CANARY_STAGES, "worker_transport"),
        ("cell", CANARY_CELLS, "none"),
        ("entry", CANARY_ENTRIES, "none"),
        ("check", CANARY_CHECKS, "python_error_other"),
    ):
        q = value.get(field)
        out[field] = q if type(q) is str and q in allowed else default
    return out


class CanaryDiagnostic(ValueError):
    def __init__(self, diagnostic):
        self.diagnostic = safe_diagnostic(diagnostic)
        super().__init__("canary_diagnostic")


def run_canaries(folder, pins, on_partial=lambda record: None, on_preflight=lambda record: None):
    stage = {"stage": "prepare", "cell": "none", "entry": "none"}

    def mark(s, cell="none"):
        stage.update(stage=s, cell=cell)

    try:
        return _run_canaries(folder, pins, on_partial, mark, on_preflight)
    except CanaryDiagnostic:
        raise
    except Exception as e:
        # Only known enum values can leave this boundary, as a label.
        label = str(e)
        raise CanaryDiagnostic({**stage, "check": label}) from None


def _run_canaries(folder, pins, on_partial, mark, on_preflight):
    """Dedicated Worker software-only self-contained native direct shader canaries."""
    import base64
    import functools
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
    import shutil
    import subprocess
    import threading
    from playwright.sync_api import sync_playwright
    from rb_numeric import sha, PACK_BYTES

    cells = build()
    folder.mkdir()
    mark("fixture_hash")
    fixture = score_fixture.canonical(wire(cells))
    need(
        sha(fixture) == "020eef1c6e1535acb07fb661c247e7d8b637ff87810953d9395cf28ad1cb0ae3",
        "canary_fixture_pin",
    )
    (folder / "fixture.json").write_bytes(fixture)
    # Python independently compares the received exact list after Worker
    # return; the Worker also checks it before its first canary allocation.
    (folder / "compile-pins.json").write_text(
        json.dumps(pins["compile_preflight"], separators=(",", ":"))
    )
    (folder / "index.html").write_text("<!doctype html><title>Private RB canaries</title>")
    shutil.copyfile(HERE / "canary.mjs", folder / "worker.mjs")
    shutil.copyfile(ROOT / "tests/performance/webgpu_rva_actor/native.mjs", folder / "native.mjs")
    hashes = {
        "canary_worker": sha((folder / "worker.mjs").read_bytes()),
        "canary_native": sha((folder / "native.mjs").read_bytes()),
    }
    mark("bundle")
    for label, source in (
        ("rb", "optimal_webgpu_actor_vi_rb.ts"),
        ("score", "optimal_webgpu_actor_vi_score.ts"),
        ("selective", "optimal_webgpu_rvi_selective.ts"),
    ):
        dest = folder / (label + ".js")
        subprocess.run(
            [
                str(ROOT / "web/node_modules/.bin/esbuild"),
                str(ROOT / "web/worker" / source),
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
        hashes[label] = sha(dest.read_bytes())
    need(hashes == pins["canaries"], "canary_bundle_pins")

    class Quiet(SimpleHTTPRequestHandler):
        extensions_map = {
            **SimpleHTTPRequestHandler.extensions_map,
            ".mjs": "text/javascript",
            ".js": "text/javascript",
        }

        def log_message(self, *a):
            pass

        def end_headers(self):
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=folder))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        mark("browser_launch")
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
                mark("browser_identity")
                need(browser.version == "151.0.7922.34", "canary_browser_pin")
                page = browser.new_page()
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                need(page.evaluate("isSecureContext&&crossOriginIsolated"), "canary_secure")
                mark("worker_transport")
                got = page.evaluate(
                    """async()=>await new Promise(resolve=>{const w=new Worker('/worker.mjs',{type:'module'}),records=[];let closed=false,preflight=null;const done=x=>{if(closed)return;closed=true;clearTimeout(timer);w.terminate();resolve({...x,records,preflight});};const bad=check=>done({success:false,failure:{stage:'worker_transport',cell:'none',entry:'none',check}});const timer=setTimeout(()=>bad('worker_timeout'),240000);w.onmessage=e=>{const d=e.data;if(d?.preflight){if(preflight||records.length)return bad('worker_bad_progress');preflight=d.preflight;return;}if(Number.isInteger(d?.progress)){if(!preflight||d.progress!==records.length+1||records.length>=3||!d.record)return bad('worker_bad_progress');records.push(d.record);return;}done(d);};w.onerror=()=>bad('worker_error');})"""
                )
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
    need(type(got) is dict and type(got.get("records")) is list, "canaries_worker")
    records = got["records"]
    if got.get("preflight") is not None:
        mark("preflight_verify")
        from check_receipt import check_compile_preflight

        check_compile_preflight(got["preflight"], pins)
        on_preflight(got["preflight"])
    else:
        need(not records and got.get("success") is not True, "compile_preflight_proof")
    need(len(records) <= len(cells), "canary_roster")
    out = []
    for c, r in zip(cells[: len(records)], records, strict=True):
        mark("compare", c["name"])
        n = len(c["x"])
        w = base64.b64decode(r["pack"], validate=True)
        a = base64.b64decode(r["audit"], validate=True)
        need(
            len(w) == PACK_BYTES and len(a) == 4 * (n * ROW + CELL) and r["name"] == c["name"],
            "canary_size",
        )
        need(sha(w) == r["pack_sha"] and sha(a) == r["audit_sha"], "canary_byte_link")
        proof = verify(c, w, a)
        raw_native = r["native"]
        # Whitelist the exact aggregate output fields; never propagate an
        # arbitrary record, nested browser payload, extra field or raw bytes.
        from check_receipt import hex64, check_canary_record

        integer_keys = (
            "buffers",
            "dispatches",
            "copies",
            "maps",
            "submits",
            "pipelines",
            "writes",
            "uploadBytes",
            "downloadBytes",
        )
        need(
            type(raw_native) is dict
            and all(
                type(raw_native.get(k)) is int and 0 <= raw_native[k] <= 1024 * 1024
                for k in integer_keys
            )
            and type(raw_native.get("upload_sha")) is list
            and len(raw_native["upload_sha"]) == 7
            and all(hex64(h) for h in raw_native["upload_sha"])
            and hex64(raw_native.get("trace_sha")),
            "canary_actual_native",
        )
        native = {k: raw_native[k] for k in (*integer_keys, "upload_sha", "trace_sha")}
        need(native["upload_sha"] == upload_hashes(c), "canary_independent_upload_hashes")
        need(
            r["cleanup"] is True
            and native["buffers"] == 18
            and native["dispatches"] == 11
            and native["maps"] == native["copies"] == native["submits"] == 2
            and native["pipelines"] == 11
            and native["writes"] == 7
            and native["downloadBytes"] == len(w) + len(a),
            "canary_actual_native",
        )
        # Only compact, already independently checked result; raw packets stay
        # ephemeral. Caller may preserve the verified prefix on subsequent failure.
        out.append({**proof, "native": native, "cleanup": True})
        check_canary_record(out[-1])
        on_partial(out[-1])
    if got.get("success") is not True:
        raise CanaryDiagnostic(got.get("failure"))
    need(got.get("software") is True and len(records) == len(cells), "canary_roster")
    return dict(software=True, hardware=False, fixture=sha(fixture), bundles=hashes, records=out)
