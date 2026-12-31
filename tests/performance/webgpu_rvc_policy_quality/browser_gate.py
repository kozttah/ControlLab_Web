"""One Q01 seed0 C or RBC u40/80 quality run; not an equivalence or hardware gate."""

from __future__ import annotations

import functools
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from dataclasses import replace
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from zipfile import ZipFile

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
R80 = ROOT / "tests/performance/webgpu_rva_actor_quality"
RVT = ROOT / "tests/performance/webgpu_rvi_selective_train/scan_split_a2"
F6 = ROOT / "tests/unit/f6"
SCHEMA = "rvc-policy-quality/1"


def need(condition, label):
    if not condition:
        raise ValueError(label)


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def setup_references(profile="C"):
    need(profile in ("C", "RBC"), "profile")
    from control_lab.optimization.optimal_control.webgpu_rva_c_reference import c_diagnostic_problem
    from control_lab.optimization.optimal_control.actor_loss_train import train_harmonic_vi
    from control_lab.optimization.optimal_control.harmonic_vi import frozen_critic

    q = load(RVT / "quality_check.py", "_rvc_quality_fixture")
    problem, updates = q.problem_for("u40", "q01", 0)
    need(updates == 40, "fixture")
    p = load(
        F6 / "test_webgpu_rvi_selective_train_reference.py", "_rvc_quality_cpu"
    ).historical_q01_critic(0)
    need(
        frozen_critic(p)[1] == "860187f7e7baa419746c8ef5c4d186a9bea30a5c4ab69266a4beaddf27459bc6",
        "critic_fixture",
    )
    d = c_diagnostic_problem(problem, profile)
    d = replace(
        d, actor_loss=replace(d.actor_loss, pretrain=replace(d.actor_loss.pretrain, epochs=80))
    )
    w = dict(weights=[x.tolist() for x in p[::2]], biases=[x.tolist() for x in p[1::2]])
    cpu = train_harmonic_vi(d, critic_weights=w, engine="python")
    need(cpu["status"] == "completed" and len(cpu["history"]) == 80, "cpu_training")
    params = tuple(
        np.asarray(x, dtype="<f8")
        for pair in zip(cpu["actor"]["weights"], cpu["actor"]["biases"], strict=True)
        for x in pair
    )
    return problem, params


def quality(problem, params, candidate=None):
    from control_lab.optimization.optimal_control.webgpu_rva_r80_reference import r80_actor_quality

    arms = {"fp64": params}
    if candidate is not None:
        arms["candidate"] = candidate
    q = r80_actor_quality(problem, arms)
    if candidate is not None:
        # Existing independent receipt predicate, unchanged.
        sys.path.insert(0, str(R80))
        checker = load(R80 / "quality_check.py", "_rvc_quality_checker")
        need(checker.quality_disposition(q, 0) == q["status"], "quality_receipt")
    return q


def verify_worker(r, profile="C"):
    need(profile in ("C", "RBC") and r["profile"] == profile, "profile")
    need(
        r["success"] is True
        and r["software"] is True
        and r["cleanup"] is True
        and r["fallback"] is False
        and r["route"] == "trainPrivateRVAC",
        "worker",
    )
    need(
        (r["sourceUpdates"], r["sourceClock"], r["epochs"], r["trainedEpochs"])
        == (40, 960, 80, 80),
        "workload",
    )
    a, c, h, n = (r[k] for k in ("actor", "critic", "handoff", "native"))
    need(
        c["minibatches"] == 960 and c["dispatches"] > 0 and c["checkpointReads"] == 40,
        "native_critic",
    )
    need(
        a["epochs"] == 80
        and a["batches"] == 1920
        and a["updates"] == r["actorClock"] > 0
        and a["updates"] + a["skipped"] == 1920,
        "native_actor",
    )
    need(
        a["teacherTransferred"] is True
        and a["teacherUploads"] == 0
        and a["checkpointReads"] == 80
        and a["auditReads"] == 0
        and h["teacherTransfers"] == 1,
        "native_residence",
    )
    need(
        n["devices"] == n["destroyed"] == 1 and n["errors"] == r["proxies"] == r["remaining"] == 0,
        "cleanup",
    )
    need(
        n["adam"] == 960
        and n["score_lanes"] > 0
        and n["actor_adam"] == 1920
        and n["actor_c_score"] == (1920 * 16 if profile == "C" else 0)
        and n["actor_shared_score"] == (1920 * 17 if profile == "RBC" else 0)
        and n["actor_rb_forward"]
        == n["actor_rb_r_vjp"]
        == n["actor_rb_b_vjp"]
        == (1920 if profile == "RBC" else 0)
        and n["actor_c_pack"] == n["packMaps"] == 80,
        "native_dispatch",
    )
    raw = r["network"]
    need(
        type(raw) is list
        and len(raw) == 4056
        and all(type(x) is int and 0 <= x <= 255 for x in raw),
        "network_bytes",
    )
    data = bytes(raw)
    need(hashlib.sha256(data).hexdigest() == r["networkSha"], "network_hash")
    values = np.frombuffer(data, dtype="<f4")
    need(np.isfinite(values).all(), "network_finite")
    shapes = ((6, 14), (14,), (14, 14), (14,), (14, 2), (2,))
    offsets = np.cumsum([0, *(int(np.prod(sh)) for sh in shapes)])
    return tuple(
        values[offsets[i] : offsets[i + 1]].copy().reshape(sh) for i, sh in enumerate(shapes)
    )


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


def worker(problem, folder, profile="C"):
    from playwright.sync_api import sync_playwright

    dist = ROOT / "web/dist"
    os.environ["RVI03_RECEIPT"] = str(folder / "unused.json")
    release = load(
        ROOT / "tests/performance/webgpu_rvi_worker/browser_gate.py", "_rvc_quality_release"
    ).verify_dist()
    with ZipFile(dist / "wheels/control_lab-1.0.0-py3-none-any.whl") as wheel:
        module = "control_lab/core/optimal_webgpu_rva_c_session.py"
        need(wheel.read(module) == (ROOT / module).read_bytes(), "wheel_source")
    site = folder / "site"
    site.mkdir()
    (site / "dist").symlink_to(dist, target_is_directory=True)
    (site / "index.html").write_text("<!doctype html><title>Q01 policy quality</title>")
    (site / "fixture.json").write_text(json.dumps(problem.to_dict(), allow_nan=False))
    script = site / "worker.mjs"
    subprocess.run(
        [
            str(ROOT / "web/node_modules/.bin/esbuild"),
            str(HERE / "worker.mjs"),
            "--bundle",
            "--format=esm",
            "--platform=browser",
            "--target=es2022",
            "--external:/dist/*",
            f"--outfile={script}",
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    bundle = hashlib.sha256(script.read_bytes()).hexdigest()
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=site))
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
                need(browser.version == "151.0.7922.34", "browser_version")
                page = browser.new_page()
                errors = []
                page.on("pageerror", lambda _: errors.append(True))
                page.goto(f"http://127.0.0.1:{server.server_port}")
                result = page.evaluate(
                    """(profile) => new Promise(resolve => {
                  const w = new Worker('/worker.mjs',{type:'module'});
                  const finish = r => {clearTimeout(timer);w.terminate();resolve(r);};
                  const timer=setTimeout(()=>finish({success:false,stage:'timeout',reason:'timeout'}),6600000);
                  w.onmessage=e=>{if(e.data.kind==='complete')finish(e.data);};
                  w.onerror=()=>finish({success:false,stage:'worker',reason:'worker_error'});
                  w.postMessage(profile);
                })""",
                    profile,
                )
                need(not errors, "page_errors")
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
    return result, release, bundle


def emit(path, state):
    raw = json.dumps(state, allow_nan=False, sort_keys=True).encode() + b"\n"
    need(len(raw) <= 128 * 1024, "receipt_bound")
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(raw)
    tmp.chmod(0o600)
    tmp.replace(path)


def main():
    path = Path(os.environ["RVC_POLICY_RECEIPT"])
    profile = os.environ.get("RVC_POLICY_PROFILE", "C")
    need(profile in ("C", "RBC"), "profile")
    state = dict(
        schema=SCHEMA,
        success=False,
        stage="cpu",
        hardware=False,
        qualified=False,
        profile=f"Q01-{profile}80-seed0",
        reference=f"historical CPython U40 critic + fresh stock {profile}80",
        source=os.environ.get("CANDIDATE_SHA"),
    )
    emit(path, state)
    try:
        problem, params = setup_references(profile)
        baseline = quality(problem, params)
        state["baseline"] = baseline
        if not baseline["eligible"]:
            state.update(
                stage="cpu",
                disposition="ND",
                failure={"stage": "cpu", "reason": baseline["reason"]},
            )
            emit(path, state)
            return 1
        state.update(stage="worker")
        emit(path, state)
        with tempfile.TemporaryDirectory(prefix="rvc-quality-") as tmp:
            result, release, bundle = worker(problem, Path(tmp), profile)
        if not result["success"]:
            state.update(
                stage="worker_failed",
                disposition="ND",
                failure={k: result[k] for k in ("stage", "reason")},
            )
        else:
            candidate = verify_worker(result, profile)
            q = quality(problem, params, candidate)
            state.update(
                stage="complete",
                success=q["status"] == "accepted",
                disposition=q["status"],
                quality=q,
                release=release,
                bundle=bundle,
                workload={
                    k: result[k]
                    for k in (
                        "sourceUpdates",
                        "sourceClock",
                        "epochs",
                        "trainedEpochs",
                        "actorClock",
                        "route",
                        "fallback",
                        "software",
                        "cleanup",
                        "proxies",
                        "remaining",
                    )
                },
                native=result["native"],
                actor={
                    k: result["actor"][k]
                    for k in (
                        "epochs",
                        "batches",
                        "updates",
                        "skipped",
                        "teacherTransferred",
                        "teacherUploads",
                        "checkpointReads",
                        "auditReads",
                    )
                },
                critic={
                    k: result["critic"][k] for k in ("minibatches", "dispatches", "checkpointReads")
                },
                handoff={"teacherTransfers": result["handoff"]["teacherTransfers"]},
                networkSha=result["networkSha"],
            )
    except Exception:
        # No arbitrary exception/path/raw array enters public receipt.
        state["failure"] = {"stage": state["stage"], "reason": "gate_failure"}
        state["disposition"] = "ND"
        emit(path, state)
        raise
    emit(path, state)
    return 0 if state["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
