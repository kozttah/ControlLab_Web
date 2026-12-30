"""Isolated Q01 corrected C/shared phase-1 finite guard; no full component qualification."""

from __future__ import annotations
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path.cwd()
HERE = Path(__file__).resolve().parent
OLD = ROOT / "tests/performance/webgpu_rvb_score_native"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(OLD))
from rvb_score_fixtures import build_cases, canonical, sha, wire  # noqa: E402
from rvb_score_numeric import require  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from diagnostic import public_exception, sanitize_progress, verify_arm, verify_observation  # noqa: E402

from candidate_overlay import build as overlay_build, evidence as overlay_evidence  # noqa: E402

BROWSER = "151.0.7922.34"
FIXTURE = "6584e40f0364da79c24cd209d91617b7469b52718cb594267205cb3e9f75fdb5"
SCORE = ROOT / "web/worker/optimal_webgpu_actor_c_term_shared.ts"
TERM = ROOT / "web/worker/optimal_webgpu_actor_c_term.ts"
PINNED_BUNDLES = {
    "score.js": "245c3c6bba451d289646366ae626b835ef8d1d887c4a204bb14611b91eb859ef",
    "selective.js": "509c14fac0c31e4a5e20fc86acfddb509d71fd0e83738700c3af3a9585e540c0",
    "shared.js": "b66d05bb3438ff178425b1c70a9a565582216bc68c90839e260c31b44653cab6",
    "term.js": "ad9f99dc1e2b1b6bf539bf09a2bde0acee6b8c787e228f420d073d884daa0673",
    "native.mjs": "c2a8e98b7e8cdf8a12f757f1a1e80903e9708d237852299728e9b63986327bd2",
}
CANDIDATE_BUNDLES = {
    **PINNED_BUNDLES,
    "term.js": "2893df359534f37e0e6c7ceee7c8faca634c9dd796a4c84055d0c4faff7940f0",
    "shared.js": "19c36226b7068c555df541c7bfccb8aff0a52c5eb226c3290eba6257ccce1db8",
}
PAGE_RUN = """i=>new Promise(resolve=>{
    const w=new Worker('/worker.mjs',{type:'module'});let ended=false,last=null;
    const end=x=>{if(ended)return;ended=true;clearTimeout(timer);w.terminate();resolve({...x,last})};
    const timer=setTimeout(()=>end({ok:false,transport:'worker_timeout'}),360000);
    w.onerror=()=>end({ok:false,transport:'worker_error'});
    w.onmessage=e=>{
        if(ended)return;
        const v=e.data;
        if(v?.kind==='progress'){
            last=v.progress;window.rvcProgress(last).catch(()=>{});
        }else if(v?.kind==='terminal'){
            if(v.ok===false)last=v.progress;
            end(v.ok===true?{ok:true,result:v.result}:{ok:false,transport:'worker_failure'});
        }else end({ok:false,transport:'progress_schema'});
    };
    w.postMessage(i);
})"""


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".mjs": "text/javascript",
        ".js": "text/javascript",
    }

    def end_headers(self):
        for key, value in {
            "Cross-Origin-Opener-Policy": "same-origin",
            "Cross-Origin-Embedder-Policy": "require-corp",
            "Cross-Origin-Resource-Policy": "same-origin",
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; worker-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'",
        }.items():
            self.send_header(key, value)
        super().end_headers()

    def log_message(self, *_args):
        pass


def atom(path, receipt):
    raw = canonical(receipt)
    require(len(raw) <= 512 * 1024, "receipt_bound")
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(raw)
    tmp.chmod(0o600)
    tmp.replace(path)


def pack(site, fixture):
    (site / "index.html").write_text(
        "<!doctype html><meta charset=utf-8><title>Shared score component</title>"
    )
    (site / "fixture.json").write_bytes(fixture)
    shutil.copyfile(HERE / "worker.mjs", site / "worker.mjs")
    shutil.copyfile(HERE / "diagnostic.mjs", site / "diagnostic.mjs")
    shutil.copyfile(ROOT / "tests/performance/webgpu_rva_actor/native.mjs", site / "native.mjs")
    require(not SCORE.exists(), "overlay_collision")
    stock_c = TERM.read_bytes()
    stock_shared = Path(os.environ["SHARED_SOURCE"]).read_bytes()
    corrected_c = overlay_build("c", stock_c)
    corrected_shared = overlay_build("shared", stock_shared)

    def bundle():
        for f, dest in (
            ("optimal_webgpu_actor_vi_score.ts", "score.js"),
            ("optimal_webgpu_actor_c_term.ts", "term.js"),
            ("optimal_webgpu_actor_c_term_shared.ts", "shared.js"),
            ("optimal_webgpu_rvi_selective.ts", "selective.js"),
        ):
            subprocess.run(
                [
                    str(ROOT / "web/node_modules/.bin/esbuild"),
                    str(ROOT / "web/worker" / f),
                    "--bundle",
                    "--format=esm",
                    "--platform=browser",
                    "--target=es2022",
                    "--legal-comments=none",
                    f"--outfile={site / dest}",
                ],
                cwd=ROOT,
                check=True,
                capture_output=True,
            )
        return {p.name: sha(p.read_bytes()) for p in sorted(site.iterdir())}

    try:
        # Reproduce all old bundle pins BEFORE changing the temporary checkout.
        SCORE.write_bytes(stock_shared)
        old = bundle()
        require(all(old.get(k) == v for k, v in PINNED_BUNDLES.items()), "bundle_pin")
        # The two source insertions are independently hash-pinned, and only
        # the candidate C/Shared bundles are allowed to differ.
        TERM.write_bytes(corrected_c)
        SCORE.write_bytes(corrected_shared)
        subprocess.run(
            ["node", "--test", str(HERE / "boundary_contract.mjs")],
            cwd=ROOT,
            check=True,
            capture_output=True,
        )
        hashes = bundle()
        require(all(hashes.get(k) == v for k, v in CANDIDATE_BUNDLES.items()), "bundle_pin")
    finally:
        TERM.write_bytes(stock_c)
        SCORE.unlink(missing_ok=True)
    require(TERM.read_bytes() == stock_c and not SCORE.exists(), "overlay_new_pin")
    return {
        "bundles": hashes,
        "historical_bundles": {k: old[k] for k in PINNED_BUNDLES},
        "overlay": {arm: overlay_evidence(arm) for arm in ("c", "shared")},
        "boundary_contract_offline_passed": True,
    }


def main():
    path = Path(os.environ["COMPONENT_RECEIPT"])
    receipt = dict(
        schema="rvc-corrected-finite-guard-diagnostic/1",
        diagnostic_complete=False,
        scientific_case_compliant=False,
        full_component_accepted=False,
        qualified=False,
        previous_run=52769185988,
        expected_cell="q01",
        expected_index=0,
        expected_case="c_nan_count",
        expected_arms=["c", "shared"],
        arm_execution={"c": "not_reached", "shared": "not_reached"},
        success=False,
        stage="preflight",
        source=os.environ["CANDIDATE_SHA"],
        shared_commit=os.environ["SHARED_COMMIT"],
        diagnostic_commit=os.environ["GITHUB_SHA"],
        browser=BROWSER,
        hardware=False,
        training=False,
        records=[],
    )
    atom(path, receipt)
    try:
        cells = build_cases()
        raw = canonical(wire(cells))
        require(sha(raw) == FIXTURE and len(cells) == 8, "fixture_pin")
        require(
            cells[0]["name"] == "q01"
            and len(cells[0]["x"]) == 64
            and sum(len(c["x"]) for c in cells) == 74,
            "fixture_roster",
        )
        receipt.update(stage="pack", fixture_sha256=sha(raw), fixture_cells=8, fixture_rows=74)
        atom(path, receipt)
        with tempfile.TemporaryDirectory(prefix="rvc-stock-c-nan-") as tmp:
            site = Path(tmp)
            receipt.update(pack(site, raw))
            receipt["stage"] = "native"
            atom(path, receipt)
            server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=site))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    # Frozen fixture stays whole; the native entry point can execute only index zero.
                    c = cells[0]
                    receipt["current_cell"] = c["name"]
                    atom(path, receipt)

                    def accept_progress(value):
                        try:
                            progress = sanitize_progress(value)
                            previous = receipt.get("progress")
                            if previous is not None:
                                if progress["sequence"] < previous["sequence"]:
                                    return True  # delayed callback, never regress progress
                                if progress["sequence"] == previous["sequence"]:
                                    require(progress == previous, "progress_sequence")
                                    return True
                            receipt["progress"] = progress
                            for arm in receipt["arm_execution"]:
                                if arm in progress["finished"]:
                                    receipt["arm_execution"][arm] = "finished_unverified"
                                elif progress["arm"] == arm:
                                    receipt["arm_execution"][arm] = "in_progress"
                            atom(path, receipt)
                            return True
                        except Exception:
                            receipt["progress_protocol_error"] = True
                            atom(path, receipt)
                            return False

                    browser = pw.chromium.launch(
                        args=[
                            "--enable-unsafe-webgpu",
                            "--use-angle=swiftshader",
                            "--enable-unsafe-swiftshader",
                            "--enable-dawn-features=allow_unsafe_apis",
                        ]
                    )
                    try:
                        require(browser.version == BROWSER, "browser_pin")
                        page = browser.new_page()
                        page.expose_function("rvcProgress", accept_progress)
                        page.goto(f"http://127.0.0.1:{server.server_port}/")
                        require(
                            page.evaluate("isSecureContext&&crossOriginIsolated"),
                            "secure_worker",
                        )
                        result = page.evaluate(PAGE_RUN, 0)
                        require(type(result) is dict, "result_type")
                        last = result.get("last")
                        if last is not None:
                            require(accept_progress(last), "progress_schema")
                        require(not receipt.get("progress_protocol_error"), "progress_schema")
                        worker_ok = result.get("ok") is True
                        if not worker_ok:
                            transport = result.get("transport")
                            receipt["worker_transport"] = (
                                transport
                                if type(transport) is str
                                and transport
                                in {
                                    "worker_failure",
                                    "worker_timeout",
                                    "worker_error",
                                    "progress_schema",
                                }
                                else "worker_failure"
                            )
                        # Scientific refusal failure is still a failed test, but the
                        # completed observation survives and distinguishes its cause.
                        progress = receipt.get("progress")
                        if progress is not None:
                            receipt["arm_assessments"] = {}
                            for arm in progress["finished"]:
                                try:
                                    receipt["arm_assessments"][arm] = verify_arm(progress, arm)
                                    receipt["arm_execution"][arm] = "completed"
                                except Exception as exc:
                                    receipt["arm_execution"][arm] = "incomplete"
                                    receipt["arm_assessments"][arm] = {
                                        "diagnostic_complete": False,
                                        "scientific_case_compliant": False,
                                        "evidence_failure": public_exception(
                                            exc, stage="finite_guard_arm"
                                        ),
                                    }
                            for arm, state in receipt["arm_execution"].items():
                                if state == "in_progress":
                                    receipt["arm_execution"][arm] = "incomplete"
                            try:
                                require(
                                    worker_ok or receipt["worker_transport"] == "worker_failure",
                                    "incomplete_trace",
                                )
                                assessment = verify_observation(progress, worker_ok=worker_ok)
                                receipt.update(assessment)
                            except Exception as exc:
                                receipt["diagnostic_evidence_failure"] = public_exception(
                                    exc, stage="finite_guard_observation"
                                )
                        atom(path, receipt)
                        if not worker_ok:
                            require(False, receipt["worker_transport"])
                        require(receipt["diagnostic_complete"], "incomplete_trace")
                        require(receipt["scientific_case_compliant"], "guard_inconsistent")
                        require(
                            receipt["arm_execution"] == {"c": "completed", "shared": "completed"},
                            "incomplete_trace",
                        )
                        require(
                            result.get("result")
                            == {
                                "name": "q01",
                                "case": "c_nan_count",
                                "arms": ["c", "shared"],
                            },
                            "cell_roster",
                        )
                        for arm in ("c", "shared"):
                            receipt["records"].append(
                                {
                                    "name": "q01",
                                    "case": "c_nan_count",
                                    "arm": arm,
                                }
                            )
                        atom(path, receipt)
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)
        require(len(receipt["records"]) == 2, "complete_roster")
        receipt.update(success=True, stage="complete")
        receipt.pop("current_cell", None)
        atom(path, receipt)
        return 0
    except Exception as exc:
        receipt["failure"] = public_exception(exc, stage=receipt["stage"])
        atom(path, receipt)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
