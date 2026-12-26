/**
 * Sessão isolada de prévia da bancada para EPI mono-objetivo (WP-EPI-23 / N6).
 *
 * Alinhada aos requisitos de isolamento e segurança de `optimal_webgpu_capability.ts`
 * e `neon_epi_mono/README.md` §8 (N6):
 *  - detecção tipada de capacidade WebGPU, distinguindo GPU física vs software/SwiftShader;
 *  - cancelamento cooperativo via `AbortSignal` com liberação garantida em `finally`;
 *  - identificação explícita de fallback (`fallback_to_reference_required`);
 *  - verificação em GPU do shader compilado por `ast_wgsl_compiler.mjs` vs oráculo `f64`;
 *  - empacotamento/reabertura `.ctrlab` v1.0.0 e replay exato em malha fechada;
 *  - `production_enabled: false` (nunca altera worker de produção, ABI ou UI estável).
 */
import { MESHFREE_PROBLEMS, sampleStates, solveMeshfreeEPI } from "./meshfree.mjs";
import { buildFrozenArchive } from "./mono_archive.mjs";
import { evaluateArchiveModes } from "./closed_loop_selector.mjs";
import { fitArchiveCriticsFP32, evaluateCriticModes } from "./critic_selector.mjs";
import { saveEpiArchiveToCtrlab, loadEpiArchiveFromCtrlab } from "./ctrlab_archive_io.mjs";
import { compileUserSystemToWGSL } from "./ast_wgsl_compiler.mjs";
import {
  createUserProblemSpec,
  isUserAstSpec,
  sampleUserStates,
} from "./user_problem_contract.mjs";

const SOFTWARE_HINTS = ["swiftshader", "llvmpipe", "lavapipe", "software", "warp", "basic render"];

export function isSoftwareAdapterInfo(adapterInfo, isFallbackFlag) {
  if (isFallbackFlag === true) return true;
  if (!adapterInfo || typeof adapterInfo !== "object") return false;
  const hay = [
    adapterInfo.vendor || "",
    adapterInfo.architecture || "",
    adapterInfo.device || "",
    adapterInfo.description || "",
  ]
    .join(" ")
    .toLowerCase();
  return SOFTWARE_HINTS.some((hint) => hay.includes(hint));
}

/**
 * Sonda tipada de capacidade WebGPU (nunca conta SwiftShader/software como GPU física).
 */
export async function probeEpiPreviewCapability({
  gpu = globalThis.navigator?.gpu,
  signal = null,
  requirePhysicalGpu = false,
} = {}) {
  if (signal?.aborted) {
    return {
      available: false,
      reason: "cancelled",
      isSoftwareAdapter: null,
      fallbackAdapter: null,
      fallbackRequired: true,
      adapterSummary: null,
    };
  }
  if (!gpu || typeof gpu.requestAdapter !== "function") {
    return {
      available: false,
      reason: "api_unavailable",
      isSoftwareAdapter: null,
      fallbackAdapter: null,
      fallbackRequired: true,
      adapterSummary: null,
    };
  }
  let adapter = null;
  try {
    adapter = await gpu.requestAdapter();
  } catch {
    return {
      available: false,
      reason: "adapter_failed",
      isSoftwareAdapter: null,
      fallbackAdapter: null,
      fallbackRequired: true,
      adapterSummary: null,
    };
  }
  if (signal?.aborted) {
    return {
      available: false,
      reason: "cancelled",
      isSoftwareAdapter: null,
      fallbackAdapter: null,
      fallbackRequired: true,
      adapterSummary: null,
    };
  }
  if (!adapter) {
    return {
      available: false,
      reason: "adapter_unavailable",
      isSoftwareAdapter: null,
      fallbackAdapter: null,
      fallbackRequired: true,
      adapterSummary: null,
    };
  }

  const fallbackFlag =
    typeof adapter.isFallbackAdapter === "boolean"
      ? adapter.isFallbackAdapter
      : typeof adapter.info?.isFallbackAdapter === "boolean"
        ? adapter.info.isFallbackAdapter
        : null;
  const adapterSummary = adapter.info
    ? {
        vendor: adapter.info.vendor || "",
        architecture: adapter.info.architecture || "",
        device: adapter.info.device || "",
        description: adapter.info.description || "",
      }
    : { vendor: "", architecture: "", device: "", description: "" };
  const isSoftware = isSoftwareAdapterInfo(adapterSummary, fallbackFlag);
  const isUnidentified =
    fallbackFlag === null &&
    !adapterSummary.vendor &&
    !adapterSummary.architecture &&
    !adapterSummary.device &&
    !adapterSummary.description;

  if (requirePhysicalGpu && isSoftware) {
    return {
      available: false,
      reason: "software_adapter_rejected",
      isSoftwareAdapter: true,
      isUnidentifiedAdapter: false,
      fallbackAdapter: fallbackFlag,
      fallbackRequired: true,
      adapterSummary,
    };
  }
  if (requirePhysicalGpu && isUnidentified) {
    return {
      available: false,
      reason: "adapter_unidentified",
      isSoftwareAdapter: null,
      isUnidentifiedAdapter: true,
      fallbackAdapter: null,
      fallbackRequired: true,
      adapterSummary,
    };
  }

  return {
    available: true,
    reason: isSoftware
      ? "software_adapter_functional_only"
      : isUnidentified
        ? "adapter_unidentified_not_verified_physical"
        : null,
    isSoftwareAdapter: isSoftware,
    isUnidentifiedAdapter: isUnidentified,
    fallbackAdapter: fallbackFlag,
    fallbackRequired: false,
    adapterSummary,
    _adapter: adapter,
  };
}

/**
 * Executa na GPU um sistema simbólico compilado por `compileUserSystemToWGSL`
 * sobre `sampleCount` pares (x, u) e compara cada saída FP32 com o oráculo `f64`.
 */
export async function verifyCompiledSystemOnGPU(
  device,
  systemSpec,
  { sampleCount = 32, seed = 4242, customSamples = null } = {}
) {
  const compiled = compileUserSystemToWGSL(systemSpec);
  const { d, m, wgslModule, evalRhsF64, evalCostRateF64 } = compiled;

  let xData;
  let uData;
  if (customSamples) {
    sampleCount = customSamples.count;
    xData = Float32Array.from(customSamples.xData, Math.fround);
    uData = Float32Array.from(customSamples.uData, Math.fround);
  } else {
    // Gerar amostras determinísticas em [-0.85, 0.85]
    let s = seed >>> 0 || 1;
    const nextRand = () => {
      s = (s + 0x6d2b79f5) | 0;
      let t = Math.imul(s ^ (s >>> 15), 1 | s);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
    xData = new Float32Array(sampleCount * d);
    uData = new Float32Array(sampleCount * m);
    for (let i = 0; i < xData.length; i++) xData[i] = Math.fround((2 * nextRand() - 1) * 0.85);
    for (let i = 0; i < uData.length; i++) uData[i] = Math.fround((2 * nextRand() - 1) * 0.85);
  }

  const shaderCode = `
${wgslModule}

@group(0) @binding(0) var<storage, read> xs: array<f32>;
@group(0) @binding(1) var<storage, read> us: array<f32>;
@group(0) @binding(2) var<storage, read_write> outRhs: array<f32>;
@group(0) @binding(3) var<storage, read_write> outCost: array<f32>;

@compute @workgroup_size(64)
fn main(@builtin(global_invocation_id) gid: vec3u) {
  let idx = gid.x;
  if (idx >= ${sampleCount}u) { return; }
  var x: array<f32, ${d}>;
  var u: array<f32, ${m}>;
  for (var k = 0u; k < ${d}u; k++) { x[k] = xs[idx * ${d}u + k]; }
  for (var c = 0u; c < ${m}u; c++) { u[c] = us[idx * ${m}u + c]; }
  let dx = user_rhs(&x, &u);
  for (var k = 0u; k < ${d}u; k++) { outRhs[idx * ${d}u + k] = dx[k]; }
  outCost[idx] = user_cost_rate(&x, &u);
}
`;

  const createdBuffers = [];
  let liveBuffers = 0;
  const track = (b) => {
    createdBuffers.push(b);
    liveBuffers++;
    return b;
  };
  let metrics = null;

  try {
    const xBuf = track(
      device.createBuffer({
        size: xData.byteLength,
        usage: GPUBufferUsage.STORAGE | GPUBufferUsage.COPY_DST,
      })
    );
    const uBuf = track(
      device.createBuffer({
        size: uData.byteLength,
        usage: GPUBufferUsage.STORAGE | GPUBufferUsage.COPY_DST,
      })
    );
    const outRhsBuf = track(
      device.createBuffer({
        size: sampleCount * d * 4,
        usage: GPUBufferUsage.STORAGE | GPUBufferUsage.COPY_SRC,
      })
    );
    const outCostBuf = track(
      device.createBuffer({
        size: sampleCount * 4,
        usage: GPUBufferUsage.STORAGE | GPUBufferUsage.COPY_SRC,
      })
    );
    const readRhsBuf = track(
      device.createBuffer({
        size: sampleCount * d * 4,
        usage: GPUBufferUsage.MAP_READ | GPUBufferUsage.COPY_DST,
      })
    );
    const readCostBuf = track(
      device.createBuffer({
        size: sampleCount * 4,
        usage: GPUBufferUsage.MAP_READ | GPUBufferUsage.COPY_DST,
      })
    );

    device.queue.writeBuffer(xBuf, 0, xData);
    device.queue.writeBuffer(uBuf, 0, uData);

    const mod = device.createShaderModule({ code: shaderCode });
    const pipe = await device.createComputePipelineAsync({
      layout: "auto",
      compute: { module: mod, entryPoint: "main" },
    });
    const bg = device.createBindGroup({
      layout: pipe.getBindGroupLayout(0),
      entries: [
        { binding: 0, resource: { buffer: xBuf } },
        { binding: 1, resource: { buffer: uBuf } },
        { binding: 2, resource: { buffer: outRhsBuf } },
        { binding: 3, resource: { buffer: outCostBuf } },
      ],
    });
    const enc = device.createCommandEncoder();
    const pass = enc.beginComputePass();
    pass.setPipeline(pipe);
    pass.setBindGroup(0, bg);
    pass.dispatchWorkgroups(Math.ceil(sampleCount / 64));
    pass.end();
    enc.copyBufferToBuffer(outRhsBuf, 0, readRhsBuf, 0, sampleCount * d * 4);
    enc.copyBufferToBuffer(outCostBuf, 0, readCostBuf, 0, sampleCount * 4);
    device.queue.submit([enc.finish()]);

    await readRhsBuf.mapAsync(GPUMapMode.READ);
    const gpuRhs = new Float32Array(readRhsBuf.getMappedRange()).slice();
    readRhsBuf.unmap();

    await readCostBuf.mapAsync(GPUMapMode.READ);
    const gpuCost = new Float32Array(readCostBuf.getMappedRange()).slice();
    readCostBuf.unmap();

    let maxRhsDiff = 0;
    let maxCostDiff = 0;
    let nonFiniteCount = 0;
    const x64 = new Float64Array(d);
    const u64 = new Float64Array(m);
    for (let i = 0; i < sampleCount; i++) {
      for (let k = 0; k < d; k++) x64[k] = xData[i * d + k];
      for (let c = 0; c < m; c++) u64[c] = uData[i * m + c];
      const refRhs = evalRhsF64(x64, u64);
      const refCost = evalCostRateF64(x64, u64);
      for (let k = 0; k < d; k++) {
        const gv = gpuRhs[i * d + k];
        if (!Number.isFinite(gv)) nonFiniteCount++;
        else maxRhsDiff = Math.max(maxRhsDiff, Math.abs(gv - refRhs[k]));
      }
      const gc = gpuCost[i];
      if (!Number.isFinite(gc)) nonFiniteCount++;
      else maxCostDiff = Math.max(maxCostDiff, Math.abs(gc - refCost));
    }

    metrics = {
      d,
      m,
      sampleCount,
      totalAstNodes: compiled.totalAstNodes,
      maxRhsDiff,
      maxCostDiff,
      nonFiniteCount,
    };
  } finally {
    for (const b of createdBuffers) {
      b.destroy();
      liveBuffers--;
    }
  }

  return {
    ...metrics,
    buffersCreated: createdBuffers.length,
    leakedBuffers: liveBuffers,
  };
}

/**
 * Executa uma sessão completa de prévia cancelável:
 *  sonda WebGPU -> treino FP32 (benchmark ou AST do usuário) -> arquivo congelado ->
 *  críticos FP32 -> salvar/reabrir .ctrlab -> replay exato em malha fechada.
 */
export async function runEpiPreviewSession({
  problem = null,
  userProblem = null,
  basisType = "elm",
  hiddenUnits = 24,
  collocationPoints = 384,
  validationPoints = 96,
  policies = 16,
  generations = 8,
  evalSweeps = 12,
  evalTolerance = 1e-3,
  selectionPoints = 128,
  testPoints = 64,
  seed = 12345,
  selectionSeed = 318731,
  testSeed = 917333,
  rate = 0.2,
  sigma = 0.25,
  ridge = 1e-3,
  substeps = 4,
  staySteps = 6,
  acceptanceMetric = "both",
  requirePhysicalGpu = false,
  signal = null,
  gpu = globalThis.navigator?.gpu,
  onProgress = null,
  returnArtifacts = false,
} = {}) {
  const t0 = performance.now();
  const checkCancelled = (stage) => {
    if (signal?.aborted) {
      const err = new Error(`Sessão cancelada na etapa ${stage}`);
      err.code = "EPI_PREVIEW_CANCELLED";
      err.stage = stage;
      throw err;
    }
  };

  // Guarda anti-fallback silencioso (Teste G): jamais resolver MESHFREE_PROBLEMS se userProblem foi fornecido
  if (userProblem !== null && userProblem !== undefined && problem !== null && problem !== undefined) {
    throw new RangeError(
      `Configuração ambígua: não forneça simultaneamente 'userProblem' e benchmark predefinido 'problem=${problem}'.`
    );
  }

  let spec;
  let isUser = false;
  let problemKey = null;
  if (userProblem !== null && userProblem !== undefined) {
    spec = isUserAstSpec(userProblem) ? userProblem : createUserProblemSpec(userProblem);
    isUser = true;
    problemKey = spec.name;
  } else {
    problemKey = problem ?? "coupled_6x2";
    if (!Object.prototype.hasOwnProperty.call(MESHFREE_PROBLEMS, problemKey)) {
      throw new RangeError(`Problema desconhecido: ${problemKey}`);
    }
    spec = MESHFREE_PROBLEMS[problemKey];
  }

  let device = null;
  let deviceDestroyed = false;

  try {
    checkCancelled("probe");
    const probe = await probeEpiPreviewCapability({ gpu, signal, requirePhysicalGpu });
    if (!probe.available) {
      return {
        status: probe.reason === "cancelled" ? "cancelled" : "fallback_to_reference",
        reason: probe.reason,
        production_enabled: false,
        fallbackRequired: true,
        isSoftwareAdapter: probe.isSoftwareAdapter,
        adapterSummary: probe.adapterSummary,
        dynamicSource: isUser ? "user_ast_wgsl" : "builtin_chain",
        problemName: spec.name,
        deviceDestroyed: true,
        elapsedMs: performance.now() - t0,
      };
    }

    device = await probe._adapter.requestDevice();
    checkCancelled("device_ready");
    onProgress?.({ stage: "train_start" });

    const train = await solveMeshfreeEPI(device, {
      ...(isUser ? { userProblem: spec } : { problem: problemKey }),
      basisType,
      hiddenUnits,
      collocationPoints,
      validationPoints,
      policies,
      generations,
      evalSweeps,
      evalTolerance,
      seed,
      rate,
      sigma,
      ridge,
      operator: "bellman_envelope",
      nSwitchParents: 2,
      acceptanceMetric,
      allowDirectCandidate: true,
      captureArchiveSnapshot: true,
      signal,
    });

    if (isUser && train.dynamicSource !== "user_ast_wgsl") {
      throw new Error("Violação de integridade: treino personalizado não utilizou kernel AST -> WGSL");
    }

    checkCancelled("after_train");
    onProgress?.({ stage: "archive_start" });

    const selStates = isUser
      ? sampleUserStates(spec, selectionPoints, selectionSeed, 0.85).physicalF64
      : sampleStates(spec.d, selectionPoints, selectionSeed, 0.85, spec.targetRadius);
    const tstStates = isUser
      ? sampleUserStates(spec, testPoints, testSeed, 0.85).physicalF64
      : sampleStates(spec.d, testPoints, testSeed, 0.85, spec.targetRadius);

    const archive = buildFrozenArchive({
      spec,
      basis: train.basis,
      finalTheta: train.finalTheta,
      archiveSnapshot: train.archiveSnapshot,
      selectionStates: selStates,
      selectionCount: selectionPoints,
      maxRegions: 8,
      minOccupancy: 8,
      substeps,
      precision: "f64",
    });

    checkCancelled("after_archive");
    onProgress?.({ stage: "critics_start" });

    const { wPacked, fitDiagnostics } = fitArchiveCriticsFP32(archive, selStates, selectionPoints, {
      ridge,
      substeps,
      precision: "f64",
    });

    checkCancelled("after_critics");
    onProgress?.({ stage: "ctrlab_roundtrip" });

    const saved = await saveEpiArchiveToCtrlab({
      archive,
      criticsW: wPacked,
      projectId: `preview-${spec.name}-${basisType}`,
      projectRevision: 1,
      provenance: {
        problem: spec.name,
        dynamicSource: train.dynamicSource,
        userWgslCommonHash: train.userWgslCommonHash,
        basisType,
        seed,
        isSoftwareAdapter: probe.isSoftwareAdapter,
        kernelVersion: train.kernelVersion,
      },
    });
    const reopened = await loadEpiArchiveFromCtrlab(saved.zipBytes);

    checkCancelled("after_ctrlab");
    onProgress?.({ stage: "replay_start" });

    const exactOrig = evaluateArchiveModes(archive, tstStates, testPoints, {
      modes: ["champ", "memory", "fixed", "switch"],
      substeps,
      staySteps,
      precision: "f64",
    });
    const exactReopened = evaluateArchiveModes(reopened.archive, tstStates, testPoints, {
      modes: ["champ", "memory", "fixed", "switch"],
      substeps,
      staySteps,
      precision: "f64",
    });
    const criticReopened = evaluateCriticModes(
      reopened.archive,
      reopened.criticsW,
      tstStates,
      testPoints,
      exactReopened,
      { substeps, staySteps, precision: "f64" }
    );

    let maxRoundtripDiff = 0;
    for (const mode of ["champ", "memory", "fixed", "switch"]) {
      for (let i = 0; i < testPoints; i++) {
        const a = exactOrig.perModeEpisodes[mode][i];
        const b = exactReopened.perModeEpisodes[mode][i];
        if (a.status !== b.status) {
          throw new Error(`Divergência de status pós-.ctrlab em ${mode}[${i}]`);
        }
        if (a.status === "arrived") {
          maxRoundtripDiff = Math.max(maxRoundtripDiff, Math.abs(a.cost - b.cost));
        }
      }
    }

    const result = {
      status: "completed",
      reason: probe.reason,
      production_enabled: false,
      fallbackRequired: false,
      isSoftwareAdapter: probe.isSoftwareAdapter,
      adapterSummary: probe.adapterSummary,
      problemName: spec.name,
      dynamicSource: train.dynamicSource,
      userWgslCommonHash: train.userWgslCommonHash,
      kernelVersion: train.kernelVersion,
      trainMs: train.totalMs,
      acceptedGenerations: train.acceptedGenerations,
      estimatedBytes: train.estimatedBytes,
      actorCount: reopened.archive.actorCount,
      actorIds: reopened.archive.actorIds,
      ctrlabBytes: saved.zipBytes.length,
      ctrlabSha256: saved.zipSha256,
      manifest: reopened.manifest,
      maxRoundtripDiff,
      inequalities: exactReopened.inequalities,
      screenViolations: criticReopened.screenViolations,
      criticFitDiagnostics: fitDiagnostics,
      modes: {
        champ: exactReopened.summary.champ,
        memory: exactReopened.summary.memory,
        fixed: exactReopened.summary.fixed,
        switch: exactReopened.summary.switch,
        switch_screen: criticReopened.summary.switch_screen,
      },
      deviceDestroyed: true,
      elapsedMs: performance.now() - t0,
    };
    if (returnArtifacts) {
      result.artifacts = {
        train,
        archive: reopened.archive,
        criticsW: reopened.criticsW,
        selectionStates: selStates,
        testStates: tstStates,
        ctrlabZipBytes: saved.zipBytes,
        exactEval: exactReopened,
        criticEval: criticReopened,
      };
    }
    return result;
  } catch (err) {
    if (err && (err.code === "EPI_PREVIEW_CANCELLED" || err.name === "AbortError")) {
      return {
        status: "cancelled",
        reason: err.stage ? `cancelled_at_${err.stage}` : "cancelled_during_train",
        production_enabled: false,
        fallbackRequired: false,
        dynamicSource: isUser ? "user_ast_wgsl" : "builtin_chain",
        problemName: spec.name,
        deviceDestroyed: true,
        elapsedMs: performance.now() - t0,
      };
    }
    throw err;
  } finally {
    if (device && !deviceDestroyed) {
      try {
        device.destroy();
      } catch {}
      deviceDestroyed = true;
    }
  }
}
