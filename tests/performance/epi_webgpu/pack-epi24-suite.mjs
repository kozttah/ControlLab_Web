#!/usr/bin/env node
/**
 * Empacotador autocontido para a suíte física WP-EPI-24 (`ControlLab-suite/6`).
 *
 * Gera `ControlLab_EPI24_Hardware_Suite.html` pronto para abrir diretamente no navegador
 * (ARM Valhall, Qualcomm Adreno 7xx, Intel Gen 9) sem servidor ou compilação prévia.
 *
 * Contempla:
 *  - Bateria Rápida vs Bateria Completa (evita repetir ensaios longos quando desnecessário);
 *  - Regressão do operador Bellman-envelope (EPI-16);
 *  - Especialistas, seleção com memória e confirmação por simulação (`switch_screen`);
 *  - Dinâmica definida por AST -> WGSL verificada na GPU;
 *  - Treinamento completo de problemas personalizados (`workbench_thermal_6x2` e sistema assimétrico fora da origem);
 *  - Persistência, reabertura e replay exato de contêiner `.ctrlab` v1.0.0;
 *  - Exportação científica portátil (`epi-mono-scientific-export/1`) + empacotamento único em ZIP (STORE).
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

function removeDecl(src, regex) {
  return src.replace(regex, "");
}

const astSrc = stripImportsExports(fs.readFileSync(path.join(dir, "ast_wgsl_compiler.mjs"), "utf8"));
const userContractSrc = stripImportsExports(fs.readFileSync(path.join(dir, "user_problem_contract.mjs"), "utf8"));
const meshfreeSrc = stripImportsExports(fs.readFileSync(path.join(dir, "meshfree.mjs"), "utf8"));
const strictSrc = stripImportsExports(fs.readFileSync(path.join(dir, "strict_rollout.mjs"), "utf8"));
const archiveSrc = stripImportsExports(fs.readFileSync(path.join(dir, "mono_archive.mjs"), "utf8"));
const selectorSrc = stripImportsExports(fs.readFileSync(path.join(dir, "closed_loop_selector.mjs"), "utf8"));
const criticSrc = stripImportsExports(fs.readFileSync(path.join(dir, "critic_selector.mjs"), "utf8"));
const ctrlabSrc = stripImportsExports(fs.readFileSync(path.join(dir, "ctrlab_archive_io.mjs"), "utf8"));
const previewSrc = stripImportsExports(fs.readFileSync(path.join(dir, "workbench_preview_session.mjs"), "utf8"));
const sciSrc = stripImportsExports(fs.readFileSync(path.join(dir, "scientific_interchange.mjs"), "utf8"));

// Deduplicar helpers compartilhados no escopo global mesclado
const dedupeF32 = (s) => removeDecl(s, /^const f32 = Math\.fround;\s*$/gm);
const dedupeEvalActor = (s) =>
  removeDecl(s, /^function evalActor\(archive, actorIdx, x, precision\) \{[\s\S]*?\n\}\s*$/gm);

const cleanAst = astSrc;
const cleanUserContract = dedupeF32(userContractSrc);
const cleanMeshfree = dedupeF32(meshfreeSrc);
const cleanStrict = removeDecl(
  removeDecl(dedupeF32(strictSrc), /^function rhsMF64\([\s\S]*?\n\}\s*$/gm),
  /^function costRateMF64\([\s\S]*?\n\}\s*$/gm
);
const cleanArchive = dedupeF32(archiveSrc);
const cleanSelector = dedupeEvalActor(dedupeF32(selectorSrc));
const cleanCritic = dedupeEvalActor(dedupeF32(criticSrc));
const cleanCtrlab = ctrlabSrc;
const cleanPreview = previewSrc;
const cleanSci = sciSrc;

const combinedEngine = [
  "const f32 = Math.fround;",
  cleanAst,
  cleanMeshfree,
  cleanUserContract,
  cleanStrict,
  cleanArchive,
  "function evalActor(archive, actorIdx, x, precision) {",
  "  const theta = getArchiveActorTheta(archive, actorIdx);",
  "  return evalPolicyForSpec(archive.spec, x, theta, archive.basis, precision);",
  "}",
  cleanSelector,
  cleanCritic,
  cleanCtrlab,
  cleanPreview,
  cleanSci,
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
  <title>ControlLab Web · Suíte Física EPI-24 (ControlLab-suite/6)</title>
  <style>
    body { font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; margin: 16px; background: #0f172a; color: #e2e8f0; }
    h1 { font-size: 1.25rem; margin-bottom: 4px; }
    .sub { color: #94a3b8; font-size: 0.88rem; margin-bottom: 14px; line-height: 1.4; }
    .bar { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; margin-bottom: 14px; }
    button { background: #2563eb; color: #fff; border: 0; padding: 10px 15px; border-radius: 8px; font-weight: 600; cursor: pointer; font-size: 0.9rem; }
    button.full { background: #0d9488; }
    button.sec { background: #334155; }
    button.zip { background: #7c3aed; }
    button:disabled { opacity: 0.45; cursor: not-allowed; }
    .card { background: #1e293b; border-radius: 10px; padding: 12px 14px; margin-bottom: 12px; }
    pre { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.78rem; overflow: auto; max-height: 460px; white-space: pre-wrap; margin: 0; }
    .ok { color: #4ade80; font-weight: 700; }
    .warn { color: #facc15; font-weight: 700; }
    .err { color: #f87171; font-weight: 700; }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px; margin-bottom: 12px; }
    .stat { background: #1e293b; border-radius: 8px; padding: 10px 12px; font-size: 0.84rem; }
    .stat b { display: block; font-size: 0.76rem; color: #94a3b8; text-transform: uppercase; margin-bottom: 3px; }
  </style>
</head>
<body>
  <h1>ControlLab Web · EPI WebGPU WP-EPI-24 (ControlLab-suite/6)</h1>
  <div class="sub">
    Ref <code>${refSha}</code> · operador <code>bellman_envelope</code> · contrato <code>epi-user-problem/1.0</code> ·
    intercâmbio <code>epi-mono-scientific-export/1</code> · <code>production_enabled=false</code><br/>
    <b>Bateria Rápida</b>: regressão EPI-16 (6D ELM), AST→WGSL, treino completo personalizado (térmico 6D + assimétrico 4D fora da origem), .ctrlab v1.0.0 e exportações científicas.<br/>
    <b>Bateria Completa</b>: inclui também os 5 arquivos congelados de referência (6D ELM/TS, 12D, 20D, 6D sem amortecimento).
  </div>
  <div class="bar">
    <button id="btnFast">Executar Bateria Rápida</button>
    <button id="btnFull" class="full">Executar Bateria Completa</button>
    <button id="btnZip" class="zip" disabled>Baixar Pacote ZIP (Resultados + Exportações)</button>
    <button id="btnJson" class="sec" disabled>Baixar Somente JSON</button>
    <span id="status">Pronto.</span>
  </div>
  <div class="grid">
    <div class="stat"><b>Adaptador WebGPU</b><span id="gpuInfo">Aguardando execução</span></div>
    <div class="stat"><b>Modo / Progresso</b><span id="progressInfo">—</span></div>
    <div class="stat"><b>Exportações Científicas</b><span id="exportCount">0 geradas</span></div>
  </div>
  <div class="card"><pre id="log">Selecione "Executar Bateria Rápida" ou "Executar Bateria Completa" para iniciar neste dispositivo.</pre></div>
  <script type="module">
${combinedEngine}

const SUITE_VERSION = "ControlLab-suite/6";
const REFERENCE_SHA = "${refSha}";
const SCRIPT_HASH = "${scriptHash}";

const btnFast = document.getElementById("btnFast");
const btnFull = document.getElementById("btnFull");
const btnZip = document.getElementById("btnZip");
const btnJson = document.getElementById("btnJson");
const statusEl = document.getElementById("status");
const gpuInfoEl = document.getElementById("gpuInfo");
const progressInfoEl = document.getElementById("progressInfo");
const exportCountEl = document.getElementById("exportCount");
const logEl = document.getElementById("log");

let lastPayload = null;
let lastZipBytes = null;
let lastBatteryMode = "fast";

function appendLog(line) {
  logEl.textContent += "\\n" + line;
  logEl.scrollTop = logEl.scrollHeight;
}

function makeAsymmetricOffOrigin4x2() {
  return createUserProblemSpec({
    name: "asymmetric_off_origin_4x2",
    states: [
      { name: "x1", lower: 2, upper: 10, unit: "m" },
      { name: "x2", lower: -4, upper: 8, unit: "m/s" },
      { name: "x3", lower: 1, upper: 7, unit: "m" },
      { name: "x4", lower: -3, upper: 5, unit: "m/s" },
    ],
    actions: [
      { name: "u1", lower: -2, upper: 6, unit: "N" },
      { name: "u2", lower: 0, upper: 8, unit: "N" },
    ],
    dynamics: [
      "-0.6*(x1 - 6) + 0.5*(x2 - 2) + 0.1*sin(x3 - 4)",
      "-0.7*(x2 - 2) + 0.4*(u1 - 2)",
      "-0.5*(x3 - 4) + 0.5*(x4 - 1) + 0.1*sin(x1 - 6)",
      "-0.6*(x4 - 1) + 0.4*(u2 - 4)",
    ],
    target: { lower: [5.2, 1.2, 3.2, 0.2], upper: [6.8, 2.8, 4.8, 1.8] },
    cost: {
      constant: 0.3,
      q: [
        [0.25, 0, 0, 0],
        [0, 0.25, 0, 0],
        [0, 0, 0.25, 0],
        [0, 0, 0, 0.25],
      ],
      r: [
        [0.15, 0],
        [0, 0.15],
      ],
      state_reference: [6, 2, 4, 1],
      action_reference: [2, 4],
    },
    dt: 0.15,
    horizonSteps: 60,
    substeps: 4,
    nominal_action: [2, 4],
    initial_states: [
      [8.6, 5.2, 5.8, 3.4],
      [3.1, -1.8, 2.1, -1.5],
      [8.4, -1.2, 2.2, 3.2],
      [3.5, 4.8, 5.6, -1.2],
    ],
  });
}

async function runSuite(batteryMode) {
  lastBatteryMode = batteryMode;
  btnFast.disabled = true;
  btnFull.disabled = true;
  btnZip.disabled = true;
  btnJson.disabled = true;
  lastPayload = null;
  lastZipBytes = null;
  logEl.textContent = "Iniciando " + SUITE_VERSION + " (" + batteryMode + ")...";
  statusEl.textContent = "Executando...";
  progressInfoEl.textContent = batteryMode + " · sondando WebGPU";
  exportCountEl.textContent = "0 geradas";

  const tAll0 = performance.now();
  const errors = [];
  const sciExports = {};
  const ctrlabFiles = {};

  const probe = await probeEpiPreviewCapability({ requirePhysicalGpu: false });
  if (!probe.available) {
    statusEl.innerHTML = '<span class="err">WebGPU indisponível: ' + probe.reason + '</span>';
    gpuInfoEl.textContent = probe.reason;
    document.body.dataset.status = "fail";
    btnFast.disabled = false;
    btnFull.disabled = false;
    return;
  }

  const adapterLabel = [
    probe.adapterSummary?.vendor,
    probe.adapterSummary?.architecture,
    probe.adapterSummary?.device || probe.adapterSummary?.description,
  ].filter(Boolean).join(" / ") || "Adaptador sem metadados";
  const isUnidentified = Boolean(probe.isUnidentifiedAdapter);
  const adapterBadge = probe.isSoftwareAdapter
    ? " [SOFTWARE/EMULADO]"
    : isUnidentified
      ? " [ADAPTADOR NÃO IDENTIFICADO]"
      : " [GPU]";
  gpuInfoEl.textContent = adapterLabel + adapterBadge;
  if (probe.isSoftwareAdapter) {
    appendLog("⚠ Adaptador de software/emulado detectado — NÃO registrar como medição de GPU física.");
  } else if (isUnidentified) {
    appendLog("⚠ Adaptador sem metadados (não identificado) — NÃO classificar como GPU física verificada.");
  }

  const hardwareEnvironment = probe.isSoftwareAdapter
    ? "software_emulated_webgpu_not_physical"
    : isUnidentified
      ? "unidentified_webgpu_adapter_not_verified_physical"
      : "physical_browser_webgpu:" + adapterLabel;
  const suiteCampaignKind = probe.isSoftwareAdapter
    ? "software_validation_suite6"
    : isUnidentified
      ? "unidentified_adapter_suite6"
      : "physical_hardware_suite6";

  const seed = 12345;
  const selectionSeed = 318731;
  const testSeed = 917333;
  const results = {};

  // 1. Verificação isolada do compilador AST -> WGSL na GPU
  try {
    progressInfoEl.textContent = "AST -> WGSL na GPU";
    appendLog("▶ [1] Verificando compilação AST -> WGSL na GPU (térmico 6 zonas)...");
    const devProbe = await probe._adapter.requestDevice();
    try {
      const thermalSpec = createWorkbenchThermalProblem();
      const astCheck = await verifyCompiledSystemOnGPU(devProbe, {
        stateNames: thermalSpec.states.map((s) => s.name),
        actionNames: thermalSpec.actions.map((a) => a.name),
        dynamics: thermalSpec.dynamics,
        costExpr: thermalSpec.costExpr,
      }, { sampleCount: 32, seed: 4242 });
      results.astGpuParity = astCheck;
      if (astCheck.nonFiniteCount > 0 || astCheck.maxRhsDiff > 1e-5 || astCheck.maxCostDiff > 1e-5 || astCheck.leakedBuffers !== 0) {
        errors.push({ stage: "astGpuParity", message: "Divergência AST->WGSL ou vazamento de buffer" });
      }
      appendLog(
        "  ✓ AST->WGSL ok | nodes=" + astCheck.totalAstNodes +
        " | maxRhsDiff=" + astCheck.maxRhsDiff.toExponential(2) +
        " | maxCostDiff=" + astCheck.maxCostDiff.toExponential(2) +
        " | leaked=" + astCheck.leakedBuffers
      );
    } finally {
      devProbe.destroy();
    }
  } catch (e) {
    errors.push({ stage: "astGpuParity", message: e.message || String(e) });
    appendLog("  ✗ astGpuParity: " + (e.message || String(e)));
  }

  // Lista de sessões de treinamento/persistência/exportação
  const tasks = [
    {
      id: "coupled_6x2_elm",
      label: "Regressão EPI-16 + Especialistas (coupled_6x2 ELM)",
      kind: "builtin",
      params: {
        problem: "coupled_6x2",
        basisType: "elm",
        hiddenUnits: 24,
        collocationPoints: batteryMode === "full" ? 384 : 256,
        validationPoints: batteryMode === "full" ? 96 : 64,
        policies: 16,
        generations: batteryMode === "full" ? 8 : 6,
        selectionPoints: batteryMode === "full" ? 128 : 96,
        testPoints: batteryMode === "full" ? 64 : 48,
        seed,
      },
    },
    {
      id: "workbench_thermal_6x2_elm",
      label: "Treino AST Personalizado — Térmico 6 zonas da Bancada",
      kind: "user_ast",
      params: {
        userProblem: createWorkbenchThermalProblem(),
        basisType: "elm",
        hiddenUnits: 24,
        collocationPoints: 256,
        validationPoints: 64,
        policies: 14,
        generations: batteryMode === "full" ? 8 : 6,
        selectionPoints: 96,
        testPoints: 48,
        seed: 24680,
      },
    },
    {
      id: "asymmetric_off_origin_4x2_elm",
      label: "Treino AST Personalizado — Assimétrico Fora da Origem 4x2",
      kind: "user_ast",
      params: {
        userProblem: makeAsymmetricOffOrigin4x2(),
        basisType: "elm",
        hiddenUnits: 20,
        collocationPoints: 256,
        validationPoints: 64,
        policies: 14,
        generations: batteryMode === "full" ? 8 : 6,
        selectionPoints: 96,
        testPoints: 48,
        seed: 35791,
      },
    },
  ];

  if (batteryMode === "full") {
    tasks.push(
      {
        id: "coupled_6x2_ts",
        label: "Exportação Congelada — coupled_6x2 TS-RBF",
        kind: "builtin",
        params: { problem: "coupled_6x2", basisType: "ts", hiddenUnits: 24, collocationPoints: 384, validationPoints: 96, policies: 16, generations: 8, selectionPoints: 128, testPoints: 64, seed },
      },
      {
        id: "coupled_12x4_elm",
        label: "Exportação Congelada — coupled_12x4 ELM",
        kind: "builtin",
        params: { problem: "coupled_12x4", basisType: "elm", hiddenUnits: 24, collocationPoints: 384, validationPoints: 96, policies: 16, generations: 8, selectionPoints: 128, testPoints: 64, seed },
      },
      {
        id: "coupled_20x4_elm",
        label: "Exportação Congelada — coupled_20x4 ELM",
        kind: "builtin",
        params: { problem: "coupled_20x4", basisType: "elm", hiddenUnits: 24, collocationPoints: 384, validationPoints: 96, policies: 16, generations: 8, selectionPoints: 128, testPoints: 64, seed },
      },
      {
        id: "undamped_6x3_elm",
        label: "Exportação Congelada — undamped_6x3 ELM",
        kind: "builtin",
        params: { problem: "undamped_6x3", basisType: "elm", hiddenUnits: 24, collocationPoints: 384, validationPoints: 96, policies: 16, generations: 8, selectionPoints: 128, testPoints: 64, seed },
      }
    );
  }

  let doneCount = 0;
  for (const task of tasks) {
    doneCount++;
    progressInfoEl.textContent = batteryMode + " · " + doneCount + "/" + tasks.length + " (" + task.id + ")";
    appendLog("▶ [" + doneCount + "/" + tasks.length + "] " + task.label + "...");
    try {
      const sess = await runEpiPreviewSession({
        ...task.params,
        selectionSeed,
        testSeed,
        returnArtifacts: true,
      });

      if (sess.status !== "completed") {
        throw new Error("Sessão não concluída: " + sess.status + " (" + sess.reason + ")");
      }
      if (task.kind === "user_ast" && sess.dynamicSource !== "user_ast_wgsl") {
        throw new Error("Treino personalizado não usou user_ast_wgsl");
      }
      if (
        sess.maxRoundtripDiff !== 0 ||
        sess.inequalities.memoryLeChampViolations > 0 ||
        sess.inequalities.switchLeFixedViolations > 0 ||
        sess.screenViolations.switch_screen > 0
      ) {
        errors.push({ stage: task.id, message: "Violação de round-trip ou desigualdade" });
      }

      const sciObj = buildScientificExport({
        archive: sess.artifacts.archive,
        criticsW: sess.artifacts.criticsW,
        criticFitDiagnostics: sess.criticFitDiagnostics,
        referenceStates: sess.artifacts.testStates,
        referenceCount: 8,
        provenance: {
          campaignKind: suiteCampaignKind,
          reproducesHistoricalPhysicalBitForBit: false,
          referenceSha: REFERENCE_SHA,
          kernelVersion: sess.kernelVersion,
          dynamicSource: sess.dynamicSource,
          userWgslCommonHash: sess.userWgslCommonHash,
          seeds: { trainSeed: task.params.seed, selectionSeed, testSeed },
          trainingConfig: {
            problem: sess.problemName,
            basisType: task.params.basisType,
            hiddenUnits: task.params.hiddenUnits,
            collocationPoints: task.params.collocationPoints,
            policies: task.params.policies,
            generations: task.params.generations,
            operator: "bellman_envelope",
          },
          hardwareEnvironment,
        },
      });
      const eq = verifyScientificExportEquivalence(JSON.parse(JSON.stringify(sciObj)));
      if (!eq.passed) {
        errors.push({ stage: task.id, message: "Falha na equivalência de reimportação científica" });
      }

      sciExports[task.id] = sciObj;
      ctrlabFiles[task.id] = sess.artifacts.ctrlabZipBytes;
      exportCountEl.textContent = Object.keys(sciExports).length + " geradas";

      results[task.id] = {
        problemName: sess.problemName,
        dynamicSource: sess.dynamicSource,
        userWgslCommonHash: sess.userWgslCommonHash,
        kernelVersion: sess.kernelVersion,
        trainMs: sess.trainMs,
        elapsedMs: sess.elapsedMs,
        acceptedGenerations: sess.acceptedGenerations,
        estimatedBytes: sess.estimatedBytes,
        actorCount: sess.actorCount,
        actorIds: sess.actorIds,
        ctrlabBytes: sess.ctrlabBytes,
        ctrlabSha256: sess.ctrlabSha256,
        maxRoundtripDiff: sess.maxRoundtripDiff,
        inequalities: sess.inequalities,
        screenViolations: sess.screenViolations,
        scientificExportEquivalence: eq,
        modes: sess.modes,
      };

      appendLog(
        "  ✓ " + task.id +
        " | src=" + sess.dynamicSource +
        " | train=" + sess.trainMs.toFixed(0) + "ms" +
        " | actors=" + sess.actorCount +
        " | C=" + (sess.modes.champ.meanPhysicalCost?.toFixed(4) ?? "null") +
        " | mem=" + (sess.modes.memory.meanPhysicalCost?.toFixed(4) ?? "null") +
        " | scr=" + (sess.modes.switch_screen.meanPhysicalCost?.toFixed(4) ?? "null") +
        " | .ctrlab_diff=" + sess.maxRoundtripDiff +
        " | sci_eq=" + eq.passed
      );
    } catch (e) {
      errors.push({ stage: task.id, message: e.message || String(e) });
      appendLog("  ✗ " + task.id + ": " + (e.message || String(e)));
    }
  }

  const totalMs = performance.now() - tAll0;
  lastPayload = {
    suiteVersion: SUITE_VERSION,
    batteryMode,
    campaignKind: suiteCampaignKind,
    schema: ARCHIVE_SCHEMA,
    scientificExportSchema: SCIENTIFIC_EXPORT_SCHEMA,
    kernelVersion: MESHFREE_KERNEL_VERSION,
    userAstKernelVersion: MESHFREE_USER_AST_KERNEL_VERSION,
    operatorVersion: "bellman_envelope",
    referenceSha: REFERENCE_SHA,
    scriptHash: SCRIPT_HASH,
    timestampUtc: new Date().toISOString(),
    userAgent: navigator.userAgent,
    adapterInfo: probe.adapterSummary,
    isSoftwareAdapter: probe.isSoftwareAdapter,
    isUnidentifiedAdapter: isUnidentified,
    fallbackAdapter: probe.fallbackAdapter,
    hardwareEnvironment,
    seed,
    config: { selectionSeed, testSeed, substeps: 4, staySteps: 6, production_enabled: false },
    totalMs,
    status: errors.length === 0 ? "complete" : "error",
    errors,
    exportedScientificFiles: Object.keys(sciExports).map((k) => "exports/" + k + ".json"),
    exportedCtrlabFiles: Object.keys(ctrlabFiles).map((k) => "ctrlab/" + k + ".ctrlab"),
    cases: results,
  };

  // Montar pacote ZIP único (device_results.json + exports/*.json + ctrlab/*.ctrlab)
  const enc = new TextEncoder();
  const zipEntries = {
    "device_results.json": enc.encode(JSON.stringify(lastPayload, null, 2) + "\\n"),
  };
  for (const [k, obj] of Object.entries(sciExports)) {
    zipEntries["exports/" + k + ".json"] = enc.encode(JSON.stringify(obj, null, 2) + "\\n");
  }
  for (const [k, bytes] of Object.entries(ctrlabFiles)) {
    zipEntries["ctrlab/" + k + ".ctrlab"] = bytes;
  }
  lastZipBytes = buildZipStore(zipEntries);

  window.__EPI24_SUITE6_RESULT__ = lastPayload;
  window.__EPI24_SUITE6_ZIP__ = lastZipBytes;
  document.body.dataset.status = errors.length === 0 ? "pass" : "fail";
  progressInfoEl.textContent = batteryMode + " · concluído";
  statusEl.innerHTML = errors.length === 0
    ? '<span class="ok">Concluído (' + (totalMs / 1000).toFixed(2) + ' s · 0 erros · ZIP ' + (lastZipBytes.length / 1024).toFixed(1) + ' KB)</span>'
    : '<span class="err">Concluído com ' + errors.length + ' erro(s)</span>';

  btnZip.disabled = false;
  btnJson.disabled = false;
  btnFast.disabled = false;
  btnFull.disabled = false;
}

// Gancho determinístico somente-leitura para auditoria de paridade de PRNG (B-1)
window.__EPI24_SUITE6_PRNG_CHECK__ = () => {
  const th = createWorkbenchThermalProblem();
  const s = sampleUserStates(th, 8, 24680, 0.85);
  const initT = buildUserInitialTheta(th, 1 + th.d + 8, 6, 24680, 1.0);
  return {
    physicalF64: Array.from(s.physicalF64),
    normalizedF32: Array.from(s.normalizedF32),
    initTheta: Array.from(initT),
  };
};

btnFast.addEventListener("click", () => runSuite("fast"));
btnFull.addEventListener("click", () => runSuite("full"));

btnZip.addEventListener("click", () => {
  if (!lastZipBytes) return;
  const blob = new Blob([lastZipBytes], { type: "application/zip" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "ControlLab-EPI24-suite6-" + lastBatteryMode + "-" + Date.now() + ".zip";
  a.click();
});

btnJson.addEventListener("click", () => {
  if (!lastPayload) return;
  const blob = new Blob([JSON.stringify(lastPayload, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "ControlLab-EPI24-suite6-" + lastBatteryMode + "-" + Date.now() + ".json";
  a.click();
});

const urlMode = new URLSearchParams(location.search).get("autorun");
if (urlMode === "fast" || urlMode === "full") {
  runSuite(urlMode);
}
  </script>
</body>
</html>
`;

const outPath = path.join(dir, "ControlLab_EPI24_Hardware_Suite.html");
fs.writeFileSync(outPath, html, "utf8");
const htmlSha256 = crypto.createHash("sha256").update(html).digest("hex");
console.log(JSON.stringify({ outPath, bytes: html.length, referenceSha: refSha, scriptHash, htmlSha256 }, null, 2));
