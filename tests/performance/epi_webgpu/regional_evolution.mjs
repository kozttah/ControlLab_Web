/**
 * Evolução regional com 3 papéis (N4 / WP-EPI-21).
 *
 * Implementa a Seção 6 do roteiro `neon_epi_mono` (kozttah/pesquisa @ 71a1c61)
 * como módulo experimental separado, preservando integralmente o `solveMeshfreeEPI`
 * (EPI-16) como braço controle:
 *  - Papel 1: Campeã global C com promoção estrita (L <= eta*G, G - L > 1e-12, lostArrivals === 0, 0 saídas/inválidos);
 *  - Papel 2: K-1 especialistas secundários protegidos por rodízio regional (`R8`), global (`Top`) ou rótulos embaralhados (`Perm8`);
 *  - Papel 3: População comum com aceitação térmica (D = max(0, L - 0.1*G), resfriamento geométrico T0=0.005 -> 0.00005 ou T=0);
 *  - Doação 20/10/70 (C / secundários / comuns), alternância cruzamento Bellman projetado vs aritmético e mutação gaussiana limitada (±4).
 */
import {
  MESHFREE_PROBLEMS,
  createSharedBasis,
  buildProjectionMatrix,
  buildInitialTheta,
  sampleStates,
} from "./meshfree.mjs";
import {
  buildMaxMinRegions,
  buildPermutedRegionLabels,
  computeFunctionalSignature,
  buildFrozenArchive,
} from "./mono_archive.mjs";
import {
  evalBasisFP32,
  evalPolicyStrictF64,
  evalPolicyStrictF32,
  integrateControlPeriodStrict,
  evaluateTrajectoryStrict,
  isInTargetStrict,
} from "./strict_rollout.mjs";

const f32 = Math.fround;

function makeRng(seed) {
  let s = seed >>> 0 || 1;
  return () => {
    s = (s + 0x6d2b79f5) | 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function randn(rng) {
  const u1 = Math.max(1e-12, rng());
  const u2 = rng();
  return Math.sqrt(-2 * Math.log(u1)) * Math.cos(2 * Math.PI * u2);
}

function round14(v) {
  return Math.round(v * 1e14) / 1e14;
}

function sigEqual(a, b) {
  if (a.hash !== b.hash || a.quantized.length !== b.quantized.length) return false;
  for (let i = 0; i < a.quantized.length; i++) {
    if (a.quantized[i] !== b.quantized[i]) return false;
  }
  return true;
}

function sigSetHas(map, sig) {
  const arr = map.get(sig.hash);
  if (!arr) return false;
  for (const s of arr) if (sigEqual(s, sig)) return true;
  return false;
}

function sigSetAdd(map, sig) {
  let arr = map.get(sig.hash);
  if (!arr) {
    arr = [];
    map.set(sig.hash, arr);
  }
  for (const s of arr) if (sigEqual(s, sig)) return false;
  arr.push(sig);
  return true;
}

export function pairedLG(parentH, parentStatus, childH, childStatus) {
  const n = parentH.length;
  let losses = 0;
  let gains = 0;
  let lostArrivals = 0;
  for (let i = 0; i < n; i++) {
    const d = childH[i] - parentH[i];
    if (d > 0) losses += d;
    else gains += -d;
    if (parentStatus[i] === "arrived" && childStatus[i] !== "arrived") {
      lostArrivals++;
    }
  }
  return { L: losses / n, G: gains / n, lostArrivals };
}

function buildConstantProbes(B, m) {
  const pNeg = new Float32Array(B * m);
  const pPos = new Float32Array(B * m);
  for (let c = 0; c < m; c++) {
    pNeg[c] = -1.0; // bias term b=0
    pPos[c] = 1.0;
  }
  return [pNeg, pPos];
}

function fitCriticForActor(Mproj, B, selectionH) {
  const n = selectionH.length;
  const w = new Float32Array(B);
  for (let b = 0; b < B; b++) {
    let acc = 0;
    const off = b * n;
    for (let s = 0; s < n; s++) acc += Mproj[off + s] * selectionH[s];
    w[b] = f32(acc);
  }
  return w;
}

function evalCriticSingleFP32(basis, w, x) {
  const phi = evalBasisFP32(x, basis);
  let s = 0;
  for (let b = 0; b < basis.B; b++) s = f32(s + f32(phi[b] * w[b]));
  return Number.isFinite(s) ? Math.max(0, Math.min(1, s)) : 1.0;
}

/**
 * Operador de Bellman sobre a envoltória dos críticos de um conjunto de pais `parentThetas`/`parentWs`
 * nos pontos de colocação `collocStates`, seguido de projeção regularizada Mproj * U*.
 */
function bellmanEnvelopeProject(spec, basis, Mproj, collocStates, Ncolloc, parentThetas, parentWs) {
  const { d, m, targetRadius } = spec;
  const B = basis.B;
  const Ustar = new Float64Array(Ncolloc * m);
  const x = new Float64Array(d);

  for (let i = 0; i < Ncolloc; i++) {
    for (let k = 0; k < d; k++) x[k] = collocStates[i * d + k];
    let bestQ = Infinity;
    let bestU = null;

    for (let p = 0; p < parentThetas.length; p++) {
      const u = evalPolicyStrictF32(x, parentThetas[p], basis, m);
      const stepRes = integrateControlPeriodStrict(spec, x, u, 1, "f32");
      if (stepRes.status !== "ok") continue;
      let wEnv = 0;
      if (!isInTargetStrict(stepRes.next, d, targetRadius)) {
        wEnv = Infinity;
        for (let j = 0; j < parentWs.length; j++) {
          const vj = evalCriticSingleFP32(basis, parentWs[j], stepRes.next);
          if (vj < wEnv) wEnv = vj;
        }
      }
      const g = stepRes.stageCost;
      const a = g * (1 - wEnv);
      const q = (wEnv + a) / (1 + a);
      if (q < bestQ) {
        bestQ = q;
        bestU = u;
      }
    }

    if (!bestU) {
      bestU = evalPolicyStrictF32(x, parentThetas[0], basis, m);
    }
    for (let c = 0; c < m; c++) Ustar[i * m + c] = bestU[c];
  }

  const thetaProj = new Float32Array(B * m);
  for (let b = 0; b < B; b++) {
    const rowOff = b * Ncolloc;
    for (let c = 0; c < m; c++) {
      let acc = 0;
      for (let i = 0; i < Ncolloc; i++) acc += Mproj[rowOff + i] * Ustar[i * m + c];
      thetaProj[b * m + c] = f32(Math.max(-4.0, Math.min(4.0, acc)));
    }
  }
  return thetaProj;
}

function mutateTheta(theta, d, B, m, rate, sigma, rng) {
  const out = Float32Array.from(theta);
  for (let b = 0; b < B; b++) {
    const scale = b >= 1 + d ? 0.5 * sigma : sigma;
    for (let c = 0; c < m; c++) {
      if (rng() < rate) {
        const v = out[b * m + c] + scale * randn(rng);
        out[b * m + c] = f32(Math.max(-4.0, Math.min(4.0, v)));
      }
    }
  }
  return out;
}

function arithmeticCrossover(thetaA, thetaB, rng) {
  const alpha = rng();
  const out = new Float32Array(thetaA.length);
  for (let i = 0; i < thetaA.length; i++) {
    out[i] = f32(alpha * thetaA[i] + (1 - alpha) * thetaB[i]);
  }
  return out;
}

function blendTheta(thetaNew, thetaOld, alpha) {
  const out = new Float32Array(thetaNew.length);
  for (let i = 0; i < thetaNew.length; i++) {
    out[i] = f32(alpha * thetaNew[i] + (1 - alpha) * thetaOld[i]);
  }
  return out;
}

/**
 * Executa treino mono-objetivo com evolução de 3 papéis (N4).
 */
export function trainRegionalEvolution({
  problem = "coupled_6x2",
  basisType = "elm",
  hiddenUnits = 24,
  policies = 32,
  protectedSlots = null, // default: max(1, round(0.05 * (P - 2)))
  generations = 8,
  collocationPoints = 96,
  trainSelectionPoints = 96,
  seed = 12345,
  selectionSeed = 318731,
  rate = 0.2,
  sigma = 0.25,
  ridge = 1e-3,
  roleMode = "R8", // "R8" | "Top" | "Perm8"
  etaChamp = 0.01,
  etaCommon = 0.1,
  T0 = 0.005, // 0 para controle determinístico
  donorProbs = [0.2, 0.1, 0.7], // [C, secundários, comuns]
  substeps = 4,
  precision = "f32",
  maxRegions = 8,
  minOccupancy = 8,
} = {}) {
  const tStart = performance.now();
  const spec = typeof problem === "string" ? MESHFREE_PROBLEMS[problem] : problem;
  if (!spec) throw new RangeError(`Problema desconhecido: ${problem}`);
  if (!["R8", "Top", "Perm8"].includes(roleMode)) {
    throw new RangeError(`roleMode inválido: ${roleMode}`);
  }

  const { d, m } = spec;
  const basis = createSharedBasis(d, hiddenUnits, basisType, seed);
  const B = basis.B;
  const actorLen = B * m;
  const Pe = policies - 2;
  if (Pe < 3) throw new RangeError("policies deve ser >= 5");
  const K =
    protectedSlots !== null
      ? Math.min(Pe - 1, Math.max(1, protectedSlots))
      : Math.min(Pe - 1, Math.max(1, Math.floor(0.05 * Pe + 0.5)));

  const rng = makeRng(seed ^ 0x4e34a1f);
  const collocStates = sampleStates(d, collocationPoints, seed ^ 0x1111, 0.85, spec.targetRadius);
  const trainSelStates = sampleStates(d, trainSelectionPoints, selectionSeed ^ 0x2222, 0.85, spec.targetRadius);
  const { MprojF32: MprojColloc } = buildProjectionMatrix(collocStates, collocationPoints, basis, ridge);
  const { MprojF32: MprojSel } = buildProjectionMatrix(trainSelStates, trainSelectionPoints, basis, ridge);

  const partition = buildMaxMinRegions(spec, trainSelStates, trainSelectionPoints, {
    maxRegions,
    minOccupancy,
  });
  const R = partition.regionCount;
  const effectiveLabels =
    roleMode === "Perm8" ? buildPermutedRegionLabels(partition.labels, seed) : partition.labels;

  const probes = buildConstantProbes(B, m);
  let dynamicsRollouts = 0;

  const evalActorOnTrainSel = (theta) => {
    const H = new Float64Array(trainSelectionPoints);
    const statuses = new Array(trainSelectionPoints);
    let arrivals = 0;
    let exits = 0;
    let invalids = 0;
    let sumH = 0;
    let sumJ = 0;
    const regSum = new Float64Array(R);
    const regCnt = new Uint32Array(R);
    const x = new Float64Array(d);

    for (let s = 0; s < trainSelectionPoints; s++) {
      for (let k = 0; k < d; k++) x[k] = trainSelStates[s * d + k];
      const res = evaluateTrajectoryStrict(
        spec,
        x,
        (st) =>
          precision === "f32"
            ? evalPolicyStrictF32(st, theta, basis, m)
            : evalPolicyStrictF64(st, theta, basis, m),
        { substeps, staySteps: 0, precision }
      );
      dynamicsRollouts++;
      statuses[s] = res.status;
      H[s] = res.harmonicCost;
      sumH += res.harmonicCost;
      if (res.status === "arrived") {
        arrivals++;
        sumJ += res.cost;
      } else if (res.status === "exit" || res.status === "collision") {
        exits++;
      } else if (res.status === "invalid") {
        invalids++;
      }
      const r = effectiveLabels[s];
      if (r >= 0 && r < R) {
        regSum[r] += res.harmonicCost;
        regCnt[r]++;
      }
    }

    const globalH = sumH / trainSelectionPoints;
    const regionalH = new Float64Array(R);
    for (let r = 0; r < R; r++) {
      regionalH[r] = regCnt[r] > 0 ? regSum[r] / regCnt[r] : globalH;
    }
    const sig = computeFunctionalSignature(theta, basis, m, trainSelStates, trainSelectionPoints, 64);
    const w = fitCriticForActor(MprojSel, B, H);
    return {
      theta: Float32Array.from(theta),
      w,
      H,
      statuses,
      globalH,
      meanPhysical: arrivals > 0 ? sumJ / arrivals : Infinity,
      regionalH,
      arrivals,
      exits,
      invalids,
      sig,
    };
  };

  // Inicialização idêntica a meshfree.mjs (índice 0 = controlador estabilizante inicial)
  const initPop = buildInitialTheta(spec, B, policies, seed, 1.0);
  const initialTheta = initPop.subarray(0, actorLen).slice();
  const pop = new Array(Pe);
  for (let p = 0; p < Pe; p++) {
    pop[p] = evalActorOnTrainSel(initPop.subarray(p * actorLen, (p + 1) * actorLen));
  }

  // Campeã inicial e lista de exclusão de campeãs históricas
  let champ = pop[0];
  let initialChampionSubstitutions = 0;
  let initialChampLG = null;
  const historicalChampionThetas = [Float32Array.from(initialTheta)];
  const excludedSigs = new Map();
  if (champ.sig) sigSetAdd(excludedSigs, champ.sig);

  // Avaliar se algum indivíduo inicial já supera estritamente a inicial
  for (let p = 1; p < Pe; p++) {
    const cand = pop[p];
    if (cand.invalids > 0 || cand.exits > 0) continue;
    const lg = pairedLG(champ.H, champ.statuses, cand.H, cand.statuses);
    if (lg.lostArrivals === 0 && lg.L <= etaChamp * lg.G + 1e-14 && lg.G - lg.L > 1e-12) {
      champ = cand;
      initialChampionSubstitutions++;
      initialChampLG = lg;
    }
  }
  if (champ !== pop[0]) {
    historicalChampionThetas.push(Float32Array.from(champ.theta));
    if (champ.sig) sigSetAdd(excludedSigs, champ.sig);
  }

  // Organizar slots iniciais: [0] = champ, [1..K-1] = secundários, [K..Pe-1] = comuns
  const selectSecondaries = (pool, genIdx) => {
    const maxSec = K - 1;
    if (maxSec <= 0) return [];
    const seen = new Map();
    const eligible = [];
    for (let i = 0; i < pool.length; i++) {
      const ind = pool[i];
      if (!ind.sig || ind.invalids > 0 || ind.exits > 0) continue;
      if (sigSetHas(excludedSigs, ind.sig)) continue;
      if (!sigSetAdd(seen, ind.sig)) continue;
      eligible.push(ind);
    }
    const chosen = [];
    const used = new Set();

    if (roleMode === "Top" || R <= 0) {
      const sorted = eligible
        .slice()
        .sort((a, b) => round14(a.globalH) - round14(b.globalH));
      for (const ind of sorted) {
        if (chosen.length >= maxSec) break;
        chosen.push(ind);
      }
      return chosen;
    }

    // Rodízio regional R8 / Perm8: início em (seed % 4 + t + 1) % R
    const startR = (seed % 4 + genIdx + 1) % R;
    for (let slot = 0; slot < maxSec; slot++) {
      const r = (startR + slot) % R;
      let best = null;
      for (const ind of eligible) {
        if (used.has(ind)) continue;
        if (!best) {
          best = ind;
          continue;
        }
        const dr = round14(ind.regionalH[r]) - round14(best.regionalH[r]);
        if (dr < 0 || (dr === 0 && round14(ind.globalH) < round14(best.globalH))) {
          best = ind;
        }
      }
      if (!best) break;
      used.add(best);
      chosen.push(best);
    }
    return chosen;
  };

  let secondaries = selectSecondaries(pop, 0);
  let commons = pop.filter((ind) => ind !== champ && !secondaries.includes(ind));
  const history = [];

  for (let t = 0; t < generations; t++) {
    const T = T0 > 0 ? T0 * 0.01 ** (t / Math.max(1, generations - 1)) : 0;
    const frozenChamp = champ;
    const frozenSec = secondaries.slice();
    const frozenCommons = commons.slice();
    const frozenAll = [frozenChamp, ...frozenSec, ...frozenCommons];
    const keff = 1 + frozenSec.length;

    // 1. Escolher doadores (20/10/70; transfere 10% para comuns se não houver secundários)
    const pickDonor = () => {
      const u = rng();
      const pC = donorProbs[0];
      const pSec = frozenSec.length > 0 ? donorProbs[1] : 0;
      if (u < pC) return frozenChamp;
      if (u < pC + pSec) return frozenSec[Math.floor(rng() * frozenSec.length)];
      if (frozenCommons.length > 0) return frozenCommons[Math.floor(rng() * frozenCommons.length)];
      return frozenChamp;
    };

    // 2. Propor 1 filho para cada posição evolutiva
    const children = new Array(frozenAll.length);
    for (let i = 0; i < frozenAll.length; i++) {
      const parent = frozenAll[i];
      const donor = pickDonor();
      let childTheta;
      if (i % 2 === 1) {
        // Cruzamento por Policy/Value Switching de 2 pais + projeção
        childTheta = bellmanEnvelopeProject(
          spec,
          basis,
          MprojColloc,
          collocStates,
          collocationPoints,
          [parent.theta, donor.theta],
          [parent.w, donor.w]
        );
      } else {
        childTheta = arithmeticCrossover(parent.theta, donor.theta, rng);
      }
      childTheta = mutateTheta(childTheta, d, B, m, rate, sigma, rng);
      children[i] = evalActorOnTrainSel(childTheta);
    }

    // 3. Desafiantes globais adicionais: projeção Bellman global (incluindo sondas constantes) + 0.5 / 0.25
    const probeW0 = new Float32Array(B).fill(1.0);
    const globalThetas = [...frozenAll.map((a) => a.theta), probes[0], probes[1]];
    const globalWs = [...frozenAll.map((a) => a.w), probeW0, probeW0];
    const projRawTheta = bellmanEnvelopeProject(
      spec,
      basis,
      MprojColloc,
      collocStates,
      collocationPoints,
      globalThetas,
      globalWs
    );
    const globalChallengers = [
      evalActorOnTrainSel(projRawTheta),
      evalActorOnTrainSel(blendTheta(projRawTheta, frozenChamp.theta, 0.5)),
      evalActorOnTrainSel(blendTheta(projRawTheta, frozenChamp.theta, 0.25)),
    ];

    // 4. Desafio da Campeã C (todas as propostas + globais desafiam a mesma frozenChamp)
    let bestChampCand = null;
    let bestChampGain = -Infinity;
    let bestChampLG = null;
    const allChallengers = [...children, ...globalChallengers];
    for (let i = 0; i < allChallengers.length; i++) {
      const cand = allChallengers[i];
      if (cand.invalids > 0 || cand.exits > 0) continue;
      const lg = pairedLG(frozenChamp.H, frozenChamp.statuses, cand.H, cand.statuses);
      if (lg.lostArrivals === 0 && lg.L <= etaChamp * lg.G + 1e-14 && lg.G - lg.L > 1e-12) {
        const net = lg.G - lg.L;
        if (net > bestChampGain) {
          bestChampGain = net;
          bestChampCand = cand;
          bestChampLG = lg;
        }
      }
    }

    let promoted = false;
    if (bestChampCand) {
      champ = bestChampCand;
      promoted = true;
      historicalChampionThetas.push(Float32Array.from(champ.theta));
      if (champ.sig) sigSetAdd(excludedSigs, champ.sig);
    }

    // 5. Atualizar K-1 secundários protegidos na união de pais e filhos
    const unionPool = [...frozenAll, ...children];
    secondaries = selectSecondaries(unionPool, t + 1);

    // 6. Atualizar população comum (cada comum desafia o próprio pai congelado)
    const nextCommons = [];
    let meritAdmissions = 0;
    let thermalAdmissions = 0;
    let commonViolations = 0;
    const commonStart = keff;
    for (let idx = 0; idx < frozenCommons.length; idx++) {
      const parent = frozenCommons[idx];
      const child = children[commonStart + idx];
      if (child.invalids > 0 || child.exits > 0) {
        nextCommons.push(parent);
        continue;
      }
      const lg = pairedLG(parent.H, parent.statuses, child.H, child.statuses);
      const D = Math.max(0, lg.L - etaCommon * lg.G - 1e-14);
      if (D === 0) {
        nextCommons.push(child);
        meritAdmissions++;
      } else {
        commonViolations++;
        if (T > 0) {
          const draw = Math.max(1e-12, Math.min(1 - 1e-12, rng()));
          if (D <= -T * Math.log(draw)) {
            nextCommons.push(child);
            thermalAdmissions++;
          } else {
            nextCommons.push(parent);
          }
        } else {
          nextCommons.push(parent);
        }
      }
    }
    // Se faltaram secundários, preencher vagas liberadas com comuns preservados
    while (1 + secondaries.length + nextCommons.length < Pe && frozenAll.length > 0) {
      nextCommons.push(frozenAll[nextCommons.length % frozenAll.length]);
    }
    commons = nextCommons.slice(0, Pe - 1 - secondaries.length);

    // Diversidade funcional da nova geração
    const divSet = new Map();
    const newGen = [champ, ...secondaries, ...commons];
    let distinctCount = 0;
    for (const ind of newGen) {
      if (ind.sig && sigSetAdd(divSet, ind.sig)) distinctCount++;
    }

    history.push({
      generation: t,
      T,
      promoted,
      champGlobalH: champ.globalH,
      champMeanPhysical: champ.meanPhysical,
      champLG: bestChampLG,
      effectiveK: 1 + secondaries.length,
      meritAdmissions,
      thermalAdmissions,
      commonViolations,
      diversityRatio: distinctCount / newGen.length,
    });
  }

  // Empacotar população final avaliada no formato compatível com buildFrozenArchive (N1)
  const finalPop = [champ, ...secondaries, ...commons];
  const lastEvaluatedTheta = new Float32Array(policies * actorLen);
  for (let p = 0; p < finalPop.length; p++) {
    lastEvaluatedTheta.set(finalPop[p].theta, p * actorLen);
  }
  lastEvaluatedTheta.set(probes[0], Pe * actorLen);
  lastEvaluatedTheta.set(probes[1], (Pe + 1) * actorLen);

  const generationalPromotions = history.filter((h) => h.promoted).length;
  return {
    problem: spec.name,
    basisType,
    roleMode,
    T0,
    etaChamp,
    policies,
    K,
    generations,
    seed,
    selectionSeed,
    dynamicsRollouts,
    elapsedMs: performance.now() - tStart,
    basis,
    initialTheta,
    finalTheta: Float32Array.from(champ.theta),
    archiveSnapshot: {
      lastEvaluatedTheta,
      lastEvaluatedW: null,
      historicalChampionThetas,
      initialPopulationTheta: Float32Array.from(initPop),
      collocationStates: Float32Array.from(collocStates),
      validationStates: Float32Array.from(trainSelStates),
      projectionMatrixShape: [B, collocationPoints],
      ridge,
      rate,
      sigma,
      policies,
      constantTailCount: 2,
    },
    initialChampionSubstitutions,
    initialChampLG,
    generationalPromotions,
    promotionsCount: generationalPromotions,
    totalChampionChanges: initialChampionSubstitutions + generationalPromotions,
    history,
  };
}
