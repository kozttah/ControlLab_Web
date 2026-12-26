/**
 * Arquivo reduzido e congelado (epi-mono-archive/1) para EPI mono-objetivo (N1 / WP-EPI-18).
 *
 * Implementa a Seção 4 e a Seção 7 do roteiro neon_epi_mono (kozttah/pesquisa @ 71a1c61):
 *  - partição regional max-min (<= 8 regiões, ocupação mínima >= 8);
 *  - deduplicação funcional (64 origens, quantização 1e-5 + conferência exata do vetor);
 *  - exclusão de campeãs históricas, cópias funcionais, sondas constantes e candidatos inválidos/com saída;
 *  - extração de líderes regionais (1 a 9 atores distintos, índice 0 sempre a campeã C);
 *  - serialização/desserialização sem NaN/Infinity em JSON, preservando base e modelo.
 */
import {
  isFiniteVector,
  isInTargetStrictSpec,
  isInDomainStrictSpec,
  evalPolicyForSpec,
  evalPolicyStrictF64,
  evaluateTrajectoryStrict,
} from "./strict_rollout.mjs";
import {
  isUserAstSpec,
  normalizeState,
  serializeUserProblemSpec,
  deserializeUserProblemSpec,
} from "./user_problem_contract.mjs";

export const ARCHIVE_SCHEMA = "epi-mono-archive/1";

function fnv1aHex(str) {
  let h1 = 0x811c9dc5;
  let h2 = 0x9e3779b9;
  for (let i = 0; i < str.length; i++) {
    const ch = str.charCodeAt(i);
    h1 = Math.imul(h1 ^ ch, 0x01000193) >>> 0;
    h2 = Math.imul(h2 ^ ((ch + i) & 0xff), 0x85ebca6b) >>> 0;
  }
  return h1.toString(16).padStart(8, "0") + h2.toString(16).padStart(8, "0");
}

function makeLocalRng(seed) {
  let s = seed >>> 0 || 1;
  return () => {
    s = (s + 0x6d2b79f5) | 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function computeSpecHash(spec) {
  if (isUserAstSpec(spec)) {
    const ser = serializeUserProblemSpec(spec);
    const payload = JSON.stringify({
      kind: ser.kind,
      contractVersion: ser.contractVersion,
      name: ser.name,
      d: ser.d,
      m: ser.m,
      dt: ser.dt,
      horizonSteps: ser.horizonSteps,
      substeps: ser.substeps,
      costKind: ser.costKind,
      costExpr: ser.costExpr,
      dynamics: ser.dynamics,
      states: ser.states,
      actions: ser.actions,
      target: ser.target,
      nominal_action: ser.nominal_action,
    });
    return fnv1aHex(payload);
  }
  const payload = JSON.stringify({
    name: spec.name,
    d: spec.d,
    m: spec.m,
    dt: spec.dt,
    targetRadius: spec.targetRadius,
    horizonSteps: spec.horizonSteps,
    costParams: spec.costParams,
    costMode: spec.costMode ?? null,
    chainMode: spec.chainMode,
  });
  return fnv1aHex(payload);
}

export function computeBasisHash(basis) {
  const arr = Array.from(basis.params, (v) => Math.fround(v));
  const payload = JSON.stringify({
    basisType: basis.basisType,
    d: basis.d,
    H: basis.H,
    B: basis.B,
    params: arr,
  });
  return fnv1aHex(payload);
}

/**
 * Assinatura funcional de um ator nas primeiras `sigCount` origens de seleção.
 * Quantiza ações saturadas em f64 a 1e-5; retorna null se alguma ação for não finita.
 */
export function computeFunctionalSignature(
  theta,
  basis,
  m,
  selectionStates,
  selectionCount,
  sigCount = 64,
  spec = null
) {
  if (!isFiniteVector(theta, basis.B * m)) return null;
  const n = Math.min(sigCount, selectionCount);
  const q = new Int32Array(n * m);
  const d = basis.d;
  const x = new Float64Array(d);
  const useSpec = spec && isUserAstSpec(spec);
  for (let i = 0; i < n; i++) {
    for (let k = 0; k < d; k++) x[k] = selectionStates[i * d + k];
    const u = useSpec
      ? evalPolicyForSpec(spec, x, theta, basis, "f64")
      : evalPolicyStrictF64(x, theta, basis, m);
    if (!isFiniteVector(u, m)) return null;
    for (let c = 0; c < m; c++) {
      q[i * m + c] = Math.round(u[c] * 1e5);
    }
  }
  const hash = fnv1aHex(Array.from(q).join(","));
  return { hash, quantized: q };
}

function signaturesEqual(sigA, sigB) {
  if (sigA.hash !== sigB.hash) return false;
  if (sigA.quantized.length !== sigB.quantized.length) return false;
  for (let i = 0; i < sigA.quantized.length; i++) {
    if (sigA.quantized[i] !== sigB.quantized[i]) return false;
  }
  return true;
}

function signatureSetHas(buckets, sig) {
  const list = buckets.get(sig.hash);
  if (!list) return false;
  for (const existing of list) {
    if (signaturesEqual(existing, sig)) return true;
  }
  return false;
}

function signatureSetAdd(buckets, sig) {
  let list = buckets.get(sig.hash);
  if (!list) {
    list = [];
    buckets.set(sig.hash, list);
  }
  for (const existing of list) {
    if (signaturesEqual(existing, sig)) return false;
  }
  list.push(sig);
  return true;
}

function round14(v) {
  return Math.round(v * 1e14) / 1e14;
}

/**
 * Partição regional max-min sobre origens de seleção fora do alvo (Seção 4).
 * Coordenadas normalizadas pelos limites físicos em [-1, 1]^d (para built-ins equivale à identidade).
 */
export function buildMaxMinRegions(spec, selectionStates, count, { maxRegions = 8, minOccupancy = 8 } = {}) {
  const { d } = spec;
  const isUser = isUserAstSpec(spec);
  const normStates = isUser ? new Float64Array(count * d) : selectionStates;
  const outsideIdx = [];
  for (let i = 0; i < count; i++) {
    const x = selectionStates.subarray(i * d, (i + 1) * d);
    if (isUser) {
      const z = normalizeState(spec, x);
      normStates.set(z, i * d);
    }
    if (isInDomainStrictSpec(spec, x) && !isInTargetStrictSpec(spec, x, 1.0)) {
      outsideIdx.push(i);
    }
  }

  if (outsideIdx.length < minOccupancy) {
    return {
      centers: new Float64Array(0),
      regionCount: 0,
      labels: new Int32Array(count).fill(-1),
      counts: new Uint32Array(0),
      outsideCount: outsideIdx.length,
      disabledReason: "insufficient_selection_samples",
    };
  }

  // Média das origens fora do alvo (em coordenadas normalizadas)
  const meanX = new Float64Array(d);
  for (const idx of outsideIdx) {
    for (let k = 0; k < d; k++) meanX[k] += normStates[idx * d + k];
  }
  for (let k = 0; k < d; k++) meanX[k] /= outsideIdx.length;

  // Primeiro centro: origem mais distante da média (empate pelo menor índice)
  let firstIdx = outsideIdx[0];
  let bestDist2 = -1;
  for (const idx of outsideIdx) {
    let dist2 = 0;
    for (let k = 0; k < d; k++) {
      const diff = normStates[idx * d + k] - meanX[k];
      dist2 += diff * diff;
    }
    if (dist2 > bestDist2) {
      bestDist2 = dist2;
      firstIdx = idx;
    }
  }

  const centerOrigins = [firstIdx];
  const minDist2 = new Float64Array(outsideIdx.length).fill(Infinity);

  const updateMinDist = (cIdx) => {
    for (let pos = 0; pos < outsideIdx.length; pos++) {
      const idx = outsideIdx[pos];
      let dist2 = 0;
      for (let k = 0; k < d; k++) {
        const diff = normStates[idx * d + k] - normStates[cIdx * d + k];
        dist2 += diff * diff;
      }
      if (dist2 < minDist2[pos]) minDist2[pos] = dist2;
    }
  };
  updateMinDist(firstIdx);

  while (centerOrigins.length < maxRegions) {
    let nextIdx = -1;
    let maxD2 = 0;
    for (let pos = 0; pos < outsideIdx.length; pos++) {
      if (minDist2[pos] > maxD2) {
        maxD2 = minDist2[pos];
        nextIdx = outsideIdx[pos];
      }
    }
    if (nextIdx === -1 || maxD2 <= 0) break;
    centerOrigins.push(nextIdx);
    updateMinDist(nextIdx);
  }

  // Centros iniciais como vetores de estado (normalizados em [-1, 1]^d)
  let activeCenters = centerOrigins.map((idx) =>
    Float64Array.from(normStates.subarray(idx * d, (idx + 1) * d))
  );

  // Atribuição e remoção iterativa de centros subocupados (< minOccupancy)
  let labels = new Int32Array(count).fill(-1);
  let counts = new Uint32Array(activeCenters.length);

  const assignAll = () => {
    labels.fill(-1);
    counts = new Uint32Array(activeCenters.length);
    for (const idx of outsideIdx) {
      let bestR = 0;
      let bestD2 = Infinity;
      for (let r = 0; r < activeCenters.length; r++) {
        const c = activeCenters[r];
        let dist2 = 0;
        for (let k = 0; k < d; k++) {
          const diff = normStates[idx * d + k] - c[k];
          dist2 += diff * diff;
        }
        if (dist2 < bestD2) {
          bestD2 = dist2;
          bestR = r;
        }
      }
      labels[idx] = bestR;
      counts[bestR]++;
    }
  };

  assignAll();
  while (activeCenters.length > 1) {
    let worstR = -1;
    let worstCount = Infinity;
    for (let r = 0; r < activeCenters.length; r++) {
      if (counts[r] < minOccupancy) {
        // Menos ocupado primeiro; empate pelo maior índice
        if (counts[r] < worstCount || (counts[r] === worstCount && r > worstR)) {
          worstCount = counts[r];
          worstR = r;
        }
      }
    }
    if (worstR === -1) break;
    activeCenters.splice(worstR, 1);
    assignAll();
  }

  const centersFlat = new Float64Array(activeCenters.length * d);
  for (let r = 0; r < activeCenters.length; r++) {
    centersFlat.set(activeCenters[r], r * d);
  }

  return {
    centers: centersFlat,
    regionCount: activeCenters.length,
    labels,
    counts,
    outsideCount: outsideIdx.length,
    disabledReason: null,
  };
}

export function assignRegion(x, centers, regionCount, d) {
  if (regionCount <= 0) return -1;
  let bestR = 0;
  let bestD2 = Infinity;
  for (let r = 0; r < regionCount; r++) {
    const off = r * d;
    let dist2 = 0;
    for (let k = 0; k < d; k++) {
      const diff = x[k] - centers[off + k];
      dist2 += diff * diff;
    }
    if (dist2 < bestD2) {
      bestD2 = dist2;
      bestR = r;
    }
  }
  return bestR;
}

export function assignRegionForSpec(spec, x, centers, regionCount) {
  if (regionCount <= 0) return -1;
  const z = isUserAstSpec(spec) ? normalizeState(spec, x) : x;
  return assignRegion(z, centers, regionCount, spec.d);
}

/**
 * Permutação de rótulos de seleção preservando contagens exatas (controle Perm8).
 */
export function buildPermutedRegionLabels(labels, seed) {
  const rng = makeLocalRng(seed ^ 0x51a9c3d);
  const validPos = [];
  for (let i = 0; i < labels.length; i++) {
    if (labels[i] >= 0) validPos.push(i);
  }
  const out = new Int32Array(labels);
  for (let i = validPos.length - 1; i > 0; i--) {
    const j = Math.floor(rng() * (i + 1));
    const pi = validPos[i];
    const pj = validPos[j];
    const tmp = out[pi];
    out[pi] = out[pj];
    out[pj] = tmp;
  }
  return out;
}

/**
 * Constrói o arquivo congelado `epi-mono-archive/1` a partir do resultado de
 * `solveMeshfreeEPI(..., { captureArchiveSnapshot: true })` sem alterar o treino.
 */
export function buildFrozenArchive({
  spec,
  basis,
  finalTheta,
  archiveSnapshot,
  selectionStates,
  selectionCount,
  maxRegions = 8,
  minOccupancy = 8,
  substeps = 4,
  precision = "f64",
  regionLabelsOverride = null,
}) {
  const { d, m } = spec;
  const B = basis.B;
  const actorLen = B * m;
  if (!isFiniteVector(finalTheta, actorLen)) {
    throw new RangeError("Campeã final possui pesos não finitos ou dimensão inválida");
  }
  if (!archiveSnapshot || !archiveSnapshot.lastEvaluatedTheta) {
    throw new RangeError("archiveSnapshot ausente: execute solveMeshfreeEPI com captureArchiveSnapshot=true");
  }

  const partition = buildMaxMinRegions(spec, selectionStates, selectionCount, {
    maxRegions,
    minOccupancy,
  });
  const effectiveLabels = regionLabelsOverride || partition.labels;
  const R = partition.regionCount;

  // Avaliar uma política em todas as origens de seleção
  const evalOnSelection = (theta) => {
    const statuses = new Array(selectionCount);
    const J = new Array(selectionCount);
    const H = new Float64Array(selectionCount);
    let invalidCount = 0;
    let exitCount = 0;
    let timeoutCount = 0;
    let arrivalCount = 0;
    let sumH = 0;
    const regSum = new Float64Array(R);
    const regCnt = new Uint32Array(R);
    const x = new Float64Array(d);

    for (let s = 0; s < selectionCount; s++) {
      for (let k = 0; k < d; k++) x[k] = selectionStates[s * d + k];
      const res = evaluateTrajectoryStrict(
        spec,
        x,
        (st) => evalPolicyForSpec(spec, st, theta, basis, precision),
        { substeps, staySteps: 0, precision }
      );
      statuses[s] = res.status;
      J[s] = res.cost;
      H[s] = res.harmonicCost;
      sumH += res.harmonicCost;
      if (res.status === "arrived") arrivalCount++;
      else if (res.status === "exit" || res.status === "collision") exitCount++;
      else if (res.status === "timeout") timeoutCount++;
      else invalidCount++;
      const r = effectiveLabels[s];
      if (r >= 0 && r < R) {
        regSum[r] += res.harmonicCost;
        regCnt[r]++;
      }
    }
    const globalH = sumH / selectionCount;
    const regionalH = new Float64Array(R);
    for (let r = 0; r < R; r++) {
      regionalH[r] = regCnt[r] > 0 ? regSum[r] / regCnt[r] : globalH;
    }
    return {
      statuses,
      J,
      H,
      globalH,
      regionalH,
      arrivalCount,
      exitCount,
      timeoutCount,
      invalidCount,
    };
  };

  // Conjunto de exclusão: política inicial, todas as campeãs promovidas e campeã final C
  const excludedSigs = new Map();
  const champSig = computeFunctionalSignature(finalTheta, basis, m, selectionStates, selectionCount, 64, spec);
  if (!champSig) throw new RangeError("Assinatura funcional inválida para a campeã final");
  signatureSetAdd(excludedSigs, champSig);

  const hist = archiveSnapshot.historicalChampionThetas || [];
  for (const hTheta of hist) {
    const sig = computeFunctionalSignature(hTheta, basis, m, selectionStates, selectionCount, 64, spec);
    if (sig) signatureSetAdd(excludedSigs, sig);
  }

  // Avaliar campeã C
  const champEval = evalOnSelection(finalTheta);
  if (champEval.invalidCount > 0) {
    throw new RangeError("Campeã final produziu estados ou ações inválidos na seleção");
  }

  // Filtrar população avaliada antes do último cruzamento (excluindo sondas constantes finais)
  const P = archiveSnapshot.policies;
  const constTail = archiveSnapshot.constantTailCount ?? 2;
  const poolLimit = Math.max(0, P - constTail);
  const seenCandidates = new Map();
  const eligible = [];
  const rejectedStats = {
    constantTailExcluded: P - poolLimit,
    invalidWeightsOrSig: 0,
    historicalChampionDup: 0,
    candidateDup: 0,
    exitOrInvalidOnSelection: 0,
  };

  if (!partition.disabledReason && R > 0) {
    for (let p = 0; p < poolLimit; p++) {
      const pTheta = archiveSnapshot.lastEvaluatedTheta.subarray(p * actorLen, (p + 1) * actorLen);
      const sig = computeFunctionalSignature(pTheta, basis, m, selectionStates, selectionCount, 64, spec);
      if (!sig) {
        rejectedStats.invalidWeightsOrSig++;
        continue;
      }
      if (signatureSetHas(excludedSigs, sig)) {
        rejectedStats.historicalChampionDup++;
        continue;
      }
      if (!signatureSetAdd(seenCandidates, sig)) {
        rejectedStats.candidateDup++;
        continue;
      }
      const ev = evalOnSelection(pTheta);
      // Adendo do supervisor + Seção 6.3: rejeitar especialistas inválidos ou com saída do domínio
      if (ev.invalidCount > 0 || ev.exitCount > 0) {
        rejectedStats.exitOrInvalidOnSelection++;
        continue;
      }
      eligible.push({
        popIndex: p,
        id: `S${p}`,
        theta: Float32Array.from(pTheta),
        sigHash: sig.hash,
        globalH: ev.globalH,
        regionalH: ev.regionalH,
        arrivalCount: ev.arrivalCount,
        timeoutCount: ev.timeoutCount,
      });
    }
  }

  // Extrair melhor especialista por região e deduplicar em ordem estável
  const archivedActors = [
    {
      id: "C",
      popIndex: -1,
      theta: Float32Array.from(finalTheta),
      sigHash: champSig.hash,
      globalH: champEval.globalH,
      regionalH: champEval.regionalH,
    },
  ];
  const leader = new Uint32Array(R);
  const withChamp = new Uint32Array(R);
  const popToArchiveIdx = new Map();

  if (eligible.length > 0 && R > 0) {
    for (let r = 0; r < R; r++) {
      // Ordenar ascendentemente por regionalH[r] (14 casas), depois globalH (14 casas), depois índice estável
      let best = eligible[0];
      for (let i = 1; i < eligible.length; i++) {
        const cand = eligible[i];
        const dr = round14(cand.regionalH[r]) - round14(best.regionalH[r]);
        if (dr < 0) {
          best = cand;
        } else if (dr === 0) {
          const dg = round14(cand.globalH) - round14(best.globalH);
          if (dg < 0) best = cand;
        }
      }
      let arcIdx = popToArchiveIdx.get(best.popIndex);
      if (arcIdx === undefined) {
        arcIdx = archivedActors.length;
        popToArchiveIdx.set(best.popIndex, arcIdx);
        archivedActors.push(best);
      }
      leader[r] = arcIdx;
    }
  }

  // Calcular withChamp[r]: vencedor da média regional entre todos os arquivados (incluindo C)
  for (let r = 0; r < R; r++) {
    let bestIdx = 0;
    for (let a = 1; a < archivedActors.length; a++) {
      const dr =
        round14(archivedActors[a].regionalH[r]) -
        round14(archivedActors[bestIdx].regionalH[r]);
      if (dr < 0) {
        bestIdx = a;
      } else if (dr === 0) {
        const dg =
          round14(archivedActors[a].globalH) -
          round14(archivedActors[bestIdx].globalH);
        if (dg < 0) bestIdx = a;
      }
    }
    withChamp[r] = bestIdx;
  }

  const A = archivedActors.length;
  const thetaPacked = new Float32Array(A * actorLen);
  const globalH = new Float64Array(A);
  const regionalH = new Float64Array(A * R);
  const actorIds = new Array(A);
  for (let a = 0; a < A; a++) {
    actorIds[a] = archivedActors[a].id;
    thetaPacked.set(archivedActors[a].theta, a * actorLen);
    globalH[a] = archivedActors[a].globalH;
    for (let r = 0; r < R; r++) {
      regionalH[a * R + r] = archivedActors[a].regionalH[r];
    }
  }

  return {
    schema: ARCHIVE_SCHEMA,
    spec: isUserAstSpec(spec) ? spec : { ...spec },
    specHash: computeSpecHash(spec),
    basis: {
      basisType: basis.basisType,
      d: basis.d,
      H: basis.H,
      B: basis.B,
      params: Float32Array.from(basis.params),
    },
    basisHash: computeBasisHash(basis),
    actorCount: A,
    actorIds,
    theta: thetaPacked,
    regionCount: R,
    centers: partition.centers,
    regionCounts: partition.counts,
    leader,
    withChamp,
    globalH,
    regionalH,
    diagnostics: {
      selectionCount,
      outsideTargetCount: partition.outsideCount,
      disabledReason: partition.disabledReason,
      eligibleSpecialistsCount: eligible.length,
      rejectedStats,
      championSelectionArrivals: champEval.arrivalCount,
      championSelectionExits: champEval.exitCount,
      championSelectionTimeouts: champEval.timeoutCount,
    },
  };
}

export function getArchiveActorTheta(archive, actorIdx) {
  const actorLen = archive.basis.B * archive.spec.m;
  return archive.theta.subarray(actorIdx * actorLen, (actorIdx + 1) * actorLen);
}

/**
 * Serializa o arquivo congelado em objeto JSON seguro (sem NaN ou Infinity).
 */
export function serializeArchive(archive) {
  const safeNum = (v) => (Number.isFinite(v) ? v : null);
  return {
    schema: archive.schema,
    spec: isUserAstSpec(archive.spec) ? serializeUserProblemSpec(archive.spec) : archive.spec,
    specHash: archive.specHash,
    basis: {
      basisType: archive.basis.basisType,
      d: archive.basis.d,
      H: archive.basis.H,
      B: archive.basis.B,
      params: Array.from(archive.basis.params, safeNum),
    },
    basisHash: archive.basisHash,
    actorCount: archive.actorCount,
    actorIds: archive.actorIds.slice(),
    theta: Array.from(archive.theta, safeNum),
    regionCount: archive.regionCount,
    centers: Array.from(archive.centers, safeNum),
    regionCounts: Array.from(archive.regionCounts),
    leader: Array.from(archive.leader),
    withChamp: Array.from(archive.withChamp),
    globalH: Array.from(archive.globalH, safeNum),
    regionalH: Array.from(archive.regionalH, safeNum),
    diagnostics: archive.diagnostics,
  };
}

/**
 * Reconstrói o arquivo congelado a partir de JSON validando hashes, dimensões e finitude.
 */
export function deserializeArchive(jsonObj) {
  if (!jsonObj || jsonObj.schema !== ARCHIVE_SCHEMA) {
    throw new RangeError(`Schema inválido: ${jsonObj?.schema}`);
  }
  const checkNumArray = (arr, name, expectedLen) => {
    if (!Array.isArray(arr) || (expectedLen !== undefined && arr.length !== expectedLen)) {
      throw new RangeError(`${name} com dimensão inválida na recarga do arquivo`);
    }
    for (let i = 0; i < arr.length; i++) {
      if (typeof arr[i] !== "number" || !Number.isFinite(arr[i])) {
        throw new RangeError(`${name}[${i}] não finito na recarga do arquivo`);
      }
    }
  };
  if (!Array.isArray(jsonObj.actorIds) || jsonObj.actorIds[0] !== "C") {
    throw new RangeError("actorIds inválido: índice 0 deve ser 'C'");
  }
  checkNumArray(jsonObj.basis?.params, "basis.params");
  const basis = {
    basisType: jsonObj.basis.basisType,
    d: jsonObj.basis.d,
    H: jsonObj.basis.H,
    B: jsonObj.basis.B,
    params: Float32Array.from(jsonObj.basis.params),
  };
  const spec =
    jsonObj.spec && jsonObj.spec.kind === "user_ast"
      ? deserializeUserProblemSpec(jsonObj.spec)
      : { ...jsonObj.spec };
  if (computeSpecHash(spec) !== jsonObj.specHash) {
    throw new RangeError("specHash divergente na recarga do arquivo");
  }
  if (computeBasisHash(basis) !== jsonObj.basisHash) {
    throw new RangeError("basisHash divergente na recarga do arquivo");
  }
  const expectedThetaLen = jsonObj.actorCount * basis.B * spec.m;
  checkNumArray(jsonObj.theta, "theta", expectedThetaLen);
  const theta = Float32Array.from(jsonObj.theta);
  const expectedCentersLen = jsonObj.regionCount * spec.d;
  checkNumArray(jsonObj.centers, "centers", expectedCentersLen);
  const centers = Float64Array.from(jsonObj.centers);
  checkNumArray(jsonObj.leader, "leader", jsonObj.regionCount);
  checkNumArray(jsonObj.withChamp, "withChamp", jsonObj.regionCount);
  for (let r = 0; r < jsonObj.regionCount; r++) {
    if (jsonObj.leader[r] < 0 || jsonObj.leader[r] >= jsonObj.actorCount) {
      throw new RangeError(`leader[${r}] fora do intervalo`);
    }
    if (jsonObj.withChamp[r] < 0 || jsonObj.withChamp[r] >= jsonObj.actorCount) {
      throw new RangeError(`withChamp[${r}] fora do intervalo`);
    }
  }
  return {
    schema: jsonObj.schema,
    spec,
    specHash: jsonObj.specHash,
    basis,
    basisHash: jsonObj.basisHash,
    actorCount: jsonObj.actorCount,
    actorIds: jsonObj.actorIds.slice(),
    theta,
    regionCount: jsonObj.regionCount,
    centers,
    regionCounts: Uint32Array.from(jsonObj.regionCounts),
    leader: Uint32Array.from(jsonObj.leader),
    withChamp: Uint32Array.from(jsonObj.withChamp),
    globalH: Float64Array.from(jsonObj.globalH),
    regionalH: Float64Array.from(jsonObj.regionalH),
    diagnostics: jsonObj.diagnostics,
  };
}
