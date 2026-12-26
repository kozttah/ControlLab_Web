// EPI-09 · Meshfree EPI on WebGPU for high-dimensional systems (6 to 20 states).
// Uses shared basis matrices (ELM or fixed-antecedent Takagi-Sugeno RBF) across the entire population
// so policy evaluation, ridge projection, Policy Switching, and elite projection run as batched GPU ops.
// Strictly research-only inside tests/performance/epi_webgpu/.
import {
  createUserProblemSpec,
  isUserAstSpec,
  buildUserMeshfreeCommonWGSL,
  buildUserInitialTheta,
  sampleUserStates,
} from "./user_problem_contract.mjs";

export const MESHFREE_PROBLEMS = {
  coupled_6x2: {
    name: "coupled_6x2",
    d: 6, m: 2, chainMode: 0,
    dt: 0.12, targetRadius: 0.25,
    costMode: 1, costParams: [0.4, 0.35, 0.2], // c0 + q*||x||^2/d + ru*||u||^2/m
    horizonSteps: 80,
  },
  undamped_6x3: {
    name: "undamped_6x3",
    d: 6, m: 3, chainMode: 1,
    dt: 0.1, targetRadius: 0.28,
    costMode: 1, costParams: [0.3, 0.4, 0.25],
    horizonSteps: 90,
  },
  coupled_12x4: {
    name: "coupled_12x4",
    d: 12, m: 4, chainMode: 0,
    dt: 0.12, targetRadius: 0.28,
    costMode: 1, costParams: [0.4, 0.35, 0.2],
    horizonSteps: 80,
  },
  coupled_20x4: {
    name: "coupled_20x4",
    d: 20, m: 4, chainMode: 0,
    dt: 0.12, targetRadius: 0.32,
    costMode: 1, costParams: [0.4, 0.35, 0.2],
    horizonSteps: 90,
  },
};

export const MESHFREE_LIMITS = {
  minStateDim: 6,
  maxStateDim: 20,
  minControlDim: 1,
  maxControlDim: 8,
  maxTsHiddenUnits: 96,
  maxValidationPoints: 40000, // guarantees no u32 overflow in counts[4] (40000 * 100 * 1000 = 4e9 < 2^32-1)
};

export const MESHFREE_KERNEL_VERSION = "epi16-bellman-envelope-v1";

export function estimateMeshfreeBytes({ d, m, N, B, P, Nval }) {
  const X = 4 * N * d;
  const Xval = 4 * Nval * d;
  const Phi = 4 * N * B;
  const Mproj = 4 * B * N;
  const basisParams = 4 * Math.max(1, B - 1 - d) * (d + 1);
  const Theta = 2 * (4 * P * B * m); // ping-pong populations
  const W = 2 * (4 * P * B);         // ping-pong value weights
  const Y = 4 * N * P;               // Bellman targets
  const candTheta = 4 * B * m;
  const incTheta = 4 * B * m;
  const candW = 2 * (4 * B);         // ping-pong candidate W
  const candY = 4 * N;
  const targetU = 4 * N * m;
  const bestV = 4 * N;
  const fitness = 4 * P;
  const nSwitchSlots = Math.max(1, Math.floor((P - 2) / 2));
  const childTargetU = 4 * nSwitchSlots * N * m;
  const childSwitchTheta = 4 * nSwitchSlots * B * m;
  // Temporary readback staging peak during generation diagnostics (popW + candW + targetU + candTheta)
  const staging = 4 * P * B + 4 * B + 4 * N * m + 4 * B * m;
  const uniformsAndCounters = 368; // 64*3 + 16*3 + 64 + 16 + 4 + 4 + 20 + 20
  return X + Xval + Phi + Mproj + basisParams + Theta + W + Y
    + candTheta + incTheta + candW + candY + targetU + bestV + fitness
    + childTargetU + childSwitchTheta + staging + uniformsAndCounters;
}

// Deterministic comparison of physical mean vs harmonic mean (Jensen inversion check).
export function compareMeanCriteria(costsA, costsB) {
  const meanPhys = arr => arr.reduce((s, v) => s + v, 0) / arr.length;
  const meanHarm = arr => arr.reduce((s, v) => s + (Number.isFinite(v) ? v / (1 + v) : 1), 0) / arr.length;
  const physA = meanPhys(costsA), physB = meanPhys(costsB);
  const harmA = meanHarm(costsA), harmB = meanHarm(costsB);
  const physicalWinner = physA < physB ? "A" : (physB < physA ? "B" : "tie");
  const harmonicWinner = harmA < harmB ? "A" : (harmB < harmA ? "B" : "tie");
  return {
    physA, physB, harmA, harmB,
    physicalWinner, harmonicWinner,
    inverted: physicalWinner !== "tie" && harmonicWinner !== "tie" && physicalWinner !== harmonicWinner,
  };
}

// Deterministic LCG PRNG for CPU setup (collocation points, fixed basis weights, validation/test sets).
function makeRng(seed) {
  let st = (seed >>> 0) || 1;
  return () => {
    st = (Math.imul(1664525, st) + 1013904223) >>> 0;
    return (st >>> 8) / 16777216;
  };
}

// Stratified sampling in [-bound, bound]^d: near-target, interior, and outer shell.
export function sampleStates(d, count, seed, bound = 0.85, targetRadius = 0.25) {
  const rng = makeRng(seed);
  const X = new Float32Array(count * d);
  for (let i = 0; i < count; i++) {
    const stratum = i % 10;
    const scale = stratum < 2 ? targetRadius * 1.15
      : stratum < 7 ? bound * 0.72
      : bound;
    for (let k = 0; k < d; k++) {
      X[i * d + k] = (2 * rng() - 1) * scale;
    }
  }
  return X;
}

// Build shared basis parameters:
// basisType === "elm": B = 1 + d + H, features = [1, x_0..x_{d-1}, tanh(W_in x + b_in)]
// basisType === "ts":  B = 1 + d + K, features = [1, x_0..x_{d-1}, normalized Gaussian RBFs at K centers]
export function createSharedBasis(d, H, basisType, seed) {
  const rng = makeRng(seed ^ 0x51f15e3);
  const B = 1 + d + H;
  // Pack as H rows of (d + 1) floats:
  // For ELM: [w_0..w_{d-1}, bias]
  // For TS:  [c_0..c_{d-1}, gamma]
  const params = new Float32Array(Math.max(1, H) * (d + 1));
  const scale = basisType === "elm" ? 1.2 / Math.sqrt(d) : 0.75;
  const gamma = 1.5 / d;
  for (let h = 0; h < H; h++) {
    for (let k = 0; k < d; k++) {
      params[h * (d + 1) + k] = (2 * rng() - 1) * scale;
    }
    params[h * (d + 1) + d] = basisType === "elm" ? (2 * rng() - 1) * 0.4 : gamma;
  }
  return { basisType, d, H, B, params };
}

export function evalBasisF64(x, basis) {
  const { d, H, B, params, basisType } = basis;
  const phi = new Float64Array(B);
  phi[0] = 1.0;
  for (let k = 0; k < d; k++) phi[1 + k] = x[k];
  if (basisType === "elm") {
    for (let h = 0; h < H; h++) {
      const off = h * (d + 1);
      let s = params[off + d];
      for (let k = 0; k < d; k++) s += params[off + k] * x[k];
      phi[1 + d + h] = Math.tanh(s);
    }
  } else {
    let sum = 0;
    const raw = new Float64Array(H);
    let maxLog = -Infinity;
    for (let h = 0; h < H; h++) {
      const off = h * (d + 1);
      const gamma = params[off + d];
      let dist2 = 0;
      for (let k = 0; k < d; k++) {
        const diff = x[k] - params[off + k];
        dist2 += diff * diff;
      }
      const lp = -gamma * dist2;
      raw[h] = lp;
      if (lp > maxLog) maxLog = lp;
    }
    for (let h = 0; h < H; h++) {
      raw[h] = Math.exp(raw[h] - maxLog);
      sum += raw[h];
    }
    const inv = sum > 0 ? 1 / sum : 1 / Math.max(1, H);
    for (let h = 0; h < H; h++) phi[1 + d + h] = raw[h] * inv;
  }
  return phi;
}

// Compute Phi (N x B) and ridge projection operator M_proj = (Phi^T Phi + lambda I)^(-1) Phi^T (B x N) in f64.
export function buildProjectionMatrix(X, N, basis, ridge = 1e-3) {
  const { d, B } = basis;
  const Phi = new Float64Array(N * B);
  const row = new Float64Array(d);
  for (let i = 0; i < N; i++) {
    for (let k = 0; k < d; k++) row[k] = X[i * d + k];
    const p = evalBasisF64(row, basis);
    Phi.set(p, i * B);
  }

  // Gram matrix G = Phi^T Phi + ridge * I (B x B, symmetric positive definite)
  const G = new Float64Array(B * B);
  for (let i = 0; i < N; i++) {
    const off = i * B;
    for (let r = 0; r < B; r++) {
      const pr = Phi[off + r];
      for (let c = r; c < B; c++) {
        G[r * B + c] += pr * Phi[off + c];
      }
    }
  }
  for (let r = 0; r < B; r++) {
    G[r * B + r] += ridge;
    for (let c = 0; c < r; c++) G[r * B + c] = G[c * B + r];
  }

  // Cholesky factorization G = L L^T in f64
  const L = new Float64Array(B * B);
  for (let i = 0; i < B; i++) {
    for (let j = 0; j <= i; j++) {
      let s = G[i * B + j];
      for (let k = 0; k < j; k++) s -= L[i * B + k] * L[j * B + k];
      if (i === j) {
        if (!(s > 0)) throw new Error("Matriz Gram mal condicionada na projeção");
        L[i * B + j] = Math.sqrt(s);
      } else {
        L[i * B + j] = s / L[j * B + j];
      }
    }
  }

  // Solve G * M_proj = Phi^T column-by-column (i = 0..N-1) -> M_proj stored as (B x N) row-major
  const Mproj = new Float32Array(B * N);
  const y = new Float64Array(B);
  const z = new Float64Array(B);
  for (let i = 0; i < N; i++) {
    const off = i * B;
    // Forward solve L y = Phi[i, :]
    for (let r = 0; r < B; r++) {
      let s = Phi[off + r];
      for (let k = 0; k < r; k++) s -= L[r * B + k] * y[k];
      y[r] = s / L[r * B + r];
    }
    // Backward solve L^T z = y
    for (let r = B - 1; r >= 0; r--) {
      let s = y[r];
      for (let k = r + 1; k < B; k++) s -= L[k * B + r] * z[k];
      z[r] = s / L[r * B + r];
    }
    for (let r = 0; r < B; r++) Mproj[r * N + i] = z[r];
  }

  return { PhiF32: Float32Array.from(Phi), MprojF32: Mproj };
}

// ============================================================================
// WGSL Shaders for Batched High-Dimensional Meshfree EPI (d <= 20, m <= 8)
// ============================================================================

const MESHFREE_COMMON = `
struct MFConfig {
  d: u32, m: u32, B: u32, H: u32,
  N: u32, P: u32, basisType: u32, chainMode: u32,
  dt: f32, targetR: f32, c0: f32, qx: f32,
  ru: f32, domainHi: f32, steps: u32, slack: f32,
};

fn in_target(x: ptr<function, array<f32, 20>>, d: u32, r: f32) -> bool {
  for (var k = 0u; k < d; k++) {
    if (abs((*x)[k]) > r) { return false; }
  }
  return true;
}

fn in_domain(x: ptr<function, array<f32, 20>>, d: u32, hi: f32) -> bool {
  for (var k = 0u; k < d; k++) {
    if (abs((*x)[k]) > hi) { return false; }
  }
  return true;
}

// Shared high-dimensional nonlinear coupled dynamics (MEPI-ready).
fn rhs_vec(x: ptr<function, array<f32, 20>>, u: ptr<function, array<f32, 8>>,
           out: ptr<function, array<f32, 20>>, d: u32, m: u32, chainMode: u32) {
  let L = d / m;
  if (chainMode == 1u) {
    // Undamped coupled double integrators: x_{2c}' = x_{2c+1} + 0.08*sin(x_{(2c+2)%d}), x_{2c+1}' = u_c
    for (var c = 0u; c < m; c++) {
      let base = c * 2u;
      let neigh = (base + 2u) % d;
      (*out)[base] = (*x)[base + 1u] + 0.08 * sin((*x)[neigh]);
      (*out)[base + 1u] = (*u)[c];
    }
    return;
  }
  // Damped coupled nonlinear chains of length L (supports 6x2, 12x4, 20x4)
  for (var c = 0u; c < m; c++) {
    let base = c * L;
    let neigh = ((c + 1u) % m) * L;
    for (var j = 0u; j < L - 1u; j++) {
      var coup = 0.0;
      if (j == 0u) { coup = 0.12 * sin((*x)[neigh]); }
      (*out)[base + j] = -0.55 * (*x)[base + j] + 0.55 * (*x)[base + j + 1u] + coup;
    }
    (*out)[base + L - 1u] = -0.55 * (*x)[base + L - 1u] + (*u)[c];
  }
}

fn step_rk2(x: ptr<function, array<f32, 20>>, u: ptr<function, array<f32, 8>>,
            xn: ptr<function, array<f32, 20>>, cfg: MFConfig) -> bool {
  var f0: array<f32, 20>;
  var x1: array<f32, 20>;
  var f1: array<f32, 20>;
  rhs_vec(x, u, &f0, cfg.d, cfg.m, cfg.chainMode);
  for (var k = 0u; k < cfg.d; k++) { x1[k] = (*x)[k] + cfg.dt * f0[k]; }
  if (!in_domain(&x1, cfg.d, cfg.domainHi)) { return false; }
  rhs_vec(&x1, u, &f1, cfg.d, cfg.m, cfg.chainMode);
  for (var k = 0u; k < cfg.d; k++) { (*xn)[k] = (*x)[k] + 0.5 * cfg.dt * (f0[k] + f1[k]); }
  return in_domain(xn, cfg.d, cfg.domainHi);
}

fn cost_rate_fn(x: ptr<function, array<f32, 20>>, u: ptr<function, array<f32, 8>>, cfg: MFConfig) -> f32 {
  var x2 = 0.0;
  for (var k = 0u; k < cfg.d; k++) { x2 += (*x)[k] * (*x)[k]; }
  var u2 = 0.0;
  for (var c = 0u; c < cfg.m; c++) { u2 += (*u)[c] * (*u)[c]; }
  return cfg.c0 + cfg.qx * (x2 / f32(cfg.d)) + cfg.ru * (u2 / f32(cfg.m));
}

fn harmonic_fn(v: f32, g: f32) -> f32 {
  let vc = clamp(v, 0.0, 1.0);
  let a = g * (1.0 - vc);
  return (vc + a) / (1.0 + a);
}
`;

// Batched semi-Lagrangian Bellman backup for all N collocation points x P policies.
const EVAL_STEP_BODY = `
@group(0) @binding(0) var<uniform> cfg: MFConfig;
@group(0) @binding(1) var<storage,read> X: array<f32>;           // N * d
@group(0) @binding(2) var<storage,read> Phi: array<f32>;         // N * B
@group(0) @binding(3) var<storage,read> basisParams: array<f32>; // H * (d + 1)
@group(0) @binding(4) var<storage,read> Theta: array<f32>;       // P * B * m
@group(0) @binding(5) var<storage,read> W: array<f32>;           // P * B
@group(0) @binding(6) var<storage,read_write> Y: array<f32>;     // N * P

fn eval_v_at(x: ptr<function, array<f32, 20>>, p: u32) -> f32 {
  if (in_target(x, cfg.d, cfg.targetR)) { return 0.0; }
  let wOff = p * cfg.B;
  var acc = W[wOff];
  for (var k = 0u; k < cfg.d; k++) { acc += (*x)[k] * W[wOff + 1u + k]; }
  let stride = cfg.d + 1u;
  if (cfg.basisType == 0u) {
    // ELM: tanh(W_in x + b_in)
    for (var h = 0u; h < cfg.H; h++) {
      let bo = h * stride;
      var s = basisParams[bo + cfg.d];
      for (var k = 0u; k < cfg.d; k++) { s += basisParams[bo + k] * (*x)[k]; }
      acc += tanh(s) * W[wOff + 1u + cfg.d + h];
    }
  } else {
    // TS-RBF: normalized Gaussian memberships
    var maxLog = -1e30;
    var logs: array<f32, 96>;
    for (var h = 0u; h < cfg.H; h++) {
      let bo = h * stride;
      let gamma = basisParams[bo + cfg.d];
      var dist2 = 0.0;
      for (var k = 0u; k < cfg.d; k++) {
        let diff = (*x)[k] - basisParams[bo + k];
        dist2 += diff * diff;
      }
      let lp = -gamma * dist2;
      logs[h] = lp;
      maxLog = max(maxLog, lp);
    }
    var sumExp = 0.0;
    var dotW = 0.0;
    for (var h = 0u; h < cfg.H; h++) {
      let e = exp(logs[h] - maxLog);
      sumExp += e;
      dotW += e * W[wOff + 1u + cfg.d + h];
    }
    if (sumExp > 0.0) { acc += dotW / sumExp; }
  }
  return clamp(acc, 0.0, 1.0);
}

@compute @workgroup_size(64)
fn main(@builtin(global_invocation_id) id: vec3u) {
  let idx = id.x;
  if (idx >= cfg.N * cfg.P) { return; }
  let i = idx / cfg.P;
  let p = idx % cfg.P;
  var x: array<f32, 20>;
  for (var k = 0u; k < cfg.d; k++) { x[k] = X[i * cfg.d + k]; }
  if (in_target(&x, cfg.d, cfg.targetR)) {
    Y[idx] = 0.0;
    return;
  }
  // Compute u = clip(Phi[i, :] @ Theta[p, :, :], -1, 1)
  var u: array<f32, 8>;
  let tBase = p * cfg.B * cfg.m;
  let pBase = i * cfg.B;
  for (var c = 0u; c < cfg.m; c++) {
    var s = 0.0;
    for (var b = 0u; b < cfg.B; b++) {
      s += Phi[pBase + b] * Theta[tBase + b * cfg.m + c];
    }
    u[c] = clamp(s, -1.0, 1.0);
  }
  var xn: array<f32, 20>;
  if (!step_rk2(&x, &u, &xn, cfg)) {
    Y[idx] = 1.0;
    return;
  }
  let vn = eval_v_at(&xn, p);
  let g = 0.5 * cfg.dt * (cost_rate_fn(&x, &u, cfg) + cost_rate_fn(&xn, &u, cfg));
  Y[idx] = harmonic_fn(vn, g);
}
`;

// Batched Ridge Projection on GPU: W_new[p, b] = sum_i Mproj[b, i] * Y[i, p]
const PROJECT_W_SHADER = `
struct ProjCfg { B: u32, N: u32, P: u32, _pad: u32 };
@group(0) @binding(0) var<uniform> cfg: ProjCfg;
@group(0) @binding(1) var<storage,read> Mproj: array<f32>; // B * N
@group(0) @binding(2) var<storage,read> Y: array<f32>;     // N * P
@group(0) @binding(3) var<storage,read> prevW: array<f32>; // P * B
@group(0) @binding(4) var<storage,read_write> nextW: array<f32>; // P * B
@group(0) @binding(5) var<storage,read_write> residual: atomic<u32>;

@compute @workgroup_size(64)
fn main(@builtin(global_invocation_id) id: vec3u) {
  let idx = id.x;
  if (idx >= cfg.P * cfg.B) { return; }
  let p = idx / cfg.B;
  let b = idx % cfg.B;
  var acc = 0.0;
  let mOff = b * cfg.N;
  for (var i = 0u; i < cfg.N; i++) {
    acc += Mproj[mOff + i] * Y[i * cfg.P + p];
  }
  // Damped update for stability of fitted policy evaluation in FP32
  let blended = 0.7 * acc + 0.3 * prevW[idx];
  nextW[idx] = blended;
  let diff = abs(blended - prevW[idx]);
  if (diff > 0.0) { atomicMax(&residual, bitcast<u32>(diff)); }
}
`;

// Policy Switching & Value Switching at collocation points (elite + switching crossover) + projection onto shared basis.
const SWITCH_AND_PROJECT_BODY = `
override legacyArgmin: bool = false;
struct SwChildCfg { seed: u32, generation: u32, constCount: u32, nSwitchParents: u32 };
@group(0) @binding(0) var<uniform> cfg: MFConfig;
@group(0) @binding(1) var<storage,read> Phi: array<f32>;             // N * B
@group(0) @binding(2) var<storage,read> Theta: array<f32>;           // P * B * m
@group(0) @binding(3) var<storage,read> W: array<f32>;               // P * B
@group(0) @binding(4) var<storage,read> Mproj: array<f32>;           // B * N
@group(0) @binding(5) var<storage,read_write> targetU: array<f32>;   // N * m
@group(0) @binding(6) var<storage,read_write> bestV: array<f32>;     // N
@group(0) @binding(7) var<storage,read_write> candTheta: array<f32>; // B * m
@group(0) @binding(8) var<storage,read_write> fitness: array<f32>;   // P
@group(0) @binding(9) var<storage,read> X: array<f32>;               // N * d
@group(0) @binding(10) var<storage,read> basisParams: array<f32>;    // H * (d + 1)
@group(0) @binding(11) var<uniform> swc: SwChildCfg;
@group(0) @binding(12) var<storage,read_write> childTargetU: array<f32>;     // nSwitch * N * m
@group(0) @binding(13) var<storage,read_write> childSwitchTheta: array<f32>; // nSwitch * B * m

fn eval_basis_vec(x: ptr<function, array<f32, 20>>, phiOut: ptr<function, array<f32, 128>>) {
  (*phiOut)[0] = 1.0;
  for (var k = 0u; k < cfg.d; k++) { (*phiOut)[1u + k] = (*x)[k]; }
  let stride = cfg.d + 1u;
  if (cfg.basisType == 0u) {
    for (var h = 0u; h < cfg.H; h++) {
      let bo = h * stride;
      var s = basisParams[bo + cfg.d];
      for (var k = 0u; k < cfg.d; k++) { s += basisParams[bo + k] * (*x)[k]; }
      (*phiOut)[1u + cfg.d + h] = tanh(s);
    }
  } else {
    var maxLog = -1e30;
    var logs: array<f32, 96>;
    for (var h = 0u; h < cfg.H; h++) {
      let bo = h * stride;
      let gamma = basisParams[bo + cfg.d];
      var dist2 = 0.0;
      for (var k = 0u; k < cfg.d; k++) {
        let diff = (*x)[k] - basisParams[bo + k];
        dist2 += diff * diff;
      }
      let lp = -gamma * dist2;
      logs[h] = lp;
      maxLog = max(maxLog, lp);
    }
    var sumExp = 0.0;
    var wts: array<f32, 96>;
    for (var h = 0u; h < cfg.H; h++) {
      let e = exp(logs[h] - maxLog);
      wts[h] = e;
      sumExp += e;
    }
    let inv = select(0.0, 1.0 / sumExp, sumExp > 0.0);
    for (var h = 0u; h < cfg.H; h++) {
      (*phiOut)[1u + cfg.d + h] = wts[h] * inv;
    }
  }
}

fn eval_v_from_phi(phiVec: ptr<function, array<f32, 128>>, p: u32) -> f32 {
  let wOff = p * cfg.B;
  var v = 0.0;
  for (var b = 0u; b < cfg.B; b++) { v += (*phiVec)[b] * W[wOff + b]; }
  return clamp(v, 0.0, 1.0);
}

fn sw_hash32(input: u32) -> u32 {
  var z = input;
  z = (z ^ (z >> 16u)) * 0x7feb352du;
  z = (z ^ (z >> 15u)) * 0x846ca68bu;
  return z ^ (z >> 16u);
}

fn sw_rnd(index: u32, stream: u32) -> f32 {
  let key = sw_hash32(swc.seed ^ 0x9e3779b9u) ^ sw_hash32(swc.generation + 1u);
  let bits = sw_hash32(sw_hash32(index + 0x7f4a7c15u) ^ sw_hash32(stream + 313u) ^ key);
  return (f32(bits >> 9u) + 0.5) / 8388608.0;
}

fn sw_tournament(child: u32, s: u32) -> u32 {
  let a = min(cfg.P - 1u, u32(sw_rnd(child, s) * f32(cfg.P)));
  let b = min(cfg.P - 1u, u32(sw_rnd(child, s + 1u) * f32(cfg.P)));
  return select(a, b, fitness[b] < fitness[a] || (fitness[b] == fitness[a] && b < a));
}

// Elite Policy Switching over all P policies at collocation points.
@compute @workgroup_size(64)
fn switch_colloc(@builtin(global_invocation_id) id: vec3u) {
  let i = id.x;
  if (i >= cfg.N) { return; }
  let pBase = i * cfg.B;
  var minV = 2.0;
  var argminV = 0u;
  for (var p = 0u; p < cfg.P; p++) {
    let wOff = p * cfg.B;
    var v = 0.0;
    for (var b = 0u; b < cfg.B; b++) { v += Phi[pBase + b] * W[wOff + b]; }
    v = clamp(v, 0.0, 1.0);
    if (v < minV) { minV = v; argminV = p; }
  }
  if (legacyArgmin) {
    bestV[i] = minV;
    let tBase = argminV * cfg.B * cfg.m;
    for (var c = 0u; c < cfg.m; c++) {
      var u = 0.0;
      for (var b = 0u; b < cfg.B; b++) { u += Phi[pBase + b] * Theta[tBase + b * cfg.m + c]; }
      targetU[i * cfg.m + c] = clamp(u, -1.0, 1.0);
    }
    return;
  }

  var x: array<f32, 20>;
  for (var k = 0u; k < cfg.d; k++) { x[k] = X[i * cfg.d + k]; }
  if (in_target(&x, cfg.d, cfg.targetR)) {
    bestV[i] = 0.0;
    let tBase = argminV * cfg.B * cfg.m;
    for (var c = 0u; c < cfg.m; c++) {
      var u = 0.0;
      for (var b = 0u; b < cfg.B; b++) { u += Phi[pBase + b] * Theta[tBase + b * cfg.m + c]; }
      targetU[i * cfg.m + c] = clamp(u, -1.0, 1.0);
    }
    return;
  }

  var bestQ = 2.0;
  var bestU: array<f32, 8>;
  var found = false;
  var uCand: array<f32, 8>;
  var xn: array<f32, 20>;
  var phiN: array<f32, 128>;
  let perPol = cfg.B * cfg.m;
  for (var p = 0u; p < cfg.P; p++) {
    let tBase = p * perPol;
    for (var c = 0u; c < cfg.m; c++) {
      var u = 0.0;
      for (var b = 0u; b < cfg.B; b++) { u += Phi[pBase + b] * Theta[tBase + b * cfg.m + c]; }
      uCand[c] = clamp(u, -1.0, 1.0);
    }
    if (!step_rk2(&x, &uCand, &xn, cfg)) { continue; }
    let g = 0.5 * cfg.dt * (cost_rate_fn(&x, &uCand, cfg) + cost_rate_fn(&xn, &uCand, cfg));
    var wEnv = 0.0;
    if (!in_target(&xn, cfg.d, cfg.targetR)) {
      // Reuse phi(x_next) once across all P value functions for direct functional envelope W(x_next) = min_j Vbar_j(x_next).
      eval_basis_vec(&xn, &phiN);
      wEnv = 1.0;
      for (var j = 0u; j < cfg.P; j++) {
        wEnv = min(wEnv, eval_v_from_phi(&phiN, j));
      }
    }
    let a = (1.0 - wEnv) * g;
    let qv = (wEnv + a) / (1.0 + a);
    if (qv >= 0.0 && qv <= 1.0 && qv < bestQ) {
      bestQ = qv;
      for (var c = 0u; c < cfg.m; c++) { bestU[c] = uCand[c]; }
      found = true;
    }
  }
  if (!found) {
    bestV[i] = minV;
    let tBase = argminV * perPol;
    for (var c = 0u; c < cfg.m; c++) {
      var u = 0.0;
      for (var b = 0u; b < cfg.B; b++) { u += Phi[pBase + b] * Theta[tBase + b * cfg.m + c]; }
      targetU[i * cfg.m + c] = clamp(u, -1.0, 1.0);
    }
    return;
  }
  bestV[i] = bestQ;
  for (var c = 0u; c < cfg.m; c++) { targetU[i * cfg.m + c] = bestU[c]; }
}

// Switching crossover at collocation points over each switching child's selected parent subset.
@compute @workgroup_size(64)
fn switch_children_colloc(@builtin(global_invocation_id) id: vec3u) {
  let idx = id.x;
  let nSwitch = (cfg.P - swc.constCount) / 2u;
  if (idx >= nSwitch * cfg.N) { return; }
  let slot = idx / cfg.N;
  let i = idx % cfg.N;
  let childP = 2u * slot + 1u;
  let pBase = i * cfg.B;
  let perPol = cfg.B * cfg.m;

  var parIds: array<u32, 3>;
  parIds[0] = sw_tournament(childP, 0u);
  parIds[1] = sw_tournament(childP, 2u);
  parIds[2] = select(parIds[0], sw_tournament(childP, 8u), swc.nSwitchParents >= 3u);
  let nPar = min(swc.nSwitchParents, 3u);

  var minV = 2.0;
  var argminV = parIds[0];
  for (var k = 0u; k < nPar; k++) {
    let wOff = parIds[k] * cfg.B;
    var v = 0.0;
    for (var b = 0u; b < cfg.B; b++) { v += Phi[pBase + b] * W[wOff + b]; }
    v = clamp(v, 0.0, 1.0);
    if (v < minV) { minV = v; argminV = parIds[k]; }
  }

  var x: array<f32, 20>;
  for (var k = 0u; k < cfg.d; k++) { x[k] = X[i * cfg.d + k]; }
  let outBase = idx * cfg.m;
  if (in_target(&x, cfg.d, cfg.targetR)) {
    let tBase = argminV * perPol;
    for (var c = 0u; c < cfg.m; c++) {
      var u = 0.0;
      for (var b = 0u; b < cfg.B; b++) { u += Phi[pBase + b] * Theta[tBase + b * cfg.m + c]; }
      childTargetU[outBase + c] = clamp(u, -1.0, 1.0);
    }
    return;
  }

  var bestQ = 2.0;
  var bestU: array<f32, 8>;
  var found = false;
  var uCand: array<f32, 8>;
  var xn: array<f32, 20>;
  var phiN: array<f32, 128>;
  for (var k = 0u; k < nPar; k++) {
    let tBase = parIds[k] * perPol;
    for (var c = 0u; c < cfg.m; c++) {
      var u = 0.0;
      for (var b = 0u; b < cfg.B; b++) { u += Phi[pBase + b] * Theta[tBase + b * cfg.m + c]; }
      uCand[c] = clamp(u, -1.0, 1.0);
    }
    if (!step_rk2(&x, &uCand, &xn, cfg)) { continue; }
    let g = 0.5 * cfg.dt * (cost_rate_fn(&x, &uCand, cfg) + cost_rate_fn(&xn, &uCand, cfg));
    var wEnv = 0.0;
    if (!in_target(&xn, cfg.d, cfg.targetR)) {
      eval_basis_vec(&xn, &phiN);
      wEnv = 1.0;
      for (var j = 0u; j < nPar; j++) {
        wEnv = min(wEnv, eval_v_from_phi(&phiN, parIds[j]));
      }
    }
    let a = (1.0 - wEnv) * g;
    let qv = (wEnv + a) / (1.0 + a);
    if (qv >= 0.0 && qv <= 1.0 && qv < bestQ) {
      bestQ = qv;
      for (var c = 0u; c < cfg.m; c++) { bestU[c] = uCand[c]; }
      found = true;
    }
  }
  if (!found) {
    let tBase = argminV * perPol;
    for (var c = 0u; c < cfg.m; c++) {
      var u = 0.0;
      for (var b = 0u; b < cfg.B; b++) { u += Phi[pBase + b] * Theta[tBase + b * cfg.m + c]; }
      childTargetU[outBase + c] = clamp(u, -1.0, 1.0);
    }
    return;
  }
  for (var c = 0u; c < cfg.m; c++) { childTargetU[outBase + c] = bestU[c]; }
}

@compute @workgroup_size(64)
fn project_elite(@builtin(global_invocation_id) id: vec3u) {
  let idx = id.x;
  if (idx >= cfg.B * cfg.m) { return; }
  let b = idx / cfg.m;
  let c = idx % cfg.m;
  var acc = 0.0;
  let mOff = b * cfg.N;
  for (var i = 0u; i < cfg.N; i++) {
    acc += Mproj[mOff + i] * targetU[i * cfg.m + c];
  }
  candTheta[idx] = acc;
}

@compute @workgroup_size(64)
fn project_children(@builtin(global_invocation_id) id: vec3u) {
  let idx = id.x;
  let nSwitch = (cfg.P - swc.constCount) / 2u;
  let perPol = cfg.B * cfg.m;
  if (idx >= nSwitch * perPol) { return; }
  let slot = idx / perPol;
  let rem = idx % perPol;
  let b = rem / cfg.m;
  let c = rem % cfg.m;
  var acc = 0.0;
  let mOff = b * cfg.N;
  let uBase = slot * cfg.N * cfg.m;
  for (var i = 0u; i < cfg.N; i++) {
    acc += Mproj[mOff + i] * childTargetU[uBase + i * cfg.m + c];
  }
  childSwitchTheta[idx] = acc;
}

@compute @workgroup_size(64)
fn score_pop(@builtin(global_invocation_id) id: vec3u) {
  let p = id.x;
  if (p >= cfg.P) { return; }
  let wOff = p * cfg.B;
  var sum = 0.0;
  for (var i = 0u; i < cfg.N; i++) {
    let pBase = i * cfg.B;
    var v = 0.0;
    for (var b = 0u; b < cfg.B; b++) { v += Phi[pBase + b] * W[wOff + b]; }
    sum += clamp(v, 0.0, 1.0);
  }
  fitness[p] = sum / f32(cfg.N);
}
`;

// Closed-loop GPU audit on independent off-training validation states.
const AUDIT_MF_BODY = `
@group(0) @binding(0) var<uniform> cfg: MFConfig;
@group(0) @binding(1) var<storage,read> Xval: array<f32>;        // Nval * d
@group(0) @binding(2) var<storage,read> basisParams: array<f32>; // H * (d + 1)
@group(0) @binding(3) var<storage,read> polTheta: array<f32>;    // B * m
// counts: [0]=arrivals, [1]=exits, [2]=timeouts, [3]=sumHarmonicFixed (scale 1e4), [4]=sumPhysicalFixed (scale 1e3)
@group(0) @binding(4) var<storage,read_write> counts: array<atomic<u32>>;

fn eval_u_at(x: ptr<function, array<f32, 20>>, u: ptr<function, array<f32, 8>>) {
  for (var c = 0u; c < cfg.m; c++) { (*u)[c] = polTheta[c]; }
  for (var k = 0u; k < cfg.d; k++) {
    let xk = (*x)[k];
    let row = (1u + k) * cfg.m;
    for (var c = 0u; c < cfg.m; c++) { (*u)[c] += xk * polTheta[row + c]; }
  }
  let stride = cfg.d + 1u;
  if (cfg.basisType == 0u) {
    for (var h = 0u; h < cfg.H; h++) {
      let bo = h * stride;
      var s = basisParams[bo + cfg.d];
      for (var k = 0u; k < cfg.d; k++) { s += basisParams[bo + k] * (*x)[k]; }
      let act = tanh(s);
      let row = (1u + cfg.d + h) * cfg.m;
      for (var c = 0u; c < cfg.m; c++) { (*u)[c] += act * polTheta[row + c]; }
    }
  } else {
    var maxLog = -1e30;
    var logs: array<f32, 96>;
    for (var h = 0u; h < cfg.H; h++) {
      let bo = h * stride;
      let gamma = basisParams[bo + cfg.d];
      var dist2 = 0.0;
      for (var k = 0u; k < cfg.d; k++) {
        let diff = (*x)[k] - basisParams[bo + k];
        dist2 += diff * diff;
      }
      let lp = -gamma * dist2;
      logs[h] = lp;
      maxLog = max(maxLog, lp);
    }
    var sumExp = 0.0;
    var weights: array<f32, 96>;
    for (var h = 0u; h < cfg.H; h++) {
      let e = exp(logs[h] - maxLog);
      weights[h] = e;
      sumExp += e;
    }
    if (sumExp > 0.0) {
      for (var h = 0u; h < cfg.H; h++) {
        let w = weights[h] / sumExp;
        let row = (1u + cfg.d + h) * cfg.m;
        for (var c = 0u; c < cfg.m; c++) { (*u)[c] += w * polTheta[row + c]; }
      }
    }
  }
  for (var c = 0u; c < cfg.m; c++) { (*u)[c] = clamp((*u)[c], -1.0, 1.0); }
}

@compute @workgroup_size(64)
fn main(@builtin(global_invocation_id) id: vec3u) {
  let i = id.x;
  if (i >= cfg.N) { return; }
  var x: array<f32, 20>;
  for (var k = 0u; k < cfg.d; k++) { x[k] = Xval[i * cfg.d + k]; }
  var J = 0.0;
  var arrived = false;
  var exited = false;
  var u: array<f32, 8>;
  var xn: array<f32, 20>;
  for (var t = 0u; t < cfg.steps; t++) {
    if (in_target(&x, cfg.d, cfg.targetR)) { arrived = true; break; }
    eval_u_at(&x, &u);
    if (!step_rk2(&x, &u, &xn, cfg)) { exited = true; break; }
    J += 0.5 * cfg.dt * (cost_rate_fn(&x, &u, cfg) + cost_rate_fn(&xn, &u, cfg));
    for (var k = 0u; k < cfg.d; k++) { x[k] = xn[k]; }
  }
  if (!arrived && !exited && in_target(&x, cfg.d, cfg.targetR)) { arrived = true; }
  var hVal = 1.0;
  if (exited) {
    atomicAdd(&counts[1], 1u);
  } else if (arrived) {
    atomicAdd(&counts[0], 1u);
    hVal = J / (1.0 + J);
    atomicAdd(&counts[4], u32(round(clamp(J, 0.0, 100.0) * 1000.0)));
  } else {
    atomicAdd(&counts[2], 1u);
  }
  atomicAdd(&counts[3], u32(round(clamp(hVal, 0.0, 1.0) * 10000.0)));
}
`;

// GPU Breeding of policy weight matrices Theta (P x B x m) with switching crossover + arithmetic crossover + counter PRNG.
const BREED_MF_SHADER = `
override legacyArgmin: bool = false;
struct BreedMFCfg {
  P: u32, B: u32, m: u32, seed: u32,
  generation: u32, accepted: u32, constCount: u32, d: u32,
  rate: f32, sigma: f32, weightClip: f32, _p1: f32,
};
@group(0) @binding(0) var<uniform> cfg: BreedMFCfg;
@group(0) @binding(1) var<storage,read> parents: array<f32>;          // P * B * m
@group(0) @binding(2) var<storage,read> fitness: array<f32>;          // P
@group(0) @binding(3) var<storage,read> elite: array<f32>;            // B * m
@group(0) @binding(4) var<storage,read_write> children: array<f32>;   // P * B * m
@group(0) @binding(5) var<storage,read> childSwitchTheta: array<f32>; // nSwitch * B * m

fn hash32(input: u32) -> u32 {
  var z = input;
  z = (z ^ (z >> 16u)) * 0x7feb352du;
  z = (z ^ (z >> 15u)) * 0x846ca68bu;
  return z ^ (z >> 16u);
}

fn rnd(index: u32, stream: u32) -> f32 {
  let key = hash32(cfg.seed ^ 0x9e3779b9u) ^ hash32(cfg.generation + 1u);
  let bits = hash32(hash32(index + 0x7f4a7c15u) ^ hash32(stream + 313u) ^ key);
  return (f32(bits >> 9u) + 0.5) / 8388608.0;
}

fn tournament(child: u32, s: u32) -> u32 {
  let a = min(cfg.P - 1u, u32(rnd(child, s) * f32(cfg.P)));
  let b = min(cfg.P - 1u, u32(rnd(child, s + 1u) * f32(cfg.P)));
  return select(a, b, fitness[b] < fitness[a] || (fitness[b] == fitness[a] && b < a));
}

@compute @workgroup_size(64)
fn main(@builtin(global_invocation_id) id: vec3u) {
  let idx = id.x;
  let perPol = cfg.B * cfg.m;
  if (idx >= cfg.P * perPol) { return; }
  let p = idx / perPol;
  let rem = idx % perPol;
  let b = rem / cfg.m;
  let c = rem % cfg.m;

  // Col 0: protected elite or incumbent (never mutated)
  if (p == 0u) {
    children[idx] = select(parents[idx], elite[rem], cfg.accepted == 1u);
    return;
  }
  // Constant control exploration policies on bias feature b == 0
  if (cfg.constCount > 0u && p >= cfg.P - cfg.constCount) {
    let k = p - (cfg.P - cfg.constCount);
    if (b == 0u) {
      let sign = select(-1.0, 1.0, ((k + c) % 2u) == 0u);
      children[idx] = 0.5 * sign;
    } else {
      children[idx] = 0.0;
    }
    return;
  }
  var w = 0.0;
  if (!legacyArgmin && (p % 2u) == 1u) {
    // Odd offspring: projected Bellman-envelope switching crossover over selected parent subset
    let slot = (p - 1u) / 2u;
    w = childSwitchTheta[slot * perPol + rem];
  } else {
    // Even offspring (or legacy mode): arithmetic/convex crossover for diversity
    let a = select(tournament(p, 0u), 0u, p <= 3u);
    let bPar = tournament(p, 2u);
    let alpha = select(rnd(p, 4u), 0.35 * rnd(p, 4u), p <= 3u);
    w = mix(parents[a * perPol + rem], parents[bPar * perPol + rem], alpha);
  }
  if (rnd(idx, 5u) < cfg.rate) {
    let u1 = rnd(idx, 6u);
    let u2 = rnd(idx, 7u);
    let z = sqrt(-2.0 * log(u1)) * cos(6.28318530718 * u2);
    // Smaller mutation on nonlinear features (b > d) than linear feedback terms (b <= d)
    let scale = select(cfg.sigma * 0.5, cfg.sigma, b <= cfg.d);
    w += scale * z;
  }
  children[idx] = clamp(w, -cfg.weightClip, cfg.weightClip);
}
`;

function packMFConfig(spec, B, H, N, P, basisType, stepsOverride) {
  const ab = new ArrayBuffer(64);
  const u = new Uint32Array(ab);
  const f = new Float32Array(ab);
  const userAst = isUserAstSpec(spec);
  u[0] = spec.d;
  u[1] = spec.m;
  u[2] = B;
  u[3] = H;
  u[4] = N;
  u[5] = P;
  u[6] = basisType === "elm" ? 0 : 1;
  u[7] = userAst ? 0xffffffff : spec.chainMode;
  f[8] = spec.dt;
  f[9] = userAst ? 0.0 : spec.targetRadius;
  f[10] = userAst ? 0.0 : spec.costParams[0];
  f[11] = userAst ? 0.0 : spec.costParams[1];
  f[12] = userAst ? 0.0 : spec.costParams[2];
  f[13] = 1.0; // normalized domain [-1, 1]^d
  u[14] = stepsOverride ?? spec.horizonSteps;
  f[15] = 1e-4;
  return ab;
}

function hashWgslString(str) {
  let h1 = 0x811c9dc5;
  let h2 = 0x9e3779b9;
  for (let i = 0; i < str.length; i++) {
    const ch = str.charCodeAt(i);
    h1 = Math.imul(h1 ^ ch, 0x01000193) >>> 0;
    h2 = Math.imul(h2 ^ ((ch + i) & 0xff), 0x85ebca6b) >>> 0;
  }
  return h1.toString(16).padStart(8, "0") + h2.toString(16).padStart(8, "0");
}

async function readF32(device, buf) {
  const r = device.createBuffer({ size: buf.size, usage: GPUBufferUsage.COPY_DST | GPUBufferUsage.MAP_READ });
  try {
    const enc = device.createCommandEncoder();
    enc.copyBufferToBuffer(buf, 0, r, 0, buf.size);
    device.queue.submit([enc.finish()]);
    await r.mapAsync(GPUMapMode.READ);
    return new Float32Array(r.getMappedRange()).slice();
  } finally { r.destroy(); }
}

// Initial stabilizing linear feedback + random perturbations for population diversity.
export function buildInitialTheta(spec, B, P, seed, incumbentScale = 1.0) {
  const { d, m, chainMode } = spec;
  const L = d / m;
  const rng = makeRng(seed ^ 0xabcdef1);
  const Theta = new Float32Array(P * B * m);
  for (let p = 0; p < P; p++) {
    const pOff = p * B * m;
    for (let c = 0; c < m; c++) {
      const base = c * L;
      if (p === 0) {
        // Conservative stabilizing linear incumbent (scalable for alternative-init ablations)
        if (chainMode === 1) {
          Theta[pOff + (1 + base) * m + c] = -0.8 * incumbentScale;
          Theta[pOff + (1 + base + 1) * m + c] = -1.2 * incumbentScale;
        } else {
          for (let j = 0; j < L; j++) {
            Theta[pOff + (1 + base + j) * m + c] = (-0.45 - 0.15 * j) * incumbentScale;
          }
        }
      } else {
        // Perturbed linear + small nonlinear weights
        const gain = 0.5 + 1.4 * rng();
        for (let j = 0; j < L; j++) {
          Theta[pOff + (1 + base + j) * m + c] = -gain * (0.4 + 0.35 * j) + (2 * rng() - 1) * 0.2;
        }
        for (let b = 1 + d; b < B; b++) {
          Theta[pOff + b * m + c] = (2 * rng() - 1) * 0.15;
        }
      }
    }
  }
  return Theta;
}

export const MESHFREE_USER_AST_KERNEL_VERSION = "epi24-user-ast-bellman-envelope-v1";

export async function solveMeshfreeEPI(device, {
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
  seed = 12345,
  rate = 0.2,
  sigma = 0.25,
  ridge = 1e-3,
  budgetBytes = 32 * 1024 * 1024,
  acceptanceMetric = "both", // "harmonic" | "physical" | "both"
  allowDirectCandidate = true,
  initialIncumbentScale = 1.0,
  corruptCandidateForTest = false,
  operator = "bellman_envelope",
  nSwitchParents = 2,
  captureArchiveSnapshot = false,
  signal = null,
  onProgress = null,
}) {
  if (userProblem !== null && userProblem !== undefined && problem !== null && problem !== undefined) {
    throw RangeError(
      `Configuração ambígua em solveMeshfreeEPI: não combine 'userProblem' com 'problem=${typeof problem === "string" ? problem : problem?.name}'.`
    );
  }
  let spec;
  if (userProblem !== null && userProblem !== undefined) {
    spec = isUserAstSpec(userProblem) ? userProblem : createUserProblemSpec(userProblem);
  } else if (problem !== null && problem !== undefined) {
    if (typeof problem === "string") {
      if (!Object.prototype.hasOwnProperty.call(MESHFREE_PROBLEMS, problem)) {
        throw RangeError("Problema sem malha desconhecido: " + problem);
      }
      spec = MESHFREE_PROBLEMS[problem];
    } else if (isUserAstSpec(problem)) {
      spec = problem;
    } else if (problem && typeof problem === "object" && Array.isArray(problem.dynamics)) {
      spec = createUserProblemSpec(problem);
    } else {
      spec = problem;
    }
  } else {
    spec = MESHFREE_PROBLEMS.coupled_6x2;
  }
  if (!spec) throw RangeError("Problema sem malha desconhecido: " + problem);
  const userAst = isUserAstSpec(spec);
  if (operator !== "bellman_envelope" && operator !== "legacy_argmin") {
    throw RangeError("Operador inválido: " + operator);
  }
  if (!Number.isInteger(nSwitchParents) || nSwitchParents < 2 || nSwitchParents > 3) {
    throw RangeError("nSwitchParents deve ser 2 ou 3");
  }
  const minStateDim = userAst ? 1 : MESHFREE_LIMITS.minStateDim;
  if (!Number.isInteger(spec.d) || spec.d < minStateDim || spec.d > MESHFREE_LIMITS.maxStateDim) {
    throw RangeError(`Dimensão fora de [${minStateDim}, ${MESHFREE_LIMITS.maxStateDim}]: ${spec.d}`);
  }
  if (!Number.isInteger(spec.m) || spec.m < MESHFREE_LIMITS.minControlDim || spec.m > MESHFREE_LIMITS.maxControlDim) {
    throw RangeError("Dimensão de controle m fora de [1, 8]: " + spec.m);
  }
  if (!userAst) {
    if (spec.d % spec.m !== 0) {
      throw RangeError("Dinâmica em cadeia exige d divisível por m (" + spec.d + " / " + spec.m + ")");
    }
    if (spec.chainMode === 1 && spec.d !== 2 * spec.m) {
      throw RangeError("Modo undamped exige d === 2*m");
    }
  }
  if (basisType !== "elm" && basisType !== "ts") {
    throw RangeError("Base inválida (esperado elm ou ts): " + basisType);
  }
  if (!["harmonic", "physical", "both"].includes(acceptanceMetric)) {
    throw RangeError("acceptanceMetric inválido: " + acceptanceMetric);
  }
  if (![hiddenUnits, collocationPoints, validationPoints, policies, generations, evalSweeps, budgetBytes].every(
    v => Number.isSafeInteger(v) && v > 0
  )) throw RangeError("Parâmetros inteiros inválidos em solveMeshfreeEPI");
  if (basisType === "ts" && hiddenUnits > MESHFREE_LIMITS.maxTsHiddenUnits) {
    throw RangeError("TS-RBF excede capacidade WGSL (H <= 96): " + hiddenUnits);
  }
  if (validationPoints > MESHFREE_LIMITS.maxValidationPoints) {
    throw RangeError("validationPoints excede limite seguro de redução u32 (" + MESHFREE_LIMITS.maxValidationPoints + ")");
  }
  if (policies < 4) throw RangeError("População sem malha exige policies >= 4");
  if (!Number.isFinite(ridge) || ridge <= 0) throw RangeError("Regularização ridge deve ser positiva");
  if (!Number.isFinite(evalTolerance) || evalTolerance < 0 || evalTolerance >= 1) {
    throw RangeError("evalTolerance fora de [0, 1)");
  }
  const B = 1 + spec.d + hiddenUnits;
  if (B > 128) throw RangeError("Dimensão da base B excede limite WGSL (B <= 128): " + B);
  if (B >= collocationPoints) throw RangeError("Número de parâmetros da base deve ser menor que pontos de colocação");
  const estBytes = estimateMeshfreeBytes({ d: spec.d, m: spec.m, N: collocationPoints, B, P: policies, Nval: validationPoints });
  if (!Number.isSafeInteger(estBytes) || estBytes > budgetBytes) {
    throw RangeError("Orçamento de memória excedido: " + estBytes + " > " + budgetBytes);
  }
  const maxBind = Math.min(device.limits.maxBufferSize, device.limits.maxStorageBufferBindingSize);
  const maxSingleBuf = Math.max(4 * collocationPoints * policies, 4 * B * collocationPoints, 4 * policies * B * spec.m);
  if (maxSingleBuf > maxBind) throw RangeError("Buffer excede limites do dispositivo WebGPU");

  const t0 = performance.now();
  const X = userAst
    ? sampleUserStates(spec, collocationPoints, seed, 0.85).normalizedF32
    : sampleStates(spec.d, collocationPoints, seed, 0.85, spec.targetRadius);
  const Xval = userAst
    ? sampleUserStates(spec, validationPoints, seed ^ 0x777777, 0.85).normalizedF32
    : sampleStates(spec.d, validationPoints, seed ^ 0x777777, 0.85, spec.targetRadius);
  const basis = createSharedBasis(spec.d, hiddenUnits, basisType, seed ^ 0x333333);
  const { PhiF32, MprojF32 } = buildProjectionMatrix(X, collocationPoints, basis, ridge);

  // Precompute Phi(Xval) and explicit in_target mask in CPU for out-of-sample projection loss measurement
  const PhiValF64 = new Float64Array(validationPoints * B);
  const inTargetVal = new Uint8Array(validationPoints);
  const tmpX = new Float64Array(spec.d);
  let valOutsideTargetCount = 0;
  for (let i = 0; i < validationPoints; i++) {
    let inside = true;
    for (let k = 0; k < spec.d; k++) {
      tmpX[k] = Xval[i * spec.d + k];
      if (userAst) {
        if (tmpX[k] < spec.targetLowerNorm[k] || tmpX[k] > spec.targetUpperNorm[k]) inside = false;
      } else {
        if (Math.abs(tmpX[k]) > spec.targetRadius) inside = false;
      }
    }
    inTargetVal[i] = inside ? 1 : 0;
    if (!inside) valOutsideTargetCount++;
    PhiValF64.set(evalBasisF64(tmpX, basis), i * B);
  }

  const legacyVal = Number(operator === "legacy_argmin");
  const constCount = 2;
  const nSwitchSlots = Math.max(1, Math.floor((policies - constCount) / 2));

  const commonWgsl = userAst ? buildUserMeshfreeCommonWGSL(spec) : MESHFREE_COMMON;
  const userWgslCommonHash = userAst ? hashWgslString(commonWgsl) : null;

  const [evalPipe, projWPipe, swMod, auditPipe, breedPipe] = await Promise.all([
    device.createComputePipelineAsync({ layout: "auto", compute: { module: device.createShaderModule({ code: commonWgsl + EVAL_STEP_BODY }), entryPoint: "main" } }),
    device.createComputePipelineAsync({ layout: "auto", compute: { module: device.createShaderModule({ code: PROJECT_W_SHADER }), entryPoint: "main" } }),
    Promise.resolve(device.createShaderModule({ code: commonWgsl + SWITCH_AND_PROJECT_BODY })),
    device.createComputePipelineAsync({ layout: "auto", compute: { module: device.createShaderModule({ code: commonWgsl + AUDIT_MF_BODY }), entryPoint: "main" } }),
    device.createComputePipelineAsync({ layout: "auto", compute: { module: device.createShaderModule({ code: BREED_MF_SHADER }), entryPoint: "main", constants: { legacyArgmin: legacyVal } } }),
  ]);
  const [switchPipe, switchChildrenPipe, projElitePipe, projChildrenPipe, scorePipe] = await Promise.all([
    device.createComputePipelineAsync({ layout: "auto", compute: { module: swMod, entryPoint: "switch_colloc", constants: { legacyArgmin: legacyVal } } }),
    device.createComputePipelineAsync({ layout: "auto", compute: { module: swMod, entryPoint: "switch_children_colloc" } }),
    device.createComputePipelineAsync({ layout: "auto", compute: { module: swMod, entryPoint: "project_elite" } }),
    device.createComputePipelineAsync({ layout: "auto", compute: { module: swMod, entryPoint: "project_children" } }),
    device.createComputePipelineAsync({ layout: "auto", compute: { module: swMod, entryPoint: "score_pop" } }),
  ]);

  const U = GPUBufferUsage;
  const owned = [];
  const make = (size, usage) => { const b = device.createBuffer({ size, usage }); owned.push(b); return b; };
  const destroyAll = () => owned.forEach(b => b.destroy());

  try {
    const mfCfgBuf = make(64, U.UNIFORM | U.COPY_DST);
    const mfCfg1Buf = make(64, U.UNIFORM | U.COPY_DST);
    const auditCfgBuf = make(64, U.UNIFORM | U.COPY_DST);
    const projWCfgBuf = make(16, U.UNIFORM | U.COPY_DST);
    const projW1CfgBuf = make(16, U.UNIFORM | U.COPY_DST);
    const swChildCfgBuf = make(16, U.UNIFORM | U.COPY_DST);
    const breedCfgBuf = make(48, U.UNIFORM | U.COPY_DST);

    device.queue.writeBuffer(mfCfgBuf, 0, packMFConfig(spec, B, hiddenUnits, collocationPoints, policies, basisType));
    device.queue.writeBuffer(mfCfg1Buf, 0, packMFConfig(spec, B, hiddenUnits, collocationPoints, 1, basisType));
    device.queue.writeBuffer(auditCfgBuf, 0, packMFConfig(spec, B, hiddenUnits, validationPoints, 1, basisType));
    device.queue.writeBuffer(projWCfgBuf, 0, new Uint32Array([B, collocationPoints, policies, 0]));
    device.queue.writeBuffer(projW1CfgBuf, 0, new Uint32Array([B, collocationPoints, 1, 0]));

    const XBuf = make(X.byteLength, U.STORAGE | U.COPY_DST);
    const XvalBuf = make(Xval.byteLength, U.STORAGE | U.COPY_DST);
    const PhiBuf = make(PhiF32.byteLength, U.STORAGE | U.COPY_DST);
    const MprojBuf = make(MprojF32.byteLength, U.STORAGE | U.COPY_DST);
    const basisBuf = make(basis.params.byteLength, U.STORAGE | U.COPY_DST);
    device.queue.writeBuffer(XBuf, 0, X);
    device.queue.writeBuffer(XvalBuf, 0, Xval);
    device.queue.writeBuffer(PhiBuf, 0, PhiF32);
    device.queue.writeBuffer(MprojBuf, 0, MprojF32);
    device.queue.writeBuffer(basisBuf, 0, basis.params);

    const initTheta = userAst
      ? buildUserInitialTheta(spec, B, policies, seed, initialIncumbentScale)
      : buildInitialTheta(spec, B, policies, seed, initialIncumbentScale);
    const thetaBufs = [0, 1].map(() => make(initTheta.byteLength, U.STORAGE | U.COPY_SRC | U.COPY_DST));
    device.queue.writeBuffer(thetaBufs[0], 0, initTheta);

    const wBufs = [0, 1].map(() => make(4 * policies * B, U.STORAGE | U.COPY_SRC | U.COPY_DST));
    const yBuf = make(4 * collocationPoints * policies, U.STORAGE | U.COPY_SRC);
    const resBuf = make(4, U.STORAGE | U.COPY_SRC | U.COPY_DST);
    const resRead = make(4, U.MAP_READ | U.COPY_DST);

    const targetUBuf = make(4 * collocationPoints * spec.m, U.STORAGE | U.COPY_SRC);
    const bestVBuf = make(4 * collocationPoints, U.STORAGE | U.COPY_SRC);
    const candThetaBuf = make(4 * B * spec.m, U.STORAGE | U.COPY_SRC | U.COPY_DST);
    const incThetaBuf = make(4 * B * spec.m, U.STORAGE | U.COPY_SRC | U.COPY_DST);
    const candWBufs = [0, 1].map(() => make(4 * B, U.STORAGE | U.COPY_SRC | U.COPY_DST));
    const candYBuf = make(4 * collocationPoints, U.STORAGE | U.COPY_SRC);
    const fitnessBuf = make(4 * policies, U.STORAGE | U.COPY_SRC);
    const childTargetUBuf = make(4 * nSwitchSlots * collocationPoints * spec.m, U.STORAGE | U.COPY_SRC);
    const childSwitchThetaBuf = make(4 * nSwitchSlots * B * spec.m, U.STORAGE | U.COPY_SRC);
    const auditCounts = make(20, U.STORAGE | U.COPY_SRC | U.COPY_DST);
    const auditRead = make(20, U.MAP_READ | U.COPY_DST);

    // Initialize incumbent = col 0 of initial population
    device.queue.writeBuffer(incThetaBuf, 0, initTheta.subarray(0, B * spec.m));

    async function evalBatchW(thetaBuf, pCount, cfgBuf, pWCfgBuf, wPair, yOutBuf) {
      const wInit = new Float32Array(pCount * B);
      for (let p = 0; p < pCount; p++) wInit[p * B] = 0.5;
      device.queue.writeBuffer(wPair[0], 0, wInit);
      let src = 0;
      for (let s = 0; s < evalSweeps; s++) {
        const enc = device.createCommandEncoder();
        enc.clearBuffer(resBuf);
        const g1 = device.createBindGroup({
          layout: evalPipe.getBindGroupLayout(0),
          entries: [
            { binding: 0, resource: { buffer: cfgBuf } },
            { binding: 1, resource: { buffer: XBuf } },
            { binding: 2, resource: { buffer: PhiBuf } },
            { binding: 3, resource: { buffer: basisBuf } },
            { binding: 4, resource: { buffer: thetaBuf } },
            { binding: 5, resource: { buffer: wPair[src] } },
            { binding: 6, resource: { buffer: yOutBuf } },
          ],
        });
        const p1 = enc.beginComputePass();
        p1.setPipeline(evalPipe);
        p1.setBindGroup(0, g1);
        p1.dispatchWorkgroups(Math.ceil((collocationPoints * pCount) / 64));
        p1.end();

        const g2 = device.createBindGroup({
          layout: projWPipe.getBindGroupLayout(0),
          entries: [
            { binding: 0, resource: { buffer: pWCfgBuf } },
            { binding: 1, resource: { buffer: MprojBuf } },
            { binding: 2, resource: { buffer: yOutBuf } },
            { binding: 3, resource: { buffer: wPair[src] } },
            { binding: 4, resource: { buffer: wPair[1 - src] } },
            { binding: 5, resource: { buffer: resBuf } },
          ],
        });
        const p2 = enc.beginComputePass();
        p2.setPipeline(projWPipe);
        p2.setBindGroup(0, g2);
        p2.dispatchWorkgroups(Math.ceil((pCount * B) / 64));
        p2.end();
        device.queue.submit([enc.finish()]);
        src = 1 - src;
      }
      const enc = device.createCommandEncoder();
      enc.copyBufferToBuffer(resBuf, 0, resRead, 0, 4);
      device.queue.submit([enc.finish()]);
      await resRead.mapAsync(GPUMapMode.READ);
      const residual = new Float32Array(resRead.getMappedRange())[0];
      resRead.unmap();
      return { wBuf: wPair[src], residual };
    }

    async function auditValidationGPU(polBuf) {
      const enc = device.createCommandEncoder();
      enc.clearBuffer(auditCounts);
      const g = device.createBindGroup({
        layout: auditPipe.getBindGroupLayout(0),
        entries: [
          { binding: 0, resource: { buffer: auditCfgBuf } },
          { binding: 1, resource: { buffer: XvalBuf } },
          { binding: 2, resource: { buffer: basisBuf } },
          { binding: 3, resource: { buffer: polBuf } },
          { binding: 4, resource: { buffer: auditCounts } },
        ],
      });
      const pass = enc.beginComputePass();
      pass.setPipeline(auditPipe);
      pass.setBindGroup(0, g);
      pass.dispatchWorkgroups(Math.ceil(validationPoints / 64));
      pass.end();
      enc.copyBufferToBuffer(auditCounts, 0, auditRead, 0, 20);
      device.queue.submit([enc.finish()]);
      await auditRead.mapAsync(GPUMapMode.READ);
      const c = Array.from(new Uint32Array(auditRead.getMappedRange()));
      auditRead.unmap();
      return {
        arrivals: c[0],
        exits: c[1],
        timeouts: c[2],
        meanHarmonic: c[3] / (10000 * validationPoints),
        meanPhysical: c[0] > 0 ? c[4] / (1000 * c[0]) : Infinity,
      };
    }

    const isBetter = (cand, inc) => {
      if (cand.arrivals < inc.arrivals || cand.exits > inc.exits) return false;
      if (cand.arrivals > inc.arrivals) return true;
      if (acceptanceMetric === "harmonic") {
        return cand.meanHarmonic < inc.meanHarmonic - 1e-4;
      }
      if (acceptanceMetric === "physical") {
        return cand.meanPhysical < inc.meanPhysical - 1e-4;
      }
      // "both": strict improvement in physical cost without worsening harmonic cost (or vice versa without worsening physical)
      return (cand.meanPhysical < inc.meanPhysical - 1e-4 && cand.meanHarmonic <= inc.meanHarmonic + 1e-5)
        || (cand.meanHarmonic < inc.meanHarmonic - 1e-4 && cand.meanPhysical <= inc.meanPhysical + 1e-5);
    };

    // Baseline incumbent audit on validation set before generation 0
    let incAudit = await auditValidationGPU(incThetaBuf);
    const initialIncumbentAudit = { ...incAudit };
    const historicalChampionThetas = captureArchiveSnapshot
      ? [initTheta.subarray(0, B * spec.m).slice()]
      : null;
    let lastEvaluatedTheta = null;
    let lastEvaluatedW = null;

    const history = [];
    let curIdx = 0;

    for (let g = 0; g < generations; g++) {
      if (signal?.aborted) {
        const err = new Error(`Treino cancelado na geração ${g}`);
        err.code = "EPI_PREVIEW_CANCELLED";
        err.stage = `train_gen_${g}`;
        throw err;
      }
      // 1. Batched semi-Lagrangian evaluation of all P policies on GPU
      const { wBuf: popWBuf, residual: evalRes } = await evalBatchW(
        thetaBufs[curIdx], policies, mfCfgBuf, projWCfgBuf, wBufs, yBuf,
      );

      // 2. Policy Switching & Value Switching + Elite Projection + Fitness scoring on GPU
      const swEnc = device.createCommandEncoder();
      const swGroup = device.createBindGroup({
        layout: switchPipe.getBindGroupLayout(0),
        entries: [
          { binding: 0, resource: { buffer: mfCfgBuf } },
          { binding: 1, resource: { buffer: PhiBuf } },
          { binding: 2, resource: { buffer: thetaBufs[curIdx] } },
          { binding: 3, resource: { buffer: popWBuf } },
          { binding: 5, resource: { buffer: targetUBuf } },
          { binding: 6, resource: { buffer: bestVBuf } },
          { binding: 9, resource: { buffer: XBuf } },
          { binding: 10, resource: { buffer: basisBuf } },
        ],
      });
      const sp1 = swEnc.beginComputePass();
      sp1.setPipeline(switchPipe);
      sp1.setBindGroup(0, swGroup);
      sp1.dispatchWorkgroups(Math.ceil(collocationPoints / 64));
      sp1.end();

      const peGroup = device.createBindGroup({
        layout: projElitePipe.getBindGroupLayout(0),
        entries: [
          { binding: 0, resource: { buffer: mfCfgBuf } },
          { binding: 4, resource: { buffer: MprojBuf } },
          { binding: 5, resource: { buffer: targetUBuf } },
          { binding: 7, resource: { buffer: candThetaBuf } },
        ],
      });
      const sp2 = swEnc.beginComputePass();
      sp2.setPipeline(projElitePipe);
      sp2.setBindGroup(0, peGroup);
      sp2.dispatchWorkgroups(Math.ceil((B * spec.m) / 64));
      sp2.end();

      const scGroup = device.createBindGroup({
        layout: scorePipe.getBindGroupLayout(0),
        entries: [
          { binding: 0, resource: { buffer: mfCfgBuf } },
          { binding: 1, resource: { buffer: PhiBuf } },
          { binding: 3, resource: { buffer: popWBuf } },
          { binding: 8, resource: { buffer: fitnessBuf } },
        ],
      });
      const sp3 = swEnc.beginComputePass();
      sp3.setPipeline(scorePipe);
      sp3.setBindGroup(0, scGroup);
      sp3.dispatchWorkgroups(Math.ceil(policies / 64));
      sp3.end();
      device.queue.submit([swEnc.finish()]);

      // Optional intentional regression test mode (EPI-13: destabilizing positive-feedback candidate)
      if (corruptCandidateForTest) {
        const bad = new Float32Array(B * spec.m);
        const stride = Math.max(1, Math.floor(spec.d / spec.m));
        for (let c = 0; c < spec.m; c++) bad[(1 + Math.min(spec.d - 1, c * stride)) * spec.m + c] = 4.0;
        device.queue.writeBuffer(candThetaBuf, 0, bad);
      }

      // 3. Re-evaluate projected elite candidate on GPU
      const { wBuf: candWBuf, residual: candRes } = await evalBatchW(
        candThetaBuf, 1, mfCfg1Buf, projW1CfgBuf, candWBufs, candYBuf,
      );
      const candAudit = await auditValidationGPU(candThetaBuf);

      // Measure explicit projection loss on out-of-training validation states (zeroing in_target states!)
      const [popWData, candWData, targetUData, candThetaData, fitnessData] = await Promise.all([
        readF32(device, popWBuf),
        readF32(device, candWBuf),
        readF32(device, targetUBuf),
        readF32(device, candThetaBuf),
        readF32(device, fitnessBuf),
      ]);
      let sqErr = 0;
      for (let i = 0; i < collocationPoints; i++) {
        const pOff = i * B;
        for (let c = 0; c < spec.m; c++) {
          let pred = 0;
          for (let b = 0; b < B; b++) pred += PhiF32[pOff + b] * candThetaData[b * spec.m + c];
          pred = Math.max(-1, Math.min(1, pred));
          const diff = pred - targetUData[i * spec.m + c];
          sqErr += diff * diff;
        }
      }
      const actionProjRMSE = Math.sqrt(sqErr / (collocationPoints * spec.m));

      let sumProjLoss = 0, maxProjLoss = 0;
      for (let i = 0; i < validationPoints; i++) {
        if (inTargetVal[i]) continue; // Exact target value is 0 for both parent and projected elite
        const pOff = i * B;
        let minParentV = 1.0;
        for (let p = 0; p < policies; p++) {
          let v = 0;
          for (let b = 0; b < B; b++) v += PhiValF64[pOff + b] * popWData[p * B + b];
          v = Math.max(0, Math.min(1, v));
          if (v < minParentV) minParentV = v;
        }
        let vProj = 0;
        for (let b = 0; b < B; b++) vProj += PhiValF64[pOff + b] * candWData[b];
        vProj = Math.max(0, Math.min(1, vProj));
        const loss = vProj - minParentV;
        sumProjLoss += loss;
        if (loss > maxProjLoss) maxProjLoss = loss;
      }
      const meanOutOfSampleProjLoss = valOutsideTargetCount > 0 ? sumProjLoss / valOutsideTargetCount : 0;

      // 4. Acceptance decision on independent validation rollout (never assume monotonicity after projection!)
      const rawProjectionAccepted = isBetter(candAudit, incAudit);
      let accepted = rawProjectionAccepted;
      let acceptMode = rawProjectionAccepted ? "raw_projection" : "rejected";
      let chosenAudit = candAudit;
      let bestThetaToInstall = rawProjectionAccepted ? candThetaData : null;
      let dampedAuditBest = null;
      let directAudit = null;

      if (!corruptCandidateForTest) {
        const incThetaData = await readF32(device, incThetaBuf);
        // Test damped trust-region projections (alpha = 0.5, 0.25)
        for (const alpha of [0.5, 0.25]) {
          const damped = new Float32Array(candThetaData.length);
          for (let k = 0; k < damped.length; k++) {
            damped[k] = (1 - alpha) * incThetaData[k] + alpha * candThetaData[k];
          }
          device.queue.writeBuffer(candThetaBuf, 0, damped);
          const dAudit = await auditValidationGPU(candThetaBuf);
          if (!dampedAuditBest || isBetter(dAudit, dampedAuditBest)) dampedAuditBest = dAudit;
          const refAudit = accepted ? chosenAudit : incAudit;
          if (isBetter(dAudit, refAudit)) {
            accepted = true;
            acceptMode = "damped_projection";
            chosenAudit = dAudit;
            bestThetaToInstall = damped;
          }
        }

        // Test top-4 non-incumbent individuals directly in basis space (zero projection error!)
        if (allowDirectCandidate) {
          const ranked = [];
          for (let p = 1; p < policies - 2; p++) ranked.push(p);
          ranked.sort((a, b) => fitnessData[a] - fitnessData[b]);
          const topK = ranked.slice(0, Math.min(4, ranked.length));
          const popAll = await readF32(device, thetaBufs[curIdx]);
          const perPol = B * spec.m;
          for (const pIdx of topK) {
            const directTheta = popAll.subarray(pIdx * perPol, (pIdx + 1) * perPol).slice();
            device.queue.writeBuffer(candThetaBuf, 0, directTheta);
            const curDirectAudit = await auditValidationGPU(candThetaBuf);
            if (!directAudit || isBetter(curDirectAudit, directAudit)) directAudit = curDirectAudit;
            const refAudit = accepted ? chosenAudit : incAudit;
            if (isBetter(curDirectAudit, refAudit)) {
              accepted = true;
              acceptMode = "direct_population";
              chosenAudit = curDirectAudit;
              bestThetaToInstall = directTheta;
            }
          }
        }
      }

      if (accepted && bestThetaToInstall) {
        incAudit = chosenAudit;
        device.queue.writeBuffer(incThetaBuf, 0, bestThetaToInstall);
      }

      if (captureArchiveSnapshot) {
        if (accepted) {
          historicalChampionThetas.push(await readF32(device, incThetaBuf));
        }
        if (g === generations - 1) {
          lastEvaluatedTheta = await readF32(device, thetaBufs[curIdx]);
          lastEvaluatedW = await readF32(device, popWBuf);
        }
      }

      // 5. Breed next generation on GPU: Bellman switching crossover (projected) + arithmetic crossover + mutation
      const bAb = new ArrayBuffer(48);
      const bu = new Uint32Array(bAb);
      const bf = new Float32Array(bAb);
      bu[0] = policies; bu[1] = B; bu[2] = spec.m; bu[3] = seed >>> 0;
      bu[4] = g; bu[5] = accepted ? 1 : 0; bu[6] = constCount; bu[7] = spec.d;
      bf[8] = rate; bf[9] = sigma; bf[10] = 4.0;
      device.queue.writeBuffer(breedCfgBuf, 0, bAb);

      const brEnc = device.createCommandEncoder();
      if (operator === "bellman_envelope") {
        device.queue.writeBuffer(swChildCfgBuf, 0, new Uint32Array([seed >>> 0, g, constCount, nSwitchParents]));
        const swcGroup = device.createBindGroup({
          layout: switchChildrenPipe.getBindGroupLayout(0),
          entries: [
            { binding: 0, resource: { buffer: mfCfgBuf } },
            { binding: 1, resource: { buffer: PhiBuf } },
            { binding: 2, resource: { buffer: thetaBufs[curIdx] } },
            { binding: 3, resource: { buffer: popWBuf } },
            { binding: 8, resource: { buffer: fitnessBuf } },
            { binding: 9, resource: { buffer: XBuf } },
            { binding: 10, resource: { buffer: basisBuf } },
            { binding: 11, resource: { buffer: swChildCfgBuf } },
            { binding: 12, resource: { buffer: childTargetUBuf } },
          ],
        });
        const pSwc = brEnc.beginComputePass();
        pSwc.setPipeline(switchChildrenPipe);
        pSwc.setBindGroup(0, swcGroup);
        pSwc.dispatchWorkgroups(Math.ceil((nSwitchSlots * collocationPoints) / 64));
        pSwc.end();

        const pcGroup = device.createBindGroup({
          layout: projChildrenPipe.getBindGroupLayout(0),
          entries: [
            { binding: 0, resource: { buffer: mfCfgBuf } },
            { binding: 4, resource: { buffer: MprojBuf } },
            { binding: 11, resource: { buffer: swChildCfgBuf } },
            { binding: 12, resource: { buffer: childTargetUBuf } },
            { binding: 13, resource: { buffer: childSwitchThetaBuf } },
          ],
        });
        const pPc = brEnc.beginComputePass();
        pPc.setPipeline(projChildrenPipe);
        pPc.setBindGroup(0, pcGroup);
        pPc.dispatchWorkgroups(Math.ceil((nSwitchSlots * B * spec.m) / 64));
        pPc.end();
      }

      const brGroup = device.createBindGroup({
        layout: breedPipe.getBindGroupLayout(0),
        entries: [
          { binding: 0, resource: { buffer: breedCfgBuf } },
          { binding: 1, resource: { buffer: thetaBufs[curIdx] } },
          { binding: 2, resource: { buffer: fitnessBuf } },
          { binding: 3, resource: { buffer: incThetaBuf } },
          { binding: 4, resource: { buffer: thetaBufs[1 - curIdx] } },
          { binding: 5, resource: { buffer: childSwitchThetaBuf } },
        ],
      });
      const bp = brEnc.beginComputePass();
      bp.setPipeline(breedPipe);
      bp.setBindGroup(0, brGroup);
      bp.dispatchWorkgroups(Math.ceil((policies * B * spec.m) / 64));
      bp.end();
      device.queue.submit([brEnc.finish()]);
      curIdx = 1 - curIdx;

      const evalConverged = Number.isFinite(evalRes) && evalRes <= evalTolerance;
      const candEvalConverged = Number.isFinite(candRes) && candRes <= evalTolerance;

      history.push({
        generation: g,
        accepted,
        rawProjectionAccepted,
        acceptMode,
        evalResidual: evalRes,
        evalConverged,
        candResidual: candRes,
        candEvalConverged,
        actionProjRMSE,
        meanOutOfSampleProjLoss,
        maxOutOfSampleProjLoss: maxProjLoss,
        candArrivals: candAudit.arrivals,
        candExits: candAudit.exits,
        candTimeouts: candAudit.timeouts,
        candMeanHarmonic: candAudit.meanHarmonic,
        candMeanPhysical: candAudit.meanPhysical,
        dampedMeanPhysical: dampedAuditBest?.meanPhysical ?? null,
        directMeanPhysical: directAudit?.meanPhysical ?? null,
        incArrivals: incAudit.arrivals,
        incExits: incAudit.exits,
        incMeanHarmonic: incAudit.meanHarmonic,
        incMeanPhysical: incAudit.meanPhysical,
      });
      if (typeof onProgress === "function") {
        onProgress({
          stage: "train",
          generation: g + 1,
          totalGenerations: generations,
          accepted,
          acceptMode,
          incArrivals: incAudit.arrivals,
          validationPoints,
          incMeanPhysical: incAudit.meanPhysical,
          incMeanHarmonic: incAudit.meanHarmonic,
          acceptedGenerations: history.filter(h => h.accepted).length,
          elapsedMs: performance.now() - t0,
        });
      }
    }

    const finalTheta = await readF32(device, incThetaBuf);
    const initialTheta = initTheta.subarray(0, B * spec.m).slice();
    const allEvalConverged = history.every(h => h.evalConverged && h.candEvalConverged);
    return {
      problem: spec.name,
      dynamicSource: userAst ? "user_ast_wgsl" : "builtin_chain",
      userWgslCommonHash,
      d: spec.d,
      m: spec.m,
      basisType,
      operator,
      nSwitchParents,
      kernelVersion: userAst ? MESHFREE_USER_AST_KERNEL_VERSION : MESHFREE_KERNEL_VERSION,
      acceptanceMetric,
      allowDirectCandidate,
      initialIncumbentScale,
      B,
      collocationPoints,
      validationPoints,
      valOutsideTargetCount,
      policies,
      generations,
      evalSweeps,
      evalTolerance,
      evalMode: "fixed_sweeps_approximate",
      allEvalConverged,
      seed,
      estimatedBytes: estBytes,
      totalMs: performance.now() - t0,
      initialIncumbentAudit,
      finalIncumbentAudit: incAudit,
      acceptedGenerations: history.filter(h => h.accepted).length,
      rejectedGenerations: history.filter(h => !h.accepted).length,
      history,
      basis,
      initialTheta,
      finalTheta,
      ...(captureArchiveSnapshot
        ? {
            archiveSnapshot: {
              lastEvaluatedTheta,
              lastEvaluatedW,
              historicalChampionThetas,
              initialPopulationTheta: Float32Array.from(initTheta),
              collocationStates: Float32Array.from(X),
              validationStates: Float32Array.from(Xval),
              projectionMatrixShape: [B, collocationPoints],
              ridge,
              rate,
              sigma,
              policies,
              constantTailCount: constCount,
            },
          }
        : {}),
    };
  } finally {
    destroyAll();
  }
}

// ============================================================================
// Independent f64 RK4 Closed-Loop Generalization Evaluator (unseen test set)
// ============================================================================

function rhsMF64(x, u, d, m, chainMode) {
  const out = new Float64Array(d);
  const L = d / m;
  if (chainMode === 1) {
    for (let c = 0; c < m; c++) {
      const base = 2 * c;
      out[base] = x[base + 1] + 0.08 * Math.sin(x[(base + 2) % d]);
      out[base + 1] = u[c];
    }
    return out;
  }
  for (let c = 0; c < m; c++) {
    const base = c * L;
    const neigh = ((c + 1) % m) * L;
    for (let j = 0; j < L - 1; j++) {
      out[base + j] = -0.55 * x[base + j] + 0.55 * x[base + j + 1] + (j === 0 ? 0.12 * Math.sin(x[neigh]) : 0);
    }
    out[base + L - 1] = -0.55 * x[base + L - 1] + u[c];
  }
  return out;
}

function costRateMF64(x, u, spec) {
  let x2 = 0, u2 = 0;
  for (let k = 0; k < spec.d; k++) x2 += x[k] * x[k];
  for (let c = 0; c < spec.m; c++) u2 += u[c] * u[c];
  return spec.costParams[0] + spec.costParams[1] * (x2 / spec.d) + spec.costParams[2] * (u2 / spec.m);
}

export function evalPolicyF64(x, theta, basis, m) {
  const phi = evalBasisF64(x, basis);
  const u = new Float64Array(m);
  for (let c = 0; c < m; c++) {
    let s = 0;
    for (let b = 0; b < basis.B; b++) s += phi[b] * theta[b * m + c];
    u[c] = Math.max(-1, Math.min(1, s));
  }
  return u;
}

export function evaluateTestSetF64(spec, testStates, count, policyFn, substeps = 4) {
  const { d, m, dt, targetRadius, horizonSteps, chainMode } = spec;
  const h = dt / substeps;
  let arrivals = 0, exits = 0, timeouts = 0, sumCost = 0, sumHarmonic = 0;

  for (let i = 0; i < count; i++) {
    const x = Float64Array.from(testStates.subarray(i * d, (i + 1) * d));
    let J = 0, arrived = false, exited = false;
    const inTgt = () => { for (let k = 0; k < d; k++) if (Math.abs(x[k]) > targetRadius) return false; return true; };
    const inDom = () => { for (let k = 0; k < d; k++) if (Math.abs(x[k]) > 1.0) return false; return true; };

    for (let step = 0; step < horizonSteps; step++) {
      if (inTgt()) { arrived = true; break; }
      const u = policyFn(x);
      const r0 = costRateMF64(x, u, spec);
      for (let s = 0; s < substeps; s++) {
        const k1 = rhsMF64(x, u, d, m, chainMode);
        const x2 = new Float64Array(d); for (let k = 0; k < d; k++) x2[k] = x[k] + 0.5 * h * k1[k];
        const k2 = rhsMF64(x2, u, d, m, chainMode);
        const x3 = new Float64Array(d); for (let k = 0; k < d; k++) x3[k] = x[k] + 0.5 * h * k2[k];
        const k3 = rhsMF64(x3, u, d, m, chainMode);
        const x4 = new Float64Array(d); for (let k = 0; k < d; k++) x4[k] = x[k] + h * k3[k];
        const k4 = rhsMF64(x4, u, d, m, chainMode);
        for (let k = 0; k < d; k++) x[k] += (h / 6) * (k1[k] + 2 * k2[k] + 2 * k3[k] + k4[k]);
        if (!inDom()) { exited = true; break; }
      }
      if (exited) break;
      const r1 = costRateMF64(x, u, spec);
      J += 0.5 * dt * (r0 + r1);
    }
    if (!arrived && !exited && inTgt()) arrived = true;
    if (exited) { exits++; sumHarmonic += 1; }
    else if (arrived) { arrivals++; sumCost += J; sumHarmonic += J / (1 + J); }
    else { timeouts++; sumHarmonic += 1; }
  }

  return {
    total: count,
    arrivals,
    arrivalRate: arrivals / count,
    exits,
    timeouts,
    meanRealCost: arrivals > 0 ? sumCost / arrivals : null,
    meanHarmonicAll: sumHarmonic / count,
  };
}
