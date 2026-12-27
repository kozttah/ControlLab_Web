"""F9 one-cell scan-split native opening preflight; no teacher, optimizer or scientific credit."""

import functools
import hashlib
import importlib.util
import os
import re
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
PARENT = HERE.parent
ROOT = PARENT.parents[2]
ORIGINAL = "9fb666e65d3401105b622f662b6729a4bc133bb97d78d3f5317ffc37954b02c0"
PRIOR_DIAG = "da165647c6564c416346480534d53d796cbdeae9370c112beb32ecc8312df9ab"
REPLACED = {
    "web/worker/optimal_webgpu_rvi_selective_train.ts",
    "tests/unit/f7/webgpu_rvi_selective_train.test.ts",
}
NEW_SESSION_SHA = "19c2f744a74acca339210cbd8c0844e3ac6bc53af782e3728a902ecc17ea6e42"
OLD_BUILD = {
    "kernel": "60e373efd31f73a3fe14a2a340504c9852a5b3117efc3419f913a9ba7f9fce6a",
    "registry": "ce741426a4df1cd9f2caad54eb58cedd95d0f9f6a6eef2245c18161bba72fb68",
    "selective": "509c14fac0c31e4a5e20fc86acfddb509d71fd0e83738700c3af3a9585e540c0",
    "session": NEW_SESSION_SHA,
    "session_fixture": "9b72770bd9505c2bbebb4c1bc2b52d32953dda452fa72b1729bbe13aa88c7bcf",
    "worker": "16f57198599dcfd6306a06664241ed477355d0d9443b903b426b5dbce98ce250",
    "worker_body": "77c81f52e51fccddb48fd684ff33bfaa2c45df11f0ee891f8ea810c4ac2b292f",
    "native_prelude": "c8a1374643674d18af1f9cae2d85aee3acdb54525ebabdb8347308e9dc58a946",
    "native_check": "d3c079c4f65ec3784c88c50b0919c332615fed6586adcca6944d2e18064cbd4d",
    "witness_aux": "76ecb5386a2f6186df53a82d3019a82a19c3d463569f1d3bad7bbf551bfe3ce9",
}
MODULES = (
    "vjp",
    "score",
    "reduce",
    "pack_witness",
    "validate_meta_rows",
    "scan",
    "regression",
    "adam",
    "pack",
)
PIPELINES = (
    "score_lanes",
    "reduce_initial",
    "reduce_final",
    "selected_vjp",
    "pack_witness",
    "validate_meta_rows",
    "scan",
    "regression",
    "adam",
    "pack",
)
NAMES = (
    {"opening", "adapter", "device", "first_buffer", "last_buffer"}
    | {f"{p}_{x}" for p in ("module", "compile") for x in MODULES}
    | {f"pipeline_{x}" for x in PIPELINES}
)

COUNTS = {
    "device",
    "new",
    "destroy",
    "device_destroy",
    "module",
    "compile_info",
    "pipeline",
    "bind",
    "write",
    "encoder",
    "dispatch",
    "copy",
    "submit",
    "map",
    "range",
    "unmap",
    "sync_pipeline",
    "indirect",
}

ORDER = (
    ("adapter", "device", "first_buffer", "last_buffer")
    + tuple(f"{prefix}_{name}" for name in MODULES[:3] for prefix in ("module", "compile"))
    + tuple(f"pipeline_{name}" for name in PIPELINES[:4])
    + tuple(
        f"{prefix}_{name}" for name in MODULES[3:] for prefix in ("module", "compile", "pipeline")
    )
)


def check(predicate, label):
    if not predicate:
        raise RuntimeError(label)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def roster(manifest):
    result = {}
    for line in manifest.read_text().splitlines():
        digest, name = line.split("  ", 1)
        check(name not in result and re.fullmatch(r"[a-f0-9]{64}", digest), "source roster")
        result[name] = digest
    return result


def verify_probe_sources():
    old = PARENT / "SOURCE_SHA256.txt"
    prior = PARENT / "init_probe/SOURCE_SHA256.txt"
    check(sha(old) == ORIGINAL and sha(prior) == PRIOR_DIAG, "frozen historical manifests")
    older = roster(old)
    diag = roster(prior)
    check(len(older) == 65 and len(diag) == 6, "historical path roster")
    custom = {
        str((HERE / n).relative_to(ROOT))
        for n in ("PREREG.md", "probe.py", "worker_tail.mjs", "test_probe.py")
    } | {
        ".github/workflows/wg-rvt-init-correction.yml",
        str(prior.relative_to(ROOT)),
        str(old.relative_to(ROOT)),
    }
    expected = set(older) | set(diag) | custom
    manifest = HERE / "SOURCE_SHA256.txt"
    check(sha(manifest) == os.environ["RVT_SCAN_PREFLIGHT_MANIFEST"], "scan preflight manifest pin")
    current = roster(manifest)
    check(set(current) == expected, "complete preflight roster")
    check(
        {n for n in older if older[n] != current[n]} == REPLACED, "exact two F7 allowed corrections"
    )
    check(all(current[n] == h for n, h in diag.items()), "prior diagnostic exact source")
    check(
        current[str(old.relative_to(ROOT))] == ORIGINAL
        and current[str(prior.relative_to(ROOT))] == PRIOR_DIAG,
        "exact historical manifests",
    )
    check(all(sha(ROOT / n) == h for n, h in current.items()), "source hash")


def classify(result):
    """Qualify only complete native initialization within original deadline."""
    check(
        result.get("diagnostic") is True
        and result.get("software") is True
        and type(result.get("opened")) is bool,
        "actual diagnostic",
    )
    check(
        all(
            type(result[k]) is int and result[k] == 0
            for k in ("remaining_python", "proxies", "native_errors", "liveProxyAtNative")
        ),
        "cleanup",
    )
    c = result["counts"]
    check(
        type(c) is dict
        and set(c) == COUNTS
        and all(type(v) is int and 0 <= v <= 21 for v in c.values()),
        "strict bounded count schema",
    )
    check(
        c["new"] == c["destroy"] <= 21 and c["device"] == c["device_destroy"] <= 1,
        "resource cleanup",
    )
    check(
        all(
            c[k] == 0
            for k in (
                "encoder",
                "dispatch",
                "copy",
                "submit",
                "map",
                "range",
                "unmap",
                "sync_pipeline",
                "indirect",
            )
        ),
        "no numerical work",
    )
    phases = result["phases"]
    check(2 <= len(phases) <= 96, "phase count")
    pending = []
    ended = []
    prev = 0
    for r in phases:
        check(
            set(r) == {"name", "state", "ms", "overDeadline"}
            and r["name"] in NAMES
            and r["state"] in ("start", "end", "error")
            and type(r["ms"]) is int
            and prev <= r["ms"] <= 75000
            and type(r["overDeadline"]) is bool
            and (not r["overDeadline"] or r["ms"] == 75000),
            "phase shape",
        )
        prev = r["ms"]
        name = r["name"]
        if r["state"] == "start":
            check(name not in pending and name not in ended, "phase not repeated")
            pending.append(name)
        else:
            check(name in pending, "phase completion without start")
            pending.remove(name)
            ended.append(name)
    check(
        phases[0]["name"] == phases[-1]["name"] == "opening" and phases[0]["state"] == "start",
        "outer opening identity",
    )
    expected = [(name, state) for name in ORDER for state in ("start", "end")]
    actual = [(r["name"], r["state"]) for r in phases[1:-1]]
    check(actual == expected[: len(actual)], "exact native init prefix")
    check(
        c["module"] == sum(name.startswith("module_") and st == "start" for name, st in actual)
        and c["compile_info"]
        == sum(name.startswith("compile_") and st == "start" for name, st in actual)
        and c["pipeline"]
        == sum(name.startswith("pipeline_") and st == "end" for name, st in actual),
        "actual native progress counts",
    )
    check(c["device"] == int(("device", "end") in actual), "actual native device phase")
    if ("last_buffer", "end") in actual:
        check(c["new"] == 21, "all actual allocated buffers")
    if result["opened"]:
        check(
            result["reason"] is None
            and not pending
            and actual == expected
            and phases[-1]["state"] == "end"
            and [
                c[k]
                for k in ("device", "new", "module", "compile_info", "pipeline", "bind", "write")
            ]
            == [1, 21, 9, 9, 10, 7, 5],
            "full native open",
        )
        if any(r["overDeadline"] for r in phases):
            return "ND_opened_after_deadline", None
        return "initialized", None
    check(
        result["reason"] == "timeout" and phases[-1]["state"] == "error", "original typed timeout"
    )
    # Only one unfinished actual native await localizes the timeout. If a sync call
    # or host interval consumed the deadline, keep ND; do not guess a cause.
    if (
        phases[-1]["ms"] == 75000
        and len(pending) == 1
        and (
            pending[0] in ("adapter", "device") or pending[0].startswith(("compile_", "pipeline_"))
        )
    ):
        return "ND_localized_timeout", pending[0]
    return "ND_ambiguous_timeout", None


PAGE = """async () => await new Promise(resolve=>{
 const w=new Worker('/gate/init_probe.mjs',{type:'module'}),phases=[];
 const t=setTimeout(()=>{w.terminate();resolve({diagnostic:false,reason:'page_timeout',phases});},285000);
 w.onmessage=e=>{const r=e.data;if(r?.kind==='phase'){if(phases.length<96)phases.push(r);void window.probePhase(r);return;}if(r?.kind==='complete'){clearTimeout(t);w.terminate();resolve(r);}};
 w.onerror=()=>{clearTimeout(t);w.terminate();resolve({diagnostic:false,reason:'worker_error',phases});};w.postMessage('rvt-scan-preflight');
})"""


def main():
    os.environ.update(
        RVT_STAGE="u2",
        RVT_PROFILE="ring",
        RVT_SEED="9",
        RVT_SOURCE_MANIFEST=ORIGINAL,
        RVT_RECEIPT="/tmp/rvt-scan-unused.json",
        RVT_PRIVATE="/tmp/rvt-scan-unused-private",
    )
    import sys

    sys.path.insert(0, str(PARENT))
    bg = importlib.import_module("browser_gate")
    verify_probe_sources()
    bridge = bg.preflight_bridge_roster()
    check(
        bridge
        == {
            "count": 12,
            "sha256": "e3f65fa2d702a0cecf1e085b071ab750865d9c41f3ef669cfb309d02952b4182",
        },
        "same bridge roster",
    )
    os.environ["RVI03_RECEIPT"] = "/tmp/rvt-scan-unused-old.json"
    release = bg.load_module(bg.OLD / "browser_gate.py", "rvt_scan_release").verify_dist()
    for k, v in {
        "assets": 49,
        "manifest": "85a8fa2a19f504bdb8e546bc1b2e6178d0f9ab55b8de245de6358618505a67c4",
        "production_worker": "c2720d8edd03499daeda84551d226c0421e6acc75c1bd8e91477577f2e7faf94",
        "wheel": "67a8df995daf4d07e88d6121c161fa91fe484dfc2abfbdbb92c21c7d853a78a1",
        "pyodide": "0.27.5",
    }.items():
        # New planning-only PROJECT_STATE changes may change the release manifest
        # identity; exact product worker/wheel and source pins must remain fixed.
        if k != "manifest":
            check(release[k] == v, "same A1 release asset")
    output = Path(os.environ["RVT_SCAN_PREFLIGHT_RECEIPT"])
    receipt = {
        "scope": "private_software_scan_split_preflight_only",
        "original_source": "dc25944878f141f6eadf477b25fcc770de4b9803",
        "original_tree": "557eff86ad8374147011cd35a1b8bbbedf6ce0e3",
        "original_manifest": ORIGINAL,
        "preflight_manifest": os.environ["RVT_SCAN_PREFLIGHT_MANIFEST"],
        "profile": "ring",
        "seed": 9,
        "success": False,
        "science": False,
        "training": False,
        "outcome": "ND_no_result",
        "release": release,
        "bridge": bridge,
        "phases": [],
    }
    bg.atomic_receipt(output, receipt)
    with tempfile.TemporaryDirectory(prefix="rvt-scan-preflight-") as tmp:
        site = Path(tmp)
        builds, _, _ = bg.make_site(site)
        check(builds == OLD_BUILD, "original artifacts plus exact revised session bundle")
        built = site / "gate/worker.mjs"
        old = built.read_text()
        anchor = 'self.addEventListener("unhandledrejection"'
        check(old.count(anchor) == 1, "A1 worker entry anchor")
        probe = site / "gate/init_probe.mjs"
        probe.write_text(old[: old.index(anchor)] + (HERE / "worker_tail.mjs").read_text())
        receipt.update(builds=builds, probe_sha=sha(probe))
        bg.atomic_receipt(output, receipt)
        srv = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(bg.Quiet, directory=site))
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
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
                    check(browser.version == bg.BROWSER, "Chromium exact")
                    page = browser.new_page()
                    errors = []
                    page.on("pageerror", lambda _: errors.append(1))
                    page.on("console", lambda m: errors.append(1) if m.type == "error" else None)

                    def report(_source, r):
                        check(
                            type(r) is dict
                            and set(r) == {"kind", "seq", "name", "state", "ms", "overDeadline"}
                            and r["seq"] == len(receipt["phases"]) + 1 <= 96
                            and r["kind"] == "phase"
                            and r["name"] in NAMES
                            and r["state"] in ("start", "end", "error")
                            and type(r["ms"]) is int
                            and 0 <= r["ms"] <= 75000
                            and type(r["overDeadline"]) is bool,
                            "bounded phase packet",
                        )
                        receipt["phases"].append(
                            {k: r[k] for k in ("name", "state", "ms", "overDeadline")}
                        )
                        bg.atomic_receipt(output, receipt)

                    page.expose_binding("probePhase", report)
                    page.goto(f"http://127.0.0.1:{srv.server_port}/index.html")
                    r = page.evaluate(PAGE)
                    check(not errors, "page errors")
                    for _ in range(30):
                        if len(receipt["phases"]) == len(r.get("phases", [])):
                            break
                        page.wait_for_timeout(100)
                    check(r.get("phases") == receipt["phases"], "phase stream integrity")
                    outcome, localized = classify(r)
                    receipt.update(
                        outcome=outcome,
                        localized=localized,
                        opened=r["opened"],
                        reason=r["reason"],
                        counts=r["counts"],
                        cleanup={
                            k: r[k]
                            for k in (
                                "remaining_python",
                                "proxies",
                                "native_errors",
                                "liveProxyAtNative",
                            )
                        },
                        browser=browser.version,
                        success=outcome == "initialized",
                    )
                    bg.atomic_receipt(output, receipt)
                    check(receipt["success"], "preflight ND, no complete bounded opening")
                finally:
                    browser.close()
        finally:
            srv.shutdown()
            srv.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    main()
