"""Phase 13 real Chromium /preview/ benchmark, no RPC substitution."""

import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright
from control_lab.io.meshless import export_meshless_ctrlab
from tests.e2e.test_actor_loss_close import _direct_vi
from tests.e2e.test_optimal_control_e2e import DIST, TAP, rpc_results

ROOT = (
    Path(__file__).resolve().parents[2]
    if Path(__file__).parent.name == "performance"
    else Path.cwd()
)
WASM = "/preview/wasm/optimal_control_rust.wasm"
TRAIN = "optimal_control.meshless_train"
PREP = "optimal_control.meshless_prepare"
DIAG = "optimal_control.meshless_diagnose"
TAP_TIMED = (
    TAP.replace("progress:[]", "clock:{}, progress:[]")
    .replace(
        "if (ev.data?.kind==='rpc_response') f9Rpc.received.push(ev.data.response);",
        "if (ev.data?.kind==='rpc_response') {const r=ev.data.response; if (f9Rpc.clock[r.request_id]) f9Rpc.clock[r.request_id].end=performance.now(); f9Rpc.received.push(r);}",
    )
    .replace(
        "if (m?.kind==='rpc_request') f9Rpc.sent.push(m.request);",
        "if (m?.kind==='rpc_request') {f9Rpc.clock[m.request.request_id]={start:performance.now()}; f9Rpc.sent.push(m.request);}",
    )
)


def fixture(n, gn, full, seed):
    if n == 6:
        p = json.loads(
            (ROOT / "docs/audits/FASE_13_PERF_RUST.md")
            .read_text()
            .split("```json\n")[1]
            .split("```")[0]
        )
    else:
        m = 4 if n == 12 else 8
        p = dict(
            version="1.0",
            mode="meshless",
            states=[dict(name=f"x{i}", lower=-1, upper=1) for i in range(n)],
            actions=[dict(name=f"u{i}", lower=-1, upper=1) for i in range(m)],
            dynamics=[
                f"-0.15*x{i}+0.36*x{(i - 1) % n}-0.18*x{(i + 1) % n}+0.08*sin(x{(i + 3) % n})+0.95*u{i % m}-0.24*u{(i + 1) % m}"
                for i in range(n)
            ],
            target=dict(lower=[-0.16] * n, upper=[0.16] * n),
            cost=None,
            dt=0.18,
            substeps=1,
            profile="desktop",
            nominal_action=[0] * m,
            actor_hidden_layers=[14, 14],
            critic_hidden_layers=[14, 14],
            training=dict(points=1536, validation_points=96, batch_size=64, block_size=5),
            test_battery=dict(
                arrival_timeout=28,
                post_contact_window=3,
                substeps=3,
                seed=1,
                initial_states=[
                    [round(0.46 * np.sin((i + 1) * (k + 1)), 8) for i in range(n)] for k in range(4)
                ],
            ),
        )
    p.update(training_method="harmonic_vi", use_gauss_newton=gn)
    p["training"].update(updates=40 if full else 2, warmup=0, seed=seed)
    return p


def reply(page, op, count=1):
    try:
        page.wait_for_function(
            "(x)=>f9Rpc.sent.filter(r=>r.operation===x[0]).length>=x[1]",
            arg=[op, count],
            timeout=8_000,
        )
    except Exception as exc:
        status = page.locator("#optimal-status").inner_text()
        raise RuntimeError(f"RPC not issued: {op} #{count}; UI: {status}") from exc
    print("sent:", op, count, flush=True)
    page.wait_for_function(
        """([op,n])=>{
       const known=new Set(f9Rpc.sent.filter(r=>r.operation===op).map(x=>x.request_id));
       return f9Rpc.received.filter(r=>known.has(r.request_id)).length>=n;
    }""",
        arg=[op, count],
        timeout={TRAIN: 925_000, DIAG: 145_000}.get(op, 55_000),
    )
    data = rpc_results(page, op)[count - 1]
    print("RPC", op, count, data["status"], flush=True)
    req, times = page.evaluate(
        """id=>[f9Rpc.sent.find(r=>r.request_id===id),f9Rpc.clock[id]]""", data["request_id"]
    )
    return data, req, (times["end"] - times["start"]) / 1000


def trial(browser, origin, engine, n, gn, full, seed):
    start = time.monotonic()
    page = browser.new_page(viewport={"width": 1366, "height": 900}, service_workers="block")
    page.set_default_timeout(30_000)
    page.add_init_script(f"({TAP_TIMED})();")
    wasm = []
    page.on("response", lambda r: wasm.append(r.status) if r.url.endswith(WASM) else None)
    raw = {"engine": engine, "states": n, "gn": gn, "full": full, "seed": seed, "stages": {}}
    last = "navigation"
    try:
        page.goto(origin + "/preview/")
        page.locator("#tab-optimal_control").click()
        last = "warmup"
        warm_config = fixture(6, False, False, 0)
        warm_config.update(critic_hidden_layers=[3], actor_hidden_layers=[3])
        warm_config["training"].update(points=128, validation_points=8, updates=1)
        warmup = export_meshless_ctrlab(
            {"version": "1.0", "problem": warm_config}, config_only=True
        )

        def load(archive, count):
            page.locator("#ctrlab-file-input").set_input_files(
                {"name": "bench.ctrlab", "mimeType": "application/zip", "buffer": archive}
            )
            r, _, t = reply(page, "io.import_ctrlab", count)
            assert r["status"] == "success", r
            if page.locator("#tab-optimal_control").get_attribute("aria-selected") != "true":
                page.locator("#tab-optimal_control").click()
            return t

        warm_import = load(warmup, 1)
        raw["cold_navigation_and_import_s"] = time.monotonic() - start
        raw["cold_import_rpc_s"] = warm_import
        _direct_vi(page)
        page.locator("#optimal-engine-select").select_option(engine)
        page.locator("#optimal-meshless-points").fill("128")
        page.locator("#optimal-meshless-updates").fill("1")
        page.locator("#optimal-solve").click()
        r, _, t = reply(page, TRAIN)
        raw["unmeasured_warmup_critic_s"] = t
        assert r["status"] in ("success", "warning"), r
        if engine == "rust_wasm":
            assert r["result"]["engine_provenance"]["executed_in_rust"] and 200 in wasm
        archive = export_meshless_ctrlab(
            {"version": "1.0", "problem": fixture(n, gn, full, seed)}, config_only=True
        )
        load(archive, 2)
        from playwright.sync_api import expect

        expect(page.locator("#optimal-meshless-training-method")).to_have_value("harmonic_vi")
        expect(page.locator("#optimal-meshless-updates")).to_have_value(str(40 if full else 2))
        page.locator("#optimal-engine-select").select_option(engine)

        def measure(click, op, count, stage):
            nonlocal last
            last = stage
            stage_start = time.monotonic()
            page.locator(click).click()
            try:
                r, q, t = reply(page, op, count)
            except Exception:
                raw["stages"][stage] = {
                    "observed_seconds_lower_bound": time.monotonic() - stage_start,
                    "status": "response_not_observed",
                    "ui_status": page.locator("#optimal-status").inner_text(),
                    "request": page.evaluate(
                        "x=>f9Rpc.sent.filter(r=>r.operation===x[0])[x[1]-1]??null", [op, count]
                    ),
                }
                raise
            sent = q["payload"]["problem"]
            assert sent["training"]["updates"] == (40 if full else 2), sent["training"]
            assert sent["training"]["seed"] == seed and sent["use_gauss_newton"] == gn
            assert (
                sent["training"]["points"] == 1536 and sent["training"]["validation_points"] == 96
            )
            raw["stages"][stage] = {
                "seconds": t,
                "status": r["status"],
                "error": r.get("error"),
                "request": q,
            }
            result = r.get("result")
            if result:
                raw["stages"][stage]["result"] = {
                    k: result[k]
                    for k in (
                        "training_seconds",
                        "engine_provenance",
                        "budget",
                        "validation",
                        "vi_history",
                        "critic_snapshot",
                        "weights",
                        "diagnostic",
                        "problem",
                    )
                    if k in result
                }
            return r["status"] in ("success", "warning")

        if not measure("#optimal-prepare", PREP, 1, "prepare"):
            return raw
        if not measure("#optimal-solve", TRAIN, 2, "critic"):
            return raw
        page.locator("#optimal-loss-preset").select_option("D16")
        page.locator("#optimal-loss-horizon").fill("16")
        page.locator("#optimal-loss-pretrain-epochs").fill("80" if full else "1")
        page.locator("#optimal-loss-refinement-epochs").fill("100" if full else "2")
        if not measure(
            "#optimal-meshless-refit-actor", TRAIN, 3, "actor_with_automatic_diagnostic"
        ):
            return raw
        measure("#optimal-meshless-rerun", DIAG, 1, "standalone_diagnostic")
        return raw
    except Exception as exc:
        raw["harness_error"] = {"stage": last, "type": type(exc).__name__, "message": str(exc)}
        return raw
    finally:
        raw["wasm_http_statuses"] = wasm
        page.context.close()


def run():
    from functools import partial
    from http.server import ThreadingHTTPServer
    from threading import Thread

    from tests.e2e.test_optimal_control_e2e import PreviewHandler

    manifest = (DIST / "release-manifest.json").read_bytes()
    for a in json.loads(manifest)["assets"]:
        asset = (DIST / a["path"]).read_bytes()
        assert (len(asset), hashlib.sha256(asset).hexdigest()) == (a["size"], a["sha256"]), a
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(PreviewHandler, directory=DIST))
    Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    destination = Path(os.environ["F9_RAW"])
    existing = (
        [json.loads(line) for line in destination.read_text().splitlines()]
        if destination.exists()
        else []
    )
    completed = {(r["states"], r["gn"], r["full"], r["pair"], r["engine"]) for r in existing[1:]}
    with sync_playwright() as p, destination.open("a") as output:
        browser = p.chromium.launch(executable_path=os.environ["CONTROLLAB_CHROMIUM"])
        stamp = {
            "manifest_sha256": hashlib.sha256(manifest).hexdigest(),
            "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
            "browser": browser.version,
            "platform": os.uname().machine,
        }
        if existing:
            assert stamp == existing[0], "An output file cannot mix different builds or runtimes"
        else:
            output.write(json.dumps(stamp) + "\n")
            output.flush()
        profiles = json.loads(
            os.environ.get(
                "F9_PROFILES",
                "[[6,false,false],[6,true,false],[12,false,false],[12,true,false],[20,false,false],[20,true,false],[6,true,true],[6,false,true]]",
            )
        )
        for n, gn, full in profiles:
            for pair in range(int(os.environ.get("F9_PAIRS", "5"))):
                engines = ["python", "rust_wasm"] if pair % 2 == 0 else ["rust_wasm", "python"]
                for e in engines:
                    if (n, gn, full, pair, e) in completed:
                        continue
                    # Pilot specification uses seeds 0,1,2; full always uses 0.
                    row = trial(browser, origin, e, n, gn, full, 0 if full else pair % 3)
                    row["pair"] = pair
                    output.write(json.dumps(row, allow_nan=False) + "\n")
                    output.flush()
                    print(
                        n,
                        gn,
                        full,
                        pair,
                        e,
                        {
                            k: (
                                v["status"],
                                round(
                                    v.get("seconds", v.get("observed_seconds_lower_bound", 0)), 3
                                ),
                                v.get("error"),
                            )
                            for k, v in row["stages"].items()
                        },
                        row.get("harness_error"),
                        flush=True,
                    )
        browser.close()
    server.shutdown()


def parity(python, rust):
    """Checks paired scientific outputs and effective backend; never gates on speed."""
    errors = []
    numerics = {}
    for stage in ("prepare", "critic", "actor_with_automatic_diagnostic", "standalone_diagnostic"):
        try:
            py, rs = (record["stages"][stage] for record in (python, rust))
            assert py["status"] in {"success", "warning"} and rs["status"] == py["status"]
            py_req, rs_req = [dict(record["request"]["payload"]) for record in (py, rs)]
            assert rs_req.pop("engine") == "rust_wasm"
            assert py_req.pop("engine", "python") == "python"
            # Refit/diagnostic snapshots differ in numeric roundoff and signed hashes.
            py_req.pop("weights", None)
            rs_req.pop("weights", None)
            assert py_req == rs_req, stage
            if stage == "prepare":
                continue
            a, b = (record["result"] for record in (py, rs))
            assert a["engine_provenance"]["engine_effective"] == "python"
            assert not a["engine_provenance"]["executed_in_rust"]
            assert not any(
                v
                for k, v in a["engine_provenance"]["operation_counts"].items()
                if k.startswith(("rust_", "bridge_", "wasm_"))
            )
            if stage == "standalone_diagnostic":
                assert not b["engine_provenance"]["executed_in_rust"]
            else:
                assert b["engine_provenance"]["engine_effective"] == "hybrid"
                assert b["engine_provenance"]["executed_in_rust"]
                assert b["engine_provenance"]["operation_counts"]["bridge_copy_bytes"] > 0
                assert not any(
                    "fallback" in k and v
                    for k, v in b["engine_provenance"]["operation_counts"].items()
                )
                assert a["validation"]["vi_evaluations"] == b["validation"]["vi_evaluations"]
            if stage == "critic":
                counts = b["engine_provenance"]["stages"]["critic_vi"]["operation_counts"]
                assert counts["rust_greedy_calls"] == counts["bridge_greedy_calls"] > 0
                assert bool(counts.get("bridge_gn_calls")) == python["gn"]
                data_keys = (
                    "epoch",
                    "train_evaluations",
                    "validation_evaluations",
                    "train_unsupported",
                    "validation_unsupported",
                    "stop_reason",
                )
                assert [tuple(row.get(k) for k in data_keys) for row in a["vi_history"]] == [
                    tuple(row.get(k) for k in data_keys) for row in b["vi_history"]
                ]
                vectors = [result["critic_snapshot"]["critic"] for result in (a, b)]
            elif stage == "actor_with_automatic_diagnostic":
                counts = b["engine_provenance"]["stages"]["actor_refine"]["operation_counts"]
                for k, j in (
                    ("rust_actor_mlp_forward_batches", "bridge_forward_calls"),
                    ("rust_actor_mlp_vjp_batches", "bridge_networkVjp_calls"),
                    ("rust_actor_trajectory_batches", "bridge_trajectory_calls"),
                ):
                    assert counts[k] == counts[j] > 0
                assert a["validation"]["admissible"] == b["validation"]["admissible"]
                assert a["validation"]["points"] == b["validation"]["points"]
                vectors = [result["weights"]["actor"] for result in (a, b)]
            else:
                vectors = None
            if vectors is not None:
                x, y = [
                    np.concatenate(
                        [np.asarray(m).ravel() for k in ("weights", "biases") for m in vector[k]]
                    )
                    for vector in vectors
                ]
                numerics[stage] = float(np.max(np.abs(x - y)))
                np.testing.assert_allclose(x, y, rtol=1e-7, atol=1e-8)
            if "diagnostic" in a:
                for key in ("status", "arrived", "uninterrupted", "requested", "executed"):
                    assert a["diagnostic"][key] == b["diagnostic"][key], key
                for loop in zip(a["diagnostic"]["runs"], b["diagnostic"]["runs"], strict=True):
                    x, y = loop
                    for key in (
                        "reached",
                        "stayed",
                        "reason",
                        "arrival_time",
                        "times",
                        "exits",
                        "returns",
                    ):
                        assert x[key] == y[key], key
                    for key in ("states", "actions"):
                        np.testing.assert_allclose(x[key], y[key], rtol=1e-7, atol=1e-8)
        except (KeyError, AssertionError) as exc:
            errors.append(f"{stage}: {exc}")
    return {"errors": errors, "parameter_max_abs": numerics}


def summarize(data):
    """Summarize valid matched observations; retain failures separately."""
    from collections import defaultdict
    from statistics import median, quantiles

    def stats(values):
        if not values:
            return None
        quartiles = (
            quantiles(values, n=4, method="inclusive") if len(values) > 1 else [values[0]] * 3
        )
        return {
            "median": median(values),
            "q1": quartiles[0],
            "q3": quartiles[2],
            "iqr": quartiles[2] - quartiles[0],
            "n": len(values),
        }

    by_profile = defaultdict(dict)
    for row in data:
        if "engine" in row:
            by_profile[(row["states"], row["gn"], row["full"])].setdefault(row["pair"], {})[
                row["engine"]
            ] = row
    results = {}
    for profile, pairs in sorted(by_profile.items()):
        measurements = defaultdict(list)
        exceptions = []
        for k, pair in sorted(pairs.items()):
            if set(pair) != {"python", "rust_wasm"}:
                exceptions.append({"pair": k, "errors": ["missing completed engine result"]})
                continue
            a, b = pair["python"], pair["rust_wasm"]
            verdict = parity(a, b)
            if verdict["errors"]:
                exceptions.append({"pair": k, **verdict})
            for row in (a, b):
                for stage, values in row["stages"].items():
                    if values["status"] in {"success", "warning"}:
                        measurements[(stage, row["engine"])].append(values["seconds"])
                for key in (
                    "cold_navigation_and_import_s",
                    "cold_import_rpc_s",
                    "unmeasured_warmup_critic_s",
                ):
                    if key in row:
                        measurements[(key, row["engine"])].append(row[key])
            if verdict["errors"]:
                continue
            for stage in a["stages"]:
                measurements[(stage, "paired_speedup")].append(
                    a["stages"][stage]["seconds"] / b["stages"][stage]["seconds"]
                )
            core = ("critic", "actor_with_automatic_diagnostic")
            measures = [sum(row["stages"][stage]["seconds"] for stage in core) for row in (a, b)]
            measurements[("critic_plus_actor_with_diagnostic", "python")].append(measures[0])
            measurements[("critic_plus_actor_with_diagnostic", "rust_wasm")].append(measures[1])
            measurements[("critic_plus_actor_with_diagnostic", "paired_speedup")].append(
                measures[0] / measures[1]
            )
        results[str(profile)] = {
            "pairs_observed": len(pairs),
            "failed_or_unmatched": exceptions,
            "measurements": {
                f"{stage}.{mode}": stats(samples)
                for (stage, mode), samples in sorted(measurements.items())
            },
        }
    return results


if __name__ == "__main__":
    if summary := os.environ.get("F9_SUMMARIZE"):
        from gzip import open as gzip_open

        path = Path(summary)
        stream = gzip_open(path, mode="rt") if path.suffix == ".gz" else path.open()
        with stream as data:
            print(json.dumps(summarize([json.loads(line) for line in data]), indent=2))
    else:
        run()
