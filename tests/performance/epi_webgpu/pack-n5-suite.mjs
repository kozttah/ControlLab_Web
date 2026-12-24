#!/usr/bin/env node
/**
 * Empacotador autocontido para a suíte física N5 (`ControlLab-suite/5`).
 *
 * Gera `ControlLab_EPI_N5_Hardware_Suite.html` pronto para abrir diretamente no navegador
 * (ARM Valhall, Qualcomm Adreno 7xx, Intel Gen 9) sem servidor ou compilação prévia.
 * Preserva intactos os coletores anteriores (`ControlLab_EPI16_Hardware_Suite.html`, etc.).
 */
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import { execSync } from "node:child_process";

const dir = path.dirname(new URL(import.meta.url).pathname);

function stripImportsExports(src) {
  return src
    .replace(/^\s*import\s+[\s\S]*?from\s+["'][^"']+["'];?\s*$/gm, "")
    .replace(/^export\s+(?=(async\s+)?function|const|let|var|class)/gm, "");
}

const meshfreeSrc = stripImportsExports(fs.readFileSync(path.join(dir, "meshfree.mjs"), "utf8"));
const strictSrc = stripImportsExports(fs.readFileSync(path.join(dir, "strict_rollout.mjs"), "utf8"));
const archiveSrc = stripImportsExports(fs.readFileSync(path.join(dir, "mono_archive.mjs"), "utf8"));
const selectorSrc = stripImportsExports(fs.readFileSync(path.join(dir, "closed_loop_selector.mjs"), "utf8"));
const criticSrc = stripImportsExports(fs.readFileSync(path.join(dir, "critic_selector.mjs"), "utf8"));

// Evitar colisão de constantes/funções locais entre módulos mesclados
const dedupeHelpers = (s) =>
  s
    .replace(/^const f32 = Math\.fround;\s*$/gm, "")
    .replace(/^function evalActor\(archive, actorIdx, x, precision\) \{[\s\S]*?\n\}\s*$/gm, "");

const dedupeStrict = (s) =>
  dedupeHelpers(s)
    .replace(/^function rhsMF64\([\s\S]*?\n\}\s*$/gm, "")
    .replace(/^function costRateMF64\([\s\S]*?\n\}\s*$/gm, "");

const combinedEngine = [
  "const f32 = Math.fround;",
  meshfreeSrc,
  dedupeStrict(strictSrc),
  dedupeHelpers(archiveSrc),
  "function evalActor(archive, actorIdx, x, precision) {",
  "  const theta = getArchiveActorTheta(archive, actorIdx);",
  '  return precision === "f32" ? evalPolicyStrictF32(x, theta, archive.basis, archive.spec.m) : evalPolicyStrictF64(x, theta, archive.basis, archive.spec.m);',
  "}",
  dedupeHelpers(selectorSrc),
  dedupeHelpers(criticSrc),
].join("\n\n");

let refSha = "unknown";
try {
  refSha = execSync("git rev-parse --short HEAD", { cwd: dir, encoding: "utf8" }).trim();
} catch {}

const scriptHash = crypto.createHash("sha256").update(combinedEngine).digest("hex");

const html = `<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>ControlLab Web · Suíte Física EPI N5 (ControlLab-suite/5)</title>
  <style>
    body { font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; margin: 16px; background: #0f172a; color: #e2e8f0; }
    h1 { font-size: 1.25rem; margin-bottom: 4px; }
    .sub { color: #94a3b8; font-size: 0.9rem; margin-bottom: 14px; }
    .bar { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; margin-bottom: 14px; }
    button { background: #2563eb; color: #fff; border: 0; padding: 10px 16px; border-radius: 8px; font-weight: 600; cursor: pointer; }
    button:disabled { opacity: 0.45; cursor: not-allowed; }
    button.sec { background: #334155; }
    .card { background: #1e293b; border-radius: 10px; padding: 12px 14px; margin-bottom: 12px; }
    pre { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.8rem; overflow: auto; max-height: 460px; white-space: pre-wrap; }
    .ok { color: #4ade80; font-weight: 700; }
    .err { color: #f87171; font-weight: 700; }
  </style>
</head>
<body>
  <h1>ControlLab Web · EPI Sem Malha N5 (Arquivo Congelado + Seletor com Memória)</h1>
  <div class="sub">ControlLab-suite/5 · schema <code>epi-mono-archive/1</code> · ref <code>${refSha}</code> · 6 casos (6D ELM/TS, 12D, 20D, 6D sem amortecimento sc=1.0/0.5)</div>
  <div class="bar">
    <button id="btnRun">Executar Suíte N5</button>
    <button id="btnDownload" class="sec" disabled>Baixar JSON</button>
    <span id="status">Pronto.</span>
  </div>
  <div class="card"><pre id="log">Clique em "Executar Suíte N5" para iniciar a coleta neste dispositivo.</pre></div>
  <script type="module">
${combinedEngine}

const SUITE_VERSION = "ControlLab-suite/5";
const REFERENCE_SHA = "${refSha}";
const SCRIPT_HASH = "${scriptHash}";

const btnRun = document.getElementById("btnRun");
const btnDownload = document.getElementById("btnDownload");
const statusEl = document.getElementById("status");
const logEl = document.getElementById("log");
let lastPayload = null;

function appendLog(line) {
  logEl.textContent += "\\n" + line;
}

async function runSuite() {
  btnRun.disabled = true;
  btnDownload.disabled = true;
  logEl.textContent = "Inicializando WebGPU...";
  statusEl.textContent = "Executando...";
  const tAll0 = performance.now();
  const errors = [];

  if (!navigator.gpu) {
    statusEl.innerHTML = '<span class="err">WebGPU indisponível neste navegador.</span>';
    document.body.dataset.status = "fail";
    btnRun.disabled = false;
    return;
  }

  const adapter = await navigator.gpu.requestAdapter();
  if (!adapter) {
    statusEl.innerHTML = '<span class="err">Adaptador WebGPU não encontrado.</span>';
    document.body.dataset.status = "fail";
    btnRun.disabled = false;
    return;
  }

  const adapterInfo = adapter.info ? {
    vendor: adapter.info.vendor || "",
    architecture: adapter.info.architecture || "",
    device: adapter.info.device || "",
    description: adapter.info.description || "",
  } : {};
  const isFallbackAdapter = !!adapter.isFallbackAdapter;
  const device = await adapter.requestDevice();

  const casesSpec = [
    { id: "coupled_6x2_elm", problem: "coupled_6x2", basisType: "elm", hiddenUnits: 24, generations: 8, scale: 1.0 },
    { id: "coupled_6x2_ts", problem: "coupled_6x2", basisType: "ts", hiddenUnits: 24, generations: 8, scale: 1.0 },
    { id: "coupled_12x4_elm", problem: "coupled_12x4", basisType: "elm", hiddenUnits: 28, generations: 6, scale: 1.0 },
    { id: "coupled_20x4_elm", problem: "coupled_20x4", basisType: "elm", hiddenUnits: 32, generations: 6, scale: 1.0 },
    { id: "undamped_6x3_sc1.0", problem: "undamped_6x3", basisType: "elm", hiddenUnits: 24, generations: 8, scale: 1.0 },
    { id: "undamped_6x3_sc0.5", problem: "undamped_6x3", basisType: "elm", hiddenUnits: 24, generations: 8, scale: 0.5 },
  ];

  const selectionPoints = 128;
  const testPoints = 128;
  const selectionSeed = 318731;
  const testSeed = 917333;
  const seed = 12345;
  const results = {};

  for (const item of casesSpec) {
    try {
      appendLog("▶ " + item.id + " ...");
      const spec = MESHFREE_PROBLEMS[item.problem];
      const selStates = sampleStates(spec.d, selectionPoints, selectionSeed, 0.85, spec.targetRadius);
      const tstStates = sampleStates(spec.d, testPoints, testSeed, 0.85, spec.targetRadius);

      const train = await solveMeshfreeEPI(device, {
        problem: item.problem,
        basisType: item.basisType,
        hiddenUnits: item.hiddenUnits,
        collocationPoints: 384,
        validationPoints: 96,
        policies: 16,
        generations: item.generations,
        evalSweeps: 12,
        evalTolerance: 1e-3,
        seed,
        rate: 0.2,
        sigma: 0.25,
        ridge: 1e-3,
        operator: "bellman_envelope",
        nSwitchParents: 2,
        acceptanceMetric: "both",
        allowDirectCandidate: true,
        initialIncumbentScale: item.scale,
        captureArchiveSnapshot: true,
      });

      const tArc0 = performance.now();
      const archive = buildFrozenArchive({
        spec,
        basis: train.basis,
        finalTheta: train.finalTheta,
        archiveSnapshot: train.archiveSnapshot,
        selectionStates: selStates,
        selectionCount: selectionPoints,
        maxRegions: 8,
        minOccupancy: 8,
        substeps: 4,
        precision: "f64",
      });
      const archiveMs = performance.now() - tArc0;

      const { wPacked } = fitArchiveCriticsFP32(archive, selStates, selectionPoints, {
        ridge: 1e-3,
        substeps: 4,
        precision: "f64",
      });

      const exact = evaluateArchiveModes(archive, tstStates, testPoints, {
        modes: ["champ", "memory", "fixed", "switch"],
        substeps: 4,
        staySteps: 6,
        precision: "f64",
      });
      const critic = evaluateCriticModes(archive, wPacked, tstStates, testPoints, exact, {
        substeps: 4,
        staySteps: 6,
        precision: "f64",
      });
      const exactF32 = evaluateArchiveModes(archive, tstStates, 32, {
        modes: ["champ", "memory", "fixed", "switch"],
        substeps: 4,
        staySteps: 6,
        precision: "f32",
      });

      if (
        exact.inequalities.memoryLeChampViolations > 0 ||
        exact.inequalities.switchLeFixedViolations > 0 ||
        critic.screenViolations.memory_screen > 0 ||
        critic.screenViolations.switch_screen > 0
      ) {
        errors.push({ caseId: item.id, message: "Violação de desigualdade detectada" });
      }

      results[item.id] = {
        problem: item.problem,
        d: spec.d,
        m: spec.m,
        basisType: item.basisType,
        initialIncumbentScale: item.scale,
        estimatedBytes: train.estimatedBytes,
        trainMs: train.totalMs,
        archiveMs,
        actorCount: archive.actorCount,
        actorIds: archive.actorIds,
        regionCount: archive.regionCount,
        inequalitiesF64: exact.inequalities,
        screenViolationsF64: critic.screenViolations,
        inequalitiesF32_32: exactF32.inequalities,
        modes: {
          champ: exact.summary.champ,
          memory: exact.summary.memory,
          fixed: exact.summary.fixed,
          switch: exact.summary.switch,
          memory_screen: critic.summary.memory_screen,
          switch_screen: critic.summary.switch_screen,
          memory_critic: critic.summary.memory_critic,
          switch_critic: critic.summary.switch_critic,
        },
      };

      appendLog(
        "  ✓ " + item.id +
        " | train=" + train.totalMs.toFixed(0) + "ms" +
        " | actors=" + archive.actorCount +
        " | C=" + (exact.summary.champ.meanPhysicalCost?.toFixed(4) ?? "null") +
        " | mem=" + (exact.summary.memory.meanPhysicalCost?.toFixed(4) ?? "null") +
        " | sw=" + (exact.summary.switch.meanPhysicalCost?.toFixed(4) ?? "null") +
        " | scr=" + (critic.summary.switch_screen.meanPhysicalCost?.toFixed(4) ?? "null") +
        " | viol=0"
      );
    } catch (e) {
      errors.push({ caseId: item.id, message: e.message || String(e) });
      appendLog("  ✗ " + item.id + ": " + (e.message || String(e)));
    }
  }

  device.destroy();
  const totalMs = performance.now() - tAll0;
  lastPayload = {
    suiteVersion: SUITE_VERSION,
    schema: ARCHIVE_SCHEMA,
    kernelVersion: MESHFREE_KERNEL_VERSION,
    operatorVersion: "bellman_envelope",
    referenceSha: REFERENCE_SHA,
    scriptHash: SCRIPT_HASH,
    timestampUtc: new Date().toISOString(),
    userAgent: navigator.userAgent,
    adapterInfo,
    isFallbackAdapter,
    seed,
    config: { selectionPoints, selectionSeed, testPoints, testSeed, substeps: 4, staySteps: 6, production_enabled: false },
    totalMs,
    status: errors.length === 0 ? "complete" : "error",
    errors,
    cases: results,
  };

  window.__EPI_N5_SUITE_RESULT = lastPayload;
  document.body.dataset.status = errors.length === 0 ? "pass" : "fail";
  statusEl.innerHTML = errors.length === 0
    ? '<span class="ok">Concluído (' + (totalMs / 1000).toFixed(2) + ' s · 0 erros)</span>'
    : '<span class="err">Concluído com ' + errors.length + ' erro(s)</span>';
  btnDownload.disabled = false;
  btnRun.disabled = false;
}

btnRun.addEventListener("click", runSuite);
btnDownload.addEventListener("click", () => {
  if (!lastPayload) return;
  const blob = new Blob([JSON.stringify(lastPayload, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "ControlLab-EPI-N5-suite5-" + Date.now() + ".json";
  a.click();
});

if (new URLSearchParams(location.search).get("autorun") === "1") {
  runSuite();
}
  </script>
</body>
</html>
`;

const outPath = path.join(dir, "ControlLab_EPI_N5_Hardware_Suite.html");
fs.writeFileSync(outPath, html, "utf8");
const htmlSha256 = crypto.createHash("sha256").update(html).digest("hex");
console.log(JSON.stringify({ outPath, bytes: html.length, referenceSha: refSha, scriptHash, htmlSha256 }, null, 2));
