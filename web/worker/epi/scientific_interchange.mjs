/**
 * Formato portátil de intercâmbio científico independente de `.ctrlab` (WP-EPI-24).
 *
 * Schema: `epi-mono-scientific-export/1`
 * Objetivo: permitir validação cruzada independente em Python, MATLAB, Julia ou
 * outros workspaces de pesquisa usando exatamente os mesmos especialistas congelados,
 * pesos FP32 sem arredondamento (incluindo representação exata IEEE-754 hex),
 * definição matemática explícita do sistema, partição regional, críticos FP32 e
 * vetores de referência de decisão e trajetória.
 */
import {
  ARCHIVE_SCHEMA,
  computeSpecHash,
  computeBasisHash,
  assignRegionForSpec,
  getArchiveActorTheta,
  serializeArchive,
} from "./mono_archive.mjs";
import {
  isUserAstSpec,
  normalizeState,
  serializeUserProblemSpec,
  deserializeUserProblemSpec,
  builtinSpecToUserAstProblem,
} from "./user_problem_contract.mjs";
import {
  evalPolicyForSpec,
  evaluateTrajectoryStrict,
  integrateControlPeriodStrict,
} from "./strict_rollout.mjs";
import { simulateClosedLoopEpisode, ALL_EXACT_SELECTOR_MODES } from "./closed_loop_selector.mjs";
import { evalCriticValuesForSpec, simulateCriticEpisode, CRITIC_MODES } from "./critic_selector.mjs";
import { MESHFREE_PROBLEMS, MESHFREE_KERNEL_VERSION } from "./meshfree.mjs";
import { buildZipStore, parseZipStore, sha256Hex } from "./ctrlab_archive_io.mjs";

export const SCIENTIFIC_EXPORT_SCHEMA = "epi-mono-scientific-export/1";
export const SCIENTIFIC_EXPORT_CONTRACT_VERSION = "1.0.0";
export const SCIENTIFIC_RESEARCH_EXPORT_SCHEMA = "epi-mono-scientific-export/2";
export const SCIENTIFIC_RESEARCH_CONTRACT_VERSION = "2.0.0";

const _f32Buf = new ArrayBuffer(4);
const _f32View = new Float32Array(_f32Buf);
const _u32View = new Uint32Array(_f32Buf);

export function float32ToHex(v) {
  const fv = Math.fround(v);
  if (!Number.isFinite(fv)) throw new RangeError(`Valor FP32 não finito: ${v}`);
  _f32View[0] = fv;
  return "0x" + _u32View[0].toString(16).padStart(8, "0");
}

export function hexToFloat32(hexStr) {
  if (typeof hexStr !== "string" || !/^0x[0-9a-fA-F]{8}$/.test(hexStr)) {
    throw new RangeError(`Hex IEEE-754 inválido: ${hexStr}`);
  }
  _u32View[0] = parseInt(hexStr.slice(2), 16) >>> 0;
  const fv = _f32View[0];
  if (!Number.isFinite(fv)) throw new RangeError(`Hex IEEE-754 representa valor não finito: ${hexStr}`);
  return fv;
}

function encodeFloat32ArrayLossless(arr) {
  const values = new Array(arr.length);
  const ieee754Hex = new Array(arr.length);
  for (let i = 0; i < arr.length; i++) {
    const fv = Math.fround(arr[i]);
    if (!Number.isFinite(fv)) throw new RangeError(`Valor não finito em [${i}] ao exportar FP32`);
    values[i] = fv;
    ieee754Hex[i] = float32ToHex(fv);
  }
  return { values, ieee754Hex };
}

function decodeFloat32ArrayChecked(values, ieee754Hex, expectedLen, label) {
  if (!Array.isArray(values) || values.length !== expectedLen) {
    throw new RangeError(`${label}.values com tamanho inválido (esperado ${expectedLen})`);
  }
  if (!Array.isArray(ieee754Hex) || ieee754Hex.length !== expectedLen) {
    throw new RangeError(`${label}.ieee754Hex com tamanho inválido (esperado ${expectedLen})`);
  }
  const out = new Float32Array(expectedLen);
  for (let i = 0; i < expectedLen; i++) {
    const fromHex = hexToFloat32(ieee754Hex[i]);
    const fromVal = Math.fround(values[i]);
    if (!Number.isFinite(fromVal) || Object.is(fromHex, fromVal) === false) {
      // Aceitar -0 vs +0 se ambos forem zero
      if (!(fromHex === 0 && fromVal === 0)) {
        throw new RangeError(`Inconsistência FP32/hex em ${label}[${i}]: ${fromVal} vs ${fromHex}`);
      }
    }
    out[i] = fromHex;
  }
  return out;
}

function buildSystemMathDescription(spec) {
  if (isUserAstSpec(spec)) {
    const ser = serializeUserProblemSpec(spec);
    return {
      kind: "user_ast",
      contractVersion: ser.contractVersion,
      name: ser.name,
      d: ser.d,
      m: ser.m,
      states: ser.states,
      actions: ser.actions,
      dynamics: ser.dynamics,
      cost: {
        kind: ser.costKind,
        expr: ser.costExpr,
        spec: ser.costSpec,
      },
      normalization: {
        convention: "z[k] = (x[k] - stateMid[k]) / stateHalf[k]; u[c] = clamp(actionMid[c] + actionHalf[c] * clamp(a[c], -1, 1), actionLower[c], actionUpper[c])",
        stateLower: Array.from(spec.stateLower),
        stateUpper: Array.from(spec.stateUpper),
        stateMid: Array.from(spec.stateMid),
        stateHalf: Array.from(spec.stateHalf),
        actionLower: Array.from(spec.actionLower),
        actionUpper: Array.from(spec.actionUpper),
        actionMid: Array.from(spec.actionMid),
        actionHalf: Array.from(spec.actionHalf),
      },
      target: {
        kind: "box",
        lower: ser.target.lower,
        upper: ser.target.upper,
        lowerNormalized: Array.from(spec.targetLowerNorm),
        upperNormalized: Array.from(spec.targetUpperNorm),
        stayTolFactor: 1.5,
      },
      nominalAction: ser.nominal_action,
      parameters: ser.parameters,
      initialFeedback: ser.initialFeedback,
      integrator: {
        trainingGpu: "RK2_Heun_single_step_FP32",
        closedLoopReference: "RK4_substeps_F64",
        dt: ser.dt,
        substeps: ser.substeps,
        horizonSteps: ser.horizonSteps,
        staySteps: 6,
      },
      termination: {
        arrival: "all_k: target.lower[k] <= x[k] <= target.upper[k]",
        domain: "all_k: stateLower[k] <= x[k] <= stateUpper[k]",
        timeout: "steps >= horizonSteps without arrival or exit",
        invalid: "any non-finite state, action, derivative, or negative/non-finite stage cost",
      },
      serializedSpec: ser,
    };
  }

  // Benchmark interno: emitir também equações simbólicas equivalentes para reprodução direta em Python/MATLAB
  const astMirror = builtinSpecToUserAstProblem(spec, { includeLinearInit: false });
  return {
    kind: "builtin_chain",
    contractVersion: "builtin-meshfree/1.0",
    name: spec.name,
    chainMode: spec.chainMode,
    d: spec.d,
    m: spec.m,
    states: astMirror.states,
    actions: astMirror.actions,
    dynamics: astMirror.dynamics,
    cost: {
      kind: "quadratic_builtin",
      expr: astMirror.costExpr,
      costMode: spec.costMode,
      costParams: spec.costParams.slice(),
    },
    normalization: {
      convention: "identity (physical coordinates == normalized coordinates in [-1, 1])",
      stateLower: new Array(spec.d).fill(-1),
      stateUpper: new Array(spec.d).fill(1),
      stateMid: new Array(spec.d).fill(0),
      stateHalf: new Array(spec.d).fill(1),
      actionLower: new Array(spec.m).fill(-1),
      actionUpper: new Array(spec.m).fill(1),
      actionMid: new Array(spec.m).fill(0),
      actionHalf: new Array(spec.m).fill(1),
    },
    target: {
      kind: "box",
      lower: new Array(spec.d).fill(-spec.targetRadius),
      upper: new Array(spec.d).fill(spec.targetRadius),
      targetRadius: spec.targetRadius,
      stayTolFactor: 1.5,
    },
    nominalAction: new Array(spec.m).fill(0),
    parameters: null,
    integrator: {
      trainingGpu: "RK2_Heun_single_step_FP32",
      closedLoopReference: "RK4_substeps_F64",
      dt: spec.dt,
      substeps: 4,
      horizonSteps: spec.horizonSteps,
      staySteps: 6,
    },
    termination: {
      arrival: `max_k |x[k]| <= ${spec.targetRadius}`,
      domain: "max_k |x[k]| <= 1.0",
      timeout: `steps >= ${spec.horizonSteps} without arrival or exit`,
      invalid: "any non-finite state, action, derivative, or negative/non-finite stage cost",
    },
    serializedSpec: { ...spec },
  };
}

/**
 * Gera o objeto JSON portátil `epi-mono-scientific-export/1` completo, com vetores de referência.
 */
export function buildScientificExport({
  archive,
  criticsW = null,
  criticFitDiagnostics = null,
  criticRidge = 1e-3,
  referenceStates = null,
  referenceCount = 8,
  substeps = 4,
  staySteps = 6,
  provenance = {},
}) {
  const { spec, basis, actorCount, actorIds, regionCount } = archive;
  const d = spec.d;
  const m = spec.m;

  // Selecionar pequeno conjunto determinístico de vetores de referência
  const refList = [];
  if (referenceStates) {
    const nAvail = Math.floor(referenceStates.length / d);
    const nUse = Math.min(referenceCount, nAvail);
    for (let i = 0; i < nUse; i++) {
      refList.push(Float64Array.from(referenceStates.subarray(i * d, (i + 1) * d)));
    }
  } else if (isUserAstSpec(spec) && spec.initialStates && spec.initialStates.length > 0) {
    for (let i = 0; i < Math.min(referenceCount, spec.initialStates.length); i++) {
      refList.push(Float64Array.from(spec.initialStates[i]));
    }
  } else {
    // Fallback determinístico no interior do domínio
    const lo = isUserAstSpec(spec) ? spec.stateLower : new Float64Array(d).fill(-1);
    const hi = isUserAstSpec(spec) ? spec.stateUpper : new Float64Array(d).fill(1);
    for (let i = 0; i < referenceCount; i++) {
      const v = new Float64Array(d);
      for (let k = 0; k < d; k++) {
        const t = 0.25 + 0.5 * (((i * 7 + k * 13) % 17) / 16);
        v[k] = lo[k] + t * (hi[k] - lo[k]);
      }
      refList.push(v);
    }
  }

  const allActors = Array.from({ length: actorCount }, (_, i) => i);
  const referenceVectors = refList.map((x0, idx) => {
    const z0 = normalizeState(spec, x0);
    const region = regionCount > 0 ? assignRegionForSpec(spec, x0, archive.centers, regionCount) : -1;
    const actorActionsF64 = [];
    const actorActionsF32 = [];
    const continuationCostsF64 = [];
    for (let a = 0; a < actorCount; a++) {
      const th = getArchiveActorTheta(archive, a);
      const u64 = evalPolicyForSpec(spec, x0, th, basis, "f64");
      const u32 = evalPolicyForSpec(spec, x0, th, basis, "f32");
      actorActionsF64.push(Array.from(u64));
      actorActionsF32.push(Array.from(u32));
      const cont = evaluateTrajectoryStrict(
        spec,
        x0,
        (st) => evalPolicyForSpec(spec, st, th, basis, "f64"),
        { substeps, staySteps: 0, precision: "f64" }
      );
      continuationCostsF64.push({
        actorId: actorIds[a],
        status: cont.status,
        cost: cont.cost,
        harmonicCost: cont.harmonicCost,
        steps: cont.steps,
      });
    }
    const criticValuesF32 = criticsW
      ? Array.from(evalCriticValuesForSpec(spec, basis, criticsW, allActors, x0))
      : null;

    const champEp = simulateClosedLoopEpisode(archive, x0, "champ", { substeps, staySteps, precision: "f64", recordTrace: true });
    const memoryEp = simulateClosedLoopEpisode(archive, x0, "memory", { substeps, staySteps, precision: "f64", recordTrace: true });
    const switchEp = simulateClosedLoopEpisode(archive, x0, "switch", { substeps, staySteps, precision: "f64", recordTrace: true });
    const screenEp = criticsW
      ? simulateCriticEpisode(archive, criticsW, x0, "switch_screen", { substeps, staySteps, precision: "f64" })
      : null;

    const firstChampStep =
      champEp.trace && champEp.trace.length > 0
        ? champEp.trace[0]
        : (() => {
            const u0 = actorActionsF64[0];
            const st = integrateControlPeriodStrict(spec, x0, u0, substeps, "f64");
            return {
              x: Array.from(x0),
              u: u0,
              g: st.stageCost ?? null,
              next: st.next ? Array.from(st.next) : null,
            };
          })();

    const compactEp = (ep) => ({
      status: ep.status,
      cost: ep.cost,
      harmonicCost: ep.harmonicCost,
      steps: ep.steps,
      queries: ep.queries,
      switches: ep.switches,
      stayStrict: ep.stayStrict,
      stayTolerated: ep.stayTolerated,
      policySequence: ep.policySequence ? ep.policySequence.slice(0, 16) : undefined,
    });

    return {
      index: idx,
      statePhysical: Array.from(x0),
      stateNormalized: Array.from(z0),
      region,
      actorActionsF64,
      actorActionsF32,
      criticValuesF32,
      continuationCostsF64,
      firstStepChampion: {
        x: firstChampStep.x,
        u: firstChampStep.u,
        stageCost: firstChampStep.g,
        nextState: firstChampStep.next,
      },
      modeResultsF64: {
        champ: compactEp(champEp),
        memory: compactEp(memoryEp),
        switch: compactEp(switchEp),
        ...(screenEp ? { switch_screen: compactEp(screenEp) } : {}),
      },
    };
  });

  const basisEncoded = encodeFloat32ArrayLossless(basis.params);
  const thetaEncoded = encodeFloat32ArrayLossless(archive.theta);
  const criticsEncoded = criticsW ? encodeFloat32ArrayLossless(criticsW) : null;

  return {
    schema: SCIENTIFIC_EXPORT_SCHEMA,
    contractVersion: SCIENTIFIC_EXPORT_CONTRACT_VERSION,
    archiveSchema: ARCHIVE_SCHEMA,
    system: buildSystemMathDescription(spec),
    basis: {
      basisType: basis.basisType,
      d: basis.d,
      H: basis.H,
      B: basis.B,
      formula:
        basis.basisType === "elm"
          ? "phi = [1, z_0..z_{d-1}, tanh(W_h . z + b_h) for h=0..H-1]"
          : "phi = [1, z_0..z_{d-1}, softmax_h(-gamma_h * ||z - c_h||_2^2) for h=0..H-1]",
      storagePrecision: "float32",
      tensorLayout: {
        paramsShape: [basis.H, basis.d + 1],
        order: "row-major",
        rowSemantics:
          basis.basisType === "elm"
            ? "[W_{h,0}, ..., W_{h,d-1}, bias_h]"
            : "[center_{h,0}, ..., center_{h,d-1}, gamma_h]",
      },
      params: basisEncoded,
      basisHash: archive.basisHash,
    },
    actors: {
      count: actorCount,
      ids: actorIds.slice(),
      championIndex: 0,
      championId: actorIds[0],
      specialistIndices: allActors.slice(1),
      specialistIds: actorIds.slice(1),
      storagePrecision: "float32",
      tensorLayout: {
        thetaShape: [actorCount, basis.B, m],
        order: "row-major",
        indexFormula: "theta[((a * B) + b) * m + c]",
        outputSemantics:
          "a_norm[c] = clamp(sum_{b=0}^{B-1} phi[b] * theta[a, b, c], -1, 1); u_phys = denormalizeAction(a_norm)",
      },
      theta: thetaEncoded,
      globalH: Array.from(archive.globalH),
      regionalH: {
        shape: [actorCount, regionCount],
        order: "row-major",
        values: Array.from(archive.regionalH),
      },
    },
    critics: criticsEncoded
      ? {
          present: true,
          role: "screening_and_diagnostics_only_never_default_pure_decision",
          storagePrecision: "float32",
          ridge: criticRidge,
          tensorLayout: {
            wShape: [actorCount, basis.B],
            order: "row-major",
            indexFormula: "w[a * B + b]",
            outputSemantics: "V_hat[a](z) = clamp(sum_{b=0}^{B-1} phi[b] * w[a, b], 0, 1)",
          },
          w: criticsEncoded,
          fitDiagnostics: criticFitDiagnostics,
        }
      : { present: false },
    regions: {
      regionCount,
      coordinateSpace: "normalized_[-1,1]^d",
      assignmentRule: "argmin_{r in 0..R-1} ||z - centers[r]||_2^2 (tie -> smallest r)",
      tensorLayout: {
        centersShape: [regionCount, d],
        order: "row-major",
      },
      centers: Array.from(archive.centers),
      counts: Array.from(archive.regionCounts),
      leader: Array.from(archive.leader),
      withChamp: Array.from(archive.withChamp),
    },
    selector: {
      defaultAcceleratedMode: "switch_screen",
      exactReferenceMode: "switch",
      supportedModes: ["champ", "origin", "region", "duel", "memory", "fixed", "switch", "memory_screen", "switch_screen"],
      approximateDiagnosticModes: ["memory_critic", "switch_critic"],
      perTrajectoryStateIsolation: true,
      remainingHorizonRule: "strictly_decremented_each_step_never_reset_on_switch",
      tieBreak: {
        exactTieTolF64: 1e-13,
        exactTieTolF32: 1e-6,
        criticTieTol: 1e-6,
        duelPriority: "champion_index_0",
        memoryAndSwitchPriority: "active_actor_then_lowest_index",
        regionalSelectionRoundingDigits: 14,
      },
    },
    provenance: {
      campaignKind: provenance.campaignKind ?? "fresh_retrain_epi24",
      reproducesHistoricalPhysicalBitForBit: Boolean(provenance.reproducesHistoricalPhysicalBitForBit ?? false),
      referenceSha: provenance.referenceSha ?? "unknown",
      kernelVersion: provenance.kernelVersion ?? MESHFREE_KERNEL_VERSION,
      dynamicSource: provenance.dynamicSource ?? (isUserAstSpec(spec) ? "user_ast_wgsl" : "builtin_chain"),
      userWgslCommonHash: provenance.userWgslCommonHash ?? null,
      specHash: archive.specHash,
      basisHash: archive.basisHash,
      seeds: provenance.seeds ?? {},
      trainingConfig: provenance.trainingConfig ?? {},
      initialStatesSampleCount: refList.length,
      hardwareEnvironment: provenance.hardwareEnvironment ?? "unspecified",
      exportedAt: new Date().toISOString(),
    },
    referenceVectors,
    archiveDiagnostics: archive.diagnostics,
  };
}

/**
 * Importa um JSON `epi-mono-scientific-export/1`, validando integridade FP32/hex,
 * hashes, dimensões e reconstruindo `archive` + `criticsW` executáveis.
 */
export function importScientificExport(jsonObj) {
  if (!jsonObj || jsonObj.schema !== SCIENTIFIC_EXPORT_SCHEMA) {
    throw new RangeError(`Schema de exportação científica inválido: ${jsonObj?.schema}`);
  }
  const sys = jsonObj.system;
  if (!sys || (sys.kind !== "user_ast" && sys.kind !== "builtin_chain")) {
    throw new RangeError(`Tipo de sistema inválido na importação científica: ${sys?.kind}`);
  }

  let spec;
  if (sys.kind === "user_ast") {
    spec = deserializeUserProblemSpec(sys.serializedSpec);
  } else {
    const raw = sys.serializedSpec;
    if (!raw || typeof raw.name !== "string" || !Number.isInteger(raw.d) || !Number.isInteger(raw.m)) {
      throw new RangeError("Especificação builtin_chain malformada na importação científica");
    }
    // Preservar parâmetros exatos do arquivo (não sobrescrever silenciosamente com defaults)
    spec = { ...raw };
  }

  const bObj = jsonObj.basis;
  const expectedParamsLen = bObj.H * (bObj.d + 1);
  const basisParams = decodeFloat32ArrayChecked(
    bObj.params?.values,
    bObj.params?.ieee754Hex,
    expectedParamsLen,
    "basis.params"
  );
  const basis = {
    basisType: bObj.basisType,
    d: bObj.d,
    H: bObj.H,
    B: bObj.B,
    params: basisParams,
  };

  const actualSpecHash = computeSpecHash(spec);
  if (jsonObj.provenance?.specHash && actualSpecHash !== jsonObj.provenance.specHash) {
    throw new RangeError(`specHash divergente na importação científica: ${actualSpecHash} vs ${jsonObj.provenance.specHash}`);
  }
  const actualBasisHash = computeBasisHash(basis);
  if (bObj.basisHash && actualBasisHash !== bObj.basisHash) {
    throw new RangeError(`basisHash divergente na importação científica: ${actualBasisHash} vs ${bObj.basisHash}`);
  }

  const aObj = jsonObj.actors;
  const actorCount = aObj.count;
  if (!Array.isArray(aObj.ids) || aObj.ids.length !== actorCount || aObj.ids[0] !== "C") {
    throw new RangeError("actors.ids inválido: índice 0 deve ser 'C'");
  }
  const theta = decodeFloat32ArrayChecked(
    aObj.theta?.values,
    aObj.theta?.ieee754Hex,
    actorCount * basis.B * spec.m,
    "actors.theta"
  );

  let criticsW = null;
  if (jsonObj.critics && jsonObj.critics.present) {
    criticsW = decodeFloat32ArrayChecked(
      jsonObj.critics.w?.values,
      jsonObj.critics.w?.ieee754Hex,
      actorCount * basis.B,
      "critics.w"
    );
  }

  const rObj = jsonObj.regions;
  const regionCount = rObj.regionCount;
  if (!Array.isArray(rObj.centers) || rObj.centers.length !== regionCount * spec.d) {
    throw new RangeError("regions.centers com dimensão inválida");
  }
  if (!Array.isArray(rObj.leader) || rObj.leader.length !== regionCount) {
    throw new RangeError("regions.leader com dimensão inválida");
  }
  if (!Array.isArray(rObj.withChamp) || rObj.withChamp.length !== regionCount) {
    throw new RangeError("regions.withChamp com dimensão inválida");
  }

  const archive = {
    schema: ARCHIVE_SCHEMA,
    spec,
    specHash: actualSpecHash,
    basis,
    basisHash: actualBasisHash,
    actorCount,
    actorIds: aObj.ids.slice(),
    theta,
    regionCount,
    centers: Float64Array.from(rObj.centers),
    regionCounts: Uint32Array.from(rObj.counts),
    leader: Uint32Array.from(rObj.leader),
    withChamp: Uint32Array.from(rObj.withChamp),
    globalH: Float64Array.from(aObj.globalH),
    regionalH: Float64Array.from(aObj.regionalH.values),
    diagnostics: jsonObj.archiveDiagnostics ?? {},
  };

  return {
    archive,
    criticsW,
    selector: jsonObj.selector,
    provenance: jsonObj.provenance,
    referenceVectors: jsonObj.referenceVectors || [],
  };
}

/**
 * Reimporta um objeto `epi-mono-scientific-export/1` e verifica equivalência exata
 * de ações, críticos, continuações e decisões em malha fechada nos vetores de referência.
 */
export function verifyScientificExportEquivalence(jsonObj, { tolF64 = 1e-12, tolF32 = 1e-6 } = {}) {
  const imported = importScientificExport(jsonObj);
  const { archive, criticsW, referenceVectors } = imported;
  const { spec, basis, actorCount } = archive;
  const substeps = jsonObj.system?.integrator?.substeps ?? 4;
  const staySteps = jsonObj.system?.integrator?.staySteps ?? 6;
  const allActors = Array.from({ length: actorCount }, (_, i) => i);

  let maxActionDiffF64 = 0;
  let maxActionDiffF32 = 0;
  let maxCriticDiffF32 = 0;
  let maxCostDiffF64 = 0;
  let statusMismatches = 0;
  let policySeqMismatches = 0;
  let regionMismatches = 0;

  for (const rv of referenceVectors) {
    const x0 = Float64Array.from(rv.statePhysical);
    const region = archive.regionCount > 0 ? assignRegionForSpec(spec, x0, archive.centers, archive.regionCount) : -1;
    if (region !== rv.region) regionMismatches++;

    for (let a = 0; a < actorCount; a++) {
      const th = getArchiveActorTheta(archive, a);
      const u64 = evalPolicyForSpec(spec, x0, th, basis, "f64");
      const u32 = evalPolicyForSpec(spec, x0, th, basis, "f32");
      for (let c = 0; c < spec.m; c++) {
        maxActionDiffF64 = Math.max(maxActionDiffF64, Math.abs(u64[c] - rv.actorActionsF64[a][c]));
        maxActionDiffF32 = Math.max(maxActionDiffF32, Math.abs(u32[c] - rv.actorActionsF32[a][c]));
      }
    }

    if (criticsW && rv.criticValuesF32) {
      const vPred = evalCriticValuesForSpec(spec, basis, criticsW, allActors, x0);
      for (let a = 0; a < actorCount; a++) {
        maxCriticDiffF32 = Math.max(maxCriticDiffF32, Math.abs(vPred[a] - rv.criticValuesF32[a]));
      }
    }

    for (const mode of ["champ", "memory", "switch"]) {
      const exp = rv.modeResultsF64[mode];
      if (!exp) continue;
      const got = simulateClosedLoopEpisode(archive, x0, mode, { substeps, staySteps, precision: "f64" });
      if (got.status !== exp.status) statusMismatches++;
      if (got.status === "arrived" && exp.status === "arrived") {
        maxCostDiffF64 = Math.max(maxCostDiffF64, Math.abs(got.cost - exp.cost));
      }
      if (exp.policySequence) {
        const gotSeq = got.policySequence.slice(0, exp.policySequence.length);
        if (gotSeq.length !== exp.policySequence.length || gotSeq.some((s, i) => s !== exp.policySequence[i])) {
          policySeqMismatches++;
        }
      }
    }

    if (criticsW && rv.modeResultsF64.switch_screen) {
      const exp = rv.modeResultsF64.switch_screen;
      const got = simulateCriticEpisode(archive, criticsW, x0, "switch_screen", { substeps, staySteps, precision: "f64" });
      if (got.status !== exp.status) statusMismatches++;
      if (got.status === "arrived" && exp.status === "arrived") {
        maxCostDiffF64 = Math.max(maxCostDiffF64, Math.abs(got.cost - exp.cost));
      }
    }
  }

  const passed =
    regionMismatches === 0 &&
    statusMismatches === 0 &&
    policySeqMismatches === 0 &&
    maxActionDiffF64 <= tolF64 &&
    maxActionDiffF32 <= tolF32 &&
    maxCriticDiffF32 <= tolF32 &&
    maxCostDiffF64 <= tolF64;

  return {
    passed,
    vectorsChecked: referenceVectors.length,
    regionMismatches,
    statusMismatches,
    policySeqMismatches,
    maxActionDiffF64,
    maxActionDiffF32,
    maxCriticDiffF32,
    maxCostDiffF64,
  };
}

function encodeOptionalFloat32(arr) {
  if (!arr || typeof arr.length !== "number" || arr.length === 0) return null;
  return encodeFloat32ArrayLossless(arr);
}

function encodeFloatArrayFlat(arr) {
  if (!arr || typeof arr.length !== "number") return null;
  if (arr instanceof Float32Array) return encodeFloat32ArrayLossless(arr);
  return {
    dtype: "float64",
    values: Array.from(arr, (v) => (Number.isFinite(v) ? v : null)),
  };
}

/**
 * Modo detalhado de exportação científica para pesquisa (`epi-mono-scientific-export/2`, Grupos A–E).
 * Permite reproduzir treinamento, filtros pré-arquivo e decisões passo-a-passo fora do ControlLab,
 * preservando compatibilidade total com `epi-mono-scientific-export/1`.
 */
export function buildDetailedResearchExport({
  archive,
  criticsW = null,
  criticFitDiagnostics = null,
  criticRidge = 1e-3,
  trainingResult = null,
  selectionStates = null,
  testStates = null,
  detailOriginIndices = null,
  maxDetailedOrigins = 16,
  detailModes = ["champ", "fixed", "memory", "switch", "switch_opt", "switch_screen"],
  substeps = 4,
  staySteps = 6,
  permanenceMode = "arrival_only",
  stayLevel = "strict",
  stayCostInclusion = "admissibility_only",
  precision = "f64",
  tieTol = null,
  includeProjectionMatrix = false,
  projectionMatrixF32 = null,
  provenance = {},
}) {
  const { spec, basis, actorCount, actorIds, regionCount } = archive;
  const d = spec.d;
  const m = spec.m;
  const B = basis.B;
  const effectiveTieTol = tieTol ?? (precision === "f32" ? 1e-6 : 1e-13);

  // Construir exportação padrão v1 compatível como base canônica
  const standardV1 = buildScientificExport({
    archive,
    criticsW,
    criticFitDiagnostics,
    criticRidge,
    referenceStates: testStates || selectionStates,
    referenceCount: Math.min(8, maxDetailedOrigins),
    substeps,
    staySteps,
    provenance,
  });

  // GRUPO A — Arquivo congelado imediatamente após buildFrozenArchive
  const groupA_frozenArchive = {
    serializedArchive: serializeArchive(archive),
    systemMath: standardV1.system,
    basisLosslessF32: standardV1.basis,
    actorsLosslessF32: standardV1.actors,
    criticsLosslessF32: standardV1.critics,
    regions: standardV1.regions,
    hashes: {
      specHash: archive.specHash,
      basisHash: archive.basisHash,
      actorThetaHashes: archive.actorThetaHashes ? archive.actorThetaHashes.slice() : null,
    },
    diagnostics: archive.diagnostics ?? {},
  };

  // GRUPO B — População anterior aos filtros (preservando rejeitados p/ estudo de admissibilidade local §2.8)
  const snap = trainingResult?.archiveSnapshot ?? null;
  const rejectedRaw =
    archive.rejectedCandidatesWithWeights ?? archive.diagnostics?.rejectedCandidates ?? [];
  const rejectedCandidates = rejectedRaw.map((cand) => {
    const out = { ...cand };
    if (cand.theta) {
      out.thetaLosslessF32 = encodeFloat32ArrayLossless(cand.theta);
      delete out.theta;
    }
    return out;
  });

  const groupB_preFilterPopulation = {
    present: Boolean(snap || rejectedCandidates.length > 0),
    policies: snap?.policies ?? null,
    constantTailCount: snap?.constantTailCount ?? null,
    finalTheta: encodeOptionalFloat32(trainingResult?.finalTheta ?? getArchiveActorTheta(archive, 0)),
    lastEvaluatedTheta: encodeOptionalFloat32(snap?.lastEvaluatedTheta),
    lastEvaluatedW: encodeOptionalFloat32(snap?.lastEvaluatedW),
    historicalChampionThetas: Array.isArray(snap?.historicalChampionThetas)
      ? snap.historicalChampionThetas.map((th) => encodeFloat32ArrayLossless(th))
      : [],
    rejectedStats: archive.diagnostics?.rejectedStats ?? null,
    rejectedCandidates,
    globalAdmissionRulePreserved: true,
    localAdmissibilityNote:
      "Candidatos rejeitados globalmente por saída de domínio são preservados aqui exclusivamente para pesquisa de admissibilidade local (§2.8); a admissão global do arquivo principal permanece inalterada.",
  };

  // GRUPO C — Reprodução do treinamento
  const groupC_trainingReproduction = {
    present: Boolean(trainingResult || selectionStates || testStates),
    initialPopulationTheta: encodeOptionalFloat32(snap?.initialPopulationTheta),
    collocationPoints: encodeOptionalFloat32(snap?.collocationStates),
    validationPoints: encodeOptionalFloat32(snap?.validationStates),
    selectionPoints: encodeFloatArrayFlat(selectionStates),
    testPoints: encodeFloatArrayFlat(testStates),
    projectionMatrix: {
      shape: snap?.projectionMatrixShape ?? [B, trainingResult?.collocationPoints ?? null],
      ridge: snap?.ridge ?? criticRidge,
      included: Boolean(includeProjectionMatrix && projectionMatrixF32),
      valuesLosslessF32:
        includeProjectionMatrix && projectionMatrixF32
          ? encodeFloat32ArrayLossless(projectionMatrixF32)
          : null,
    },
    basisParamsLosslessF32: standardV1.basis.params,
    seeds: {
      trainSeed: trainingResult?.seed ?? provenance.seeds?.trainSeed ?? null,
      selectionSeed: trainingResult?.selectionSeed ?? provenance.seeds?.selectionSeed ?? null,
      testSeed: provenance.seeds?.testSeed ?? null,
      basisSeedXor: "seed ^ 0x51f15e3",
      initThetaSeedXor: "seed ^ 0xabcdef1",
    },
    randomProcessSpecification: {
      cpuPrng: "LCG_1664525_1013904223_shift8_div_16777216",
      gpuCounterRng: "pcg_hash(seed, generation, index)",
      regionalPrng: "mulberry32_0x6d2b79f5",
      deterministicReconstructibleFromSeeds: true,
      note: "As sequências de doadores, mutações e decisões aleatórias do motor WebGPU/regional são deterministicamente derivadas das sementes acima e do contador por geração/índice.",
    },
    hyperparameters: {
      problem: trainingResult?.problem ?? spec.name,
      basisType: basis.basisType,
      d,
      m,
      H: basis.H,
      B,
      policies: trainingResult?.policies ?? snap?.policies ?? null,
      generations: trainingResult?.generations ?? null,
      evalSweeps: trainingResult?.evalSweeps ?? null,
      evalTolerance: trainingResult?.evalTolerance ?? null,
      collocationPoints: trainingResult?.collocationPoints ?? null,
      validationPoints: trainingResult?.validationPoints ?? null,
      ridge: snap?.ridge ?? criticRidge,
      rate: snap?.rate ?? null,
      sigma: snap?.sigma ?? null,
      operator: trainingResult?.operator ?? "bellman_envelope",
      nSwitchParents: trainingResult?.nSwitchParents ?? 2,
      acceptanceMetric: trainingResult?.acceptanceMetric ?? "both",
      allowDirectCandidate: trainingResult?.allowDirectCandidate ?? true,
      initialIncumbentScale: trainingResult?.initialIncumbentScale ?? 1.0,
      roleMode: trainingResult?.roleMode ?? null,
      etaChamp: trainingResult?.etaChamp ?? null,
      T0: trainingResult?.T0 ?? null,
      initialChampionSubstitutions: trainingResult?.initialChampionSubstitutions ?? null,
      generationalPromotions: trainingResult?.generationalPromotions ?? trainingResult?.acceptedGenerations ?? null,
    },
    trainingHistory: trainingResult?.history ?? [],
  };

  // GRUPO D — Execução por trajetória (limitável a um subconjunto de origens para controlar RAM)
  const sourceStates = testStates || selectionStates;
  const availableOrigins = sourceStates ? Math.floor(sourceStates.length / d) : 0;
  let chosenIndices = [];
  if (Array.isArray(detailOriginIndices) && detailOriginIndices.length > 0) {
    chosenIndices = detailOriginIndices
      .filter((idx) => Number.isInteger(idx) && idx >= 0 && idx < availableOrigins)
      .slice(0, Math.max(1, maxDetailedOrigins));
  } else {
    const nTake = Math.min(availableOrigins, Math.max(0, maxDetailedOrigins));
    for (let i = 0; i < nTake; i++) chosenIndices.push(i);
  }

  const trajectories = [];
  for (const originIdx of chosenIndices) {
    const x0 = Float64Array.from(sourceStates.subarray(originIdx * d, (originIdx + 1) * d));
    const perMode = {};
    for (const mode of detailModes) {
      let ep = null;
      if (ALL_EXACT_SELECTOR_MODES.includes(mode)) {
        ep = simulateClosedLoopEpisode(archive, x0, mode, {
          substeps,
          staySteps,
          precision,
          tieTol: effectiveTieTol,
          permanenceMode,
          stayLevel,
          stayCostInclusion,
          criticsW: mode === "switch_opt" ? criticsW : null,
          recordDetailedTrace: true,
        });
      } else if (CRITIC_MODES.includes(mode) && criticsW) {
        ep = simulateCriticEpisode(archive, criticsW, x0, mode, {
          substeps,
          staySteps,
          precision,
          tieTol: effectiveTieTol,
          permanenceMode,
          stayLevel,
          stayCostInclusion,
          recordDetailedTrace: true,
        });
      }
      if (!ep) continue;
      perMode[mode] = {
        mode,
        finalStatus: ep.status,
        outcomeClass: ep.outcomeClass,
        reason: ep.reason,
        arrived: ep.status === "arrived",
        stayStrict: ep.stayStrict,
        stayTolerated: ep.stayTolerated,
        cost: ep.cost,
        arrivalCost: ep.arrivalCost ?? ep.cost,
        stayCost: ep.stayCost ?? null,
        harmonicCost: ep.harmonicCost,
        steps: ep.steps,
        initialChanged: ep.initialChanged ?? false,
        switches: ep.switches ?? 0,
        queries: ep.queries ?? 0,
        criticCalls: ep.criticCalls ?? 0,
        periodsIntegrated: ep.periodsIntegrated ?? 0,
        periodsSavedByReuse: ep.periodsSavedByReuse ?? 0,
        continuationsReused: ep.continuationsReused ?? 0,
        earlyPrunes: ep.earlyPrunes ?? 0,
        controlTotalVariation: ep.controlTotalVariation ?? 0,
        policySequence: ep.policySequence ?? [],
        stepTrace: ep.trace ?? [],
      };
    }
    trajectories.push({
      originIdx,
      initialState: Array.from(x0),
      modes: perMode,
    });
  }

  const groupD_trajectoryExecutions = {
    source: testStates ? "testStates" : selectionStates ? "selectionStates" : "none",
    totalAvailableOrigins: availableOrigins,
    collectedOriginsCount: trajectories.length,
    collectedOriginIndices: chosenIndices,
    maxDetailedOrigins,
    modesRecorded: detailModes.filter(
      (mode) => ALL_EXACT_SELECTOR_MODES.includes(mode) || (CRITIC_MODES.includes(mode) && Boolean(criticsW))
    ),
    evaluationConfig: {
      substeps,
      staySteps,
      permanenceMode,
      stayLevel,
      stayCostInclusion,
      precision,
      tieTol: effectiveTieTol,
      asymptoticInvarianceCertified: false,
    },
    trajectories,
  };

  // GRUPO E — Proveniência completa
  const groupE_provenance = {
    codeSha: provenance.codeSha ?? provenance.referenceSha ?? "unknown",
    kernelVersion: provenance.kernelVersion ?? trainingResult?.kernelVersion ?? MESHFREE_KERNEL_VERSION,
    hardware: provenance.hardware ?? provenance.hardwareEnvironment ?? "unspecified",
    browser: provenance.browser ?? (typeof navigator !== "undefined" ? navigator.userAgent : "node"),
    precisionByStage: provenance.precisionByStage ?? {
      training: trainingResult?.dynamicSource === "user_ast_wgsl" || trainingResult?.kernelVersion ? "fp32_native_gpu_with_f64_host_projection" : "fp64_reference",
      archiveBuild: precision === "f32" ? "fp32_partial_emulation" : "fp64_reference",
      criticFit: "fp64_targets_fp32_weights",
      selectorEvaluation: precision === "f32" ? "fp32_partial_emulation" : "fp64_reference",
      integratorClosedLoop: precision === "f32" ? "rk4_fp32_partial_emulation" : "rk4_fp64_reference",
    },
    tolerances: {
      tieTol: effectiveTieTol,
      reportTol: 1e-6,
      inequalityTol: precision === "f32" ? 1e-4 : 1e-11,
      evalTolerance: trainingResult?.evalTolerance ?? 1e-3,
    },
    formatVersion: SCIENTIFIC_RESEARCH_CONTRACT_VERSION,
    schema: SCIENTIFIC_RESEARCH_EXPORT_SCHEMA,
    campaignId: provenance.campaignId ?? provenance.campaignKind ?? "epi25_research_campaign",
    reproducesHistoricalPhysicalBitForBit: false,
    exportedAt: new Date().toISOString(),
  };

  return {
    schema: SCIENTIFIC_RESEARCH_EXPORT_SCHEMA,
    contractVersion: SCIENTIFIC_RESEARCH_CONTRACT_VERSION,
    compatibleStandardSchema: SCIENTIFIC_EXPORT_SCHEMA,
    groupA_frozenArchive,
    groupB_preFilterPopulation,
    groupC_trainingReproduction,
    groupD_trajectoryExecutions,
    groupE_provenance,
    standardExportV1: standardV1,
  };
}

/**
 * Reimporta e valida estruturalmente um pacote `epi-mono-scientific-export/2` (Grupos A–E).
 */
export function importDetailedResearchExport(jsonObj) {
  if (!jsonObj || jsonObj.schema !== SCIENTIFIC_RESEARCH_EXPORT_SCHEMA) {
    throw new RangeError(`Schema detalhado inválido: ${jsonObj?.schema}`);
  }
  const requiredGroups = [
    "groupA_frozenArchive",
    "groupB_preFilterPopulation",
    "groupC_trainingReproduction",
    "groupD_trajectoryExecutions",
    "groupE_provenance",
    "standardExportV1",
  ];
  for (const g of requiredGroups) {
    if (!jsonObj[g] || typeof jsonObj[g] !== "object") {
      throw new RangeError(`Grupo obrigatório ausente na exportação detalhada: ${g}`);
    }
  }
  const importedV1 = importScientificExport(jsonObj.standardExportV1);
  if (jsonObj.groupE_provenance.reproducesHistoricalPhysicalBitForBit === true) {
    throw new RangeError("Proveniência não pode reivindicar reprodução bit-a-bit de campanhas físicas históricas sem evidência original.");
  }
  return {
    ...importedV1,
    groups: {
      A: jsonObj.groupA_frozenArchive,
      B: jsonObj.groupB_preFilterPopulation,
      C: jsonObj.groupC_trainingReproduction,
      D: jsonObj.groupD_trajectoryExecutions,
      E: jsonObj.groupE_provenance,
    },
  };
}

/**
 * Empacota todos os artefatos científicos (Grupos A–E + exportação v1 + arquivo congelado +
 * manifesto com SHA-256 de cada membro) em um único arquivo ZIP padrão (STORE).
 */
export async function buildResearchExportZip(researchExport, { extraFiles = {} } = {}) {
  const isV2 = researchExport?.schema === SCIENTIFIC_RESEARCH_EXPORT_SCHEMA;
  const isBellman = researchExport?.schema === "epi-bellman-moe-scientific-export/1";
  if (!researchExport || (!isV2 && !isBellman)) {
    throw new RangeError(
      "buildResearchExportZip exige objeto epi-mono-scientific-export/2 ou epi-bellman-moe-scientific-export/1",
    );
  }
  const enc = new TextEncoder();
  const rawMembers = isV2
    ? {
        "scientific_export_v1.json": enc.encode(JSON.stringify(researchExport.standardExportV1, null, 2)),
        "frozen_archive.json": enc.encode(JSON.stringify(researchExport.groupA_frozenArchive.serializedArchive, null, 2)),
        "research_export_v2.json": enc.encode(JSON.stringify(researchExport, null, 2)),
      }
    : {
        "bellman_frozen_archive.json": enc.encode(JSON.stringify(researchExport.archive, null, 2)),
        "bellman_research_export.json": enc.encode(JSON.stringify(researchExport, null, 2)),
      };
  for (const [name, content] of Object.entries(extraFiles)) {
    rawMembers[name] =
      content instanceof Uint8Array
        ? content
        : enc.encode(typeof content === "string" ? content : JSON.stringify(content, null, 2));
  }

  const hashes = {};
  for (const [name, bytes] of Object.entries(rawMembers)) {
    hashes[name] = await sha256Hex(bytes);
  }
  const manifest = {
    schema: "epi-research-bundle-zip/1",
    formatVersion: isV2 ? SCIENTIFIC_RESEARCH_CONTRACT_VERSION : "epi-bellman-moe-scientific-export/1",
    campaignId: isV2
      ? researchExport.groupE_provenance.campaignId
      : (researchExport.provenance?.campaign ?? "epi27-bellman"),
    codeSha: isV2
      ? researchExport.groupE_provenance.codeSha
      : (researchExport.referenceSha ?? researchExport.provenance?.codeSha ?? null),
    createdAt: isV2
      ? researchExport.groupE_provenance.exportedAt
      : (researchExport.exportedAt ?? new Date().toISOString()),
    hashes,
  };
  const entries = {
    "manifest.json": enc.encode(JSON.stringify(manifest, null, 2)),
    ...rawMembers,
  };
  const zipBytes = buildZipStore(entries);
  const zipSha256 = await sha256Hex(zipBytes);
  return { zipBytes, zipSha256, manifest, memberCount: Object.keys(entries).length };
}

/**
 * Lê e valida a integridade SHA-256 de todos os membros de um ZIP `epi-research-bundle-zip/1`.
 */
export async function parseResearchExportZip(zipBytes) {
  const dec = new TextDecoder("utf-8", { fatal: true });
  const files = parseZipStore(zipBytes, { maxMembers: 64, maxUncompressedBytes: 64 * 1024 * 1024 });
  if (!files["manifest.json"]) throw new RangeError("manifest.json ausente no pacote ZIP científico");
  const manifest = JSON.parse(dec.decode(files["manifest.json"]));
  if (manifest.schema !== "epi-research-bundle-zip/1" || !manifest.hashes) {
    throw new RangeError("Manifesto do pacote ZIP científico inválido");
  }
  const memberNames = Object.keys(files).filter((k) => k !== "manifest.json").sort();
  const hashNames = Object.keys(manifest.hashes).sort();
  if (memberNames.length !== hashNames.length || memberNames.some((n, i) => n !== hashNames[i])) {
    throw new RangeError("Cobertura SHA-256 1-para-1 violada no pacote ZIP científico");
  }
  for (const name of memberNames) {
    const actual = await sha256Hex(files[name]);
    if (actual !== manifest.hashes[name]) {
      throw new RangeError(`SHA-256 divergente para membro ${name}`);
    }
  }
  if (files["research_export_v2.json"]) {
    const researchExport = JSON.parse(dec.decode(files["research_export_v2.json"]));
    const imported = importDetailedResearchExport(researchExport);
    return { manifest, researchExport, imported, files };
  }
  if (files["bellman_research_export.json"]) {
    const researchExport = JSON.parse(dec.decode(files["bellman_research_export.json"]));
    return { manifest, researchExport, imported: researchExport, files };
  }
  throw new RangeError("Pacote ZIP científico não contém research_export_v2.json nem bellman_research_export.json");
}
