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
import { simulateClosedLoopEpisode } from "./closed_loop_selector.mjs";
import { evalCriticValuesForSpec, simulateCriticEpisode } from "./critic_selector.mjs";
import { MESHFREE_PROBLEMS, MESHFREE_KERNEL_VERSION } from "./meshfree.mjs";

export const SCIENTIFIC_EXPORT_SCHEMA = "epi-mono-scientific-export/1";
export const SCIENTIFIC_EXPORT_CONTRACT_VERSION = "1.0.0";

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
