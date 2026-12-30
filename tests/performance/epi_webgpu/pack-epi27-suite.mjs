#!/usr/bin/env node
/**
 * Empacotador autocontido da suíte física consolidada WP-EPI-27 (`ControlLab-suite/8`).
 *
 * Usa `esbuild` sobre a fonte única `web/worker/epi/index.mjs` (sem duplicação nem
 * colisão de escopos) e gera `ControlLab_EPI27_Hardware_Suite.html` pronto para abrir
 * diretamente em qualquer navegador WebGPU (desktop ou mobile) e exportar um único ZIP
 * verificável por `verify_epi27_python_oracle.py`.
 */
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import { execSync } from "node:child_process";
import { createRequire } from "node:module";

const dir = path.dirname(new URL(import.meta.url).pathname);
const repoRoot = path.resolve(dir, "../../..");
const require = createRequire(import.meta.url);
const esbuild = require(path.join(repoRoot, "web/node_modules/esbuild"));

let gitSha = "unknown";
try {
  gitSha = execSync("git rev-parse --short HEAD", { cwd: repoRoot }).toString().trim();
} catch {
  /* fallback */
}

// Bundle da fonte única web/worker/epi/index.mjs + MESHFREE_PROBLEMS como IIFE global window.EPI27
const entryCode = `
export * from "./web/worker/epi/index.mjs";
export { MESHFREE_PROBLEMS } from "./web/worker/epi/meshfree.mjs";
`;

const built = esbuild.buildSync({
  stdin: {
    contents: entryCode,
    resolveDir: repoRoot,
    loader: "js",
  },
  bundle: true,
  format: "iife",
  globalName: "EPI27",
  platform: "browser",
  target: ["es2022"],
  minify: false,
  write: false,
});

const engineBundle = built.outputFiles[0].text.replace(/<\/script>/gi, "<\\/script>");
const builtAt = new Date().toISOString();

const html = `<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>ControlLab Web — Suíte Física WP-EPI-27 (Bellman FPE &amp; MoE)</title>
<style>
  :root { color-scheme: dark; --bg:#0d1117; --card:#161b22; --bd:#30363d; --fg:#e6edf3; --muted:#8b949e; --acc:#58a6ff; --ok:#3fb950; --warn:#d29922; --err:#f85149; }
  body { margin:0; font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif; background:var(--bg); color:var(--fg); line-height:1.45; }
  main { max-width:1100px; margin:0 auto; padding:20px; }
  h1 { margin:0 0 6px; font-size:1.35rem; }
  .meta { color:var(--muted); font-size:0.86rem; margin-bottom:16px; }
  .card { background:var(--card); border:1px solid var(--bd); border-radius:10px; padding:14px 16px; margin-bottom:14px; }
  .row { display:flex; flex-wrap:wrap; gap:10px; align-items:center; }
  button, select { background:#21262d; color:var(--fg); border:1px solid var(--bd); border-radius:7px; padding:8px 12px; font-size:0.9rem; cursor:pointer; }
  button.primary { background:#1f6feb; border-color:#388bfd; font-weight:600; }
  button:disabled { opacity:0.5; cursor:not-allowed; }
  .badge { display:inline-block; padding:2px 8px; border-radius:999px; font-size:0.78rem; font-weight:600; border:1px solid var(--bd); }
  .badge.ok { color:var(--ok); border-color:var(--ok); }
  .badge.warn { color:var(--warn); border-color:var(--warn); }
  .badge.err { color:var(--err); border-color:var(--err); }
  table { width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }
  th, td { border-bottom:1px solid var(--bd); padding:6px 8px; text-align:right; }
  th:first-child, td:first-child { text-align:left; }
  pre { background:#090c10; border:1px solid var(--bd); border-radius:8px; padding:10px; max-height:260px; overflow:auto; font-size:0.78rem; }
</style>
</head>
<body>
<main>
  <h1>ControlLab Web — Suíte Física WP-EPI-27 (Bellman FPE &amp; MoE)</h1>
  <div class="meta">
    Schema: <code>ControlLab-suite/8</code> · SHA base: <code id="code-sha">${gitSha}</code> · Empacotado em <code>${builtAt}</code> ·
    Fonte única: <code>web/worker/epi/</code>
  </div>

  <section class="card">
    <div class="row" style="justify-content:space-between;">
      <div>
        <strong>Diagnóstico do Dispositivo:</strong>
        <span id="gpu-badge" class="badge warn">Sondando WebGPU…</span>
        <div id="gpu-detail" class="meta" style="margin:4px 0 0;"></div>
      </div>
      <div class="row">
        <label for="battery-select">Bateria:</label>
        <select id="battery-select">
          <option value="quick">Rápida (3 problemas: Integrador Duplo, Coupled 6x2, Térmico 6x2)</option>
          <option value="full">Completa (8 problemas obrigatórios WP-EPI-27)</option>
        </select>
        <button id="btn-run" class="primary">Executar Suíte WP-EPI-27</button>
        <button id="btn-zip" disabled>Exportar ZIP Consolidado</button>
      </div>
    </div>
  </section>

  <section class="card">
    <strong>Progresso &amp; Invariantes:</strong>
    <span id="inv-badge" class="badge warn">Aguardando execução</span>
    <div id="progress-text" class="meta" style="margin-top:6px;">Clique em "Executar Suíte WP-EPI-27" para comparar EPI-16, Bellman FPE, MoE por valor, MoE por Bellman e referência por rollout completo.</div>
    <div style="overflow-x:auto;">
      <table id="results-table">
        <thead>
          <tr>
            <th>Problema</th>
            <th>A</th>
            <th>Treino (ms)</th>
            <th>r_pi RMS</th>
            <th>Campeã (C)</th>
            <th>Valor (D)</th>
            <th>Bellman (E)</th>
            <th>Reg. Bell. (F1)</th>
            <th>Ref. Opt (G)</th>
            <th>Viés Otim.</th>
          </tr>
        </thead>
        <tbody id="results-body"></tbody>
      </table>
    </div>
  </section>

  <section class="card">
    <strong>Log de Execução:</strong>
    <pre id="log-box"></pre>
  </section>
</main>

<script>
${engineBundle}
</script>
<script>
(function () {
  const SUITE_SCHEMA = "ControlLab-suite/8";
  const CODE_SHA = ${JSON.stringify(gitSha)};
  const BUILT_AT = ${JSON.stringify(builtAt)};

  const logBox = document.getElementById("log-box");
  const gpuBadge = document.getElementById("gpu-badge");
  const gpuDetail = document.getElementById("gpu-detail");
  const invBadge = document.getElementById("inv-badge");
  const progressText = document.getElementById("progress-text");
  const resultsBody = document.getElementById("results-body");
  const batterySelect = document.getElementById("battery-select");
  const btnRun = document.getElementById("btn-run");
  const btnZip = document.getElementById("btn-zip");

  let deviceInfo = null;
  let lastPayload = null;
  let lastExports = {};

  function log(msg) {
    const line = "[" + new Date().toISOString().slice(11, 19) + "] " + msg;
    logBox.textContent += line + "\\n";
    logBox.scrollTop = logBox.scrollHeight;
  }

  function fmtMode(s) {
    if (!s) return "—";
    const j = Number.isFinite(s.meanPhysicalCostOnArrived) ? s.meanPhysicalCostOnArrived.toFixed(3) : "inf";
    return s.arrived + "/" + s.totalOrigins + " (" + j + ")";
  }

  function createThermalSpec() {
    return EPI27.createUserProblemSpec({
      id: "workbench_thermal_6x2",
      label: "Malha Térmica 6 Estados x 2 Ações",
      states: [
        { name: "T1", lower: -1, upper: 1 },
        { name: "T2", lower: -1, upper: 1 },
        { name: "T3", lower: -1, upper: 1 },
        { name: "T4", lower: -1, upper: 1 },
        { name: "T5", lower: -1, upper: 1 },
        { name: "T6", lower: -1, upper: 1 },
      ],
      actions: [
        { name: "u1", lower: -1, upper: 1 },
        { name: "u2", lower: -1, upper: 1 },
      ],
      dynamics: [
        "-0.45*T1 + 0.18*T2 + 0.70*u1",
        "0.18*T1 - 0.50*T2 + 0.16*T3",
        "0.16*T2 - 0.50*T3 + 0.16*T4",
        "0.16*T3 - 0.50*T4 + 0.16*T5",
        "0.16*T4 - 0.50*T5 + 0.18*T6",
        "0.18*T5 - 0.45*T6 + 0.70*u2",
      ],
      target: {
        lower: [-0.15, -0.15, -0.15, -0.15, -0.15, -0.15],
        upper: [0.15, 0.15, 0.15, 0.15, 0.15, 0.15],
      },
      cost: {
        constant: 0.2,
        q: [
          [1.0, 0, 0, 0, 0, 0],
          [0, 0.8, 0, 0, 0, 0],
          [0, 0, 0.6, 0, 0, 0],
          [0, 0, 0, 0.6, 0, 0],
          [0, 0, 0, 0, 0.8, 0],
          [0, 0, 0, 0, 0, 1.0],
        ],
        r: [[0.15, 0], [0, 0.15]],
      },
      dt: 0.2,
      horizonSteps: 30,
      substeps: 4,
    });
  }

  function createAsymSpec() {
    return EPI27.createUserProblemSpec({
      id: "asymmetric_off_origin_4x2",
      label: "Assimétrico Fora da Origem 4x2",
      states: [
        { name: "x1", lower: -0.5, upper: 1.5 },
        { name: "x2", lower: -1.0, upper: 1.0 },
        { name: "x3", lower: -0.5, upper: 1.5 },
        { name: "x4", lower: -1.0, upper: 1.0 },
      ],
      actions: [
        { name: "u1", lower: -1.5, upper: 1.5 },
        { name: "u2", lower: -1.5, upper: 1.5 },
      ],
      dynamics: [
        "x2",
        "-0.3*(x1 - 0.5) - 0.4*x2 + 0.1*(x3 - 0.4) + u1",
        "x4",
        "0.1*(x1 - 0.5) - 0.3*(x3 - 0.4) - 0.4*x4 + u2",
      ],
      target: {
        lower: [0.35, -0.15, 0.25, -0.15],
        upper: [0.65, 0.15, 0.55, 0.15],
      },
      cost: {
        constant: 0.2,
        q: [[1,0,0,0],[0,0.5,0,0],[0,0,1,0],[0,0,0,0.5]],
        r: [[0.15,0],[0,0.15]],
      },
      dt: 0.15,
      horizonSteps: 35,
      substeps: 4,
    });
  }

  function sampleSpecStates(spec, count, seed) {
    if (EPI27.isUserAstSpec(spec)) return EPI27.sampleUserStates(spec, count, seed).physicalF64;
    return Float64Array.from(EPI27.sampleStates(spec.d, count, seed));
  }

  async function probeGpu() {
    try {
      const probe = await EPI27.probeEpiPreviewCapability({ gpu: navigator.gpu });
      deviceInfo = {
        available: probe.available,
        isSoftwareAdapter: probe.isSoftwareAdapter,
        adapterSummary: probe.adapterSummary,
        userAgent: navigator.userAgent,
      };
      if (!probe.available) {
        gpuBadge.textContent = "WebGPU Indisponível (execução CPU FP64)";
        gpuBadge.className = "badge warn";
      } else if (probe.isSoftwareAdapter) {
        gpuBadge.textContent = "WebGPU Emulado / Software";
        gpuBadge.className = "badge warn";
      } else {
        gpuBadge.textContent = "WebGPU Físico Detectado";
        gpuBadge.className = "badge ok";
      }
      gpuDetail.textContent = JSON.stringify(probe.adapterSummary || { reason: probe.reason });
    } catch (err) {
      gpuBadge.textContent = "Erro na sonda WebGPU";
      gpuBadge.className = "badge err";
      gpuDetail.textContent = String(err);
    }
  }

  function getCases(mode) {
    const all = [
      { id: "double_integrator_2x1_elm", spec: EPI27.createDoubleIntegratorUserSpec(), basisType: "elm", hiddenUnits: 16, policies: 8, generations: 5, collocationPoints: 80, validationPoints: 40, selectionCount: 56, testCount: 24, evalSweeps: 20, seed: 2027 },
      { id: "coupled_6x2_elm", spec: EPI27.MESHFREE_PROBLEMS.coupled_6x2, basisType: "elm", hiddenUnits: 18, policies: 8, generations: 5, collocationPoints: 80, validationPoints: 40, selectionCount: 56, testCount: 24, evalSweeps: 20, seed: 2027 },
      { id: "workbench_thermal_6x2_elm", spec: createThermalSpec(), basisType: "elm", hiddenUnits: 18, policies: 8, generations: 4, collocationPoints: 72, validationPoints: 36, selectionCount: 48, testCount: 20, evalSweeps: 20, seed: 2027 },
      { id: "coupled_6x2_ts", spec: EPI27.MESHFREE_PROBLEMS.coupled_6x2, basisType: "ts", hiddenUnits: 18, policies: 8, generations: 4, collocationPoints: 72, validationPoints: 36, selectionCount: 48, testCount: 20, evalSweeps: 20, seed: 2027 },
      { id: "coupled_12x4_elm", spec: EPI27.MESHFREE_PROBLEMS.coupled_12x4, basisType: "elm", hiddenUnits: 18, policies: 6, generations: 4, collocationPoints: 64, validationPoints: 32, selectionCount: 40, testCount: 16, evalSweeps: 16, seed: 2027 },
      { id: "coupled_20x4_elm", spec: EPI27.MESHFREE_PROBLEMS.coupled_20x4, basisType: "elm", hiddenUnits: 18, policies: 6, generations: 3, collocationPoints: 56, validationPoints: 28, selectionCount: 36, testCount: 16, evalSweeps: 16, seed: 2027 },
      { id: "undamped_6x3_elm", spec: EPI27.MESHFREE_PROBLEMS.undamped_6x3, basisType: "elm", hiddenUnits: 18, policies: 8, generations: 4, collocationPoints: 72, validationPoints: 36, selectionCount: 48, testCount: 20, evalSweeps: 20, seed: 2027 },
      { id: "asymmetric_off_origin_4x2_elm", spec: createAsymSpec(), basisType: "elm", hiddenUnits: 16, policies: 8, generations: 4, collocationPoints: 64, validationPoints: 32, selectionCount: 48, testCount: 20, evalSweeps: 20, seed: 2027 },
    ];
    return mode === "quick" ? all.slice(0, 3) : all;
  }

  async function runSuite() {
    btnRun.disabled = true;
    btnZip.disabled = true;
    resultsBody.textContent = "";
    logBox.textContent = "";
    lastExports = {};
    const mode = batterySelect.value;
    const cases = getCases(mode);
    const results = [];
    const t0 = performance.now();

    log("Iniciando bateria " + mode + " (" + cases.length + " problemas)...");
    for (let i = 0; i < cases.length; i++) {
      const cfg = cases[i];
      progressText.textContent = "Executando (" + (i + 1) + "/" + cases.length + "): " + cfg.id + "…";
      await new Promise((r) => setTimeout(r, 15));

      const train = await EPI27.solveBellmanEPI(null, {
        spec: cfg.spec,
        basisType: cfg.basisType,
        hiddenUnits: cfg.hiddenUnits,
        policies: cfg.policies,
        generations: cfg.generations,
        collocationPoints: cfg.collocationPoints,
        validationPoints: cfg.validationPoints,
        evalSweeps: cfg.evalSweeps,
        dampingAlpha: 0.75,
        ridge: 1e-3,
        seed: cfg.seed,
        precision: "f64",
      });

      const selStates = sampleSpecStates(cfg.spec, cfg.selectionCount, cfg.seed + 10001);
      const archive = EPI27.buildBellmanFrozenArchive({
        spec: cfg.spec,
        basis: train.basis,
        finalTheta: train.finalTheta,
        finalW: train.finalWF64,
        archiveSnapshot: train.archiveSnapshot,
        selectionStates: selStates,
        selectionCount: cfg.selectionCount,
        maxRegions: 6,
        minOccupancy: 6,
        maxSpecialists: 7,
        precision: "f64",
      });

      const testStates = sampleSpecStates(cfg.spec, cfg.testCount, cfg.seed + 20002);
      const audit = EPI27.auditBellmanMoeAgainstRollouts(archive, testStates, cfg.testCount, {
        staySteps: 0,
        includeRolloutReference: true,
        precision: "f64",
      });

      const exp = EPI27.buildBellmanScientificExport({
        trainResult: train,
        archive,
        validationAudit: audit,
        testStates,
        testCount: cfg.testCount,
        gatingMode: "bellman_switch",
        metadata: {
          suiteSchema: SUITE_SCHEMA,
          referenceSha: CODE_SHA,
          device: deviceInfo,
          battery: mode,
        },
      });
      lastExports["exports/" + cfg.id + "_bellman_export.json"] = exp;

      const cl = audit.closedLoop;
      const rowData = {
        id: cfg.id,
        actorCount: archive.actorCount,
        trainMs: train.totalMs,
        rPiRms: train.finalBellmanResidual ? train.finalBellmanResidual.rms : null,
        trainingFullRollouts: train.counters.training_full_rollouts,
        gatingFullRollouts: cl.bellman_switch.gating_full_rollouts,
        optimisticBias: audit.optimisticBiasAnalysis.envelopeOptimisticBias,
        closedLoop: cl,
        criticQuality: audit.criticQuality,
        optimisticBiasAnalysis: audit.optimisticBiasAnalysis,
      };
      results.push(rowData);

      const tr = document.createElement("tr");
      const cells = [
        cfg.id,
        String(archive.actorCount),
        train.totalMs.toFixed(0),
        rowData.rPiRms !== null ? rowData.rPiRms.toFixed(4) : "—",
        fmtMode(cl.champion),
        fmtMode(cl.value_switch),
        fmtMode(cl.bellman_switch),
        fmtMode(cl.regional_bellman_switch_global),
        fmtMode(cl.switch_opt_reference),
        rowData.optimisticBias.toFixed(4),
      ];
      for (const txt of cells) {
        const td = document.createElement("td");
        td.textContent = txt;
        tr.appendChild(td);
      }
      resultsBody.appendChild(tr);
      log(cfg.id + " concluído: A=" + archive.actorCount + ", trainRollouts=" + rowData.trainingFullRollouts + ", gatingRollouts=" + rowData.gatingFullRollouts + ", Bell=" + fmtMode(cl.bellman_switch));
    }

    const allZero = results.every((r) => r.trainingFullRollouts === 0 && r.gatingFullRollouts === 0);
    invBadge.textContent = allZero
      ? "PASS: training_full_rollouts = 0 e gating_full_rollouts = 0"
      : "FALHA DE INVARIANTE";
    invBadge.className = allZero ? "badge ok" : "badge err";

    lastPayload = {
      schema: SUITE_SCHEMA,
      codeSha: CODE_SHA,
      builtAt: BUILT_AT,
      executedAt: new Date().toISOString(),
      battery: mode,
      device: deviceInfo,
      totalMs: performance.now() - t0,
      invariants: { allTrainingAndGatingRolloutsZero: allZero },
      results,
    };

    progressText.textContent = "Concluído em " + ((performance.now() - t0) / 1000).toFixed(2) + " s. Pronto para exportar ZIP consolidado.";
    btnRun.disabled = false;
    btnZip.disabled = false;
    window.__EPI27_SUITE_RESULT__ = lastPayload;
    window.__EPI27_SUITE_EXPORTS__ = lastExports;
  }

  async function downloadZip() {
    if (!lastPayload) return;
    const firstKey = Object.keys(lastExports)[0];
    const extraFiles = { "suite_summary.json": lastPayload };
    for (const [k, v] of Object.entries(lastExports)) {
      extraFiles[k] = v;
    }
    const zipPkg = await EPI27.buildResearchExportZip(lastExports[firstKey], { extraFiles });
    const blob = new Blob([zipPkg.zipBytes], { type: "application/zip" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "ControlLab_EPI27_Hardware_" + CODE_SHA + ".zip";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    log("ZIP exportado (" + zipPkg.zipBytes.length + " bytes, SHA-256 " + zipPkg.zipSha256.slice(0, 16) + "…).");
  }

  btnRun.addEventListener("click", runSuite);
  btnZip.addEventListener("click", downloadZip);
  probeGpu();
})();
</script>
</body>
</html>
`;

const outPath = path.join(dir, "ControlLab_EPI27_Hardware_Suite.html");
fs.writeFileSync(outPath, html, "utf8");
const sha = crypto.createHash("sha256").update(html).digest("hex");
console.log(
  JSON.stringify(
    {
      status: "PACKED",
      schema: "ControlLab-suite/8",
      output: path.relative(repoRoot, outPath),
      bytes: Buffer.byteLength(html, "utf8"),
      sha256: sha,
      gitSha,
    },
    null,
    2,
  ),
);
