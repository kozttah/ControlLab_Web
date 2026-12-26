"""F9 isolated synthetic fixture WebGPU software-adapter functional gate."""

from __future__ import annotations

import functools
import hashlib
import http.server
import json
import math
import os
from pathlib import Path
import threading

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
OUTPUT = Path(os.environ["RESIDENT_RECEIPT"])
PIN = "33327b6cdf978bd856ac0e8f6fc7c4f0f5d0dbcab11989db8da394950042c19f"
BROWSER = "151.0.7922.34"
ROSTER = [
    ("ring", 405, 81),
    ("ring", 162, None),
    ("vant", 655, 131),
    ("vant", 150, None),
]


def check(predicate: bool, label: str) -> None:
    if not predicate:
        raise RuntimeError(label)


def finite_bound(value: object, maximum: float) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value <= maximum


def receipt(stage: str, **extra: object) -> None:
    data = dict(
        stage=stage,
        source_manifest_sha256=PIN,
        scope="synthetic_isolated_modular_functional_software_only",
        **extra,
    )
    OUTPUT.write_text(json.dumps(data, allow_nan=False, separators=(",", ":")) + "\n")


class Quiet(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        super().do_GET()

    def log_message(self, *_args):
        pass


def validate_report(r: dict, index: int) -> dict:
    label, rows, origins = ROSTER[index]
    check(r["fixture"] == label, "fixture-roster")
    a = r["all"]
    check(
        set(a)
        == {
            "rows",
            "validCandidates",
            "validOrigins",
            "gradientExcluded",
            "regretScope",
            "maxScore",
            "maxEndpoint",
            "maxGradient",
            "rel95",
            "regretMax",
            "regret95",
        },
        "report-schema",
    )
    check(a["rows"] == rows and a["regretScope"] == "stage_local_no_incumbent", "rows")
    for k in ("validCandidates", "validOrigins", "gradientExcluded"):
        check(type(a[k]) is int and 0 <= a[k] <= rows, "count")
    check(
        0 < a["validOrigins"] <= a["validCandidates"]
        and 0 <= a["gradientExcluded"] < a["validCandidates"],
        "nonvacuous",
    )
    for k, limit in (
        ("maxScore", 1e-4),
        ("maxEndpoint", 1e-4),
        ("maxGradient", 1e-4),
        ("rel95", 1e-4),
        ("regretMax", 1e-4),
        ("regret95", 1e-5),
    ):
        check(finite_bound(a[k], limit), "numerical")
    g = r["greedy"]
    if origins is None:
        check(g is None, "stage")
    else:
        check(
            set(g)
            == {
                "origins",
                "initialCandidates",
                "descentCandidates",
                "validOrigins",
                "initialScored",
                "descentScored",
                "initialVjpAttempts",
                "finalVjpAttempts",
                "initialTieOrigins",
                "tieOrigins",
                "actionErr",
                "scoreErr",
                "gradientErr",
            },
            "report-schema",
        )
        check(g["validOrigins"] == a["validOrigins"], "vjp-count")
        check(
            g["origins"] == origins
            and g["initialCandidates"] == rows
            and 0 < g["descentCandidates"] <= 3 * origins,
            "greedy-count",
        )
        for k, limit in (
            ("actionErr", 2e-6),
            ("scoreErr", 1e-6),
            ("gradientErr", 1e-4),
        ):
            check(finite_bound(g[k], limit), "greedy-numerical")
    c = r["counters"]
    check(
        set(c)
        == {
            "modelUploads",
            "dispatches",
            "readbacks",
            "submits",
            "copies",
            "uploadBytes",
            "downloadBytes",
            "allocatedBytes",
            "pipelineCreates",
            "greedyCalls",
            "greedyInitialScored",
            "greedyDescentScored",
            "greedyInitialVjps",
            "greedyFinalVjps",
            "score_initialDispatches",
            "reduce_initialDispatches",
            "vjp_initialDispatches",
            "score_descentDispatches",
            "reduce_finalDispatches",
            "vjp_finalDispatches",
            "all_vjpDispatches",
            "score_initialLanes",
            "score_descentLanes",
            "all_vjpLanes",
        }
        and all(type(v) is int and 0 <= v <= 32 * 1024 * 1024 for v in c.values()),
        "report-schema",
    )
    compiler = safe_compiler(r.get("compiler"))
    init_diag = safe_init(r.get("init_diagnostic"))
    check(
        compiler is not None
        and compiler["error"] == 0
        and compiler["warning"] is not None
        and compiler["info"] is not None,
        "compiler",
    )
    check(
        init_diag is not None
        and init_diag["limit_ms"] == 75_000
        and finite_bound(init_diag["elapsed_ms"], 75_000),
        "init-limit",
    )
    check(
        set(init_diag["phase_ms"])
        >= {
            "shader_module_vjp",
            "shader_module_score",
            "shader_module_reduce",
            "compilation_info_vjp",
            "compilation_info_score",
            "compilation_info_reduce",
            "pipeline_all_vjp",
            "pipeline_score_lanes",
            "pipeline_reduce_initial",
            "pipeline_reduce_final",
            "pipeline_selected_vjp",
            "bind_group",
            "initialized",
        }
        and all(finite_bound(v, 75_000) for v in init_diag["phase_ms"].values()),
        "init-phases",
    )
    descent = int(origins is None)
    base_idx = index - descent
    orig = ROSTER[base_idx][2]
    initial = ROSTER[base_idx][1]
    model_bytes = 1780 if label == "ring" else 1744
    check(c["modelUploads"] == 1 + descent and c["pipelineCreates"] == 5, "reuse")
    check(c["dispatches"] == 9 + descent, "dispatch")
    check(c["submits"] == c["copies"] == c["readbacks"] == 4 + descent, "submit")
    check(c["allocatedBytes"] == 1_785_860 + model_bytes, "allocation")
    check(c["greedyCalls"] == 1 and c["all_vjpDispatches"] == 3 + descent, "stage-count")
    for k in (
        "score_initial",
        "reduce_initial",
        "vjp_initial",
        "score_descent",
        "reduce_final",
        "vjp_final",
    ):
        check(c[k + "Dispatches"] == 1, "stage-count")
    padded = 64 * ((orig + 63) // 64)
    check(
        c["score_initialLanes"] == 5 * padded and c["score_descentLanes"] == 3 * padded,
        "lane-count",
    )
    check(c["greedyInitialScored"] == initial, "initial-score-count")
    for k in ("greedyDescentScored", "greedyInitialVjps", "greedyFinalVjps"):
        check(type(c[k]) is int and 0 < c[k] <= 3 * orig, "vjp-count")
    check(c["greedyInitialVjps"] == c["greedyFinalVjps"] <= orig, "vjp-count")
    if g is not None:
        check(c["greedyDescentScored"] == g["descentCandidates"], "descent-score-count")
        check(
            c["greedyInitialVjps"] == g["initialVjpAttempts"]
            and c["greedyFinalVjps"] == g["finalVjpAttempts"],
            "vjp-count",
        )
        check(
            g["initialScored"] == initial and g["descentScored"] == g["descentCandidates"],
            "descent-score-count",
        )
        check(
            g["initialVjpAttempts"] == g["finalVjpAttempts"] == g["validOrigins"],
            "vjp-count",
        )
        check(
            all(
                type(g[k]) is int and 0 < g[k] <= orig for k in ("initialTieOrigins", "tieOrigins")
            ),
            "tie-witness",
        )
    for k in ("uploadBytes", "downloadBytes", "allocatedBytes"):
        check(type(c[k]) is int and 0 < c[k] <= 32 * 1024 * 1024, "bytes")
    return {
        "fixture": label,
        "stage": "descent" if descent else "initial",
        "all": a,
        "greedy": g,
        "counters": c,
        "compiler": compiler,
        "init_diagnostic": init_diag,
    }


REPORT_LABELS = frozenset(
    (
        "fixture-roster",
        "report-schema",
        "compiler",
        "init-limit",
        "init-phases",
        "rows",
        "count",
        "nonvacuous",
        "numerical",
        "stage",
        "greedy-count",
        "greedy-numerical",
        "reuse",
        "dispatch",
        "submit",
        "allocation",
        "stage-count",
        "lane-count",
        "initial-score-count",
        "descent-score-count",
        "vjp-count",
        "tie-witness",
        "bytes",
    )
)


def enum(value: object, allowed: tuple[str, ...]) -> str | None:
    return value if type(value) is str and value in allowed else None


def bounded_int(value: object, limit: int = 100_000) -> int | None:
    return value if type(value) is int and 0 <= value <= limit else None


def safe_init(value: object) -> dict | None:
    if not isinstance(value, dict):
        return None
    phases = value.get("phase_ms")
    if not isinstance(phases, dict):
        phases = {}
    return {
        "limit_ms": (
            value["limit_ms"]
            if type(value.get("limit_ms")) is int and value["limit_ms"] in (30_000, 75_000)
            else None
        ),
        "elapsed_ms": bounded_int(value.get("elapsed_ms"), 300_000),
        "phase_ms": {
            k: bounded_int(phases[k], 300_000)
            for k in (
                "buffers",
                "shader_module_vjp",
                "shader_module_score",
                "shader_module_reduce",
                "compilation_info_vjp",
                "compilation_info_score",
                "compilation_info_reduce",
                "pipeline_all_vjp",
                "pipeline_score_lanes",
                "pipeline_reduce_initial",
                "pipeline_reduce_final",
                "pipeline_selected_vjp",
                "bind_group",
                "initialized",
            )
            if k in phases
        },
    }


def safe_compiler(value: object) -> dict | None:
    if not isinstance(value, dict):
        return None
    positions = value.get("positions")
    if not isinstance(positions, list):
        positions = []
    return {
        "error": bounded_int(value.get("error")),
        "warning": bounded_int(value.get("warning")),
        "info": bounded_int(value.get("info")),
        "positions": [
            {
                "type": enum(pos.get("type"), ("error", "warning", "info", "other")),
                "line": bounded_int(pos.get("line")),
                "column": bounded_int(pos.get("column")),
            }
            for pos in positions[:12]
            if isinstance(pos, dict)
        ],
    }


def safe_diagnostic(result: object) -> dict:
    # Only normalized scalars/whitelisted tuples, never raw messages or buffers.
    if not isinstance(result, dict):
        return {"status": "unknown"}
    status = enum(
        result.get("status"),
        (
            "complete",
            "unavailable",
            "adapter_unavailable",
            "adapter_unqualified",
            "inconclusive",
        ),
    )
    out = {
        "status": status or "unknown",
        "reports_emitted": bounded_int(len(result["reports"]), 4)
        if isinstance(result.get("reports"), list)
        else None,
    }
    failure = result.get("failure")
    if isinstance(failure, dict):
        out["failure"] = {
            "stage": enum(
                failure.get("stage"),
                (
                    "adapter",
                    "device",
                    "prepare",
                    "model_update",
                    "resident_buffers",
                    "resident_init",
                    "all_vjp",
                    "fixture_compare",
                    "greedy_compare",
                ),
            ),
            "fixture_index": bounded_int(failure.get("fixture_index"), 3),
            "reason": enum(
                failure.get("reason"),
                (
                    "device_loss",
                    "cancelled",
                    "timeout",
                    "device_loss_or_cancelled",
                    "shader_compilation",
                    "flags_command",
                    "valid_mask",
                    "terminal_mask",
                    "valid_finite",
                    "invalid_payload",
                    "fixture_tolerance",
                    "regret",
                    "winner_vjp_failure",
                    "greedy_valid",
                    "greedy_terminal",
                    "greedy_numerical",
                    "greedy_telemetry",
                    "stage_telemetry",
                    "greedy_tie_order",
                    "greedy_no_proposal",
                    "memory_cap",
                    "buffer_limits",
                    "compute_limits",
                    "invalid_rows",
                    "init_state",
                    "OperationError",
                    "GPUValidationError",
                    "TypeError",
                    "RangeError",
                    "AbortError",
                    "Error",
                    "other",
                ),
            ),
            "resident_stage": enum(
                failure.get("resident_stage"),
                (
                    "buffers",
                    "shader_module_vjp",
                    "shader_module_score",
                    "shader_module_reduce",
                    "compilation_info_vjp",
                    "compilation_info_score",
                    "compilation_info_reduce",
                    "pipeline_all_vjp",
                    "pipeline_score_lanes",
                    "pipeline_reduce_initial",
                    "pipeline_reduce_final",
                    "pipeline_selected_vjp",
                    "bind_group",
                    "initialized",
                    "upload",
                    "encode",
                    "submit",
                    "map",
                    "readback",
                    "readback_complete",
                ),
            ),
            "compiler": safe_compiler(failure.get("compiler")),
            "init_diagnostic": safe_init(failure.get("init_diagnostic")),
        }
    return out


NATIVE_COUNTS = {
    "createBuffer": 10,
    "destroy": 10,
    "createComputePipelineAsync": 10,
    "createComputePipeline": 0,
    "createShaderModule": 6,
    "getCompilationInfo": 6,
    "createBindGroupLayout": 2,
    "createPipelineLayout": 2,
    "createBindGroup": 2,
    "writeBuffer": 14,
    "createCommandEncoder": 10,
    "beginComputePass": 20,
    "setPipeline": 20,
    "setBindGroup": 20,
    "dispatchWorkgroups": 20,
    "dispatchWorkgroupsIndirect": 0,
    "end": 20,
    "copyBufferToBuffer": 10,
    "finish": 10,
    "submit": 10,
    "mapAsync": 10,
    "getMappedRange": 10,
    "unmap": 10,
}


def validate_native_trace(witness: dict, reports: list[dict]) -> dict:
    """Validate counts AND exact per-call transfer/encoder order; never publish raw trace."""
    check(witness.get("overflow") is False, "native-trace-overflow")
    trace = witness["trace"]
    check(isinstance(trace, list) and len(trace) <= 512, "native-trace-shape")
    expected = []
    expected_news = []
    expected_binds = []
    profiles = []
    enc = 0
    greedy_stages = (
        ("score_lanes", 5),
        ("reduce_initial", 1),
        ("selected_vjp", 1),
        ("score_lanes", 3),
        ("reduce_final", 1),
        ("selected_vjp", 1),
    )
    for profile, model_bytes in enumerate((1780, 1744)):
        initial, other = reports[2 * profile : 2 * profile + 2]
        g = initial["greedy"]
        n_orig = g["origins"]
        init_rows = initial["all"]["rows"]
        desc_rows = g["descentCandidates"]
        desc_fixture_rows = other["all"]["rows"]
        input_id = 5 * profile + 1
        model_id, output_id, staging_id = input_id + 1, input_id + 2, input_id + 3
        expected_news.extend(
            ["new", input_id + i, sz, flags, 0]
            for i, (sz, flags) in enumerate(
                (
                    (131076, 136),
                    (model_bytes, 136),
                    (458752, 132),
                    (458752, 9),
                    (737280, 128),
                )
            )
        )
        expected_binds.append(
            [
                "bind",
                profile + 1,
                [
                    [i, b, 0, -1]
                    for i, b in enumerate((input_id, model_id, output_id, input_id + 4))
                ],
            ]
        )
        expected.append(["write", model_id, 0, model_bytes, 0, 0])
        upload = model_bytes
        download = 0
        lanes = 0
        for call, (rows, greedy) in enumerate(
            (
                (init_rows, False),
                (n_orig, True),
                (g["initialCandidates"], False),
                (desc_rows, False),
                (desc_fixture_rows, False),
            )
        ):
            if call == 4:
                c = initial["counters"]
                check(
                    c["uploadBytes"] == upload
                    and c["downloadBytes"] == download
                    and c["all_vjpLanes"] == lanes,
                    "native-initial-bytes",
                )
                expected.append(["write", model_id, 0, model_bytes, 0, 0])
                upload += model_bytes
            enc += 1
            in_bytes = (1 + (6 if greedy else 8) * rows) * 4
            out_bytes = (28 if greedy else 24) * rows * 4
            expected.append(["write", input_id, 0, in_bytes, 0, 0])
            upload += in_bytes
            download += out_bytes
            x = (rows + 63) // 64
            if not greedy:
                lanes += x * 64
            stages = greedy_stages if greedy else (("all_vjp", 1),)
            expected.extend(["dispatch", enc, name, profile + 1, x, y, 1] for name, y in stages)
            expected.extend(
                (
                    ["copy", enc, output_id, 0, staging_id, 0, out_bytes],
                    ["submit", 1, enc],
                    ["map", staging_id, 1, 0, out_bytes],
                    ["range", staging_id, 0, out_bytes],
                    ["unmap", staging_id],
                )
            )
        c = other["counters"]
        check(
            c["uploadBytes"] == upload
            and c["downloadBytes"] == download
            and c["all_vjpLanes"] == lanes,
            "native-final-bytes",
        )
        check(
            all(
                c[k] == initial["counters"][k]
                for k in (
                    "greedyInitialScored",
                    "greedyDescentScored",
                    "greedyInitialVjps",
                    "greedyFinalVjps",
                    "score_initialLanes",
                    "score_descentLanes",
                )
            ),
            "resident-reuse-counters",
        )
        profiles.append(
            {
                "fixture": initial["fixture"],
                "greedy_dispatches": 6,
                "greedy_submit": 1,
                "greedy_copy": 1,
                "greedy_map": 1,
                "upload_bytes": upload,
                "download_bytes": download,
            }
        )
    allowed = {
        "new",
        "destroy",
        "pipeline",
        "bind",
        "write",
        "dispatch",
        "copy",
        "submit",
        "map",
        "range",
        "unmap",
    }
    check(
        all(isinstance(e, list) and len(e) > 0 and e[0] in allowed for e in trace),
        "native-trace-shape",
    )
    check([e for e in trace if e[0] == "new"] == expected_news, "native-allocation")
    check(
        [e for e in trace if e[0] == "destroy"] == [["destroy", i] for i in range(1, 11)],
        "native-lifetime",
    )
    check(
        [e for e in trace if e[0] == "pipeline"]
        == [
            ["pipeline", n]
            for _ in range(2)
            for n in (
                "all_vjp",
                "score_lanes",
                "reduce_initial",
                "reduce_final",
                "selected_vjp",
            )
        ],
        "native-pipeline-order",
    )
    check([e for e in trace if e[0] == "bind"] == expected_binds, "native-bind-group")
    check(
        [e for e in trace if e[0] not in {"new", "destroy", "pipeline", "bind"}] == expected,
        "native-transaction-order",
    )
    return {
        "profiles": profiles,
        "trace_events": len(trace),
        "no_intermediate_readback": True,
        "exact_stage_order": True,
    }


def main() -> None:
    receipt("source", success=False)
    check(
        hashlib.sha256((ROOT / "SOURCE_SHA256.txt").read_bytes()).hexdigest() == PIN,
        "source-manifest",
    )
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT))
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        receipt("browser", success=False)
        with sync_playwright() as p:
            browser = p.chromium.launch(
                executable_path=p.chromium.executable_path,
                args=[
                    "--enable-unsafe-webgpu",
                    "--use-angle=swiftshader",
                    "--enable-unsafe-swiftshader",
                    "--enable-dawn-features=allow_unsafe_apis",
                ],
            )
            try:
                check(browser.version == BROWSER, "browser-version")
                context = browser.new_context(service_workers="block")
                page = context.new_page()
                page.set_default_timeout(120_000)
                errors = []
                console_errors = []
                page.on("pageerror", lambda _e: errors.append("pageerror"))
                page.on(
                    "console",
                    lambda m: console_errors.append("console_error") if m.type == "error" else None,
                )
                page.goto(f"http://127.0.0.1:{server.server_port}/index.html")
                page.wait_for_function("typeof window.runFixtureGate === 'function'")
                receipt("software-refusal", success=False)
                witness = page.evaluate("""async () => {
                  const a = await navigator.gpu?.requestAdapter();
                  if (!a) return false;
                  const i=a.info??{};
                  return i.isFallbackAdapter===true||/swiftshader|llvmpipe|software|lavapipe|warp/i.test([i.vendor,i.architecture,i.description].join(' '));
                }""")
                check(witness is True, "software-adapter-unavailable")
                refusal = page.evaluate("() => window.runFixtureGate(false)")
                check(
                    refusal == {"status": "adapter_unqualified", "gpu": False},
                    "normal-refusal",
                )
                receipt("wrapper-install", success=False)
                page.evaluate("""() => {
                  const counts={}; const trace=[]; let overflow=false; let seq=0; let encSeq=0;
                  const ids=new WeakMap(), encIds=new WeakMap(), passes=new WeakMap(), pipelines=new WeakMap(), commands=new WeakMap(), bindIds=new WeakMap();let bindSeq=0;
                  const push=(e)=>{if(trace.length<512)trace.push(e);else overflow=true;};
                  const wrap=(ctor,name,handler)=>{
                    if(typeof ctor?.prototype[name]!=='function')throw Error('native API missing');
                    const original=ctor.prototype[name]; counts[name]=0;
                    ctor.prototype[name]=function(...args){counts[name]++;return handler.call(this,original,args);};
                  };
                  const passthrough=function(fn,args){return fn.apply(this,args);};
                  window.__residentWitness=counts;
                  window.__residentUncaptured=0;
                  window.__residentTrace=()=>({trace,overflow});
                  const oldRequest=GPUAdapter.prototype.requestDevice;
                  GPUAdapter.prototype.requestDevice=async function(...args){
                    const d=await oldRequest.apply(this,args);
                    d.addEventListener('uncapturederror',()=>{window.__residentUncaptured++;});
                    return d;
                  };
                  wrap(GPUDevice,'createBuffer',function(fn,args){
                    const b=fn.apply(this,args);const d=args[0];const id=++seq;ids.set(b,id);
                    push(['new',id,d.size,d.usage,d.mappedAtCreation===true?1:0]);return b;
                  });
                  wrap(GPUBuffer,'destroy',function(fn,args){push(['destroy',ids.get(this)??0]);return fn.apply(this,args);});
                  wrap(GPUDevice,'createComputePipelineAsync',async function(fn,args){
                    const name=args[0]?.compute?.entryPoint;
                    const safe=['all_vjp','score_lanes','reduce_initial','reduce_final','selected_vjp'].includes(name)?name:'other';
                    const p=await fn.apply(this,args);pipelines.set(p,safe);push(['pipeline',safe]);return p;
                  });
                  wrap(GPUDevice,'createComputePipeline',passthrough);
                  wrap(GPUDevice,'createShaderModule',passthrough);
                  wrap(GPUShaderModule,'getCompilationInfo',passthrough);
                  wrap(GPUDevice,'createBindGroupLayout',passthrough);
                  wrap(GPUDevice,'createPipelineLayout',passthrough);
                  wrap(GPUDevice,'createBindGroup',function(fn,args){
                    const b=fn.apply(this,args);const id=++bindSeq;bindIds.set(b,id);
                    const entries=args[0].entries.map(e=>[e.binding,ids.get(e.resource.buffer)??0,e.resource.offset??0,e.resource.size??-1]).sort((a,b)=>a[0]-b[0]);
                    push(['bind',id,entries]);return b;
                  });
                  wrap(GPUQueue,'writeBuffer',function(fn,args){
                    const [b,off,data,dataOff,size]=args;
                    push(['write',ids.get(b)??0,off,data?.byteLength??-1,dataOff===undefined?0:1,size===undefined?0:1]);
                    return fn.apply(this,args);
                  });
                  wrap(GPUDevice,'createCommandEncoder',function(fn,args){const e=fn.apply(this,args);encIds.set(e,++encSeq);return e;});
                  wrap(GPUCommandEncoder,'beginComputePass',function(fn,args){const p=fn.apply(this,args);passes.set(p,{enc:encIds.get(this)??0,pipe:'other',bind:0});return p;});
                  wrap(GPUComputePassEncoder,'setPipeline',function(fn,args){const q=passes.get(this);if(q)q.pipe=pipelines.get(args[0])??'other';return fn.apply(this,args);});
                  wrap(GPUComputePassEncoder,'setBindGroup',function(fn,args){
                    const q=passes.get(this);if(q)q.bind=args[0]===0?(bindIds.get(args[1])??0):0;
                    return fn.apply(this,args);
                  });
                  wrap(GPUComputePassEncoder,'dispatchWorkgroups',function(fn,args){
                    const p=passes.get(this);push(['dispatch',p?.enc??0,p?.pipe??'other',p?.bind??0,args[0],args[1]??1,args[2]??1]);return fn.apply(this,args);
                  });
                  wrap(GPUComputePassEncoder,'dispatchWorkgroupsIndirect',passthrough);
                  wrap(GPUComputePassEncoder,'end',passthrough);
                  wrap(GPUCommandEncoder,'copyBufferToBuffer',function(fn,args){
                    push(['copy',encIds.get(this)??0,ids.get(args[0])??0,args[1],ids.get(args[2])??0,args[3],args[4]]);
                    return fn.apply(this,args);
                  });
                  wrap(GPUCommandEncoder,'finish',function(fn,args){const c=fn.apply(this,args);commands.set(c,encIds.get(this)??0);return c;});
                  wrap(GPUQueue,'submit',function(fn,args){push(['submit',args[0].length,...args[0].map(c=>commands.get(c)??0)]);return fn.apply(this,args);});
                  wrap(GPUBuffer,'mapAsync',function(fn,args){push(['map',ids.get(this)??0,args[0],args[1]??0,args[2]??-1]);return fn.apply(this,args);});
                  wrap(GPUBuffer,'getMappedRange',function(fn,args){push(['range',ids.get(this)??0,args[0]??0,args[1]??-1]);return fn.apply(this,args);});
                  wrap(GPUBuffer,'unmap',function(fn,args){push(['unmap',ids.get(this)??0]);return fn.apply(this,args);});
                }""")
                receipt("fixture-execution", success=False)
                result = page.evaluate("() => window.runFixtureGate(true)")
                receipt("fixture-result", success=False, diagnostic=safe_diagnostic(result))
                check(
                    result.get("status") == "complete"
                    and result.get("gpu") is True
                    and result.get("adapter") == "software_diagnostic",
                    "software-execution",
                )
                check(
                    result.get("scope") == "isolated_fp32_functional_only_not_qualified",
                    "scope",
                )
                check(len(result.get("reports", [])) == 4, "roster")
                reports = []
                for i, report in enumerate(result["reports"]):
                    receipt("report-validation", success=False, fixture_index=i)
                    try:
                        reports.append(validate_report(report, i))
                    except RuntimeError as exc:
                        label = str(exc)
                        receipt(
                            "report-validation",
                            success=False,
                            fixture_index=i,
                            failed_check=label if label in REPORT_LABELS else "unknown",
                        )
                        raise
                receipt("native-counts", success=False)
                actual = page.evaluate("() => window.__residentWitness")
                check(actual == NATIVE_COUNTS, "native-calls")
                receipt("native-trace", success=False)
                try:
                    native_receipt = validate_native_trace(
                        page.evaluate("() => window.__residentTrace()"), reports
                    )
                except RuntimeError as exc:
                    label = str(exc)
                    allowed = {
                        "native-trace-overflow",
                        "native-trace-shape",
                        "native-initial-bytes",
                        "native-final-bytes",
                        "resident-reuse-counters",
                        "native-allocation",
                        "native-lifetime",
                        "native-pipeline-order",
                        "native-bind-group",
                        "native-transaction-order",
                    }
                    receipt(
                        "native-trace",
                        success=False,
                        failed_check=label if label in allowed else "unknown",
                    )
                    raise
                receipt("positive-error-check", success=False)
                positive_errors = {
                    "page": len(errors),
                    "console": len(console_errors),
                    "uncaptured": page.evaluate("() => window.__residentUncaptured"),
                }
                check(all(x == 0 for x in positive_errors.values()), "positive-errors")
                receipt("resource-negative", success=False)
                negatives = page.evaluate("""async () => {
                  const {prepare,Resident}=await import('./resident.mjs');
                  const fixture=await (await fetch('./fixtures/wgsl-ring-initial.json')).json();
                  const d=await (await navigator.gpu.requestAdapter()).requestDevice();
                  const m=prepare(fixture.descriptor.model);
                  const caught=async f=>{try{await f();return false;}catch{return true;}};
                  let r, outputs={};
                  try {
                    outputs.cap=await caught(()=>new Resident(d,m,64,16));
                    r=new Resident(d,m,64);
                    const a=new AbortController();a.abort();
                    outputs.init_cancel=await caught(()=>r.init(a.signal));
                    await r.init(undefined,75000);
                    outputs.reinit=await caught(()=>r.init());
                    outputs.nonfinite=await caught(()=>r.run([[NaN,0,0,0,0,0,0,0]]));
                    const inrow=[...fixture.descriptor.states[0],...fixture.descriptor.commands[0]];
                    outputs.run_cancel=await caught(()=>r.run([inrow],'all_vjp',a.signal));
                    const running=r.run([inrow]);
                    d.destroy();
                    outputs.device_loss=await caught(()=>running);
                    await d.lost;
                    outputs.closed=r.closed===true;
                    outputs.closed_run=await caught(()=>r.run([inrow]));
                    return outputs;
                  } finally {r?.close();d.destroy();}
                }""")
                receipt("resource-negative-check", success=False)
                check(
                    set(negatives)
                    == {
                        "cap",
                        "init_cancel",
                        "reinit",
                        "nonfinite",
                        "run_cancel",
                        "device_loss",
                        "closed",
                        "closed_run",
                    }
                    and all(x is True for x in negatives.values()),
                    "negative",
                )
                check(not errors, "pageerror")
                negative_errors = {
                    "page": len(errors),
                    "console": len(console_errors),
                    "uncaptured": page.evaluate("() => window.__residentUncaptured"),
                }
                receipt(
                    "complete",
                    success=True,
                    browser=BROWSER,
                    software=True,
                    normal_refusal=True,
                    reports=reports,
                    native_calls=actual,
                    native_witness=native_receipt,
                    positive_errors=positive_errors,
                    negative_errors=negative_errors,
                    negatives=negatives,
                )
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
