#!/usr/bin/env node
/**
 * Empacotador autocontido da suíte física consolidada WP-EPI-25 + WP-EPI-26 (`ControlLab-suite/7`).
 *
 * Lê diretamente da fonte única em `web/worker/epi/` (sem duplicação) e gera
 * `ControlLab_EPI25_26_Hardware_Suite.html` pronto para abrir em qualquer navegador WebGPU
 * (ARM Valhall, Qualcomm Adreno 7xx, Intel Gen 9, etc.) sem servidor ou build local.
 *
 * Escopo focado exclusivamente nos recursos adicionados em WP-EPI-25 e WP-EPI-26:
 *  - Bateria Rápida vs Bateria Completa (sem repetir baterias já concluídas no EPI-24);
 *  - Comparação dos seletores (champ, fixed, memory, switch, switch_opt, switch_screen,
 *    e switch_critic apenas diagnóstico) com aquecimento, repetições e razões antes do arredondamento;
 *  - Verificação de equivalência exata (`switch_opt` vs `switch`: 0 divergências, economia de períodos);
 *  - Permanência opcional na região-alvo (`arrival_only` vs `arrival_with_stay` estrita);
 *  - Problema térmico 6D da bancada + sistema personalizado não-benchmark 4D via AST -> WGSL;
 *  - Persistência `.ctrlab` + exportação científica detalhada v2 (`epi-mono-scientific-export/2`);
 *  - Exportação de um único ZIP consolidado com SHA do código e identificação do dispositivo.
 */
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import { execSync } from "node:child_process";

const dir = path.dirname(new URL(import.meta.url).pathname);
const repoRoot = path.resolve(dir, "../../..");
const epiSrcDir = path.join(repoRoot, "web/worker/epi");

function stripImportsExports(src) {
  return src
    .replace(/^\s*import\s+[\s\S]*?from\s+["'][^"']+["'];?\s*$/gm, "")
    .replace(/^export\s+(?=(async\s+)?function|const|let|var|class)/gm, "");
}

function readEpiModule(name) {
  return stripImportsExports(fs.readFileSync(path.join(epiSrcDir, name), "utf8"));
}

const astSrc = readEpiModule("ast_wgsl_compiler.mjs");
const userContractSrc = readEpiModule("user_problem_contract.mjs");
const meshfreeSrc = readEpiModule("meshfree.mjs");
const metricsSrc = readEpiModule("selector_metrics.mjs");
const strictSrc = readEpiModule("strict_rollout.mjs");
const archiveSrc = readEpiModule("mono_archive.mjs");
const selectorSrc = readEpiModule("closed_loop_selector.mjs");
const criticSrc = readEpiModule("critic_selector.mjs");
const ctrlabSrc = readEpiModule("ctrlab_archive_io.mjs");
const previewSrc = readEpiModule("workbench_preview_session.mjs");
const sciSrc = readEpiModule("scientific_interchange.mjs");

// Deduplicar constantes/helpers internos quando os módulos são combinados em escopo único
const dedupeF32 = (s) => s.replace(/^const f32 = Math\.fround;\s*$/gm, "");
const dedupeStrict = (s) =>
  dedupeF32(s)
    .replace(/^function rhsMF64\([\s\S]*?\n\}\s*$/gm, "")
    .replace(/^function costRateMF64\([\s\S]*?\n\}\s*$/gm, "");
const dedupeArchive = (s) =>
  dedupeF32(s).replace(/^const ARCHIVE_SCHEMA\b.*$/gm, "");
const dedupeSelector = (s) => dedupeF32(s);
const dedupeCritic = (s) =>
  dedupeF32(s)
    .replace(/^function evalActor\(archive, actorIdx, x, precision\) \{[\s\S]*?\n\}\s*$/gm, "");

const combinedEngine = [
  "const f32 = Math.fround;",
  'const ARCHIVE_SCHEMA = "epi-mono-archive/1";',
  astSrc,
  dedupeF32(userContractSrc),
  dedupeF32(meshfreeSrc),
  dedupeF32(metricsSrc),
  dedupeStrict(strictSrc),
  dedupeArchive(archiveSrc),
  dedupeSelector(selectorSrc),
  dedupeCritic(criticSrc),
  dedupeF32(ctrlabSrc),
  dedupeF32(previewSrc),
  dedupeF32(sciSrc),
].join("\n\n// --- EPI MODULE BOUNDARY ---\n\n");

let gitSha = "unknown";
try {
  gitSha = execSync("git rev-parse --short HEAD", { cwd: repoRoot, encoding: "utf8" }).trim();
} catch {
  gitSha = "local";
}

const bundleHash = crypto
  .createHash("sha256")
  .update(combinedEngine)
  .digest("hex")
  .slice(0, 16);

const html = `<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>ControlLab EPI — Suíte Física Consolidada WP-EPI-25 / WP-EPI-26 (ControlLab-suite/7)</title>
  <style>
    :root { --bg: #0f172a; --card: #1e293b; --fg: #f8fafc; --muted: #94a3b8; --accent: #38bdf8; --ok: #22c55e; --warn: #f59e0b; --err: #ef4444; }
    * { box-sizing: border-box; }
    body { margin: 0; font-family: system-ui, -apple-system, sans-serif; background: var(--bg); color: var(--fg); line-height: 1.5; padding: 1rem; }
    main { max-width: 980px; margin: 0 auto; display: grid; gap: 1rem; }
    .card { background: var(--card); border: 1px solid #334155; border-radius: .75rem; padding: 1rem 1.2rem; }
    h1, h2, h3 { margin: .25rem 0 .6rem; }
    .badge { display: inline-block; padding: .2rem .6rem; border-radius: 999px; font-size: .82rem; font-weight: 600; background: #0ea5e933; color: var(--accent); border: 1px solid #38bdf866; }
    .badge.ok { background: #22c55e22; color: var(--ok); border-color: #22c55e66; }
    .badge.warn { background: #f59e0b22; color: var(--warn); border-color: #f59e0b66; }
    .badge.err { background: #ef444422; color: var(--err); border-color: #ef444466; }
    .row { display: flex; flex-wrap: wrap; gap: .6rem; align-items: center; }
    button { min-height: 44px; padding: .55rem 1rem; border-radius: .5rem; border: 1px solid #475569; background: #334155; color: var(--fg); font-weight: 600; cursor: pointer; }
    button.primary { background: #0284c7; border-color: #38bdf8; }
    button:disabled { opacity: .5; cursor: not-allowed; }
    select { min-height: 44px; padding: .45rem .75rem; border-radius: .5rem; background: #0f172a; color: var(--fg); border: 1px solid #475569; }
    pre { background: #020617; color: #e2e8f0; padding: .8rem; border-radius: .5rem; overflow: auto; max-height: 360px; font-size: .84rem; }
    table { width: 100%; border-collapse: collapse; font-size: .88rem; }
    th, td { border: 1px solid #334155; padding: .4rem .55rem; text-align: left; }
    th { background: #0f172a; }
    .muted { color: var(--muted); font-size: .9rem; }
  </style>
</head>
<body>
<main>
  <section class="card">
    <div class="row">
      <h1 style="margin-right:auto">ControlLab EPI — Suíte Física WP-EPI-25 &amp; WP-EPI-26</h1>
      <span class="badge">ControlLab-suite/7</span>
      <span class="badge">SHA ${gitSha} · #${bundleHash}</span>
    </div>
    <p class="muted">
      Coletor consolidado autocontido para validar em GPU física <strong>apenas os recursos novos</strong> dos pacotes
      WP-EPI-25 (seletores <code>fixed</code> / <code>switch_opt</code> / <code>switch_screen</code>, poda exata, reutilização de continuações,
      permanência opcional e exportação científica v2) e WP-EPI-26 (integração da bancada, problema térmico 6D + problema personalizado 4D e persistência <code>.ctrlab</code>).
      Não repete desnecessariamente as baterias históricas do EPI-24.
    </p>
    <div id="device-box" class="row" style="margin-top:.6rem">
      <span id="device-badge" class="badge">Verificando WebGPU…</span>
      <span id="device-detail" class="muted"></span>
    </div>
  </section>

  <section class="card">
    <h2>Execução</h2>
    <div class="row">
      <label for="battery-mode">Bateria:</label>
      <select id="battery-mode">
        <option value="fast" selected>Rápida (~1–2 min: 6D seletores + permanência + térmico 6D + 4D personalizado + .ctrlab + ZIP v2)</option>
        <option value="full">Completa (~3–5 min: adiciona 20D seletores + TS-RBF 6D)</option>
      </select>
      <button id="btn-run" class="primary">Executar bateria</button>
      <button id="btn-download-zip" disabled>Baixar ZIP único consolidado</button>
    </div>
    <p id="status-line" class="muted" style="margin-top:.7rem">Pronto para iniciar.</p>
    <div id="summary-table-wrap" style="overflow-x:auto; margin-top:.7rem"></div>
  </section>

  <section class="card">
    <h3>Log de execução</h3>
    <pre id="log-out"></pre>
  </section>
</main>

<script type="module">
${combinedEngine}

const SUITE_SCHEMA = "ControlLab-suite/7";
const CODE_SHA = ${JSON.stringify(gitSha)};
const BUNDLE_HASH = ${JSON.stringify(bundleHash)};

const logEl = document.getElementById("log-out");
const statusEl = document.getElementById("status-line");
const deviceBadge = document.getElementById("device-badge");
const deviceDetail = document.getElementById("device-detail");
const summaryWrap = document.getElementById("summary-table-wrap");
const btnRun = document.getElementById("btn-run");
const btnZip = document.getElementById("btn-download-zip");
const modeSelect = document.getElementById("battery-mode");

let lastZipBytes = null;
let lastZipName = "ControlLab_EPI25_26_results.zip";
let lastDeviceProbe = null;

function log(msg) {
  const ts = new Date().toISOString().slice(11, 19);
  logEl.textContent += "[" + ts + "] " + msg + "\\n";
  logEl.scrollTop = logEl.scrollHeight;
}

function setStatus(msg) {
  statusEl.textContent = msg;
}

async function initProbe() {
  lastDeviceProbe = await probeEpiPreviewCapability({ requirePhysicalGpu: false });
  if (!lastDeviceProbe.available) {
    deviceBadge.textContent = "WebGPU indisponível";
    deviceBadge.className = "badge err";
    deviceDetail.textContent = "Motivo: " + (lastDeviceProbe.reason || "desconhecido");
    btnRun.disabled = true;
    return;
  }
  const info = lastDeviceProbe.adapterSummary || {};
  const label = [info.vendor, info.architecture, info.device, info.description].filter(Boolean).join(" · ") || "adaptador não identificado";
  if (lastDeviceProbe.isSoftwareAdapter) {
    deviceBadge.textContent = "EMULADO (software — não é GPU física)";
    deviceBadge.className = "badge warn";
  } else if (lastDeviceProbe.isUnidentifiedAdapter) {
    deviceBadge.textContent = "WebGPU ativo (adaptador não identificado)";
    deviceBadge.className = "badge warn";
  } else {
    deviceBadge.textContent = "GPU física WebGPU";
    deviceBadge.className = "badge ok";
  }
  deviceDetail.textContent = label;
}

function makeCustom4DProblem() {
  return createUserProblemSpec({
    id: "custom_asym_4x2_epi26",
    label: "Sistema assimétrico não linear 4D (fora dos benchmarks internos)",
    states: [
      { name: "z1", lower: -1, upper: 1 },
      { name: "z2", lower: -1, upper: 1 },
      { name: "z3", lower: -1, upper: 1 },
      { name: "z4", lower: -1, upper: 1 },
    ],
    actions: [
      { name: "v1", lower: -1, upper: 1 },
      { name: "v2", lower: -1, upper: 1 },
    ],
    dynamics: [
      "-0.35*z1 + 0.45*z2 + 1.3*v1",
      "-0.45*z2 + 0.2*z3 - 0.1*z2^3",
      "-0.35*z3 + 0.45*z4 + 1.3*v2",
      "-0.5*z4 + 0.2*z1",
    ],
    target: { lower: [-0.22, -0.22, -0.22, -0.22], upper: [0.22, 0.22, 0.22, 0.22] },
    cost: {
      constant: 0.25,
      q: [
        [0.8, 0, 0, 0],
        [0, 0.8, 0, 0],
        [0, 0, 0.8, 0],
        [0, 0, 0, 0.8],
      ],
      r: [
        [0.2, 0],
        [0, 0.2],
      ],
    },
    dt: 0.2,
    horizonSteps: 25,
    substeps: 4,
  });
}

function renderSummaryTable(rows) {
  summaryWrap.replaceChildren();
  const table = document.createElement("table");
  const thead = table.createTHead();
  const hr = thead.insertRow();
  for (const h of ["Caso", "Atores", "J champ", "J fixed", "J switch_opt", "J switch_screen", "Div. opt/sw", "Speedup fixed vs sw", "Permanência B"]) {
    const th = document.createElement("th");
    th.textContent = h;
    hr.appendChild(th);
  }
  const tbody = table.createTBody();
  const fmt = (v, d = 4) => (typeof v === "number" && Number.isFinite(v) ? v.toFixed(d) : "—");
  for (const r of rows) {
    const tr = tbody.insertRow();
    const sp = r.rawSpeedupVsSwitch ? r.rawSpeedupVsSwitch.fixed : null;
    for (const val of [
      r.id,
      String(r.actors),
      fmt(r.jChamp, 4),
      fmt(r.jFixed, 4),
      fmt(r.jSwitchOpt, 4),
      fmt(r.jSwitchScreen, 4),
      String(r.divergencesOptVsSwitch),
      typeof sp === "number" && Number.isFinite(sp) ? sp.toFixed(2) + "x" : "—",
      typeof r.stayStrictRate === "number" && Number.isFinite(r.stayStrictRate) ? (r.stayStrictRate * 100).toFixed(1) + "%" : "—",
    ]) {
      const td = tr.insertCell();
      td.textContent = val;
    }
  }
  summaryWrap.appendChild(table);
}

async function runCase(device, { id, spec, isBuiltin, basisType, H, N, P, K, G, seed, testCount, reps }) {
  log("==> Caso " + id + " (" + basisType.toUpperCase() + ", d=" + spec.d + ", m=" + spec.m + ", P=" + P + ", G=" + G + ")");
  const tTrain0 = performance.now();
  const solveOpts = {
    basisType,
    hiddenUnits: H,
    collocationPoints: N,
    validationPoints: Math.min(256, Math.max(64, Math.floor(N / 2))),
    policies: P,
    evalSweeps: K,
    generations: G,
    seed,
    ridge: 1e-3,
    rate: 0.2,
    sigma: 0.25,
    nSwitchParents: 2,
    acceptanceMetric: "both",
    captureArchiveSnapshot: true,
  };
  if (isBuiltin) solveOpts.problem = spec.id;
  else solveOpts.userProblem = spec;

  const solveResult = await solveMeshfreeEPI(device, solveOpts);
  const trainMs = performance.now() - tTrain0;

  const selCount = Math.min(192, N);
  const selStates = isBuiltin
    ? sampleStates(spec.d, selCount, seed + 7919)
    : sampleUserStates(spec, selCount, seed + 7919).physicalF64;
  const tArch0 = performance.now();
  const archive = buildFrozenArchive({
    spec,
    basis: solveResult.basis,
    finalTheta: solveResult.finalTheta,
    archiveSnapshot: solveResult.archiveSnapshot,
    selectionStates: selStates,
    selectionCount: selCount,
    maxRegions: 8,
    minOccupancy: 4,
    maxSpecialists: 8,
    captureRejectedWeights: true,
  });
  const archiveBuildMs = performance.now() - tArch0;

  const critCount = Math.min(192, N);
  const critStates = isBuiltin
    ? sampleStates(spec.d, critCount, seed + 15485)
    : sampleUserStates(spec, critCount, seed + 15485).physicalF64;
  const critFit = fitArchiveCriticsFP32(archive, critStates, critCount, { ridge: 1e-3, substeps: 4 });

  const testStates = isBuiltin
    ? sampleStates(spec.d, testCount, seed + 99173)
    : sampleUserStates(spec, testCount, seed + 99173).physicalF64;

  // Benchmark aquecido com repetições (WP-EPI-25 §2.6)
  const modes = ["champ", "fixed", "memory", "switch", "switch_opt", "switch_screen", "switch_critic"];
  const simOpts = {
    substeps: 4,
    precision: "f64",
    permanenceMode: "arrival_only",
    criticsW: critFit.wPacked,
  };
  const bench = benchmarkSelectorModes({
    modes,
    warmupRuns: 1,
    repetitions: reps,
    baselineMode: "switch",
    runModeOnce: (mode) => {
      const eps = [];
      for (let i = 0; i < testCount; i++) {
        const x0 = testStates.subarray(i * spec.d, (i + 1) * spec.d);
        eps.push(
          mode === "switch_screen" || mode === "switch_critic"
            ? simulateCriticEpisode(archive, critFit.wPacked, x0, mode, simOpts)
            : simulateClosedLoopEpisode(archive, x0, mode, simOpts),
        );
      }
      return eps;
    },
  });

  // Equivalência exata switch_opt vs switch
  let divergences = 0;
  let maxCostDiff = 0;
  const swEps = bench.byMode.switch.episodes;
  const optEps = bench.byMode.switch_opt.episodes;
  for (let i = 0; i < swEps.length; i++) {
    if (swEps[i].status !== optEps[i].status || swEps[i].steps !== optEps[i].steps) divergences++;
    if (swEps[i].cost !== null && optEps[i].cost !== null) {
      maxCostDiff = Math.max(maxCostDiff, Math.abs(swEps[i].cost - optEps[i].cost));
    }
  }

  // Verificação de permanência opcional (Modalidade B: arrival_with_stay estrita)
  const stayEps = [];
  for (let i = 0; i < testCount; i++) {
    const x0 = testStates.subarray(i * spec.d, (i + 1) * spec.d);
    stayEps.push(simulateClosedLoopEpisode(archive, x0, "switch_opt", {
      substeps: 4,
      precision: "f64",
      permanenceMode: "arrival_with_stay",
      staySteps: 6,
      stayLevel: "strict",
      stayCostInclusion: "admissibility_only",
      criticsW: critFit.wPacked,
    }));
  }
  const stayStrictCount = stayEps.filter((e) => e.stayStrict === true).length;
  const stayStrictRate = testCount > 0 ? stayStrictCount / testCount : null;

  const meanJ = (m) => {
    const s = summarizeModeEpisodes(m, bench.byMode[m].episodes, { dt: spec.dt });
    return s.meanPhysicalCostOnArrived ?? null;
  };
  const medMs = (m) => bench.byMode[m]?.medianMs ?? null;
  const speedupFixedVsSwitch = bench.rawSpeedupsVsBaseline.fixed ?? null;
  const speedupOptVsSwitch = bench.rawSpeedupsVsBaseline.switch_opt ?? null;

  log("   Concluído: train=" + trainMs.toFixed(0) + "ms, atores=" + archive.actorCount +
      ", div(opt/sw)=" + divergences + ", fixed/sw=" + (speedupFixedVsSwitch ? speedupFixedVsSwitch.toFixed(2) + "x" : "—") +
      ", stayStrict=" + stayStrictCount + "/" + testCount);

  return {
    id,
    basisType,
    d: spec.d,
    m: spec.m,
    actors: archive.actorCount,
    regions: archive.regionCount,
    trainMs,
    archiveBuildMs,
    criticFitMs: critFit.criticFitMs,
    estimatedBytes: solveResult.estimatedBytes,
    divergencesOptVsSwitch: divergences,
    maxCostDiffOptVsSwitch: maxCostDiff,
    jChamp: meanJ("champ"),
    jFixed: meanJ("fixed"),
    jMemory: meanJ("memory"),
    jSwitch: meanJ("switch"),
    jSwitchOpt: meanJ("switch_opt"),
    jSwitchScreen: meanJ("switch_screen"),
    jSwitchCriticDiag: meanJ("switch_critic"),
    medianMs: Object.fromEntries(modes.map((m) => [m, medMs(m)])),
    rawSpeedupVsSwitch: {
      fixed: speedupFixedVsSwitch,
      switch_opt: speedupOptVsSwitch,
      switch_screen: computeRawSpeedup(medMs("switch"), medMs("switch_screen")),
    },
    stayStrictCount,
    stayStrictRate,
    testCount,
    _archive: archive,
    _criticsW: critFit.wPacked,
    _solveResult: solveResult,
    _testStates: testStates,
  };
}

async function runBattery() {
  btnRun.disabled = true;
  btnZip.disabled = true;
  logEl.textContent = "";
  const batteryKind = modeSelect.value;
  setStatus("Executando bateria " + batteryKind + " em WebGPU…");

  const adapter = await navigator.gpu.requestAdapter();
  const device = await adapter.requestDevice();
  try {
    const isFull = batteryKind === "full";
    const cases = [
      {
        id: "S1_coupled_6x2_elm",
        spec: MESHFREE_PROBLEMS.coupled_6x2,
        isBuiltin: true,
        basisType: "elm",
        H: 24, N: 256, P: 16, K: 12, G: isFull ? 8 : 4, seed: 12345,
        testCount: isFull ? 64 : 24,
        reps: isFull ? 3 : 2,
      },
      {
        id: "S2_workbench_thermal_6x2_elm",
        spec: createWorkbenchThermalProblem({ dt: 0.2, horizonSteps: 25 }),
        isBuiltin: false,
        basisType: "elm",
        H: 24, N: 256, P: 16, K: 10, G: isFull ? 8 : 4, seed: 20261,
        testCount: isFull ? 32 : 16,
        reps: isFull ? 3 : 2,
      },
      {
        id: "S3_custom_asym_4x2_elm",
        spec: makeCustom4DProblem(),
        isBuiltin: false,
        basisType: "elm",
        H: 16, N: 192, P: 12, K: 10, G: isFull ? 6 : 4, seed: 30377,
        testCount: isFull ? 32 : 16,
        reps: isFull ? 3 : 2,
      },
    ];
    if (isFull) {
      cases.push(
        {
          id: "S4_coupled_20x4_elm",
          spec: MESHFREE_PROBLEMS.coupled_20x4,
          isBuiltin: true,
          basisType: "elm",
          H: 32, N: 384, P: 16, K: 12, G: 6, seed: 40499,
          testCount: 32,
          reps: 3,
        },
        {
          id: "S5_workbench_thermal_6x2_ts",
          spec: createWorkbenchThermalProblem({ dt: 0.2, horizonSteps: 25 }),
          isBuiltin: false,
          basisType: "ts",
          H: 12, N: 256, P: 16, K: 10, G: 6, seed: 50511,
          testCount: 24,
          reps: 2,
        },
      );
    }

    const outputs = [];
    for (const c of cases) {
      setStatus("Executando " + c.id + "…");
      outputs.push(await runCase(device, c));
    }

    // Round-trip .ctrlab + exportação científica v2 no caso S2 (bancada térmica 6D)
    const thermalOut = outputs.find((o) => o.id === "S2_workbench_thermal_6x2_elm") || outputs[0];
    log("==> Verificando persistência .ctrlab e exportação científica v2 (Grupos A–E)...");
    const ctrlabSaved = await saveEpiArchiveToCtrlab({
      archive: thermalOut._archive,
      criticsW: thermalOut._criticsW,
      projectId: "epi26-physical-suite",
      metadata: { codeSha: CODE_SHA, suiteSchema: SUITE_SCHEMA },
    });
    const ctrlabReloaded = await loadEpiArchiveFromCtrlab(ctrlabSaved.zipBytes);
    const replayOk = ctrlabReloaded.archive.specHash === thermalOut._archive.specHash;
    log("   .ctrlab round-trip: " + (replayOk ? "OK" : "FALHA") + " (" + ctrlabSaved.zipBytes.byteLength + " B)");

    const researchV2 = buildDetailedResearchExport({
      archive: thermalOut._archive,
      criticsW: thermalOut._criticsW,
      solveResult: thermalOut._solveResult,
      testStates: thermalOut._testStates,
      testCount: thermalOut.testCount,
      modes: ["champ", "fixed", "memory", "switch_opt", "switch_screen"],
      detailOriginIndices: [0, 1, 2, 3].filter((i) => i < thermalOut.testCount),
      permanenceMode: "arrival_with_stay",
      staySteps: 6,
      stayLevel: "strict",
      stayCostInclusion: "admissibility_only",
      provenance: {
        codeSha: CODE_SHA,
        bundleHash: BUNDLE_HASH,
        suiteSchema: SUITE_SCHEMA,
        campaignId: "physical-epi25-26-" + batteryKind,
        hardware: lastDeviceProbe?.adapterSummary ?? null,
        isSoftwareAdapter: lastDeviceProbe?.isSoftwareAdapter ?? null,
        userAgent: navigator.userAgent,
      },
    });

    const cleanResults = {
      schema: SUITE_SCHEMA,
      codeSha: CODE_SHA,
      bundleHash: BUNDLE_HASH,
      battery: batteryKind,
      timestamp: new Date().toISOString(),
      device: lastDeviceProbe,
      physicalGpuVerified: lastDeviceProbe?.isSoftwareAdapter === false && !lastDeviceProbe?.isUnidentifiedAdapter,
      userAgent: navigator.userAgent,
      ctrlabRoundTripOk: replayOk,
      cases: outputs.map(({ _archive, _criticsW, _solveResult, _testStates, ...rest }) => rest),
    };

    const zipBundle = await buildResearchExportZip(researchV2, {
      extraFiles: {
        "epi25_26_physical_results.json": JSON.stringify(cleanResults, null, 2),
        "workbench_epi_sample.ctrlab": ctrlabSaved.zipBytes,
      },
    });
    lastZipBytes = zipBundle.zipBytes;
    const devSlug = (lastDeviceProbe?.adapterSummary?.vendor || "gpu").replace(/[^a-zA-Z0-9]+/g, "_");
    lastZipName = "ControlLab_EPI25_26_" + devSlug + "_" + batteryKind + "_" + CODE_SHA + ".zip";

    renderSummaryTable(cleanResults.cases);
    window.__EPI25_26_SUITE_RESULT__ = {
      status: "PASS",
      cleanResults,
      zipBytesLength: lastZipBytes.byteLength,
      zipSha256: zipBundle.zipSha256,
    };
    btnZip.disabled = false;
    setStatus("Bateria " + batteryKind + " concluída com sucesso! ZIP pronto (" + (lastZipBytes.byteLength / 1024).toFixed(1) + " KiB).");
    log("==> CONCLUÍDO! SHA-256 do ZIP: " + zipBundle.zipSha256);
  } catch (err) {
    window.__EPI25_26_SUITE_RESULT__ = { status: "ERROR", error: String(err && err.stack || err) };
    setStatus("Erro durante a execução: " + String(err));
    log("ERRO: " + String(err && err.stack || err));
  } finally {
    try { device.destroy(); } catch {}
    btnRun.disabled = false;
  }
}

btnRun.addEventListener("click", () => { void runBattery(); });
btnZip.addEventListener("click", () => {
  if (!lastZipBytes) return;
  const blob = new Blob([lastZipBytes], { type: "application/zip" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = lastZipName;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

window.__EPI25_26_RUN_FAST__ = async () => {
  modeSelect.value = "fast";
  await runBattery();
  return window.__EPI25_26_SUITE_RESULT__;
};

await initProbe();
</script>
</body>
</html>
`;

const outPath = path.join(dir, "ControlLab_EPI25_26_Hardware_Suite.html");
fs.writeFileSync(outPath, html, "utf8");
console.log(
  JSON.stringify(
    {
      status: "GENERATED",
      schema: "ControlLab-suite/7",
      output: path.relative(repoRoot, outPath),
      bytes: Buffer.byteLength(html, "utf8"),
      codeSha: gitSha,
      bundleHash,
    },
    null,
    2,
  ),
);
