"""MAX05: matched public Worker requests; prepare/run only after exact MAX04 freeze."""

import argparse
from contextlib import ExitStack, contextmanager
from functools import partial
import hashlib
from http.server import ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import platform
import re
from statistics import median, quantiles
import subprocess
from threading import Event, Thread
from time import perf_counter

from playwright.sync_api import sync_playwright

from scripts.browser_harness import BrowserHarness, ReleaseHandler
from tests.performance.rust_max_gpi_baseline import digest_json, matrix
from tests.performance.test_optimal_control_budget import _sample as browser_memory
from tests.performance.test_rust_cov_profiles import compare, seconds, trial

VIEWS = {"width": 1100, "height": 800}
NATIVE = ("gn_batched_rk4_rows", "gn_batched_rk4_batches")
BASELINE = "cfc7bfd02b2c015460fe23d9feeb6c52e3ad08b2"


def attest(root, commit, expected_manifest):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()

    if git("rev-parse", "HEAD") != commit:
        raise ValueError("Wrong source revision")
    dist = (root / "web/dist").resolve(strict=True)
    manifest = (dist / "release-manifest.json").read_bytes()
    digest = hashlib.sha256(manifest).hexdigest()
    if digest != expected_manifest:
        raise ValueError("Wrong release manifest")
    assets = {}
    for asset in json.loads(manifest)["assets"]:
        path = (dist / asset["path"]).resolve(strict=True)
        if not path.is_relative_to(dist) or asset["path"] in assets:
            raise ValueError("Invalid release path")
        data = path.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        if len(data) != asset["size"] or sha != asset["sha256"]:
            raise ValueError("Dirty release asset")
        assets[asset["path"]] = sha
    for name in ("app/main.js", "wasm/optimal_control_rust.wasm"):
        if name not in assets:
            raise ValueError(f"Missing {name} in manifest")
    return dist, {
        "source": commit,
        "tree": git("rev-parse", "HEAD^{tree}"),
        "manifest_sha256": digest,
        "assets": assets,
    }


@contextmanager
def serve(dist, *, missing=False):
    class Handler(ReleaseHandler):
        def do_GET(self):
            if missing and self.path.split("?", 1)[0] == "/wasm/optimal_control_rust.wasm":
                self.send_error(404)
                return
            super().do_GET()

    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=dist))
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@contextmanager
def mount(browser, origin):
    context = browser.new_context(viewport=VIEWS, service_workers="block")
    page = context.new_page()
    page.set_default_timeout(120000)
    external = []
    page.on(
        "request",
        lambda r: external.append(r.url)
        if r.url.startswith(("http:", "https:")) and not r.url.startswith(origin + "/")
        else None,
    )
    try:
        page.goto(origin + "/probe.html")
        page.evaluate("""async () => {
          const {mountControlLabApp} = await import('/app/main.js');
          const node = document.createElement('div');
          document.body.append(node);
          globalThis.app = mountControlLabApp(node, {project_id:'f9-browser-project'});
          await app.client.init();
        }""")
        yield BrowserHarness(page, origin, browser.version)
        if external:
            raise RuntimeError("Unexpected network request outside the release origin")
    finally:
        context.close()


def result_of(arm, key):
    rpc = arm[key]["rpc"]
    if rpc["error"] is not None:
        raise ValueError(f"{key}: {rpc['error']['code']}")
    return rpc["result"]


def gpi_counts(r):
    prov = r["engine_provenance"]
    return prov["stages"].get("gpi", {}).get("operation_counts", {})


def execution(arm, side, mode, payload):
    """Native counts prove only propagation. Candidate claim restricted to stage gpi."""
    r = result_of(arm, "train")
    p = r["engine_provenance"]
    c = gpi_counts(r)
    gn = bool(payload["use_gauss_newton"])
    point = payload["target"].get("kind") == "point_lqr"
    assert p["engine_requested"] == mode, p
    if mode != "rust_wasm":
        assert p["engine_effective"] == "python" and not p["executed_in_rust"], p
        assert not any(c.get(k, 0) for k in NATIVE), c
        if mode == "auto":
            # Auto replay remains reference too; no broader promotion.
            d = result_of(arm, "diagnose")["engine_provenance"]
            assert d["engine_requested"] == "auto" and d["engine_effective"] == "python"
        return
    assert p["engine_effective"] == "hybrid" and p["execution_verified"], p
    assert p["executed_in_rust"], p
    for key in (
        "rust_rk4_rows",
        "rust_actor_mlp_forward_rows",
        "rust_actor_mlp_vjp_rows",
    ):
        assert c.get(key, 0) > 0, (key, c)
    if point:
        assert c.get("rust_domain_rk4_rows", 0) > 0 and c.get("rust_terminal_rows", 0) > 0, c
    assert not any(k.startswith("rust_gn_") and v for k, v in c.items()), c
    if side == "B" and gn:
        for key in (
            *NATIVE,
            "gn_stencil_requests",
            "gn_trial_requests",
        ):
            assert c.get(key, 0) > 0, (key, c)
        assert (
            0 <= c.get("gn_scalar_recheck_rows", 0) <= c.get("python_rk4_classification_rows", 0)
        ), c
        assert 0 < c[NATIVE[0]] <= c["rust_rk4_rows"]
        assert 0 < c[NATIVE[1]] <= c["rust_rk4_batches"]
    else:
        assert not any(c.get(k, 0) for k in NATIVE), c
        assert bool(c.get("python_gn_rk4_rows")) == gn, c
    d = result_of(arm, "diagnose")["engine_provenance"]
    assert d["engine_requested"] == "rust_wasm" and d["executed_in_rust"]
    assert d["stages"]["diagnose"]["operation_counts"]["rust_sim_ok_rows"] > 0


def equal_output(reference, other):
    assert set(reference) == set(other) == {"train", "diagnose"}
    for stage in ("train", "diagnose"):
        assert reference[stage]["rpc"]["status"] == other[stage]["rpc"]["status"]
        a, b = result_of(reference, stage), result_of(other, stage)
        for key in ("history", "target_lqr", "validation"):
            assert (key in a) == (key in b), key
            if key in a:
                compare(a[key], b[key], key)
        for net in ("actor", "critic"):
            compare(a["weights"][net], b["weights"][net], net)
        compare(a["diagnostic"]["runs"], b["diagnostic"]["runs"], "battery")


def series(values):
    if len(values) != 5 or any(not math.isfinite(v) or v <= 0 for v in values):
        raise ValueError("Exactly five valid matched ratios required")
    q1, _, q3 = quantiles(values, n=4, method="inclusive")
    m = median(values)
    return {"ratios": values, "median": m, "iqr": q3 - q1, "min": min(values)}


def analyze(row):
    a_b, py_b, py_build = [], [], []
    whole_a_b, whole_py_b = [], []
    payload = row["input"]
    for record in row["warm_pairs"]:
        arms = record["arms"]
        for side in ("A", "B"):
            for mode in ("rust_wasm", "python"):
                execution(arms[f"{side}:{mode}"], side, mode, payload)
        baseline = arms["A:python"]
        for key, arm in arms.items():
            if key != "A:python":
                equal_output(baseline, arm)

        # Elapsed host RPC includes mandatory automatic diagnosis; standalone
        # diagnosis stays separate, as does cold start and resource observation.
        def time(key):
            return arms[key]["train"]["seconds"]

        a_b.append(time("A:rust_wasm") / time("B:rust_wasm"))
        py_b.append(time("B:python") / time("B:rust_wasm"))
        py_build.append(time("A:python") / time("B:python"))
        flow = {k: seconds(v) for k, v in arms.items()}
        record["seconds_flow_with_replay"] = flow
        whole_a_b.append(flow["A:rust_wasm"] / flow["B:rust_wasm"])
        whole_py_b.append(flow["B:python"] / flow["B:rust_wasm"])
    result = {
        "rust_A_over_rust_B": series(a_b),
        "python_B_over_rust_B": series(py_b),
        "python_A_over_python_B_control": series(py_build),
        "flow_with_replay_rust_A_over_rust_B": series(whole_a_b),
        "flow_with_replay_python_B_over_rust_B": series(whole_py_b),
    }
    s = result["python_B_over_rust_B"]
    result["above_auto_floor_only"] = s["median"] > 1.5
    result["marginal"] = min(py_b) <= 1.5 or s["median"] - 1.5 <= s["iqr"]
    result["authorizes_auto"] = False
    return result


def capture(harness, mode, payload):
    try:
        return trial(harness, mode, payload, "meshless_train", False)
    except Exception as exc:
        # No successful timing can be recovered from this envelope.
        return {"failure": {"exception_type": type(exc).__name__}}


def safe_dump(path, data):
    aliases = {}

    def hide(m):
        value = m[2]
        return m[1] + json.dumps(aliases.setdefault(value, f"<rpc-{len(aliases) + 1:04d}>"))

    raw = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    text = re.sub(r'("(?:task_id|request_id|solution_token)"\s*:\s*)("[^"]*")', hide, raw)
    for p in (str(Path.cwd()), os.environ.get("VIRTUAL_ENV", "")):
        if p:
            text = text.replace(p, "<local>")
    candidate = path.with_suffix(".tmp")
    candidate.write_text(text + "\n")
    candidate.replace(path)


def sample_memory(h, payload, mode):
    # Only one browser process tree; probe detached from all timing samples.
    ticks, errors = [], []
    baseline = browser_memory()
    stop = Event()

    def poll():
        while not stop.is_set():
            try:
                ticks.append(browser_memory())
            except (AssertionError, OSError) as exc:
                errors.append(type(exc).__name__)
            stop.wait(0.025)

    thread = Thread(target=poll, daemon=True)
    thread.start()
    try:
        arm = capture(h, mode, payload)
    finally:
        stop.set()
        thread.join()
    return {
        "scope": "single browser process tree; separate probe over both RPCs",
        "baseline": baseline,
        "samples": len(ticks),
        "measured": {
            key: max([baseline[key], *(t[key] for t in ticks)])
            for key in ("rss_bytes", "pss_bytes")
        },
        "sampler_errors": errors,
        "arm": arm,
    }


def independent(playwright, executable, origin, mode, dto, *, memory=False):
    start = perf_counter()
    with playwright.chromium.launch(executable_path=executable) as browser:
        with mount(browser, origin) as h:
            setup = perf_counter() - start
            if memory:
                return {"browser": browser.version, **sample_memory(h, dto, mode)}
            result = capture(h, mode, dto)
            return {
                "browser": browser.version,
                "launcher_and_init_s": setup,
                "total_s": perf_counter() - start,
                "arm": result,
            }


def profile_run(pw, executable, origins, metadata, name, payload, output):
    row = {
        "profile": name,
        "input": payload,
        "input_sha256": digest_json(payload),
        "warm_pairs": [],
        "cold": {},
        "resources": {},
        **metadata,
    }
    safe_dump(output, row)
    for side in ("A", "B"):
        for engine in ("python", "rust_wasm"):
            key = f"{side}:{engine}"
            try:
                row["cold"][key] = independent(pw, executable, origins[side], engine, payload)
            except Exception as exc:
                row["cold"][key] = {"exception_type": type(exc).__name__}
            safe_dump(output, row)
    with (
        pw.chromium.launch(executable_path=executable) as browser,
        ExitStack() as stack,
    ):
        h = {side: stack.enter_context(mount(browser, origin)) for side, origin in origins.items()}
        row["browser"] = browser.version
        # Untimed warm-up on both build/engine combos; keep outputs for audit.
        row["warmup"] = {
            f"{side}:{engine}": capture(h[side], engine, payload)
            for side in ("A", "B")
            for engine in ("python", "rust_wasm")
        }
        safe_dump(output, row)
        for i in range(1, 6):
            order = (
                ("A:rust_wasm", "B:rust_wasm", "B:python", "A:python")
                if i % 2
                else ("A:python", "B:python", "B:rust_wasm", "A:rust_wasm")
            )
            entry = {"ordinal": i, "order": order, "arms": {}}
            row["warm_pairs"].append(entry)
            for key in order:
                side, mode = key.split(":")
                entry["arms"][key] = capture(h[side], mode, payload)
                safe_dump(output, row)
        row["auto_control"] = {side: capture(h[side], "auto", payload) for side in ("A", "B")}
        safe_dump(output, row)
    # Resource probes outside both warm and cold timing contexts.
    for side in ("A", "B"):
        for mode in ("python", "rust_wasm"):
            key = f"{side}:{mode}"
            try:
                row["resources"][key] = independent(
                    pw, executable, origins[side], mode, payload, memory=True
                )
            except Exception as exc:
                row["resources"][key] = {"exception_type": type(exc).__name__}
            safe_dump(output, row)
    try:
        for side, arm in row["auto_control"].items():
            execution(arm, side, "auto", payload)
            equal_output(row["warm_pairs"][0]["arms"][f"{side}:python"], arm)
        for key, arm in row["warmup"].items():
            a, m = key.split(":")
            execution(arm, a, m, payload)
        frozen_reference = row["warm_pairs"][0]["arms"]["A:python"]
        for key, data in row["cold"].items():
            a, m = key.split(":")
            assert row["browser"] == data["browser"]
            execution(data["arm"], a, m, payload)
            equal_output(frozen_reference, data["arm"])
        row["summary"] = analyze(row)
        probes_valid = all(
            p.get("samples", 0) >= 2
            and not p.get("sampler_errors")
            and "train" in p.get("arm", {})
            and "diagnose" in p.get("arm", {})
            for p in row["resources"].values()
        )
        row["summary"]["memory_observed_in_all_arms"] = probes_valid
        row["summary"]["requires_memory_review"] = True
    except (AssertionError, KeyError, TypeError, ValueError) as exc:
        row["failure"] = {"exception_type": type(exc).__name__, "diagnostic": str(exc)}
    safe_dump(output, row)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-root", type=Path, required=True)
    parser.add_argument("--candidate-root", type=Path, required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--baseline-manifest", required=True)
    parser.add_argument("--candidate-manifest", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--max04-acceptance-ref", required=True)
    args = parser.parse_args()
    if args.output.exists() and any(args.output.iterdir()):
        raise SystemExit("Output must be new or empty")
    if args.candidate == BASELINE:
        raise SystemExit("Require distinct product revisions")
    root = args.candidate_root
    # Do not run a prototype or the private MAX03 marker alone. A program
    # cannot certify F9 authorization; compare the explicit reviewed ref.
    governed = subprocess.check_output(
        [
            "git",
            "-C",
            str(root),
            "show",
            f"{args.max04_acceptance_ref}:PROJECT_STATE.json",
        ],
        text=True,
    )
    if subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "merge-base",
            "--is-ancestor",
            args.candidate,
            args.max04_acceptance_ref,
        ]
    ).returncode:
        raise SystemExit("Candidate is not ancestor of the accepted MAX04 record")
    record = next(
        x
        for x in json.loads(governed)["work_packages"]
        if x["wp_id"] == "WP-P13-MAX-04-F1-GPI-GN-ROUTE"
    )
    if record["status"] != "ACCEPTED_BY_F9" or record["assessed_commit"] != args.candidate:
        raise SystemExit("Require the exact candidate accepted at MAX04, not a nearby build")

    a, a_meta = attest(args.baseline_root, BASELINE, args.baseline_manifest)
    b, b_meta = attest(root, args.candidate, args.candidate_manifest)
    args.output.mkdir(parents=True, exist_ok=True)
    machine = {
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
        "cpu": next(
            (
                x.partition(":")[2].strip()
                for x in Path("/proc/cpuinfo").read_text().splitlines()
                if x.startswith("model name")
            ),
            platform.processor(),
        ),
        "viewport": VIEWS,
        "builds": {"A": a_meta, "B": b_meta},
        "max04_acceptance_ref": args.max04_acceptance_ref,
    }
    executable = os.environ["CONTROLLAB_CHROMIUM"]
    with (
        sync_playwright() as pw,
        serve(a) as origin_a,
        serve(b) as origin_b,
        serve(b, missing=True) as absent,
    ):
        profiles = list(matrix())
        # Actual missing-binary Auto refusal/fallback probe, not timed.
        with (
            pw.chromium.launch(executable_path=executable) as browser,
            mount(browser, absent) as h,
        ):
            # Rust may fail before a train is fully returned, so preserve the
            # envelope or a classified transport failure; this is not parity.
            status = []
            h.page.on(
                "response",
                lambda r: status.append(r.status)
                if r.url.split("?", 1)[0].endswith("/wasm/optimal_control_rust.wasm")
                else None,
            )
            forced = capture(h, "rust_wasm", profiles[1][1])
            auto = capture(h, "auto", profiles[1][1])
            safe_dump(
                args.output / "missing-binary.json",
                {"http": status, "forced": forced, "auto": auto},
            )
            refuse = forced["train"]["rpc"]
            assert (
                404 in status
                and refuse["result"] is None
                and refuse["error"]["code"] == "UNSUPPORTED_MODEL"
            )
            execution(auto, "B", "auto", profiles[1][1])
        for name, dto in profiles:
            profile_run(
                pw,
                executable,
                {"A": origin_a, "B": origin_b},
                machine,
                name,
                dto,
                args.output / (name + ".json"),
            )
    files = sorted(args.output.glob("*.json"))
    (args.output / "SHA256SUMS").write_text(
        "".join(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n" for f in files)
    )


if __name__ == "__main__":
    main()
