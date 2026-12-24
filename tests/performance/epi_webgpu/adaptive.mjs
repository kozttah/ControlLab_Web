// EPI-08 · Adaptive tensor-mesh EPI on WebGPU (Grüne defect indicator + grouped Jacobi).
// Strictly research-only inside tests/performance/epi_webgpu/.
// Architecture separates dynamics (step_dynamics) from scalar cost (stage_cost) to stay MEPI-ready.

export const PROBLEMS = {
  double_integrator: {
    id: 0,
    name: "double_integrator",
    domain: [[-1, 1], [-1, 1]],
    bounds: [[-1, 1], [0, 0]],
    targetHalf: [0.15, 0.15],
    dt: 0.1,
    costMode: 0, // 0 = minimum time (l = 1), 1 = quadratic (c0 + q*|x|^2 + r*|u|^2)
    costParams: [1.0, 0.0, 0.0, 0.0],
    probeControls: [[-1, 0], [-0.5, 0], [0, 0], [0.5, 0], [1, 0]],
  },
  double_integrator_quad: {
    id: 0,
    name: "double_integrator_quad",
    domain: [[-1, 1], [-1, 1]],
    bounds: [[-1, 1], [0, 0]],
    targetHalf: [0.15, 0.15],
    dt: 0.1,
    costMode: 1,
    costParams: [0.25, 0.5, 0.25, 0.5],
    probeControls: [[-1, 0], [-0.5, 0], [0, 0], [0.5, 0], [1, 0]],
  },
  static_flow: {
    id: 1,
    name: "static_flow",
    domain: [[-1, 1], [-1, 1]],
    bounds: [[-1, 1], [-1, 1]],
    targetHalf: [0.15, 0.15],
    dt: 0.1,
    costMode: 0,
    costParams: [1.0, 0.0, 0.0, 0.0],
    probeControls: [[-1, 0], [1, 0], [0, -1], [0, 1], [-1, -1], [-1, 1], [1, -1], [1, 1], [0, 0]],
  },
  static_flow_energy: {
    id: 1,
    name: "static_flow_energy",
    domain: [[-1, 1], [-1, 1]],
    bounds: [[-1, 1], [-1, 1]],
    targetHalf: [0.15, 0.15],
    dt: 0.1,
    costMode: 1,
    costParams: [0.5, 0.0, 0.0, 0.5],
    probeControls: [[-1, 0], [1, 0], [0, -1], [0, 1], [-1, -1], [-1, 1], [1, -1], [1, 1], [0, 0]],
  },
};

const WGSL_COMMON = `
struct MeshCfg {
  nx: u32, ny: u32, p: u32, problemId: u32,
  dt: f32, targetRx: f32, targetRy: f32, costMode: u32,
  c0: f32, qx: f32, qy: f32, ru: f32,
  xMin: f32, xMax: f32, yMin: f32, yMax: f32,
};

fn in_target(x: vec2f, cfg: MeshCfg) -> bool {
  return abs(x.x) <= cfg.targetRx && abs(x.y) <= cfg.targetRy;
}

fn in_domain(x: vec2f, cfg: MeshCfg) -> bool {
  return x.x >= cfg.xMin && x.x <= cfg.xMax && x.y >= cfg.yMin && x.y <= cfg.yMax;
}

// Shared dynamics (MEPI-ready: independent of scalar objective).
fn rhs(x: vec2f, u: vec2f, problemId: u32) -> vec2f {
  if (problemId == 0u) {
    // Double integrator: x1' = x2, x2' = u1
    return vec2f(x.y, u.x);
  }
  // Nonlinear static flow field (Campos et al. benchmark class):
  // x1' = u1 + 0.45*sin(pi*x2), x2' = u2 + 0.35*cos(pi*x1)
  let pi = 3.14159265359;
  return vec2f(u.x + 0.45 * sin(pi * x.y), u.y + 0.35 * cos(pi * x.x));
}

// Explicit RK2 (Heun / trapezoidal predictor-corrector) with domain check on intermediate stage.
fn step_dynamics(x: vec2f, u: vec2f, cfg: MeshCfg) -> vec3f {
  let f0 = rhs(x, u, cfg.problemId);
  let x1 = x + cfg.dt * f0;
  if (!in_domain(x1, cfg)) { return vec3f(x1, 0.0); }
  let f1 = rhs(x1, u, cfg.problemId);
  let xn = x + 0.5 * cfg.dt * (f0 + f1);
  if (!in_domain(xn, cfg)) { return vec3f(xn, 0.0); }
  return vec3f(xn, 1.0);
}

// Objective-specific running cost rate (MEPI-ready: separable per objective).
fn cost_rate(x: vec2f, u: vec2f, cfg: MeshCfg) -> f32 {
  if (cfg.costMode == 0u) { return cfg.c0; }
  return cfg.c0 + cfg.qx * x.x * x.x + cfg.qy * x.y * x.y + cfg.ru * dot(u, u);
}

fn stage_cost(x: vec2f, xn: vec2f, u: vec2f, cfg: MeshCfg) -> f32 {
  return 0.5 * cfg.dt * (cost_rate(x, u, cfg) + cost_rate(xn, u, cfg));
}

fn harmonic_update(v: f32, g: f32) -> f32 {
  let vc = clamp(v, 0.0, 1.0);
  let a = g * (1.0 - vc);
  return (vc + a) / (1.0 + a);
}
`;

const EVAL_SHADER = WGSL_COMMON + `
@group(0) @binding(0) var<uniform> cfg: MeshCfg;
@group(0) @binding(1) var<storage,read> xs: array<f32>;
@group(0) @binding(2) var<storage,read> ys: array<f32>;
@group(0) @binding(3) var<storage,read> actions: array<vec2f>;
@group(0) @binding(4) var<storage,read> prev: array<f32>;
@group(0) @binding(5) var<storage,read_write> next: array<f32>;
@group(0) @binding(6) var<storage,read_write> residual: array<atomic<u32>>;
override cutoff: u32 = 0u;

fn locate_x(val: f32) -> vec2f {
  var lo = 0u;
  var hi = cfg.nx - 1u;
  if (val <= xs[0]) { return vec2f(0.0, 0.0); }
  if (val >= xs[hi]) { return vec2f(f32(hi - 1u), 1.0); }
  while (hi - lo > 1u) {
    let mid = (lo + hi) >> 1u;
    if (xs[mid] <= val) { lo = mid; } else { hi = mid; }
  }
  let span = xs[hi] - xs[lo];
  let frac = select(0.0, clamp((val - xs[lo]) / span, 0.0, 1.0), span > 0.0);
  return vec2f(f32(lo), frac);
}

fn locate_y(val: f32) -> vec2f {
  var lo = 0u;
  var hi = cfg.ny - 1u;
  if (val <= ys[0]) { return vec2f(0.0, 0.0); }
  if (val >= ys[hi]) { return vec2f(f32(hi - 1u), 1.0); }
  while (hi - lo > 1u) {
    let mid = (lo + hi) >> 1u;
    if (ys[mid] <= val) { lo = mid; } else { hi = mid; }
  }
  let span = ys[hi] - ys[lo];
  let frac = select(0.0, clamp((val - ys[lo]) / span, 0.0, 1.0), span > 0.0);
  return vec2f(f32(lo), frac);
}

fn interp_value(q: vec2f, policy: u32) -> f32 {
  if (in_target(q, cfg)) { return 0.0; }
  let lx = locate_x(q.x);
  let ly = locate_y(q.y);
  let ix = u32(lx.x);
  let iy = u32(ly.x);
  let fx = lx.y;
  let fy = ly.y;
  var v = 0.0;
  for (var k = 0u; k < 4u; k++) {
    let ox = k & 1u;
    let oy = k >> 1u;
    let wx = select(1.0 - fx, fx, ox == 1u);
    let wy = select(1.0 - fy, fy, oy == 1u);
    let w = wx * wy;
    if (w > 0.0) {
      let idx = ((iy + oy) * cfg.nx + (ix + ox)) * cfg.p + policy;
      let z = prev[idx];
      if (z < 0.0) { return -1.0; }
      v += w * z;
    }
  }
  return clamp(v, 0.0, 1.0);
}

@compute @workgroup_size(64)
fn main(@builtin(global_invocation_id) id: vec3u) {
  let i = id.x;
  if (i >= arrayLength(&next)) { return; }
  let node = i / cfg.p;
  let ix = node % cfg.nx;
  let iy = node / cfg.nx;
  let pos = vec2f(xs[ix], ys[iy]);
  let terminal = in_target(pos, cfg);
  if (cfg.dt == 0.0) {
    next[i] = select(1.0, 0.0, terminal);
    return;
  }
  let slot = arrayLength(&residual) - 1u;
  if (slot > 0u && atomicLoad(&residual[slot - 1u]) <= cutoff) { return; }
  var v = 0.0;
  if (!terminal) {
    let u = actions[i];
    let step = step_dynamics(pos, u, cfg);
    if (step.z < 0.5) {
      v = -1.0;
    } else {
      let vn = interp_value(step.xy, i % cfg.p);
      if (vn < 0.0) {
        v = -1.0;
      } else {
        let g = stage_cost(pos, step.xy, u, cfg);
        v = harmonic_update(vn, g);
      }
    }
  }
  next[i] = v;
  let change = abs(v - prev[i]);
  if (change > 0.0) { atomicMax(&residual[slot], bitcast<u32>(change)); }
}
`;

export const ADAPTIVE_KERNEL_VERSION = "epi16-bellman-envelope-v1";

const ELITE_SHADER = WGSL_COMMON + `
struct AuditCfg {
  steps: u32, slack: f32, opMode: u32, _pad1: u32,
};
@group(0) @binding(0) var<uniform> cfg: MeshCfg;
@group(0) @binding(1) var<uniform> acfg: AuditCfg;
@group(0) @binding(2) var<storage,read> xs: array<f32>;
@group(0) @binding(3) var<storage,read> ys: array<f32>;
@group(0) @binding(4) var<storage,read> scores: array<f32>;
@group(0) @binding(5) var<storage,read> source: array<vec2f>;
@group(0) @binding(6) var<storage,read_write> owners: array<i32>;
@group(0) @binding(7) var<storage,read_write> candidate: array<vec2f>;
@group(0) @binding(8) var<storage,read_write> counts: array<atomic<u32>>;
@group(0) @binding(9) var<storage,read> updated: array<f32>;
@group(0) @binding(10) var<storage,read_write> envelope: array<f32>;

fn locate_x(val: f32) -> vec2f {
  var lo = 0u;
  var hi = cfg.nx - 1u;
  if (val <= xs[0]) { return vec2f(0.0, 0.0); }
  if (val >= xs[hi]) { return vec2f(f32(hi - 1u), 1.0); }
  while (hi - lo > 1u) {
    let mid = (lo + hi) >> 1u;
    if (xs[mid] <= val) { lo = mid; } else { hi = mid; }
  }
  let span = xs[hi] - xs[lo];
  let frac = select(0.0, clamp((val - xs[lo]) / span, 0.0, 1.0), span > 0.0);
  return vec2f(f32(lo), frac);
}

fn locate_y(val: f32) -> vec2f {
  var lo = 0u;
  var hi = cfg.ny - 1u;
  if (val <= ys[0]) { return vec2f(0.0, 0.0); }
  if (val >= ys[hi]) { return vec2f(f32(hi - 1u), 1.0); }
  while (hi - lo > 1u) {
    let mid = (lo + hi) >> 1u;
    if (ys[mid] <= val) { lo = mid; } else { hi = mid; }
  }
  let span = ys[hi] - ys[lo];
  let frac = select(0.0, clamp((val - ys[lo]) / span, 0.0, 1.0), span > 0.0);
  return vec2f(f32(lo), frac);
}

fn interp_control(q: vec2f) -> vec2f {
  let lx = locate_x(q.x);
  let ly = locate_y(q.y);
  let ix = u32(lx.x);
  let iy = u32(ly.x);
  let fx = lx.y;
  let fy = ly.y;
  var u = vec2f(0.0);
  for (var k = 0u; k < 4u; k++) {
    let ox = k & 1u;
    let oy = k >> 1u;
    let wx = select(1.0 - fx, fx, ox == 1u);
    let wy = select(1.0 - fy, fy, oy == 1u);
    u += (wx * wy) * candidate[(iy + oy) * cfg.nx + (ix + ox)];
  }
  return u;
}

fn interp_env(q: vec2f) -> f32 {
  let lx = locate_x(q.x);
  let ly = locate_y(q.y);
  let ix = u32(lx.x);
  let iy = u32(ly.x);
  let fx = lx.y;
  let fy = ly.y;
  var v = 0.0;
  for (var k = 0u; k < 4u; k++) {
    let ox = k & 1u;
    let oy = k >> 1u;
    let wx = select(1.0 - fx, fx, ox == 1u);
    let wy = select(1.0 - fy, fy, oy == 1u);
    let w = wx * wy;
    if (w > 0.0) {
      let val = envelope[(iy + oy) * cfg.nx + (ix + ox)];
      if (val < 0.0) { return -1.0; }
      v += w * val;
    }
  }
  return clamp(v, 0.0, 1.0);
}

// Pass 1 (Value Switching): nodal pointwise lower envelope W(x) = min_{p in P} Vbar_p(x).
@compute @workgroup_size(64)
fn build_envelope(@builtin(global_invocation_id) id: vec3u) {
  let i = id.x;
  if (i >= arrayLength(&envelope)) { return; }
  var best = 2.0f;
  for (var j = 0u; j < cfg.p; j++) {
    let v = scores[i * cfg.p + j];
    if (v >= 0.0 && v <= 1.0 && v < best) { best = v; }
  }
  envelope[i] = select(-1.0f, best, best <= 1.0f);
}

// Pass 2 (Policy Switching): greedy harmonic Bellman improvement over U_P(x) using I W[x_next].
@compute @workgroup_size(64)
fn pick(@builtin(global_invocation_id) id: vec3u) {
  let i = id.x;
  if (i >= arrayLength(&owners)) { return; }
  var minV = 2.0f;
  var argminV = -1i;
  for (var j = 0u; j < cfg.p; j++) {
    let v = scores[i * cfg.p + j];
    if (v >= 0.0 && v <= 1.0 && v < minV) {
      minV = v;
      argminV = i32(j);
    }
  }
  if (acfg.opMode == 1u) {
    owners[i] = argminV;
    if (argminV < 0) {
      atomicAdd(&counts[0], 1u);
      candidate[i] = source[i * cfg.p];
      return;
    }
    candidate[i] = source[i * cfg.p + u32(argminV)];
    return;
  }
  let ix = i % cfg.nx;
  let iy = i / cfg.nx;
  let q = vec2f(xs[ix], ys[iy]);
  if (in_target(q, cfg)) {
    owners[i] = argminV;
    if (argminV < 0) {
      atomicAdd(&counts[0], 1u);
      candidate[i] = source[i * cfg.p];
      return;
    }
    candidate[i] = source[i * cfg.p + u32(argminV)];
    return;
  }
  var bestQ = 2.0f;
  var winner = -1i;
  for (var j = 0u; j < cfg.p; j++) {
    let u = source[i * cfg.p + j];
    let step = step_dynamics(q, u, cfg);
    if (step.z >= 0.5) {
      let w = select(interp_env(step.xy), 0.0, in_target(step.xy, cfg));
      if (w >= 0.0) {
        let g = stage_cost(q, step.xy, u, cfg);
        let qv = harmonic_update(w, g);
        if (qv >= 0.0 && qv <= 1.0 && qv < bestQ) {
          bestQ = qv;
          winner = i32(j);
        }
      }
    }
  }
  if (winner < 0) {
    winner = argminV;
  }
  owners[i] = winner;
  if (winner < 0) {
    atomicAdd(&counts[0], 1u);
    candidate[i] = source[i * cfg.p];
    return;
  }
  candidate[i] = source[i * cfg.p + u32(winner)];
}

// counts[0]=missing, counts[1]=regressions, counts[2]=exits, counts[3]=timeouts, counts[4]=arrivals
// counts[5]=sum_v_fixed (fixed-point 1e4 scaled sum for fast GPU reduction)
@compute @workgroup_size(64)
fn audit(@builtin(global_invocation_id) id: vec3u) {
  let i = id.x;
  if (i >= arrayLength(&owners)) { return; }
  let v = updated[i];
  let v_eff = select(v, 1.0, v < 0.0);
  atomicAdd(&counts[5], u32(round(clamp(v_eff, 0.0, 1.0) * 10000.0)));
  let env = envelope[i];
  if (env >= 0.0) {
    if (v < 0.0 || v > env + acfg.slack) {
      atomicAdd(&counts[1], 1u);
    }
  }
  let ix = i % cfg.nx;
  let iy = i / cfg.nx;
  var q = vec2f(xs[ix], ys[iy]);
  for (var t = 0u; t < acfg.steps; t++) {
    if (in_target(q, cfg)) {
      atomicAdd(&counts[4], 1u);
      return;
    }
    let u = interp_control(q);
    let step = step_dynamics(q, u, cfg);
    if (step.z < 0.5) {
      atomicAdd(&counts[2], 1u);
      return;
    }
    q = step.xy;
  }
  if (in_target(q, cfg)) {
    atomicAdd(&counts[4], 1u);
  } else {
    atomicAdd(&counts[3], 1u);
  }
}
`;

const BREED_SHADER = WGSL_COMMON + `
struct BreedCfg {
  p: u32, seed: u32, generation: u32, accepted: u32,
  lo: vec2f, hi: vec2f, rate: f32, sigma: f32,
  constCount: u32, nNodes: u32, opMode: u32, nSwitchParents: u32,
};
@group(0) @binding(0) var<uniform> cfg: BreedCfg;
@group(0) @binding(1) var<storage,read> costs: array<f32>;
@group(0) @binding(2) var<storage,read> parents: array<vec2f>;
@group(0) @binding(3) var<storage,read_write> fitness: array<f32>;
@group(0) @binding(4) var<storage,read> elite: array<vec2f>;
@group(0) @binding(5) var<storage,read_write> children: array<vec2f>;
@group(0) @binding(6) var<storage,read> constActions: array<vec2f>;
@group(0) @binding(7) var<uniform> mcfg: MeshCfg;
@group(0) @binding(8) var<storage,read> axes: array<f32>;
@group(0) @binding(9) var<storage,read_write> childEnv: array<f32>;

var<workgroup> sums: array<f32, 64>;
@compute @workgroup_size(64)
fn score(@builtin(workgroup_id) group: vec3u, @builtin(local_invocation_index) k: u32) {
  let p = group.x;
  var sum = 0.0;
  for (var i = k * cfg.p + p; i < arrayLength(&costs); i += 64u * cfg.p) {
    let v = costs[i];
    sum += select(v, 1.0, v < 0.0);
  }
  sums[k] = sum;
  workgroupBarrier();
  for (var stride = 32u; stride > 0u; stride >>= 1u) {
    if (k < stride) { sums[k] += sums[k + stride]; }
    workgroupBarrier();
  }
  if (k == 0u) { fitness[p] = sums[0] / f32(cfg.nNodes); }
}

fn hash32(input: u32) -> u32 {
  var z = input;
  z = (z ^ (z >> 16u)) * 0x7feb352du;
  z = (z ^ (z >> 15u)) * 0x846ca68bu;
  return z ^ (z >> 16u);
}

fn rnd(index: u32, stream: u32) -> f32 {
  let key = hash32(cfg.seed ^ 0xd1b54a35u) ^ hash32(cfg.generation + 1u);
  let bits = hash32(hash32(index + 0x9e3779b9u) ^ hash32(stream + 101u) ^ key);
  return (f32(bits >> 9u) + 0.5) / 8388608.0;
}

fn tournament(child: u32, s: u32) -> u32 {
  let a = min(cfg.p - 1u, u32(rnd(child, s) * f32(cfg.p)));
  let b = min(cfg.p - 1u, u32(rnd(child, s + 1u) * f32(cfg.p)));
  return select(a, b, fitness[b] < fitness[a] || (fitness[b] == fitness[a] && b < a));
}

fn locate_x_b(val: f32) -> vec2f {
  var lo = 0u;
  var hi = mcfg.nx - 1u;
  if (val <= axes[0]) { return vec2f(0.0, 0.0); }
  if (val >= axes[hi]) { return vec2f(f32(hi - 1u), 1.0); }
  while (hi - lo > 1u) {
    let mid = (lo + hi) >> 1u;
    if (axes[mid] <= val) { lo = mid; } else { hi = mid; }
  }
  let span = axes[hi] - axes[lo];
  let frac = select(0.0, clamp((val - axes[lo]) / span, 0.0, 1.0), span > 0.0);
  return vec2f(f32(lo), frac);
}

fn locate_y_b(val: f32) -> vec2f {
  let yOff = mcfg.nx;
  var lo = 0u;
  var hi = mcfg.ny - 1u;
  if (val <= axes[yOff]) { return vec2f(0.0, 0.0); }
  if (val >= axes[yOff + hi]) { return vec2f(f32(hi - 1u), 1.0); }
  while (hi - lo > 1u) {
    let mid = (lo + hi) >> 1u;
    if (axes[yOff + mid] <= val) { lo = mid; } else { hi = mid; }
  }
  let span = axes[yOff + hi] - axes[yOff + lo];
  let frac = select(0.0, clamp((val - axes[yOff + lo]) / span, 0.0, 1.0), span > 0.0);
  return vec2f(f32(lo), frac);
}

fn interp_child_env(q: vec2f, child: u32) -> f32 {
  let lx = locate_x_b(q.x);
  let ly = locate_y_b(q.y);
  let ix = u32(lx.x);
  let iy = u32(ly.x);
  let fx = lx.y;
  let fy = ly.y;
  var v = 0.0;
  for (var k = 0u; k < 4u; k++) {
    let ox = k & 1u;
    let oy = k >> 1u;
    let wx = select(1.0 - fx, fx, ox == 1u);
    let wy = select(1.0 - fy, fy, oy == 1u);
    let w = wx * wy;
    if (w > 0.0) {
      let val = childEnv[((iy + oy) * mcfg.nx + (ix + ox)) * cfg.p + child];
      if (val < 0.0) { return -1.0; }
      v += w * val;
    }
  }
  return clamp(v, 0.0, 1.0);
}

// Pass 1 for switching crossover: pointwise lower envelope over each switching child's parent subset.
@compute @workgroup_size(64)
fn child_envelope(@builtin(global_invocation_id) id: vec3u) {
  let i = id.x;
  if (i >= arrayLength(&childEnv)) { return; }
  let j = i % cfg.p;
  if (j == 0u || (cfg.constCount > 0u && j >= cfg.p - cfg.constCount) || (j % 2u) == 0u) {
    childEnv[i] = -1.0f;
    return;
  }
  let offset = i - j;
  let pa = tournament(j, 0u);
  let pb = tournament(j, 2u);
  var best = 2.0f;
  let va = costs[offset + pa];
  if (va >= 0.0 && va <= 1.0 && va < best) { best = va; }
  let vb = costs[offset + pb];
  if (vb >= 0.0 && vb <= 1.0 && vb < best) { best = vb; }
  if (cfg.nSwitchParents >= 3u) {
    let pc = tournament(j, 8u);
    let vc = costs[offset + pc];
    if (vc >= 0.0 && vc <= 1.0 && vc < best) { best = vc; }
  }
  childEnv[i] = select(-1.0f, best, best <= 1.0f);
}

@compute @workgroup_size(64)
fn breed(@builtin(global_invocation_id) id: vec3u) {
  let i = id.x;
  if (i >= arrayLength(&children)) { return; }
  let j = i % cfg.p;
  let offset = i - j;
  // Column 0: protected elite (or incumbent)
  if (j == 0u) {
    children[i] = select(parents[i], elite[i / cfg.p], cfg.accepted == 1u);
    return;
  }
  // Last constCount columns: constant control exploration policies (Campos et al. Alg. 2)
  if (cfg.constCount > 0u && j >= cfg.p - cfg.constCount) {
    let cIdx = j - (cfg.p - cfg.constCount);
    children[i] = constActions[cIdx];
    return;
  }
  let pa = tournament(j, 0u);
  let pb = tournament(j, 2u);
  let a = offset + pa;
  let b = offset + pb;
  var u = parents[a];
  if (j % 2u == 1u) {
    if (cfg.opMode == 1u) {
      let x = costs[a];
      let y = costs[b];
      if (y >= 0.0 && (x < 0.0 || y < x)) { u = parents[b]; }
    } else {
      let node = i / cfg.p;
      let ix = node % mcfg.nx;
      let iy = node / mcfg.nx;
      let q = vec2f(axes[ix], axes[mcfg.nx + iy]);
      var parIds: array<u32, 3>;
      parIds[0] = pa;
      parIds[1] = pb;
      parIds[2] = select(pa, tournament(j, 8u), cfg.nSwitchParents >= 3u);
      let nPar = min(cfg.nSwitchParents, 3u);
      if (in_target(q, mcfg)) {
        var bestV = 2.0f;
        for (var k = 0u; k < nPar; k++) {
          let v = costs[offset + parIds[k]];
          if (v >= 0.0 && v <= 1.0 && v < bestV) { bestV = v; u = parents[offset + parIds[k]]; }
        }
      } else {
        var bestQ = 2.0f;
        var found = false;
        for (var k = 0u; k < nPar; k++) {
          let candU = parents[offset + parIds[k]];
          let step = step_dynamics(q, candU, mcfg);
          if (step.z >= 0.5) {
            let w = select(interp_child_env(step.xy, j), 0.0, in_target(step.xy, mcfg));
            if (w >= 0.0) {
              let g = stage_cost(q, step.xy, candU, mcfg);
              let qv = harmonic_update(w, g);
              if (qv >= 0.0 && qv <= 1.0 && qv < bestQ) {
                bestQ = qv;
                u = candU;
                found = true;
              }
            }
          }
        }
        if (!found) {
          var bestV = 2.0f;
          for (var k = 0u; k < nPar; k++) {
            let v = costs[offset + parIds[k]];
            if (v >= 0.0 && v <= 1.0 && v < bestV) { bestV = v; u = parents[offset + parIds[k]]; }
          }
        }
      }
    }
  } else {
    u = mix(u, parents[b], rnd(j, 4u));
  }
  if (rnd(i, 5u) < cfg.rate) {
    let angle = 6.28318530718 * rnd(i, 6u);
    let radius = sqrt(-2.0 * log(rnd(i, 7u)));
    u += cfg.sigma * (cfg.hi - cfg.lo) * radius * vec2f(cos(angle), sin(angle));
  }
  children[i] = clamp(u, cfg.lo, cfg.hi);
}
`;

// Grüne sampled Bellman defect + policy-switch detector on GPU.
const DEFECT_SHADER = WGSL_COMMON + `
@group(0) @binding(0) var<uniform> cfg: MeshCfg;
@group(0) @binding(1) var<storage,read> xs: array<f32>;
@group(0) @binding(2) var<storage,read> ys: array<f32>;
@group(0) @binding(3) var<storage,read> values: array<f32>;
@group(0) @binding(4) var<storage,read> elite: array<vec2f>;
@group(0) @binding(5) var<storage,read> probes: array<vec2f>;
// Output per cell: vec4f(maxDefect, contrastX, contrastY, policyJump)
@group(0) @binding(6) var<storage,read_write> cellOut: array<vec4f>;

fn locate_x(val: f32) -> vec2f {
  var lo = 0u;
  var hi = cfg.nx - 1u;
  if (val <= xs[0]) { return vec2f(0.0, 0.0); }
  if (val >= xs[hi]) { return vec2f(f32(hi - 1u), 1.0); }
  while (hi - lo > 1u) {
    let mid = (lo + hi) >> 1u;
    if (xs[mid] <= val) { lo = mid; } else { hi = mid; }
  }
  let span = xs[hi] - xs[lo];
  let frac = select(0.0, clamp((val - xs[lo]) / span, 0.0, 1.0), span > 0.0);
  return vec2f(f32(lo), frac);
}

fn locate_y(val: f32) -> vec2f {
  var lo = 0u;
  var hi = cfg.ny - 1u;
  if (val <= ys[0]) { return vec2f(0.0, 0.0); }
  if (val >= ys[hi]) { return vec2f(f32(hi - 1u), 1.0); }
  while (hi - lo > 1u) {
    let mid = (lo + hi) >> 1u;
    if (ys[mid] <= val) { lo = mid; } else { hi = mid; }
  }
  let span = ys[hi] - ys[lo];
  let frac = select(0.0, clamp((val - ys[lo]) / span, 0.0, 1.0), span > 0.0);
  return vec2f(f32(lo), frac);
}

fn interp_val(q: vec2f) -> f32 {
  if (in_target(q, cfg)) { return 0.0; }
  let lx = locate_x(q.x);
  let ly = locate_y(q.y);
  let ix = u32(lx.x);
  let iy = u32(ly.x);
  let fx = lx.y;
  let fy = ly.y;
  var v = 0.0;
  for (var k = 0u; k < 4u; k++) {
    let ox = k & 1u;
    let oy = k >> 1u;
    let wx = select(1.0 - fx, fx, ox == 1u);
    let wy = select(1.0 - fy, fy, oy == 1u);
    let w = wx * wy;
    if (w > 0.0) {
      let z = values[(iy + oy) * cfg.nx + (ix + ox)];
      if (z < 0.0) { return 1.0; }
      v += w * z;
    }
  }
  return clamp(v, 0.0, 1.0);
}

fn interp_u(q: vec2f) -> vec2f {
  let lx = locate_x(q.x);
  let ly = locate_y(q.y);
  let ix = u32(lx.x);
  let iy = u32(ly.x);
  let fx = lx.y;
  let fy = ly.y;
  var u = vec2f(0.0);
  for (var k = 0u; k < 4u; k++) {
    let ox = k & 1u;
    let oy = k >> 1u;
    let wx = select(1.0 - fx, fx, ox == 1u);
    let wy = select(1.0 - fy, fy, oy == 1u);
    u += (wx * wy) * elite[(iy + oy) * cfg.nx + (ix + ox)];
  }
  return u;
}

fn eval_backup(q: vec2f, u: vec2f) -> f32 {
  let step = step_dynamics(q, u, cfg);
  if (step.z < 0.5) { return 1.0; }
  let vn = interp_val(step.xy);
  let g = stage_cost(q, step.xy, u, cfg);
  return harmonic_update(vn, g);
}

fn point_residual(q: vec2f) -> f32 {
  if (in_target(q, cfg)) { return 0.0; }
  let v_interp = interp_val(q);
  var best = eval_backup(q, interp_u(q));
  let nProbes = arrayLength(&probes);
  for (var k = 0u; k < nProbes; k++) {
    best = min(best, eval_backup(q, probes[k]));
  }
  return v_interp - best;
}

@compute @workgroup_size(64)
fn main(@builtin(global_invocation_id) id: vec3u) {
  let c = id.x;
  let cxCount = cfg.nx - 1u;
  let cyCount = cfg.ny - 1u;
  if (c >= cxCount * cyCount) { return; }
  let cx = c % cxCount;
  let cy = c / cxCount;
  let x0 = xs[cx]; let x1 = xs[cx + 1u];
  let y0 = ys[cy]; let y1 = ys[cy + 1u];
  let xm = 0.5 * (x0 + x1);
  let ym = 0.5 * (y0 + y1);

  // 5-point tensor probe stencil (center + 2 per axis, matching adaptive_tensor.py)
  let rC = point_residual(vec2f(xm, ym));
  let rL = point_residual(vec2f(x0 + 0.25 * (x1 - x0), ym));
  let rR = point_residual(vec2f(x0 + 0.75 * (x1 - x0), ym));
  let rB = point_residual(vec2f(xm, y0 + 0.25 * (y1 - y0)));
  let rT = point_residual(vec2f(xm, y0 + 0.75 * (y1 - y0)));

  let maxDef = max(abs(rC), max(max(abs(rL), abs(rR)), max(abs(rB), abs(rT))));
  let contrastX = max(abs(rL - rC), abs(rR - rC));
  let contrastY = max(abs(rB - rC), abs(rT - rC));

  // Corner policy variation (switching region detector)
  let u00 = elite[cy * cfg.nx + cx];
  let u10 = elite[cy * cfg.nx + cx + 1u];
  let u01 = elite[(cy + 1u) * cfg.nx + cx];
  let u11 = elite[(cy + 1u) * cfg.nx + cx + 1u];
  let jump = max(
    max(length(u10 - u00), length(u01 - u00)),
    max(length(u11 - u10), length(u11 - u01))
  );
  cellOut[c] = vec4f(maxDef, contrastX, contrastY, jump);
}
`;

// GPU prolongation of the entire policy population from coarse mesh to fine mesh.
const PROLONG_SHADER = `
struct ProlongCfg {
  oldNx: u32, oldNy: u32, newNx: u32, newNy: u32,
  p: u32, _p0: u32, _p1: u32, _p2: u32,
  lo: vec2f, hi: vec2f,
};
@group(0) @binding(0) var<uniform> cfg: ProlongCfg;
@group(0) @binding(1) var<storage,read> oldXs: array<f32>;
@group(0) @binding(2) var<storage,read> oldYs: array<f32>;
@group(0) @binding(3) var<storage,read> newXs: array<f32>;
@group(0) @binding(4) var<storage,read> newYs: array<f32>;
@group(0) @binding(5) var<storage,read> oldActions: array<vec2f>;
@group(0) @binding(6) var<storage,read_write> newActions: array<vec2f>;

fn locate(val: f32, isX: bool) -> vec2f {
  var lo = 0u;
  var hi = select(cfg.oldNy - 1u, cfg.oldNx - 1u, isX);
  let v0 = select(oldYs[0], oldXs[0], isX);
  let vh = select(oldYs[hi], oldXs[hi], isX);
  if (val <= v0) { return vec2f(0.0, 0.0); }
  if (val >= vh) { return vec2f(f32(hi - 1u), 1.0); }
  while (hi - lo > 1u) {
    let mid = (lo + hi) >> 1u;
    let vm = select(oldYs[mid], oldXs[mid], isX);
    if (vm <= val) { lo = mid; } else { hi = mid; }
  }
  let a = select(oldYs[lo], oldXs[lo], isX);
  let b = select(oldYs[hi], oldXs[hi], isX);
  let frac = select(0.0, clamp((val - a) / (b - a), 0.0, 1.0), b > a);
  return vec2f(f32(lo), frac);
}

@compute @workgroup_size(64)
fn main(@builtin(global_invocation_id) id: vec3u) {
  let i = id.x;
  if (i >= arrayLength(&newActions)) { return; }
  let pol = i % cfg.p;
  let node = i / cfg.p;
  let ix = node % cfg.newNx;
  let iy = node / cfg.newNx;
  let lx = locate(newXs[ix], true);
  let ly = locate(newYs[iy], false);
  let ox0 = u32(lx.x);
  let oy0 = u32(ly.x);
  let fx = lx.y;
  let fy = ly.y;
  var u = vec2f(0.0);
  for (var k = 0u; k < 4u; k++) {
    let dx = k & 1u;
    let dy = k >> 1u;
    let wx = select(1.0 - fx, fx, dx == 1u);
    let wy = select(1.0 - fy, fy, dy == 1u);
    u += (wx * wy) * oldActions[((oy0 + dy) * cfg.oldNx + (ox0 + dx)) * cfg.p + pol];
  }
  newActions[i] = clamp(u, cfg.lo, cfg.hi);
}
`;

function packMeshCfg(xs, ys, p, spec, dtOverride) {
  const buf = new ArrayBuffer(64);
  const u32 = new Uint32Array(buf);
  const f32 = new Float32Array(buf);
  u32[0] = xs.length;
  u32[1] = ys.length;
  u32[2] = p;
  u32[3] = spec.id;
  f32[4] = dtOverride ?? spec.dt;
  f32[5] = spec.targetHalf[0];
  f32[6] = spec.targetHalf[1];
  u32[7] = spec.costMode;
  f32[8] = spec.costParams[0];
  f32[9] = spec.costParams[1];
  f32[10] = spec.costParams[2];
  f32[11] = spec.costParams[3];
  f32[12] = xs[0];
  f32[13] = xs[xs.length - 1];
  f32[14] = ys[0];
  f32[15] = ys[ys.length - 1];
  return buf;
}

export function uniformAxis(lo, hi, count) {
  const arr = new Float32Array(count);
  for (let i = 0; i < count; i++) arr[i] = lo + (hi - lo) * (i / (count - 1));
  arr[0] = lo;
  arr[count - 1] = hi;
  return arr;
}

// Maximum nodes guaranteed free of u32 overflow in audit counts[5] (scale 1e4: 400000*1e4 = 4e9 < 2^32-1).
export const MAX_ADAPTIVE_NODES = 400000;

export function estimateAdaptiveMemoryBytes(nx, ny, p, block = 32) {
  const n = nx * ny;
  const popBytes = 8 * n * p;
  const evalBytes = 8 * n * p + 64 + 8 * block;
  const eliteBytes = 16 * n + 8 * n + 64 + 8 * block; // includes envelope (4*n)
  const breedBytes = 2 * popBytes + 4 * n * p + 4 * p + 64; // includes childEnv (4*n*p)
  const defectBytes = 16 * (nx - 1) * (ny - 1);
  const axesBytes = 4 * (nx + ny);
  // Peak overlap: finalPop + finalElite + finalValues live before finally destroys tables[0,1],
  // plus temporary readBuffer staging copy (up to popBytes during initial incumbent extraction).
  const overlapAndStaging = popBytes + 12 * n + popBytes;
  return popBytes + evalBytes + eliteBytes + breedBytes + defectBytes + axesBytes + overlapAndStaging;
}

async function readBuffer(device, src, TypedArray = Float32Array) {
  const read = device.createBuffer({
    size: src.size,
    usage: GPUBufferUsage.COPY_DST | GPUBufferUsage.MAP_READ,
  });
  try {
    const enc = device.createCommandEncoder();
    enc.copyBufferToBuffer(src, 0, read, 0, src.size);
    device.queue.submit([enc.finish()]);
    await read.mapAsync(GPUMapMode.READ);
    return new TypedArray(read.getMappedRange()).slice();
  } finally {
    read.destroy();
  }
}

export async function createAdaptiveContext(device) {
  const evalMod = device.createShaderModule({ code: EVAL_SHADER });
  const eliteMod = device.createShaderModule({ code: ELITE_SHADER });
  const breedMod = device.createShaderModule({ code: BREED_SHADER });
  const defectMod = device.createShaderModule({ code: DEFECT_SHADER });
  const prolongMod = device.createShaderModule({ code: PROLONG_SHADER });
  const [envPipe, pickPipe, auditPipe, scorePipe, childEnvPipe, breedPipe, defectPipe, prolongPipe] = await Promise.all([
    device.createComputePipelineAsync({ layout: "auto", compute: { module: eliteMod, entryPoint: "build_envelope" } }),
    device.createComputePipelineAsync({ layout: "auto", compute: { module: eliteMod, entryPoint: "pick" } }),
    device.createComputePipelineAsync({ layout: "auto", compute: { module: eliteMod, entryPoint: "audit" } }),
    device.createComputePipelineAsync({ layout: "auto", compute: { module: breedMod, entryPoint: "score" } }),
    device.createComputePipelineAsync({ layout: "auto", compute: { module: breedMod, entryPoint: "child_envelope" } }),
    device.createComputePipelineAsync({ layout: "auto", compute: { module: breedMod, entryPoint: "breed" } }),
    device.createComputePipelineAsync({ layout: "auto", compute: { module: defectMod, entryPoint: "main" } }),
    device.createComputePipelineAsync({ layout: "auto", compute: { module: prolongMod, entryPoint: "main" } }),
  ]);
  const evalCache = new Map();
  async function getEvalPipe(tolerance) {
    const rounded = new Float32Array([tolerance === 0 ? 0 : tolerance]);
    const cutoff = new Uint32Array(rounded.buffer)[0] - (rounded[0] > tolerance ? 1 : 0);
    if (!evalCache.has(cutoff)) {
      evalCache.set(cutoff, await device.createComputePipelineAsync({
        layout: "auto",
        compute: { module: evalMod, entryPoint: "main", constants: { cutoff } },
      }));
    }
    return evalCache.get(cutoff);
  }
  return { device, getEvalPipe, envPipe, pickPipe, auditPipe, scorePipe, childEnvPipe, breedPipe, defectPipe, prolongPipe };
}

export async function evaluateMesh(ctx, xsBuf, ysBuf, xs, ys, actionsBuf, {
  spec, policies, tolerance = 1e-5, maxSweeps = 192, block = 32,
}) {
  if (![1, 8, 16, 32].includes(block)) throw RangeError("Bloco Jacobi inválido");
  const { device } = ctx;
  const n = xs.length * ys.length * policies;
  const bytes = 4 * n;
  const groups = Math.ceil(n / 64);
  const pipe = await ctx.getEvalPipe(tolerance);
  const U = GPUBufferUsage;
  const owned = [];
  const make = (size, usage) => { const b = device.createBuffer({ size, usage }); owned.push(b); return b; };
  const destroy = () => owned.forEach(b => b.destroy());
  try {
    const params = make(64, U.UNIFORM | U.COPY_DST);
    const values = [0, 1].map(() => make(bytes, U.STORAGE | U.COPY_SRC));
    const delta = make(4 * block, U.STORAGE | U.COPY_SRC | U.COPY_DST);
    const read = make(4 * block, U.MAP_READ | U.COPY_DST);
    const bindings = Array.from({ length: block }, (_, slot) => values.map((v, i) =>
      device.createBindGroup({
        layout: pipe.getBindGroupLayout(0),
        entries: [params, xsBuf, ysBuf, actionsBuf, v, values[1 - i], delta].map((buffer, binding) => ({
          binding,
          resource: binding === 6 ? { buffer, size: 4 * (slot + 1) } : { buffer },
        })),
      })
    ));
    function dispatch(src, measure, count = 1) {
      const enc = device.createCommandEncoder();
      enc.clearBuffer(delta);
      for (let j = 0; j < count; j++) {
        const pass = enc.beginComputePass();
        pass.setPipeline(pipe);
        pass.setBindGroup(0, bindings[j][(src + j) % 2]);
        pass.dispatchWorkgroups(groups);
        pass.end();
      }
      if (measure) enc.copyBufferToBuffer(delta, 0, read, 0, 4 * count);
      device.queue.submit([enc.finish()]);
    }
    // Initialize values: 0 on target, 1 elsewhere
    device.queue.writeBuffer(params, 0, packMeshCfg(xs, ys, policies, spec, 0.0));
    dispatch(1, false, 1);
    device.queue.writeBuffer(params, 0, packMeshCfg(xs, ys, policies, spec, spec.dt));
    let residual = Infinity, sweeps = 0, reads = 0, submitted = 0;
    while (sweeps < maxSweeps && residual > tolerance) {
      const count = Math.min(block, maxSweeps - sweeps);
      dispatch(sweeps % 2, true, count);
      await read.mapAsync(GPUMapMode.READ);
      const deltas = new Float32Array(read.getMappedRange());
      reads++;
      submitted += count;
      for (let j = 0; j < count; j++) {
        residual = deltas[j];
        sweeps++;
        if (residual <= tolerance) break;
      }
      read.unmap();
    }
    return { values: values[sweeps % 2], sweeps, residual, reads, submitted, converged: residual <= tolerance, destroy };
  } catch (e) {
    destroy();
    throw e;
  }
}

async function auditPolicy(ctx, xsBuf, ysBuf, xs, ys, policies, envelopeBuf, ownersBuf, candBuf, updatedBuf, spec, steps, slack, opMode = 0) {
  const { device } = ctx;
  const n = xs.length * ys.length;
  const U = GPUBufferUsage;
  const params = device.createBuffer({ size: 64, usage: U.UNIFORM | U.COPY_DST });
  const acfg = device.createBuffer({ size: 16, usage: U.UNIFORM | U.COPY_DST });
  const counts = device.createBuffer({ size: 24, usage: U.STORAGE | U.COPY_SRC | U.COPY_DST });
  const read = device.createBuffer({ size: 24, usage: U.MAP_READ | U.COPY_DST });
  try {
    device.queue.writeBuffer(params, 0, packMeshCfg(xs, ys, policies, spec));
    const ab = new ArrayBuffer(16);
    new Uint32Array(ab)[0] = steps;
    new Float32Array(ab)[1] = slack;
    new Uint32Array(ab)[2] = opMode;
    device.queue.writeBuffer(acfg, 0, ab);
    const enc = device.createCommandEncoder();
    enc.clearBuffer(counts);
    const group = device.createBindGroup({
      layout: ctx.auditPipe.getBindGroupLayout(0),
      entries: [
        { binding: 0, resource: { buffer: params } },
        { binding: 1, resource: { buffer: acfg } },
        { binding: 2, resource: { buffer: xsBuf } },
        { binding: 3, resource: { buffer: ysBuf } },
        { binding: 6, resource: { buffer: ownersBuf } },
        { binding: 7, resource: { buffer: candBuf } },
        { binding: 8, resource: { buffer: counts } },
        { binding: 9, resource: { buffer: updatedBuf } },
        { binding: 10, resource: { buffer: envelopeBuf } },
      ],
    });
    const pass = enc.beginComputePass();
    pass.setPipeline(ctx.auditPipe);
    pass.setBindGroup(0, group);
    pass.dispatchWorkgroups(Math.ceil(n / 64));
    pass.end();
    enc.copyBufferToBuffer(counts, 0, read, 0, 24);
    device.queue.submit([enc.finish()]);
    await read.mapAsync(GPUMapMode.READ);
    const c = Array.from(new Uint32Array(read.getMappedRange()));
    read.unmap();
    return {
      regressions: c[1],
      exits: c[2],
      timeouts: c[3],
      arrivals: c[4],
      meanValue: c[5] / (10000 * n),
    };
  } finally {
    params.destroy(); acfg.destroy(); counts.destroy(); read.destroy();
  }
}

export async function runStageEPI(ctx, xs, ys, initialPopBuf, opts) {
  const { device } = ctx;
  const {
    spec, policies, generations, seed, rate = 0.15, sigma = 0.15,
    steps = 120, slack = 5e-5, tolerance = 1e-5, maxSweeps = 192, block = 32,
    constActions = [], operator = "bellman_envelope", nSwitchParents = 2,
  } = opts;
  const opMode = operator === "legacy_argmin" ? 1 : 0;
  const n = xs.length * ys.length;
  const U = GPUBufferUsage;
  const stageOwned = [];
  const makeBuf = (size, usage) => { const b = device.createBuffer({ size, usage }); stageOwned.push(b); return b; };
  const history = [];
  let parents = initialPopBuf;
  let lastEliteValues = null;
  let incumbentMetrics = null;
  let totalSweeps = 0, totalReads = 0;
  let jacobiWork = 0, auditWork = 0;
  let incumbentInitConverged = false, incumbentInitResidual = Infinity, incumbentInitSweeps = 0;
  let parentsTruncatedCount = 0, eliteTruncatedCount = 0, fallbackEvalUsed = false;

  try {
    const xsBuf = makeBuf(xs.byteLength, U.STORAGE | U.COPY_DST);
    const ysBuf = makeBuf(ys.byteLength, U.STORAGE | U.COPY_DST);
    const axesArr = new Float32Array(xs.length + ys.length);
    axesArr.set(xs, 0);
    axesArr.set(ys, xs.length);
    const axesBuf = makeBuf(axesArr.byteLength, U.STORAGE | U.COPY_DST);
    device.queue.writeBuffer(xsBuf, 0, xs);
    device.queue.writeBuffer(ysBuf, 0, ys);
    device.queue.writeBuffer(axesBuf, 0, axesArr);

    const constFlat = new Float32Array(Math.max(1, constActions.length) * 2);
    for (let i = 0; i < constActions.length; i++) {
      constFlat[2 * i] = constActions[i][0];
      constFlat[2 * i + 1] = constActions[i][1];
    }
    const constBuf = makeBuf(constFlat.byteLength, U.STORAGE | U.COPY_DST);
    device.queue.writeBuffer(constBuf, 0, constFlat);

    const popBytes = 8 * n * policies;
    const tables = [0, 1].map(() => makeBuf(popBytes, U.STORAGE | U.COPY_SRC | U.COPY_DST));
    const childEnv = makeBuf(4 * n * policies, U.STORAGE | U.COPY_SRC);
    const fitness = makeBuf(4 * policies, U.STORAGE | U.COPY_SRC);
    const breedCfg = makeBuf(64, U.UNIFORM | U.COPY_DST);
    const meshParams = makeBuf(64, U.UNIFORM | U.COPY_DST);
    const pickAcfg = makeBuf(16, U.UNIFORM | U.COPY_DST);
    const owners = makeBuf(4 * n, U.STORAGE | U.COPY_SRC | U.COPY_DST);
    const envelope = makeBuf(4 * n, U.STORAGE | U.COPY_SRC | U.COPY_DST);
    const candidate = makeBuf(8 * n, U.STORAGE | U.COPY_SRC | U.COPY_DST);
    const incumbent = makeBuf(8 * n, U.STORAGE | U.COPY_SRC | U.COPY_DST);
    const pickCounts = makeBuf(24, U.STORAGE | U.COPY_SRC | U.COPY_DST);
    const pickRead = makeBuf(24, U.MAP_READ | U.COPY_DST);

    device.queue.writeBuffer(meshParams, 0, packMeshCfg(xs, ys, policies, spec));
    {
      const ab = new ArrayBuffer(16);
      new Uint32Array(ab)[0] = steps;
      new Float32Array(ab)[1] = slack;
      new Uint32Array(ab)[2] = opMode;
      device.queue.writeBuffer(pickAcfg, 0, ab);
    }

    // Audit initial incumbent (column 0) before g=0 so generation 0 compares strictly against it.
    {
      const initPopData = await readBuffer(device, parents, Float32Array);
      const col0 = new Float32Array(2 * n);
      for (let i = 0; i < n; i++) {
        col0[2 * i] = initPopData[2 * (i * policies)];
        col0[2 * i + 1] = initPopData[2 * (i * policies) + 1];
      }
      device.queue.writeBuffer(incumbent, 0, col0);
      const incEval = await evaluateMesh(ctx, xsBuf, ysBuf, xs, ys, incumbent, {
        spec, policies: 1, tolerance, maxSweeps, block,
      });
      totalSweeps += incEval.sweeps;
      totalReads += incEval.reads;
      jacobiWork += n * 1 * incEval.sweeps;
      incumbentInitConverged = incEval.converged;
      incumbentInitResidual = incEval.residual;
      incumbentInitSweeps = incEval.sweeps;
      if (incEval.converged) {
        const zeroIdx = new Int32Array(n).fill(0);
        device.queue.writeBuffer(owners, 0, zeroIdx);
        const c0 = device.createCommandEncoder();
        c0.copyBufferToBuffer(incEval.values, 0, envelope, 0, 4 * n);
        device.queue.submit([c0.finish()]);
        incumbentMetrics = await auditPolicy(
          ctx, xsBuf, ysBuf, xs, ys, 1,
          envelope, owners, incumbent, incEval.values,
          spec, steps, slack, opMode,
        );
        auditWork += n * steps;
        lastEliteValues = incEval;
      } else {
        incEval.destroy();
      }
    }

    for (let g = 0; g < generations; g++) {
      const parentEval = await evaluateMesh(ctx, xsBuf, ysBuf, xs, ys, parents, {
        spec, policies, tolerance, maxSweeps, block,
      });
      totalSweeps += parentEval.sweeps;
      totalReads += parentEval.reads;
      jacobiWork += n * policies * parentEval.sweeps;

      let accepted = false;
      let reason = "ok";
      let candStats = null;
      let missing = 0;
      let eliteConverged = false;
      let eliteResidual = Infinity;

      try {
        if (!parentEval.converged) {
          reason = "parents-truncated";
          parentsTruncatedCount++;
        } else {
          // Pass 1 (Value Switching) + Pass 2 (Policy Switching) on GPU
          const enc = device.createCommandEncoder();
          enc.clearBuffer(pickCounts);
          const envGroup = device.createBindGroup({
            layout: ctx.envPipe.getBindGroupLayout(0),
            entries: [
              { binding: 0, resource: { buffer: meshParams } },
              { binding: 4, resource: { buffer: parentEval.values } },
              { binding: 10, resource: { buffer: envelope } },
            ],
          });
          const pEnv = enc.beginComputePass();
          pEnv.setPipeline(ctx.envPipe);
          pEnv.setBindGroup(0, envGroup);
          pEnv.dispatchWorkgroups(Math.ceil(n / 64));
          pEnv.end();

          const pickGroup = device.createBindGroup({
            layout: ctx.pickPipe.getBindGroupLayout(0),
            entries: [
              { binding: 0, resource: { buffer: meshParams } },
              { binding: 1, resource: { buffer: pickAcfg } },
              { binding: 2, resource: { buffer: xsBuf } },
              { binding: 3, resource: { buffer: ysBuf } },
              { binding: 4, resource: { buffer: parentEval.values } },
              { binding: 5, resource: { buffer: parents } },
              { binding: 6, resource: { buffer: owners } },
              { binding: 7, resource: { buffer: candidate } },
              { binding: 8, resource: { buffer: pickCounts } },
              { binding: 10, resource: { buffer: envelope } },
            ],
          });
          const pass = enc.beginComputePass();
          pass.setPipeline(ctx.pickPipe);
          pass.setBindGroup(0, pickGroup);
          pass.dispatchWorkgroups(Math.ceil(n / 64));
          pass.end();
          enc.copyBufferToBuffer(pickCounts, 0, pickRead, 0, 24);
          device.queue.submit([enc.finish()]);
          await pickRead.mapAsync(GPUMapMode.READ);
          missing = new Uint32Array(pickRead.getMappedRange())[0];
          pickRead.unmap();

          // Re-evaluate composite elite candidate on GPU
          const eliteEval = await evaluateMesh(ctx, xsBuf, ysBuf, xs, ys, candidate, {
            spec, policies: 1, tolerance, maxSweeps, block,
          });
          totalSweeps += eliteEval.sweeps;
          totalReads += eliteEval.reads;
          jacobiWork += n * 1 * eliteEval.sweeps;
          eliteConverged = eliteEval.converged;
          eliteResidual = eliteEval.residual;

          if (!eliteEval.converged) {
            reason = "elite-truncated";
            eliteTruncatedCount++;
            eliteEval.destroy();
          } else {
            candStats = await auditPolicy(
              ctx, xsBuf, ysBuf, xs, ys, policies,
              envelope, owners, candidate, eliteEval.values,
              spec, steps, slack, opMode,
            );
            auditWork += n * steps;
            const betterThanIncumbent = incumbentMetrics === null
              ? (candStats.arrivals > 0 && candStats.regressions === 0)
              : (candStats.arrivals > incumbentMetrics.arrivals && candStats.meanValue <= incumbentMetrics.meanValue + slack)
                || (candStats.arrivals === incumbentMetrics.arrivals
                    && candStats.regressions === 0
                    && candStats.meanValue <= incumbentMetrics.meanValue + slack);

            if (betterThanIncumbent) {
              accepted = true;
              reason = "ok";
              incumbentMetrics = candStats;
              const copyEnc = device.createCommandEncoder();
              copyEnc.copyBufferToBuffer(candidate, 0, incumbent, 0, 8 * n);
              device.queue.submit([copyEnc.finish()]);
              if (lastEliteValues) lastEliteValues.destroy();
              lastEliteValues = eliteEval;
            } else {
              reason = candStats.regressions > 0 ? "regression" : "no-improvement";
              eliteEval.destroy();
            }
          }
        }

        // Breed next generation on GPU
        const nextPop = tables[g % 2];
        const bcfg = new ArrayBuffer(64);
        const bu = new Uint32Array(bcfg);
        const bf = new Float32Array(bcfg);
        bu[0] = policies;
        bu[1] = seed >>> 0;
        bu[2] = g;
        bu[3] = accepted ? 1 : 0;
        bf[4] = spec.bounds[0][0];
        bf[5] = spec.bounds[1][0];
        bf[6] = spec.bounds[0][1];
        bf[7] = spec.bounds[1][1];
        bf[8] = rate;
        bf[9] = sigma;
        bu[10] = constActions.length;
        bu[11] = n;
        bu[12] = opMode;
        bu[13] = nSwitchParents;
        device.queue.writeBuffer(breedCfg, 0, bcfg);

        const enc = device.createCommandEncoder();
        const scoreGroup = device.createBindGroup({
          layout: ctx.scorePipe.getBindGroupLayout(0),
          entries: [
            { binding: 0, resource: { buffer: breedCfg } },
            { binding: 1, resource: { buffer: parentEval.values } },
            { binding: 3, resource: { buffer: fitness } },
          ],
        });
        const p1 = enc.beginComputePass();
        p1.setPipeline(ctx.scorePipe);
        p1.setBindGroup(0, scoreGroup);
        p1.dispatchWorkgroups(policies);
        p1.end();

        if (opMode === 0) {
          const ceGroup = device.createBindGroup({
            layout: ctx.childEnvPipe.getBindGroupLayout(0),
            entries: [
              { binding: 0, resource: { buffer: breedCfg } },
              { binding: 1, resource: { buffer: parentEval.values } },
              { binding: 3, resource: { buffer: fitness } },
              { binding: 9, resource: { buffer: childEnv } },
            ],
          });
          const pCe = enc.beginComputePass();
          pCe.setPipeline(ctx.childEnvPipe);
          pCe.setBindGroup(0, ceGroup);
          pCe.dispatchWorkgroups(Math.ceil((n * policies) / 64));
          pCe.end();
        }

        const breedGroup = device.createBindGroup({
          layout: ctx.breedPipe.getBindGroupLayout(0),
          entries: [
            { binding: 0, resource: { buffer: breedCfg } },
            { binding: 1, resource: { buffer: parentEval.values } },
            { binding: 2, resource: { buffer: parents } },
            { binding: 3, resource: { buffer: fitness } },
            { binding: 4, resource: { buffer: incumbent } },
            { binding: 5, resource: { buffer: nextPop } },
            { binding: 6, resource: { buffer: constBuf } },
            { binding: 7, resource: { buffer: meshParams } },
            { binding: 8, resource: { buffer: axesBuf } },
            { binding: 9, resource: { buffer: childEnv } },
          ],
        });
        const p2 = enc.beginComputePass();
        p2.setPipeline(ctx.breedPipe);
        p2.setBindGroup(0, breedGroup);
        p2.dispatchWorkgroups(Math.ceil((n * policies) / 64));
        p2.end();
        device.queue.submit([enc.finish()]);

        history.push({
          generation: g,
          accepted,
          reason,
          missing,
          parentsConverged: parentEval.converged,
          parentsResidual: parentEval.residual,
          eliteConverged,
          eliteResidual,
          sweeps: parentEval.sweeps,
          arrivals: candStats?.arrivals ?? 0,
          exits: candStats?.exits ?? 0,
          timeouts: candStats?.timeouts ?? 0,
          regressions: candStats?.regressions ?? 0,
          meanValue: candStats?.meanValue ?? 1,
        });
        parents = nextPop;
      } finally {
        parentEval.destroy();
      }
    }

    // Fallback: if no candidate (nor initial incumbent) converged, evaluate col 0 explicitly and propagate convergence flag.
    if (!lastEliteValues) {
      fallbackEvalUsed = true;
      const popData = await readBuffer(device, parents, Float32Array);
      const col0 = new Float32Array(2 * n);
      for (let i = 0; i < n; i++) {
        col0[2 * i] = popData[2 * (i * policies)];
        col0[2 * i + 1] = popData[2 * (i * policies) + 1];
      }
      device.queue.writeBuffer(incumbent, 0, col0);
      lastEliteValues = await evaluateMesh(ctx, xsBuf, ysBuf, xs, ys, incumbent, {
        spec, policies: 1, tolerance, maxSweeps, block,
      });
      totalSweeps += lastEliteValues.sweeps;
      totalReads += lastEliteValues.reads;
      jacobiWork += n * 1 * lastEliteValues.sweeps;
    }

    const finalValuesConverged = lastEliteValues.converged;
    const finalValuesResidual = lastEliteValues.residual;
    const finalValuesSweeps = lastEliteValues.sweeps;
    const anyTruncated = !finalValuesConverged || parentsTruncatedCount > 0 || eliteTruncatedCount > 0;

    // Compute Grüne sampled Bellman defects on GPU
    const nCells = (xs.length - 1) * (ys.length - 1);
    const probesFlat = new Float32Array(spec.probeControls.flat());
    let probesBuf = null, cellOut = null, cellData;
    try {
      probesBuf = device.createBuffer({ size: probesFlat.byteLength, usage: U.STORAGE | U.COPY_DST });
      cellOut = device.createBuffer({ size: 16 * nCells, usage: U.STORAGE | U.COPY_SRC });
      device.queue.writeBuffer(probesBuf, 0, probesFlat);
      device.queue.writeBuffer(meshParams, 0, packMeshCfg(xs, ys, 1, spec));
      const dEnc = device.createCommandEncoder();
      const dGroup = device.createBindGroup({
        layout: ctx.defectPipe.getBindGroupLayout(0),
        entries: [
          { binding: 0, resource: { buffer: meshParams } },
          { binding: 1, resource: { buffer: xsBuf } },
          { binding: 2, resource: { buffer: ysBuf } },
          { binding: 3, resource: { buffer: lastEliteValues.values } },
          { binding: 4, resource: { buffer: incumbent } },
          { binding: 5, resource: { buffer: probesBuf } },
          { binding: 6, resource: { buffer: cellOut } },
        ],
      });
      const dp = dEnc.beginComputePass();
      dp.setPipeline(ctx.defectPipe);
      dp.setBindGroup(0, dGroup);
      dp.dispatchWorkgroups(Math.ceil(nCells / 64));
      dp.end();
      device.queue.submit([dEnc.finish()]);
      cellData = await readBuffer(device, cellOut, Float32Array);
    } finally {
      probesBuf?.destroy();
      cellOut?.destroy();
    }
    const defectWork = nCells * 5 * (1 + spec.probeControls.length);

    // Transfer ownership of final population & elite buffers to caller
    let finalPop = null, finalElite = null, finalValues = null;
    try {
      finalPop = device.createBuffer({ size: popBytes, usage: U.STORAGE | U.COPY_SRC | U.COPY_DST });
      finalElite = device.createBuffer({ size: 8 * n, usage: U.STORAGE | U.COPY_SRC | U.COPY_DST });
      finalValues = device.createBuffer({ size: 4 * n, usage: U.STORAGE | U.COPY_SRC | U.COPY_DST });
      const fEnc = device.createCommandEncoder();
      fEnc.copyBufferToBuffer(parents, 0, finalPop, 0, popBytes);
      fEnc.copyBufferToBuffer(incumbent, 0, finalElite, 0, 8 * n);
      fEnc.copyBufferToBuffer(lastEliteValues.values, 0, finalValues, 0, 4 * n);
      device.queue.submit([fEnc.finish()]);
    } catch (err) {
      finalPop?.destroy();
      finalElite?.destroy();
      finalValues?.destroy();
      throw err;
    }

    return {
      popBuf: finalPop,
      eliteBuf: finalElite,
      valuesBuf: finalValues,
      cellData,
      history,
      totalSweeps,
      totalReads,
      incumbentMetrics,
      convergence: {
        incumbentInitConverged,
        incumbentInitResidual,
        incumbentInitSweeps,
        parentsTruncatedCount,
        eliteTruncatedCount,
        fallbackEvalUsed,
        finalValuesConverged,
        finalValuesResidual,
        finalValuesSweeps,
        anyTruncated,
      },
      work: {
        jacobiWork,
        auditWork,
        defectWork,
        totalWork: jacobiWork + auditWork + defectWork,
      },
      destroy() {
        finalPop.destroy();
        finalElite.destroy();
        finalValues.destroy();
      },
    };
  } finally {
    stageOwned.forEach(b => b.destroy());
    lastEliteValues?.destroy();
  }
}

// Grüne tensor-mesh interval selection (volume-weighted defect per marginal added node, Dörfler 60%).
export function selectRefinementKnots(xs, ys, cellData, {
  defectTolerance = 1e-2,
  policyJumpWeight = 0.08,
  policies = 16,
  block = 32,
  budgetBytes = 16 * 1024 * 1024,
  maxNodes = Infinity,
  dorflerFraction = 0.6,
}) {
  const cxCount = xs.length - 1;
  const cyCount = ys.length - 1;
  const xSpan = xs[xs.length - 1] - xs[0];
  const ySpan = ys[ys.length - 1] - ys[0];
  const scoreX = new Float64Array(cxCount);
  const scoreY = new Float64Array(cyCount);
  let maxDefect = 0, meanDefect = 0, maxJump = 0;

  for (let cy = 0; cy < cyCount; cy++) {
    const wy = (ys[cy + 1] - ys[cy]) / ySpan;
    for (let cx = 0; cx < cxCount; cx++) {
      const wx = (xs[cx + 1] - xs[cx]) / xSpan;
      const off = 4 * (cy * cxCount + cx);
      const def = cellData[off];
      const cX = cellData[off + 1];
      const cY = cellData[off + 2];
      const jump = cellData[off + 3];
      if (def > maxDefect) maxDefect = def;
      if (jump > maxJump) maxJump = jump;
      meanDefect += def * wx * wy;
      const indicator = def + policyJumpWeight * jump;
      if (def > defectTolerance || indicator > defectTolerance * 1.5) {
        const mass = indicator * wx * wy;
        // Prefer axis with stronger directional contrast; tie-break by wider normalized cell width.
        const preferX = Math.abs(cX - cY) > 1e-6 ? (cX > cY) : (wx >= wy);
        if (preferX) scoreX[cx] += mass;
        else scoreY[cy] += mass;
      }
    }
  }

  if (maxDefect <= defectTolerance) {
    return { refined: false, reason: "defect_tolerance", xs, ys, maxDefect, meanDefect, maxJump };
  }

  const candidates = [];
  for (let cx = 0; cx < cxCount; cx++) {
    if (scoreX[cx] > 0) {
      const mid = Math.fround(0.5 * (xs[cx] + xs[cx + 1]));
      if (mid > xs[cx] && mid < xs[cx + 1]) {
        candidates.push({ score: scoreX[cx] / ys.length, axis: 0, mid });
      }
    }
  }
  for (let cy = 0; cy < cyCount; cy++) {
    if (scoreY[cy] > 0) {
      const mid = Math.fround(0.5 * (ys[cy] + ys[cy + 1]));
      if (mid > ys[cy] && mid < ys[cy + 1]) {
        candidates.push({ score: scoreY[cy] / xs.length, axis: 1, mid });
      }
    }
  }
  if (!candidates.length) {
    return { refined: false, reason: "fp32_resolution", xs, ys, maxDefect, meanDefect, maxJump };
  }

  candidates.sort((a, b) => (b.score - a.score) || (a.axis - b.axis) || (a.mid - b.mid));
  const totalScore = candidates.reduce((s, c) => s + c.score, 0);
  const addX = [], addY = [];
  let nx = xs.length, ny = ys.length, covered = 0, budgetHit = false;

  for (const cand of candidates) {
    const nextNx = nx + (cand.axis === 0 ? 1 : 0);
    const nextNy = ny + (cand.axis === 1 ? 1 : 0);
    const nextNodes = nextNx * nextNy;
    const estBytes = estimateAdaptiveMemoryBytes(nextNx, nextNy, policies, block);
    if (nextNodes > maxNodes || estBytes > budgetBytes) {
      budgetHit = true;
      continue;
    }
    if (cand.axis === 0) { addX.push(cand.mid); nx = nextNx; }
    else { addY.push(cand.mid); ny = nextNy; }
    covered += cand.score;
    if (covered >= dorflerFraction * totalScore) break;
  }

  if (!addX.length && !addY.length) {
    return {
      refined: false,
      reason: budgetHit ? "memory_or_node_budget" : "no_candidates",
      xs, ys, maxDefect, meanDefect, maxJump,
    };
  }

  const newXs = Float32Array.from([...xs, ...addX].sort((a, b) => a - b));
  const newYs = Float32Array.from([...ys, ...addY].sort((a, b) => a - b));
  return {
    refined: true,
    reason: "refined",
    xs: newXs,
    ys: newYs,
    addedX: addX.length,
    addedY: addY.length,
    maxDefect,
    meanDefect,
    maxJump,
  };
}

export async function prolongPopulation(ctx, oldXs, oldYs, newXs, newYs, oldPopBuf, policies, bounds) {
  const { device } = ctx;
  const U = GPUBufferUsage;
  const nNew = newXs.length * newYs.length;
  let newPopBuf = null, oldXsBuf = null, oldYsBuf = null, newXsBuf = null, newYsBuf = null, cfgBuf = null;
  try {
    newPopBuf = device.createBuffer({ size: 8 * nNew * policies, usage: U.STORAGE | U.COPY_SRC | U.COPY_DST });
    oldXsBuf = device.createBuffer({ size: oldXs.byteLength, usage: U.STORAGE | U.COPY_DST });
    oldYsBuf = device.createBuffer({ size: oldYs.byteLength, usage: U.STORAGE | U.COPY_DST });
    newXsBuf = device.createBuffer({ size: newXs.byteLength, usage: U.STORAGE | U.COPY_DST });
    newYsBuf = device.createBuffer({ size: newYs.byteLength, usage: U.STORAGE | U.COPY_DST });
    cfgBuf = device.createBuffer({ size: 48, usage: U.UNIFORM | U.COPY_DST });
    device.queue.writeBuffer(oldXsBuf, 0, oldXs);
    device.queue.writeBuffer(oldYsBuf, 0, oldYs);
    device.queue.writeBuffer(newXsBuf, 0, newXs);
    device.queue.writeBuffer(newYsBuf, 0, newYs);
    const ab = new ArrayBuffer(48);
    const u = new Uint32Array(ab);
    const f = new Float32Array(ab);
    u[0] = oldXs.length; u[1] = oldYs.length; u[2] = newXs.length; u[3] = newYs.length; u[4] = policies;
    f[8] = bounds[0][0]; f[9] = bounds[1][0]; f[10] = bounds[0][1]; f[11] = bounds[1][1];
    device.queue.writeBuffer(cfgBuf, 0, ab);

    const enc = device.createCommandEncoder();
    const group = device.createBindGroup({
      layout: ctx.prolongPipe.getBindGroupLayout(0),
      entries: [
        { binding: 0, resource: { buffer: cfgBuf } },
        { binding: 1, resource: { buffer: oldXsBuf } },
        { binding: 2, resource: { buffer: oldYsBuf } },
        { binding: 3, resource: { buffer: newXsBuf } },
        { binding: 4, resource: { buffer: newYsBuf } },
        { binding: 5, resource: { buffer: oldPopBuf } },
        { binding: 6, resource: { buffer: newPopBuf } },
      ],
    });
    const pass = enc.beginComputePass();
    pass.setPipeline(ctx.prolongPipe);
    pass.setBindGroup(0, group);
    pass.dispatchWorkgroups(Math.ceil((nNew * policies) / 64));
    pass.end();
    device.queue.submit([enc.finish()]);
    return newPopBuf;
  } catch (err) {
    newPopBuf?.destroy();
    throw err;
  } finally {
    oldXsBuf?.destroy(); oldYsBuf?.destroy(); newXsBuf?.destroy(); newYsBuf?.destroy(); cfgBuf?.destroy();
  }
}

export function buildInitialPopulation(xs, ys, policies, spec, seed, constActions = []) {
  const n = xs.length * ys.length;
  const arr = new Float32Array(2 * n * policies);
  let st = (seed >>> 0) || 1;
  const nextRand = () => {
    st = (Math.imul(1664525, st) + 1013904223) >>> 0;
    return (st >>> 8) / 16777216;
  };
  const [[u0Lo, u0Hi], [u1Lo, u1Hi]] = spec.bounds;
  for (let iy = 0; iy < ys.length; iy++) {
    for (let ix = 0; ix < xs.length; ix++) {
      const node = iy * xs.length + ix;
      const x = xs[ix], y = ys[iy];
      for (let p = 0; p < policies; p++) {
        let u0, u1;
        if (p === 0) {
          // Simple stabilizing heuristic incumbent (PD for double integrator, negative radial for flow)
          if (spec.id === 0) {
            u0 = Math.max(u0Lo, Math.min(u0Hi, -1.2 * x - 1.4 * y));
            u1 = 0;
          } else {
            const norm = Math.hypot(x, y) || 1;
            u0 = Math.max(u0Lo, Math.min(u0Hi, -x / norm));
            u1 = Math.max(u1Lo, Math.min(u1Hi, -y / norm));
          }
        } else if (constActions.length > 0 && p >= policies - constActions.length) {
          const c = constActions[p - (policies - constActions.length)];
          u0 = c[0]; u1 = c[1];
        } else {
          u0 = u0Lo + nextRand() * (u0Hi - u0Lo);
          u1 = u1Lo + nextRand() * (u1Hi - u1Lo);
        }
        arr[2 * (node * policies + p)] = u0;
        arr[2 * (node * policies + p) + 1] = u1;
      }
    }
  }
  return arr;
}

// Full adaptive EPI solver: coarse-to-fine with Grüne defect indicator and configurable memory budget.
export async function solveAdaptiveEPI(device, {
  problem = "static_flow",
  initialNx = 9,
  initialNy = 9,
  policies = 16,
  generationsPerLevel = 6,
  seed = 12345,
  rate = 0.2,
  sigma = 0.2,
  steps = 120,
  slack = 5e-5,
  tolerance = 1e-5,
  maxSweeps = 192,
  block = 32,
  defectTolerance = 0.025,
  budgetBytes = 8 * 1024 * 1024,
  maxNodes = 450,
  adaptive = true,
  operator = "bellman_envelope",
  nSwitchParents = 2,
}) {
  const spec = typeof problem === "string" ? PROBLEMS[problem] : problem;
  if (!spec) throw RangeError("Problema desconhecido: " + problem);
  if (operator !== "bellman_envelope" && operator !== "legacy_argmin") {
    throw RangeError("Operador inválido: " + operator);
  }
  if (!Number.isInteger(nSwitchParents) || nSwitchParents < 2 || nSwitchParents > 3) {
    throw RangeError("nSwitchParents deve ser 2 ou 3");
  }
  if (![initialNx, initialNy, policies, generationsPerLevel, maxSweeps, steps, budgetBytes].every(
    v => Number.isSafeInteger(v) && v > 0
  )) throw RangeError("Parâmetros inteiros inválidos em solveAdaptiveEPI");
  if (initialNx < 2 || initialNy < 2) throw RangeError("Malha exige initialNx >= 2 e initialNy >= 2");
  if (policies < 3) throw RangeError("População exige policies >= 3");
  if (![1, 8, 16, 32].includes(block)) throw RangeError("Bloco Jacobi inválido: " + block);
  if (!Number.isFinite(tolerance) || tolerance < 0 || tolerance >= 1) throw RangeError("Tolerância inválida");
  if (!Number.isFinite(slack) || slack < 0 || slack >= 1) throw RangeError("Slack inválido");
  if (steps > 4096) throw RangeError("Horizonte steps > 4096");
  if (!Number.isFinite(rate) || rate < 0 || rate > 1 || !Number.isFinite(sigma) || sigma < 0 || sigma > 1) {
    throw RangeError("Taxa ou desvio de mutação fora de [0,1]");
  }
  if (!Number.isFinite(maxNodes) || maxNodes < 4) throw RangeError("maxNodes deve ser finito >= 4");
  const initNodes = initialNx * initialNy;
  const effectiveMaxNodes = Math.min(Math.floor(maxNodes), MAX_ADAPTIVE_NODES);
  if (initNodes > effectiveMaxNodes) throw RangeError("Malha inicial excede limite de nós seguro (" + effectiveMaxNodes + ")");
  const initMem = estimateAdaptiveMemoryBytes(initialNx, initialNy, policies, block);
  if (!Number.isSafeInteger(initMem) || initMem > budgetBytes) {
    throw RangeError("Orçamento de memória insuficiente para malha inicial: " + initMem + " > " + budgetBytes);
  }
  const initPopBytes = 8 * initNodes * policies;
  const maxBind = Math.min(device.limits.maxBufferSize, device.limits.maxStorageBufferBindingSize);
  if (initPopBytes > maxBind || Math.ceil((initNodes * policies) / 64) > device.limits.maxComputeWorkgroupsPerDimension) {
    throw RangeError("Malha inicial excede limites do dispositivo WebGPU");
  }

  const ctx = await createAdaptiveContext(device);
  const constActions = spec.id === 0 ? [[-1, 0], [1, 0]] : [[-1, 0], [1, 0], [0, -1], [0, 1]];

  let xs = uniformAxis(spec.domain[0][0], spec.domain[0][1], initialNx);
  let ys = uniformAxis(spec.domain[1][0], spec.domain[1][1], initialNy);

  const initArr = buildInitialPopulation(xs, ys, policies, spec, seed, constActions);
  let popBuf = device.createBuffer({
    size: initArr.byteLength,
    usage: GPUBufferUsage.STORAGE | GPUBufferUsage.COPY_SRC | GPUBufferUsage.COPY_DST,
  });
  device.queue.writeBuffer(popBuf, 0, initArr);

  const stages = [];
  let level = 0;
  let finalElite = null, finalValues = null;
  let stopReason = adaptive ? "defect_tolerance" : "uniform_single_level";
  let converged = true;
  let truncated = false;
  let finalResidual = 0;
  let prolongWorkTotal = 0;
  let peakEstimatedBytes = initMem;
  let activeEliteBuf = null, activeValuesBuf = null;
  const t0 = performance.now();

  try {
    while (true) {
      const stageStart = performance.now();
      const memEst = estimateAdaptiveMemoryBytes(xs.length, ys.length, policies, block);
      if (memEst > peakEstimatedBytes) peakEstimatedBytes = memEst;
      if (memEst > budgetBytes) {
        stopReason = "memory_budget_initial";
        break;
      }
      const res = await runStageEPI(ctx, xs, ys, popBuf, {
        spec, policies, generations: generationsPerLevel,
        seed: (seed + level * 1009) >>> 0,
        rate, sigma, steps, slack, tolerance, maxSweeps, block, constActions,
        operator, nSwitchParents,
      });
      popBuf.destroy();
      popBuf = res.popBuf;
      activeEliteBuf = res.eliteBuf;
      activeValuesBuf = res.valuesBuf;

      const stageConverged = res.convergence.finalValuesConverged;
      const stageTruncated = !stageConverged;
      finalResidual = res.convergence.finalValuesResidual;

      const ref = (adaptive && !stageTruncated)
        ? selectRefinementKnots(xs, ys, res.cellData, {
            defectTolerance, policies, block, budgetBytes, maxNodes: effectiveMaxNodes,
          })
        : {
            refined: false,
            reason: stageTruncated ? "evaluation_truncated" : "uniform_single_level",
            xs, ys,
            maxDefect: Math.max(...Array.from({ length: (xs.length - 1) * (ys.length - 1) }, (_, c) => res.cellData[4 * c])),
            meanDefect: 0, maxJump: 0,
          };

      stages.push({
        level,
        nx: xs.length,
        ny: ys.length,
        nodes: xs.length * ys.length,
        cells: (xs.length - 1) * (ys.length - 1),
        estimatedBytes: memEst,
        maxDefect: ref.maxDefect,
        meanDefect: ref.meanDefect,
        maxJump: ref.maxJump,
        sweeps: res.totalSweeps,
        reads: res.totalReads,
        acceptedGens: res.history.filter(h => h.accepted).length,
        converged: stageConverged,
        truncated: stageTruncated,
        anyTruncated: res.convergence.anyTruncated,
        finalResidual: res.convergence.finalValuesResidual,
        parentsTruncatedCount: res.convergence.parentsTruncatedCount,
        eliteTruncatedCount: res.convergence.eliteTruncatedCount,
        work: res.work,
        arrivals: res.incumbentMetrics?.arrivals ?? 0,
        exits: res.incumbentMetrics?.exits ?? 0,
        timeouts: res.incumbentMetrics?.timeouts ?? 0,
        meanValue: res.incumbentMetrics?.meanValue ?? 1,
        elapsedMs: performance.now() - stageStart,
      });

      if (stageTruncated) {
        converged = false;
        truncated = true;
        stopReason = "evaluation_truncated";
        finalElite = await readBuffer(device, activeEliteBuf, Float32Array);
        finalValues = await readBuffer(device, activeValuesBuf, Float32Array);
        activeEliteBuf.destroy(); activeEliteBuf = null;
        activeValuesBuf.destroy(); activeValuesBuf = null;
        break;
      }

      if (!ref.refined) {
        stopReason = ref.reason;
        finalElite = await readBuffer(device, activeEliteBuf, Float32Array);
        finalValues = await readBuffer(device, activeValuesBuf, Float32Array);
        activeEliteBuf.destroy(); activeEliteBuf = null;
        activeValuesBuf.destroy(); activeValuesBuf = null;
        break;
      }

      // Check peak overlap and WebGPU device limits before prolongation
      const nextNodes = ref.xs.length * ref.ys.length;
      const prolongPeak = estimateAdaptiveMemoryBytes(ref.xs.length, ref.ys.length, policies, block);
      const nextPopBytes = 8 * nextNodes * policies;
      if (prolongPeak > budgetBytes || nextNodes > effectiveMaxNodes
          || nextPopBytes > maxBind
          || Math.ceil((nextNodes * policies) / 64) > device.limits.maxComputeWorkgroupsPerDimension) {
        stopReason = "memory_or_node_budget";
        finalElite = await readBuffer(device, activeEliteBuf, Float32Array);
        finalValues = await readBuffer(device, activeValuesBuf, Float32Array);
        activeEliteBuf.destroy(); activeEliteBuf = null;
        activeValuesBuf.destroy(); activeValuesBuf = null;
        break;
      }

      const nextPop = await prolongPopulation(ctx, xs, ys, ref.xs, ref.ys, popBuf, policies, spec.bounds);
      prolongWorkTotal += nextNodes * policies;
      popBuf.destroy();
      popBuf = nextPop;
      activeEliteBuf.destroy(); activeEliteBuf = null;
      activeValuesBuf.destroy(); activeValuesBuf = null;
      xs = ref.xs;
      ys = ref.ys;
      level++;
    }
  } finally {
    popBuf?.destroy();
    activeEliteBuf?.destroy();
    activeValuesBuf?.destroy();
  }

  const totalJacobiWork = stages.reduce((s, st) => s + st.work.jacobiWork, 0);
  const totalAuditWork = stages.reduce((s, st) => s + st.work.auditWork, 0);
  const totalDefectWork = stages.reduce((s, st) => s + st.work.defectWork, 0);

  return {
    problem: spec.name,
    adaptive,
    block,
    seed,
    operator,
    nSwitchParents,
    kernelVersion: ADAPTIVE_KERNEL_VERSION,
    converged,
    truncated,
    finalResidual,
    stopReason,
    totalMs: performance.now() - t0,
    xs: Array.from(xs),
    ys: Array.from(ys),
    nodes: xs.length * ys.length,
    estimatedBytes: estimateAdaptiveMemoryBytes(xs.length, ys.length, policies, block),
    peakEstimatedBytes,
    workSummary: {
      jacobiWork: totalJacobiWork,
      auditWork: totalAuditWork,
      defectWork: totalDefectWork,
      prolongWork: prolongWorkTotal,
      totalWork: totalJacobiWork + totalAuditWork + totalDefectWork + prolongWorkTotal,
    },
    stages,
    elite: finalElite,
    values: finalValues,
  };
}

// ============================================================================
// Independent f64 diagnostics & closed-loop RK4 verification (outside GPU solver)
// ============================================================================

function locateF64(axis, val) {
  let lo = 0, hi = axis.length - 1;
  if (val <= axis[0]) return [0, 0];
  if (val >= axis[hi]) return [hi - 1, 1];
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (axis[mid] <= val) lo = mid; else hi = mid;
  }
  const span = axis[hi] - axis[lo];
  return [lo, span > 0 ? Math.max(0, Math.min(1, (val - axis[lo]) / span)) : 0];
}

export function interpScalarF64(xs, ys, table, x, y) {
  const [ix, fx] = locateF64(xs, x);
  const [iy, fy] = locateF64(ys, y);
  const nx = xs.length;
  let v = 0;
  for (let k = 0; k < 4; k++) {
    const ox = k & 1, oy = k >> 1;
    const w = (ox ? fx : 1 - fx) * (oy ? fy : 1 - fy);
    if (w > 0) {
      const z = table[(iy + oy) * nx + (ix + ox)];
      if (z < 0) return -1;
      v += w * z;
    }
  }
  return v;
}

export function interpControlF64(xs, ys, elite, x, y) {
  const [ix, fx] = locateF64(xs, x);
  const [iy, fy] = locateF64(ys, y);
  const nx = xs.length;
  let u0 = 0, u1 = 0;
  for (let k = 0; k < 4; k++) {
    const ox = k & 1, oy = k >> 1;
    const w = (ox ? fx : 1 - fx) * (oy ? fy : 1 - fy);
    const off = 2 * ((iy + oy) * nx + (ix + ox));
    u0 += w * elite[off];
    u1 += w * elite[off + 1];
  }
  return [u0, u1];
}

function rhsF64(x, y, u0, u1, problemId) {
  if (problemId === 0) return [y, u0];
  return [u0 + 0.45 * Math.sin(Math.PI * y), u1 + 0.35 * Math.cos(Math.PI * x)];
}

function costRateF64(x, y, u0, u1, spec) {
  if (spec.costMode === 0) return spec.costParams[0];
  const [c0, qx, qy, ru] = spec.costParams;
  return c0 + qx * x * x + qy * y * y + ru * (u0 * u0 + u1 * u1);
}

// Independent closed-loop RK4 verification (4 substeps per dt) on off-grid probe points.
export function verifyClosedLoopF64(xs, ys, elite, values, spec, probes, {
  horizonSteps = 120,
  substeps = 4,
  staySteps = 10,
} = {}) {
  const [xMin, xMax] = spec.domain[0], [yMin, yMax] = spec.domain[1];
  const [rx, ry] = spec.targetHalf;
  const [[u0Lo, u0Hi], [u1Lo, u1Hi]] = spec.bounds;
  const h = spec.dt / substeps;

  let arrivals = 0, domainViolations = 0, controlViolations = 0, timeouts = 0, stayedAll = 0;
  let sumRealCost = 0, sumHarmonicReal = 0, sumValGap = 0, maxValGap = 0;

  for (const [x0, y0] of probes) {
    let x = x0, y = y0, J = 0, arrived = false, violated = false, ctrlBad = false;
    const vEst = interpScalarF64(xs, ys, values, x0, y0);

    for (let step = 0; step < horizonSteps; step++) {
      if (Math.abs(x) <= rx && Math.abs(y) <= ry) { arrived = true; break; }
      const [u0, u1] = interpControlF64(xs, ys, elite, x, y);
      if (u0 < u0Lo - 1e-6 || u0 > u0Hi + 1e-6 || u1 < u1Lo - 1e-6 || u1 > u1Hi + 1e-6) {
        ctrlBad = true;
        break;
      }
      const rStart = costRateF64(x, y, u0, u1, spec);
      for (let s = 0; s < substeps; s++) {
        const [k1x, k1y] = rhsF64(x, y, u0, u1, spec.id);
        const [k2x, k2y] = rhsF64(x + 0.5 * h * k1x, y + 0.5 * h * k1y, u0, u1, spec.id);
        const [k3x, k3y] = rhsF64(x + 0.5 * h * k2x, y + 0.5 * h * k2y, u0, u1, spec.id);
        const [k4x, k4y] = rhsF64(x + h * k3x, y + h * k3y, u0, u1, spec.id);
        x += (h / 6) * (k1x + 2 * k2x + 2 * k3x + k4x);
        y += (h / 6) * (k1y + 2 * k2y + 2 * k3y + k4y);
        if (x < xMin || x > xMax || y < yMin || y > yMax) { violated = true; break; }
      }
      if (violated) break;
      const rEnd = costRateF64(x, y, u0, u1, spec);
      J += 0.5 * spec.dt * (rStart + rEnd);
    }
    if (!arrived && !violated && !ctrlBad && Math.abs(x) <= rx && Math.abs(y) <= ry) arrived = true;

    if (ctrlBad) {
      controlViolations++;
    } else if (violated) {
      domainViolations++;
    } else if (arrived) {
      arrivals++;
      sumRealCost += J;
      const hReal = J / (1 + J);
      sumHarmonicReal += hReal;
      if (vEst >= 0) {
        const gap = Math.abs(vEst - hReal);
        sumValGap += gap;
        if (gap > maxValGap) maxValGap = gap;
      }
      // Check post-arrival permanence in target (continuing with same policy)
      let stayed = true;
      for (let s = 0; s < staySteps; s++) {
        const [u0, u1] = interpControlF64(xs, ys, elite, x, y);
        const [k1x, k1y] = rhsF64(x, y, u0, u1, spec.id);
        x += spec.dt * k1x;
        y += spec.dt * k1y;
        if (Math.abs(x) > rx * 1.5 || Math.abs(y) > ry * 1.5) { stayed = false; break; }
      }
      if (stayed) stayedAll++;
    } else {
      timeouts++;
    }
  }

  return {
    totalProbes: probes.length,
    arrivals,
    arrivalRate: arrivals / probes.length,
    stayedCount: stayedAll,
    domainViolations,
    controlViolations,
    timeouts,
    meanRealCost: arrivals > 0 ? sumRealCost / arrivals : null,
    meanHarmonicReal: arrivals > 0 ? sumHarmonicReal / arrivals : 1,
    meanValueGap: arrivals > 0 ? sumValGap / arrivals : null,
    maxValueGap: arrivals > 0 ? maxValGap : null,
  };
}

// Independent f64 Gauss-Seidel fixed-policy oracle on the same nonuniform tensor mesh.
export function fixedPolicyOracleF64(xs, ys, elite, spec, maxIter = 512, tol = 1e-10) {
  const nx = xs.length, ny = ys.length, n = nx * ny;
  const [xMin, xMax] = spec.domain[0], [yMin, yMax] = spec.domain[1];
  const [rx, ry] = spec.targetHalf;
  const V = new Float64Array(n).fill(1.0);
  for (let iy = 0; iy < ny; iy++) {
    for (let ix = 0; ix < nx; ix++) {
      if (Math.abs(xs[ix]) <= rx && Math.abs(ys[iy]) <= ry) V[iy * nx + ix] = 0.0;
    }
  }
  for (let it = 0; it < maxIter; it++) {
    let res = 0;
    for (let i = 0; i < n; i++) {
      const ix = i % nx, iy = Math.floor(i / nx);
      const x = xs[ix], y = ys[iy];
      if (Math.abs(x) <= rx && Math.abs(y) <= ry) continue;
      const u0 = elite[2 * i], u1 = elite[2 * i + 1];
      const [f0x, f0y] = rhsF64(x, y, u0, u1, spec.id);
      const x1 = x + spec.dt * f0x, y1 = y + spec.dt * f0y;
      let vNew;
      if (x1 < xMin || x1 > xMax || y1 < yMin || y1 > yMax) {
        vNew = -1.0;
      } else {
        const [f1x, f1y] = rhsF64(x1, y1, u0, u1, spec.id);
        const xn = x + 0.5 * spec.dt * (f0x + f1x);
        const yn = y + 0.5 * spec.dt * (f0y + f1y);
        if (xn < xMin || xn > xMax || yn < yMin || yn > yMax) {
          vNew = -1.0;
        } else {
          const vn = (Math.abs(xn) <= rx && Math.abs(yn) <= ry) ? 0.0 : interpScalarF64(xs, ys, V, xn, yn);
          if (vn < 0) vNew = -1.0;
          else {
            const g = 0.5 * spec.dt * (costRateF64(x, y, u0, u1, spec) + costRateF64(xn, yn, u0, u1, spec));
            const a = g * (1 - vn);
            vNew = (vn + a) / (1 + a);
          }
        }
      }
      res = Math.max(res, Math.abs(vNew - V[i]));
      V[i] = vNew;
    }
    if (res <= tol) return { values: V, converged: true, iterations: it + 1, residual: res };
  }
  return { values: V, converged: false, iterations: maxIter, residual: Infinity };
}
