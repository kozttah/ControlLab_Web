// EPI-15 · Representative 2D (static flow + geometric obstacle) and 3D (truly coupled 3D flow,
// trilinear interpolation) mono-objective specializations of Campos, Neto & Macharet (arXiv:2403.16859, Alg. 2).
// Strictly research-only inside tests/performance/epi_webgpu/.

export const PAPER_SPECS = {
  flow2d_obstacle_time: {
    name: "flow2d_obstacle_time",
    dim: 2,
    nx: 17, ny: 17, nz: 1,
    dt: 0.1,
    targetCenter: [0.75, 0.75, 0.0],
    targetHalf: [0.15625, 0.15625, 1.0],
    obstacleCenter: [0.05, 0.05, 0.0],
    obstacleRadius: 0.22,
    c0: 1.0, ru: 0.0,
    steps: 80,
  },
  flow2d_obstacle_energy: {
    name: "flow2d_obstacle_energy",
    dim: 2,
    nx: 17, ny: 17, nz: 1,
    dt: 0.1,
    targetCenter: [0.75, 0.75, 0.0],
    targetHalf: [0.15625, 0.15625, 1.0],
    obstacleCenter: [0.05, 0.05, 0.0],
    obstacleRadius: 0.22,
    c0: 0.4, ru: 0.6,
    steps: 80,
  },
  coupled3d_flow_energy: {
    name: "coupled3d_flow_energy",
    dim: 3,
    nx: 9, ny: 9, nz: 9,
    dt: 0.12,
    targetCenter: [0.0, 0.0, 0.0],
    targetHalf: [0.25, 0.25, 0.25],
    obstacleCenter: [0.0, 0.0, 0.0],
    obstacleRadius: 0.0, // no interior obstacle
    c0: 0.5, ru: 0.25,
    steps: 64,
  },
};

const PAPER_COMMON = `
struct PaperCfg {
  nx: u32, ny: u32, nz: u32, p: u32,
  dim: u32, steps: u32, _p0: u32, _p1: u32,
  dt: f32, c0: f32, ru: f32, obsR: f32,
  tgtC: vec4f,
  tgtH: vec4f,
  obsC: vec4f,
};

fn idx3(ix: u32, iy: u32, iz: u32, cfg: PaperCfg) -> u32 {
  return (iz * cfg.ny + iy) * cfg.nx + ix;
}

fn node_pos(node: u32, cfg: PaperCfg) -> vec3f {
  let ix = node % cfg.nx;
  let iy = (node / cfg.nx) % cfg.ny;
  let iz = node / (cfg.nx * cfg.ny);
  let x = -1.0 + 2.0 * f32(ix) / f32(cfg.nx - 1u);
  let y = -1.0 + 2.0 * f32(iy) / f32(cfg.ny - 1u);
  let z = select(0.0, -1.0 + 2.0 * f32(iz) / f32(max(cfg.nz - 1u, 1u)), cfg.dim == 3u);
  return vec3f(x, y, z);
}

fn in_target(q: vec3f, cfg: PaperCfg) -> bool {
  let d = abs(q - cfg.tgtC.xyz);
  if (cfg.dim == 2u) { return d.x <= cfg.tgtH.x && d.y <= cfg.tgtH.y; }
  return d.x <= cfg.tgtH.x && d.y <= cfg.tgtH.y && d.z <= cfg.tgtH.z;
}

fn in_obstacle(q: vec3f, cfg: PaperCfg) -> bool {
  if (cfg.obsR <= 0.0) { return false; }
  let d = q.xy - cfg.obsC.xy;
  return dot(d, d) <= cfg.obsR * cfg.obsR;
}

fn in_admissible_domain(q: vec3f, cfg: PaperCfg) -> bool {
  if (abs(q.x) > 1.0 || abs(q.y) > 1.0) { return false; }
  if (cfg.dim == 3u && abs(q.z) > 1.0) { return false; }
  return !in_obstacle(q, cfg);
}

// Shared dynamics (MEPI-ready: independent of scalar objective).
fn rhs(q: vec3f, u: vec3f, cfg: PaperCfg) -> vec3f {
  let pi = 3.14159265359;
  if (cfg.dim == 2u) {
    // 2D static nonlinear flow field
    return vec3f(u.x + 0.40 * sin(pi * q.y), u.y + 0.30 * cos(pi * q.x), 0.0);
  }
  // Truly coupled 3D nonlinear helical flow field (no countdown/autonomous 3rd state)
  return vec3f(
    u.x + 0.35 * sin(pi * q.y) * cos(0.5 * pi * q.z),
    u.y + 0.30 * cos(pi * q.x) - 0.20 * q.z,
    u.z + 0.25 * sin(pi * q.x) * sin(pi * q.y) + 0.20 * q.x
  );
}

// Explicit RK2 (Heun) with admissibility check at midpoint and endpoint (domain + obstacle).
fn step_dynamics(q: vec3f, u: vec3f, cfg: PaperCfg) -> vec4f {
  let f0 = rhs(q, u, cfg);
  let q1 = q + cfg.dt * f0;
  if (!in_admissible_domain(q1, cfg)) { return vec4f(q1, 0.0); }
  let f1 = rhs(q1, u, cfg);
  let qn = q + 0.5 * cfg.dt * (f0 + f1);
  if (!in_admissible_domain(qn, cfg)) { return vec4f(qn, 0.0); }
  return vec4f(qn, 1.0);
}

fn stage_cost(u: vec3f, cfg: PaperCfg) -> f32 {
  let u2 = select(u.x * u.x + u.y * u.y, dot(u, u), cfg.dim == 3u);
  return cfg.dt * (cfg.c0 + cfg.ru * u2);
}

fn harmonic_update(v: f32, g: f32) -> f32 {
  let vc = clamp(v, 0.0, 1.0);
  let a = g * (1.0 - vc);
  return (vc + a) / (1.0 + a);
}
`;

const PAPER_EVAL_SHADER = PAPER_COMMON + `
@group(0) @binding(0) var<uniform> cfg: PaperCfg;
@group(0) @binding(1) var<storage,read> actions: array<vec4f>;
@group(0) @binding(2) var<storage,read> prev: array<f32>;
@group(0) @binding(3) var<storage,read_write> next: array<f32>;
@group(0) @binding(4) var<storage,read_write> residual: array<atomic<u32>>;
override cutoff: u32 = 0u;

// Bilinear (2D) or full trilinear (3D, 8-corner) interpolation with conservative infeasibility.
fn interp_value(q: vec3f, policy: u32) -> f32 {
  if (in_target(q, cfg)) { return 0.0; }
  let gx = clamp((q.x + 1.0) * 0.5 * f32(cfg.nx - 1u), 0.0, f32(cfg.nx - 1u));
  let gy = clamp((q.y + 1.0) * 0.5 * f32(cfg.ny - 1u), 0.0, f32(cfg.ny - 1u));
  let ix = min(u32(floor(gx)), cfg.nx - 2u);
  let iy = min(u32(floor(gy)), cfg.ny - 2u);
  let fx = gx - f32(ix);
  let fy = gy - f32(iy);
  let iz = select(0u, min(u32(floor(clamp((q.z + 1.0) * 0.5 * f32(cfg.nz - 1u), 0.0, f32(cfg.nz - 1u)))), cfg.nz - 2u), cfg.dim == 3u);
  let fz = select(0.0, clamp((q.z + 1.0) * 0.5 * f32(cfg.nz - 1u), 0.0, f32(cfg.nz - 1u)) - f32(iz), cfg.dim == 3u);
  let kMax = select(4u, 8u, cfg.dim == 3u);
  var v = 0.0;
  for (var k = 0u; k < kMax; k++) {
    let ox = k & 1u;
    let oy = (k >> 1u) & 1u;
    let oz = k >> 2u;
    let wx = select(1.0 - fx, fx, ox == 1u);
    let wy = select(1.0 - fy, fy, oy == 1u);
    let wz = select(1.0, select(1.0 - fz, fz, oz == 1u), cfg.dim == 3u);
    let w = wx * wy * wz;
    if (w > 0.0) {
      let node = idx3(ix + ox, iy + oy, iz + oz, cfg);
      let val = prev[node * cfg.p + policy];
      if (val < 0.0) { return -1.0; }
      v += w * val;
    }
  }
  return clamp(v, 0.0, 1.0);
}

@compute @workgroup_size(64)
fn main(@builtin(global_invocation_id) id: vec3u) {
  let i = id.x;
  if (i >= arrayLength(&next)) { return; }
  let node = i / cfg.p;
  let pos = node_pos(node, cfg);
  let terminal = in_target(pos, cfg);
  let obs = in_obstacle(pos, cfg);
  if (cfg.dt == 0.0) {
    next[i] = select(select(1.0, 0.0, terminal), -1.0, obs);
    return;
  }
  let slot = arrayLength(&residual) - 1u;
  if (slot > 0u && atomicLoad(&residual[slot - 1u]) <= cutoff) { return; }
  var v = 0.0;
  if (obs) {
    v = -1.0;
  } else if (!terminal) {
    let u = actions[i].xyz;
    let step = step_dynamics(pos, u, cfg);
    if (step.w < 0.5) {
      v = -1.0;
    } else {
      let vn = interp_value(step.xyz, i % cfg.p);
      if (vn < 0.0) { v = -1.0; }
      else { v = harmonic_update(vn, stage_cost(u, cfg)); }
    }
  }
  next[i] = v;
  let change = abs(v - prev[i]);
  if (change > 0.0) { atomicMax(&residual[slot], bitcast<u32>(change)); }
}
`;

export const PAPER_KERNEL_VERSION = "epi16-bellman-envelope-v1";

const PAPER_ELITE_SHADER = PAPER_COMMON + `
override legacyArgmin: bool = false;
@group(0) @binding(0) var<uniform> cfg: PaperCfg;
@group(0) @binding(1) var<storage,read> scores: array<f32>;
@group(0) @binding(2) var<storage,read> source: array<vec4f>;
@group(0) @binding(3) var<storage,read_write> owners: array<i32>;
@group(0) @binding(4) var<storage,read_write> candidate: array<vec4f>;
@group(0) @binding(5) var<storage,read_write> counts: array<atomic<u32>>;
@group(0) @binding(6) var<storage,read> updated: array<f32>;
@group(0) @binding(7) var<storage,read_write> envelope: array<f32>;

fn interp_u(q: vec3f) -> vec3f {
  let gx = clamp((q.x + 1.0) * 0.5 * f32(cfg.nx - 1u), 0.0, f32(cfg.nx - 1u));
  let gy = clamp((q.y + 1.0) * 0.5 * f32(cfg.ny - 1u), 0.0, f32(cfg.ny - 1u));
  let ix = min(u32(floor(gx)), cfg.nx - 2u);
  let iy = min(u32(floor(gy)), cfg.ny - 2u);
  let fx = gx - f32(ix);
  let fy = gy - f32(iy);
  let iz = select(0u, min(u32(floor(clamp((q.z + 1.0) * 0.5 * f32(cfg.nz - 1u), 0.0, f32(cfg.nz - 1u)))), cfg.nz - 2u), cfg.dim == 3u);
  let fz = select(0.0, clamp((q.z + 1.0) * 0.5 * f32(cfg.nz - 1u), 0.0, f32(cfg.nz - 1u)) - f32(iz), cfg.dim == 3u);
  let kMax = select(4u, 8u, cfg.dim == 3u);
  var u = vec3f(0.0);
  for (var k = 0u; k < kMax; k++) {
    let ox = k & 1u;
    let oy = (k >> 1u) & 1u;
    let oz = k >> 2u;
    let wx = select(1.0 - fx, fx, ox == 1u);
    let wy = select(1.0 - fy, fy, oy == 1u);
    let wz = select(1.0, select(1.0 - fz, fz, oz == 1u), cfg.dim == 3u);
    u += (wx * wy * wz) * candidate[idx3(ix + ox, iy + oy, iz + oz, cfg)].xyz;
  }
  return clamp(u, vec3f(-1.0), vec3f(1.0));
}

fn interp_env(q: vec3f) -> f32 {
  let gx = clamp((q.x + 1.0) * 0.5 * f32(cfg.nx - 1u), 0.0, f32(cfg.nx - 1u));
  let gy = clamp((q.y + 1.0) * 0.5 * f32(cfg.ny - 1u), 0.0, f32(cfg.ny - 1u));
  let ix = min(u32(floor(gx)), cfg.nx - 2u);
  let iy = min(u32(floor(gy)), cfg.ny - 2u);
  let fx = gx - f32(ix);
  let fy = gy - f32(iy);
  let iz = select(0u, min(u32(floor(clamp((q.z + 1.0) * 0.5 * f32(cfg.nz - 1u), 0.0, f32(cfg.nz - 1u)))), cfg.nz - 2u), cfg.dim == 3u);
  let fz = select(0.0, clamp((q.z + 1.0) * 0.5 * f32(cfg.nz - 1u), 0.0, f32(cfg.nz - 1u)) - f32(iz), cfg.dim == 3u);
  let kMax = select(4u, 8u, cfg.dim == 3u);
  var v = 0.0;
  for (var k = 0u; k < kMax; k++) {
    let ox = k & 1u;
    let oy = (k >> 1u) & 1u;
    let oz = k >> 2u;
    let wx = select(1.0 - fx, fx, ox == 1u);
    let wy = select(1.0 - fy, fy, oy == 1u);
    let wz = select(1.0, select(1.0 - fz, fz, oz == 1u), cfg.dim == 3u);
    let w = wx * wy * wz;
    if (w > 0.0) {
      let val = envelope[idx3(ix + ox, iy + oy, iz + oz, cfg)];
      if (val < 0.0) { return -1.0; }
      v += w * val;
    }
  }
  return clamp(v, 0.0, 1.0);
}

// Pass 1 (Value Switching): pointwise lower envelope W(x) = min_{p in P} Vbar_p(x).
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
  if (legacyArgmin) {
    owners[i] = argminV;
    if (argminV < 0) {
      atomicAdd(&counts[0], 1u);
      candidate[i] = source[i * cfg.p];
      return;
    }
    candidate[i] = source[i * cfg.p + u32(argminV)];
    return;
  }
  let pos = node_pos(i, cfg);
  if (in_obstacle(pos, cfg) || in_target(pos, cfg)) {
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
    let u = source[i * cfg.p + j].xyz;
    let step = step_dynamics(pos, u, cfg);
    if (step.w >= 0.5) {
      let w = select(interp_env(step.xyz), 0.0, in_target(step.xyz, cfg));
      if (w >= 0.0) {
        let g = stage_cost(u, cfg);
        let qv = harmonic_update(w, g);
        if (qv >= 0.0 && qv <= 1.0 && qv < bestQ) {
          bestQ = qv;
          winner = i32(j);
        }
      }
    }
  }
  if (winner < 0) { winner = argminV; }
  owners[i] = winner;
  if (winner < 0) {
    atomicAdd(&counts[0], 1u);
    candidate[i] = source[i * cfg.p];
    return;
  }
  candidate[i] = source[i * cfg.p + u32(winner)];
}

@compute @workgroup_size(64)
fn audit(@builtin(global_invocation_id) id: vec3u) {
  let i = id.x;
  if (i >= arrayLength(&owners)) { return; }
  let pos = node_pos(i, cfg);
  if (in_obstacle(pos, cfg)) { return; }
  let v = updated[i];
  let v_eff = select(v, 1.0, v < 0.0);
  atomicAdd(&counts[5], u32(round(clamp(v_eff, 0.0, 1.0) * 10000.0)));
  let env = envelope[i];
  if (env >= 0.0) {
    if (v < 0.0 || v > env + 5e-5) { atomicAdd(&counts[1], 1u); }
  }
  var q = pos;
  for (var t = 0u; t < cfg.steps; t++) {
    if (in_target(q, cfg)) { atomicAdd(&counts[4], 1u); return; }
    let u = interp_u(q);
    let step = step_dynamics(q, u, cfg);
    if (step.w < 0.5) { atomicAdd(&counts[2], 1u); return; }
    q = step.xyz;
  }
  if (in_target(q, cfg)) { atomicAdd(&counts[4], 1u); }
  else { atomicAdd(&counts[3], 1u); }
}
`;

const PAPER_BREED_SHADER = PAPER_COMMON + `
override legacyArgmin: bool = false;
struct BreedPCfg {
  p: u32, seed: u32, generation: u32, accepted: u32,
  dim: u32, constCount: u32, nNodes: u32, nSwitchParents: u32,
  rate: f32, sigma: f32, _p1: f32, _p2: f32,
};
@group(0) @binding(0) var<uniform> cfg: BreedPCfg;
@group(0) @binding(1) var<storage,read> costs: array<f32>;
@group(0) @binding(2) var<storage,read> parents: array<vec4f>;
@group(0) @binding(3) var<storage,read_write> fitness: array<f32>;
@group(0) @binding(4) var<storage,read> elite: array<vec4f>;
@group(0) @binding(5) var<storage,read_write> children: array<vec4f>;
@group(0) @binding(6) var<storage,read> constActions: array<vec4f>;
@group(0) @binding(7) var<uniform> pcfg: PaperCfg;
@group(0) @binding(8) var<storage,read_write> childEnv: array<f32>;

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

fn interp_child_env(q: vec3f, child: u32) -> f32 {
  let gx = clamp((q.x + 1.0) * 0.5 * f32(pcfg.nx - 1u), 0.0, f32(pcfg.nx - 1u));
  let gy = clamp((q.y + 1.0) * 0.5 * f32(pcfg.ny - 1u), 0.0, f32(pcfg.ny - 1u));
  let ix = min(u32(floor(gx)), pcfg.nx - 2u);
  let iy = min(u32(floor(gy)), pcfg.ny - 2u);
  let fx = gx - f32(ix);
  let fy = gy - f32(iy);
  let iz = select(0u, min(u32(floor(clamp((q.z + 1.0) * 0.5 * f32(pcfg.nz - 1u), 0.0, f32(pcfg.nz - 1u)))), pcfg.nz - 2u), pcfg.dim == 3u);
  let fz = select(0.0, clamp((q.z + 1.0) * 0.5 * f32(pcfg.nz - 1u), 0.0, f32(pcfg.nz - 1u)) - f32(iz), pcfg.dim == 3u);
  let kMax = select(4u, 8u, pcfg.dim == 3u);
  var v = 0.0;
  for (var k = 0u; k < kMax; k++) {
    let ox = k & 1u;
    let oy = (k >> 1u) & 1u;
    let oz = k >> 2u;
    let wx = select(1.0 - fx, fx, ox == 1u);
    let wy = select(1.0 - fy, fy, oy == 1u);
    let wz = select(1.0, select(1.0 - fz, fz, oz == 1u), pcfg.dim == 3u);
    let w = wx * wy * wz;
    if (w > 0.0) {
      let val = childEnv[idx3(ix + ox, iy + oy, iz + oz, pcfg) * cfg.p + child];
      if (val < 0.0) { return -1.0; }
      v += w * val;
    }
  }
  return clamp(v, 0.0, 1.0);
}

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
    let pc = tournament(j, 10u);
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
  if (j == 0u) {
    children[i] = select(parents[i], elite[i / cfg.p], cfg.accepted == 1u);
    return;
  }
  if (cfg.constCount > 0u && j >= cfg.p - cfg.constCount) {
    children[i] = constActions[j - (cfg.p - cfg.constCount)];
    return;
  }
  let pa = tournament(j, 0u);
  let pb = tournament(j, 2u);
  let a = offset + pa;
  let b = offset + pb;
  var u = parents[a].xyz;
  if (j % 2u == 1u) {
    if (legacyArgmin) {
      let x = costs[a];
      let y = costs[b];
      if (y >= 0.0 && (x < 0.0 || y < x)) { u = parents[b].xyz; }
    } else {
      let node = i / cfg.p;
      let pos = node_pos(node, pcfg);
      var parIds: array<u32, 3>;
      parIds[0] = pa;
      parIds[1] = pb;
      parIds[2] = select(pa, tournament(j, 10u), cfg.nSwitchParents >= 3u);
      let nPar = min(cfg.nSwitchParents, 3u);
      if (in_obstacle(pos, pcfg) || in_target(pos, pcfg)) {
        var bestV = 2.0f;
        for (var k = 0u; k < nPar; k++) {
          let v = costs[offset + parIds[k]];
          if (v >= 0.0 && v <= 1.0 && v < bestV) { bestV = v; u = parents[offset + parIds[k]].xyz; }
        }
      } else {
        var bestQ = 2.0f;
        var found = false;
        for (var k = 0u; k < nPar; k++) {
          let candU = parents[offset + parIds[k]].xyz;
          let step = step_dynamics(pos, candU, pcfg);
          if (step.w >= 0.5) {
            let w = select(interp_child_env(step.xyz, j), 0.0, in_target(step.xyz, pcfg));
            if (w >= 0.0) {
              let g = stage_cost(candU, pcfg);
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
            if (v >= 0.0 && v <= 1.0 && v < bestV) { bestV = v; u = parents[offset + parIds[k]].xyz; }
          }
        }
      }
    }
  } else {
    u = mix(u, parents[b].xyz, rnd(j, 4u));
  }
  if (rnd(i, 5u) < cfg.rate) {
    let ang1 = 6.28318530718 * rnd(i, 6u);
    let r1 = sqrt(-2.0 * log(rnd(i, 7u)));
    let ang2 = 6.28318530718 * rnd(i, 8u);
    let r2 = sqrt(-2.0 * log(rnd(i, 9u)));
    let dz = select(0.0, r2 * cos(ang2), cfg.dim == 3u);
    u += cfg.sigma * 2.0 * vec3f(r1 * cos(ang1), r1 * sin(ang1), dz);
  }
  u = clamp(u, vec3f(-1.0), vec3f(1.0));
  if (cfg.dim == 2u) { u.z = 0.0; }
  children[i] = vec4f(u, 0.0);
}
`;

function packPaperCfg(spec, policies, dtOverride) {
  const ab = new ArrayBuffer(96);
  const u = new Uint32Array(ab);
  const f = new Float32Array(ab);
  u[0] = spec.nx; u[1] = spec.ny; u[2] = spec.nz; u[3] = policies;
  u[4] = spec.dim; u[5] = spec.steps;
  f[8] = dtOverride ?? spec.dt;
  f[9] = spec.c0; f[10] = spec.ru; f[11] = spec.obstacleRadius;
  f[12] = spec.targetCenter[0]; f[13] = spec.targetCenter[1]; f[14] = spec.targetCenter[2];
  f[16] = spec.targetHalf[0]; f[17] = spec.targetHalf[1]; f[18] = spec.targetHalf[2];
  f[20] = spec.obstacleCenter[0]; f[21] = spec.obstacleCenter[1]; f[22] = spec.obstacleCenter[2];
  return ab;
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

export async function solvePaperCaseEPI(device, specName, {
  policies = 16,
  generations = 12,
  seed = 12345,
  rate = 0.2,
  sigma = 0.2,
  tolerance = 1e-5,
  maxSweeps = 192,
  block = 32,
  operator = "bellman_envelope",
  nSwitchParents = 2,
} = {}) {
  const spec = typeof specName === "string" ? PAPER_SPECS[specName] : specName;
  if (!spec) throw RangeError("Caso desconhecido: " + specName);
  if (operator !== "bellman_envelope" && operator !== "legacy_argmin") {
    throw RangeError("Operador inválido: " + operator);
  }
  if (!Number.isInteger(nSwitchParents) || nSwitchParents < 2 || nSwitchParents > 3) {
    throw RangeError("nSwitchParents deve ser 2 ou 3");
  }
  const n = spec.nx * spec.ny * spec.nz;
  const rounded = new Float32Array([tolerance === 0 ? 0 : tolerance]);
  const cutoff = new Uint32Array(rounded.buffer)[0] - (rounded[0] > tolerance ? 1 : 0);
  const legacyVal = Number(operator === "legacy_argmin");

  const evalMod = device.createShaderModule({ code: PAPER_EVAL_SHADER });
  const eliteMod = device.createShaderModule({ code: PAPER_ELITE_SHADER });
  const breedMod = device.createShaderModule({ code: PAPER_BREED_SHADER });
  const [evalPipe, envPipe, pickPipe, auditPipe, scorePipe, childEnvPipe, breedPipe] = await Promise.all([
    device.createComputePipelineAsync({ layout: "auto", compute: { module: evalMod, entryPoint: "main", constants: { cutoff } } }),
    device.createComputePipelineAsync({ layout: "auto", compute: { module: eliteMod, entryPoint: "build_envelope" } }),
    device.createComputePipelineAsync({ layout: "auto", compute: { module: eliteMod, entryPoint: "pick", constants: { legacyArgmin: legacyVal } } }),
    device.createComputePipelineAsync({ layout: "auto", compute: { module: eliteMod, entryPoint: "audit" } }),
    device.createComputePipelineAsync({ layout: "auto", compute: { module: breedMod, entryPoint: "score" } }),
    device.createComputePipelineAsync({ layout: "auto", compute: { module: breedMod, entryPoint: "child_envelope" } }),
    device.createComputePipelineAsync({ layout: "auto", compute: { module: breedMod, entryPoint: "breed", constants: { legacyArgmin: legacyVal } } }),
  ]);

  const constList = spec.dim === 2
    ? [[-1, 0, 0], [1, 0, 0], [0, -1, 0], [0, 1, 0]]
    : [[-1, 0, 0], [1, 0, 0], [0, -1, 0], [0, 1, 0], [0, 0, -1], [0, 0, 1]];
  const constArr = new Float32Array(constList.length * 4);
  for (let i = 0; i < constList.length; i++) constArr.set([...constList[i], 0], 4 * i);

  // Initial population: col 0 points toward target (with tangent detour around obstacle in 2D), others randomized + constant
  const initArr = new Float32Array(4 * n * policies);
  let st = (seed >>> 0) || 1;
  const rng = () => { st = (Math.imul(1664525, st) + 1013904223) >>> 0; return (st >>> 8) / 16777216; };
  for (let node = 0; node < n; node++) {
    const ix = node % spec.nx;
    const iy = Math.floor(node / spec.nx) % spec.ny;
    const iz = Math.floor(node / (spec.nx * spec.ny));
    const x = -1 + 2 * ix / (spec.nx - 1);
    const y = -1 + 2 * iy / (spec.ny - 1);
    const z = spec.dim === 3 ? -1 + 2 * iz / (spec.nz - 1) : 0;
    const dx = spec.targetCenter[0] - x, dy = spec.targetCenter[1] - y, dz = spec.dim === 3 ? spec.targetCenter[2] - z : 0;
    const norm = Math.hypot(dx, dy, dz) || 1;
    let hx = dx / norm, hy = dy / norm, hz = dz / norm;
    // Simple tangential repulsion around obstacle in 2D for viable initial incumbent
    if (spec.obstacleRadius > 0) {
      const ox = x - spec.obstacleCenter[0], oy = y - spec.obstacleCenter[1];
      const od = Math.hypot(ox, oy);
      if (od < spec.obstacleRadius + 0.35 && od > 1e-4) {
        const rep = (spec.obstacleRadius + 0.35 - od) / 0.35;
        hx += 1.2 * rep * (ox / od - oy / od);
        hy += 1.2 * rep * (oy / od + ox / od);
        const hn = Math.hypot(hx, hy) || 1;
        hx /= hn; hy /= hn;
      }
    }
    for (let p = 0; p < policies; p++) {
      let ux, uy, uz;
      if (p === 0) { ux = hx; uy = hy; uz = hz; }
      else if (p >= policies - constList.length) {
        const c = constList[p - (policies - constList.length)];
        ux = c[0]; uy = c[1]; uz = c[2];
      } else if (p < 6) {
        const sgn = p % 2 === 0 ? 1 : -1;
        ux = hx + 0.45 * (2 * rng() - 1) + (spec.obstacleRadius > 0 ? 0.25 * sgn : 0);
        uy = hy + 0.45 * (2 * rng() - 1) - (spec.obstacleRadius > 0 ? 0.25 * sgn : 0);
        uz = spec.dim === 3 ? hz + 0.45 * (2 * rng() - 1) : 0;
      } else {
        ux = 2 * rng() - 1; uy = 2 * rng() - 1; uz = spec.dim === 3 ? 2 * rng() - 1 : 0;
      }
      initArr.set([Math.max(-1, Math.min(1, ux)), Math.max(-1, Math.min(1, uy)), spec.dim === 3 ? Math.max(-1, Math.min(1, uz)) : 0, 0], 4 * (node * policies + p));
    }
  }

  const U = GPUBufferUsage;
  const owned = [];
  const make = (size, usage) => { const b = device.createBuffer({ size, usage }); owned.push(b); return b; };
  const destroyAll = () => owned.forEach(b => b.destroy());
  const t0 = performance.now();

  try {
    const cfgBuf = make(96, U.UNIFORM | U.COPY_DST);
    const cfg1Buf = make(96, U.UNIFORM | U.COPY_DST);
    const breedCfgBuf = make(48, U.UNIFORM | U.COPY_DST);
    const constBuf = make(constArr.byteLength, U.STORAGE | U.COPY_DST);
    device.queue.writeBuffer(constBuf, 0, constArr);

    const popBytes = 16 * n * policies;
    const tables = [0, 1].map(() => make(popBytes, U.STORAGE | U.COPY_SRC | U.COPY_DST));
    device.queue.writeBuffer(tables[0], 0, initArr);
    const childEnvBuf = make(4 * n * policies, U.STORAGE | U.COPY_SRC);
    const fitnessBuf = make(4 * policies, U.STORAGE | U.COPY_SRC);
    const ownersBuf = make(4 * n, U.STORAGE | U.COPY_SRC | U.COPY_DST);
    const envBuf = make(4 * n, U.STORAGE | U.COPY_SRC | U.COPY_DST);
    const candBuf = make(16 * n, U.STORAGE | U.COPY_SRC | U.COPY_DST);
    const incBuf = make(16 * n, U.STORAGE | U.COPY_SRC | U.COPY_DST);
    const countsBuf = make(24, U.STORAGE | U.COPY_SRC | U.COPY_DST);
    const countsRead = make(24, U.MAP_READ | U.COPY_DST);
    const estimatedBytes = 2 * popBytes + 4 * n * policies + 8 * n * policies + 32 * n + 8 * n + 4 * policies + 512;

    async function evalBuf(actionsBuf, pCount) {
      const m = n * pCount;
      const valBufs = [0, 1].map(() => device.createBuffer({ size: 4 * m, usage: U.STORAGE | U.COPY_SRC }));
      const deltaBuf = device.createBuffer({ size: 4 * block, usage: U.STORAGE | U.COPY_SRC | U.COPY_DST });
      const readBuf = device.createBuffer({ size: 4 * block, usage: U.MAP_READ | U.COPY_DST });
      const pCfg = device.createBuffer({ size: 96, usage: U.UNIFORM | U.COPY_DST });
      const destroy = () => { valBufs.forEach(b => b.destroy()); deltaBuf.destroy(); readBuf.destroy(); pCfg.destroy(); };
      try {
        const bindings = Array.from({ length: block }, (_, slot) => valBufs.map((v, i) =>
          device.createBindGroup({
            layout: evalPipe.getBindGroupLayout(0),
            entries: [pCfg, actionsBuf, v, valBufs[1 - i], deltaBuf].map((buffer, binding) => ({
              binding, resource: binding === 4 ? { buffer, size: 4 * (slot + 1) } : { buffer },
            })),
          })
        ));
        const groups = Math.ceil(m / 64);
        const dispatch = (src, measure, count = 1) => {
          const enc = device.createCommandEncoder();
          enc.clearBuffer(deltaBuf);
          for (let j = 0; j < count; j++) {
            const pass = enc.beginComputePass();
            pass.setPipeline(evalPipe);
            pass.setBindGroup(0, bindings[j][(src + j) % 2]);
            pass.dispatchWorkgroups(groups);
            pass.end();
          }
          if (measure) enc.copyBufferToBuffer(deltaBuf, 0, readBuf, 0, 4 * count);
          device.queue.submit([enc.finish()]);
        };
        device.queue.writeBuffer(pCfg, 0, packPaperCfg(spec, pCount, 0.0));
        dispatch(1, false, 1);
        device.queue.writeBuffer(pCfg, 0, packPaperCfg(spec, pCount, spec.dt));
        let residual = Infinity, sweeps = 0, reads = 0;
        while (sweeps < maxSweeps && residual > tolerance) {
          const count = Math.min(block, maxSweeps - sweeps);
          dispatch(sweeps % 2, true, count);
          await readBuf.mapAsync(GPUMapMode.READ);
          const deltas = new Float32Array(readBuf.getMappedRange());
          reads++;
          for (let j = 0; j < count; j++) {
            residual = deltas[j];
            sweeps++;
            if (residual <= tolerance) break;
          }
          readBuf.unmap();
        }
        return { values: valBufs[sweeps % 2], sweeps, reads, residual, converged: residual <= tolerance, destroy };
      } catch (e) { destroy(); throw e; }
    }

    async function auditBuf(envelopeBuf, updatedBuf, polBuf, pCount) {
      device.queue.writeBuffer(cfg1Buf, 0, packPaperCfg(spec, pCount, spec.dt));
      const enc = device.createCommandEncoder();
      enc.clearBuffer(countsBuf);
      const grp = device.createBindGroup({
        layout: auditPipe.getBindGroupLayout(0),
        entries: [
          { binding: 0, resource: { buffer: cfg1Buf } },
          { binding: 3, resource: { buffer: ownersBuf } },
          { binding: 4, resource: { buffer: polBuf } },
          { binding: 5, resource: { buffer: countsBuf } },
          { binding: 6, resource: { buffer: updatedBuf } },
          { binding: 7, resource: { buffer: envelopeBuf } },
        ],
      });
      const pass = enc.beginComputePass();
      pass.setPipeline(auditPipe);
      pass.setBindGroup(0, grp);
      pass.dispatchWorkgroups(Math.ceil(n / 64));
      pass.end();
      enc.copyBufferToBuffer(countsBuf, 0, countsRead, 0, 24);
      device.queue.submit([enc.finish()]);
      await countsRead.mapAsync(GPUMapMode.READ);
      const c = Array.from(new Uint32Array(countsRead.getMappedRange()));
      countsRead.unmap();
      return { regressions: c[1], exits: c[2], timeouts: c[3], arrivals: c[4], meanValue: c[5] / (10000 * n) };
    }

    // Extract & audit initial incumbent (col 0)
    const initCol0 = new Float32Array(4 * n);
    for (let i = 0; i < n; i++) initCol0.set(initArr.subarray(4 * (i * policies), 4 * (i * policies) + 4), 4 * i);
    device.queue.writeBuffer(incBuf, 0, initCol0);
    device.queue.writeBuffer(ownersBuf, 0, new Int32Array(n).fill(0));
    let lastEliteEval = await evalBuf(incBuf, 1);
    let incMetrics = null;
    if (lastEliteEval.converged) {
      const ce0 = device.createCommandEncoder();
      ce0.copyBufferToBuffer(lastEliteEval.values, 0, envBuf, 0, 4 * n);
      device.queue.submit([ce0.finish()]);
      incMetrics = await auditBuf(envBuf, lastEliteEval.values, incBuf, 1);
    }
    let cur = 0;
    const history = [];

    try {
      for (let g = 0; g < generations; g++) {
        const pEval = await evalBuf(tables[cur], policies);
        let accepted = false, reason = "ok", cStats = null;
        try {
          if (!pEval.converged) {
            reason = "parents-truncated";
          } else {
            device.queue.writeBuffer(cfgBuf, 0, packPaperCfg(spec, policies, spec.dt));
            const enc = device.createCommandEncoder();
            enc.clearBuffer(countsBuf);
            const eGrp = device.createBindGroup({
              layout: envPipe.getBindGroupLayout(0),
              entries: [
                { binding: 0, resource: { buffer: cfgBuf } },
                { binding: 1, resource: { buffer: pEval.values } },
                { binding: 7, resource: { buffer: envBuf } },
              ],
            });
            const pEnv = enc.beginComputePass();
            pEnv.setPipeline(envPipe);
            pEnv.setBindGroup(0, eGrp);
            pEnv.dispatchWorkgroups(Math.ceil(n / 64));
            pEnv.end();

            const pGrp = device.createBindGroup({
              layout: pickPipe.getBindGroupLayout(0),
              entries: [
                { binding: 0, resource: { buffer: cfgBuf } },
                { binding: 1, resource: { buffer: pEval.values } },
                { binding: 2, resource: { buffer: tables[cur] } },
                { binding: 3, resource: { buffer: ownersBuf } },
                { binding: 4, resource: { buffer: candBuf } },
                { binding: 5, resource: { buffer: countsBuf } },
                { binding: 7, resource: { buffer: envBuf } },
              ],
            });
            const pass = enc.beginComputePass();
            pass.setPipeline(pickPipe);
            pass.setBindGroup(0, pGrp);
            pass.dispatchWorkgroups(Math.ceil(n / 64));
            pass.end();
            device.queue.submit([enc.finish()]);

            const eEval = await evalBuf(candBuf, 1);
            if (!eEval.converged) {
              reason = "elite-truncated";
              eEval.destroy();
            } else {
              cStats = await auditBuf(envBuf, eEval.values, candBuf, policies);
              const better = !incMetrics
                ? (cStats.arrivals > 0 && cStats.exits === 0)
                : (cStats.arrivals > incMetrics.arrivals && cStats.exits <= incMetrics.exits && cStats.meanValue <= incMetrics.meanValue + 5e-5)
                  || (cStats.arrivals === incMetrics.arrivals && cStats.exits <= incMetrics.exits && cStats.meanValue < incMetrics.meanValue - 1e-4);
              if (better) {
                accepted = true;
                incMetrics = cStats;
                const ce = device.createCommandEncoder();
                ce.copyBufferToBuffer(candBuf, 0, incBuf, 0, 16 * n);
                device.queue.submit([ce.finish()]);
                lastEliteEval?.destroy();
                lastEliteEval = eEval;
              } else {
                reason = cStats.regressions > 0 ? "regression" : "no-improvement";
                eEval.destroy();
              }
            }
          }

          // Breed next generation
          device.queue.writeBuffer(cfgBuf, 0, packPaperCfg(spec, policies, spec.dt));
          const bAb = new ArrayBuffer(48);
          const bu = new Uint32Array(bAb), bf = new Float32Array(bAb);
          bu[0] = policies; bu[1] = seed >>> 0; bu[2] = g; bu[3] = accepted ? 1 : 0;
          bu[4] = spec.dim; bu[5] = constList.length; bu[6] = n; bu[7] = nSwitchParents;
          bf[8] = rate; bf[9] = sigma;
          device.queue.writeBuffer(breedCfgBuf, 0, bAb);
          const enc = device.createCommandEncoder();
          const sGrp = device.createBindGroup({
            layout: scorePipe.getBindGroupLayout(0),
            entries: [
              { binding: 0, resource: { buffer: breedCfgBuf } },
              { binding: 1, resource: { buffer: pEval.values } },
              { binding: 3, resource: { buffer: fitnessBuf } },
            ],
          });
          const p1 = enc.beginComputePass();
          p1.setPipeline(scorePipe); p1.setBindGroup(0, sGrp); p1.dispatchWorkgroups(policies); p1.end();

          if (operator === "bellman_envelope") {
            const ceGrp = device.createBindGroup({
              layout: childEnvPipe.getBindGroupLayout(0),
              entries: [
                { binding: 0, resource: { buffer: breedCfgBuf } },
                { binding: 1, resource: { buffer: pEval.values } },
                { binding: 3, resource: { buffer: fitnessBuf } },
                { binding: 8, resource: { buffer: childEnvBuf } },
              ],
            });
            const pCe = enc.beginComputePass();
            pCe.setPipeline(childEnvPipe); pCe.setBindGroup(0, ceGrp); pCe.dispatchWorkgroups(Math.ceil((n * policies) / 64)); pCe.end();
          }

          const bGrp = device.createBindGroup({
            layout: breedPipe.getBindGroupLayout(0),
            entries: [
              { binding: 0, resource: { buffer: breedCfgBuf } },
              { binding: 1, resource: { buffer: pEval.values } },
              { binding: 2, resource: { buffer: tables[cur] } },
              { binding: 3, resource: { buffer: fitnessBuf } },
              { binding: 4, resource: { buffer: incBuf } },
              { binding: 5, resource: { buffer: tables[1 - cur] } },
              { binding: 6, resource: { buffer: constBuf } },
              { binding: 7, resource: { buffer: cfgBuf } },
              { binding: 8, resource: { buffer: childEnvBuf } },
            ],
          });
          const p2 = enc.beginComputePass();
          p2.setPipeline(breedPipe); p2.setBindGroup(0, bGrp); p2.dispatchWorkgroups(Math.ceil((n * policies) / 64)); p2.end();
          device.queue.submit([enc.finish()]);
          cur = 1 - cur;
          history.push({ g, accepted, reason, sweeps: pEval.sweeps, arrivals: cStats?.arrivals ?? 0, meanValue: cStats?.meanValue ?? 1 });
        } finally { pEval.destroy(); }
      }

      const elite = await readF32(device, incBuf);
      const values = await readF32(device, lastEliteEval.values);
      return {
        spec,
        n,
        operator,
        nSwitchParents,
        kernelVersion: PAPER_KERNEL_VERSION,
        estimatedBytes,
        converged: lastEliteEval.converged,
        finalResidual: lastEliteEval.residual,
        acceptedGenerations: history.filter(h => h.accepted).length,
        totalMs: performance.now() - t0,
        history,
        elite,
        values,
      };
    } finally { lastEliteEval?.destroy(); }
  } finally { destroyAll(); }
}

// ============================================================================
// Independent f64 references: Gauss-Seidel oracle, Discrete VI reference, RK4 closed-loop
// ============================================================================

function inTargetF64(q, spec) {
  if (Math.abs(q[0] - spec.targetCenter[0]) > spec.targetHalf[0]) return false;
  if (Math.abs(q[1] - spec.targetCenter[1]) > spec.targetHalf[1]) return false;
  if (spec.dim === 3 && Math.abs(q[2] - spec.targetCenter[2]) > spec.targetHalf[2]) return false;
  return true;
}

function inObstacleF64(q, spec) {
  if (spec.obstacleRadius <= 0) return false;
  const dx = q[0] - spec.obstacleCenter[0], dy = q[1] - spec.obstacleCenter[1];
  return dx * dx + dy * dy <= spec.obstacleRadius * spec.obstacleRadius;
}

function inDomainF64(q, spec) {
  if (Math.abs(q[0]) > 1 || Math.abs(q[1]) > 1) return false;
  if (spec.dim === 3 && Math.abs(q[2]) > 1) return false;
  return !inObstacleF64(q, spec);
}

function rhsPaperF64(q, u, spec) {
  if (spec.dim === 2) {
    return [u[0] + 0.40 * Math.sin(Math.PI * q[1]), u[1] + 0.30 * Math.cos(Math.PI * q[0]), 0];
  }
  return [
    u[0] + 0.35 * Math.sin(Math.PI * q[1]) * Math.cos(0.5 * Math.PI * q[2]),
    u[1] + 0.30 * Math.cos(Math.PI * q[0]) - 0.20 * q[2],
    u[2] + 0.25 * Math.sin(Math.PI * q[0]) * Math.sin(Math.PI * q[1]) + 0.20 * q[0],
  ];
}

function interpScalarPaperF64(V, q, spec) {
  if (inTargetF64(q, spec)) return 0;
  const gx = Math.max(0, Math.min(spec.nx - 1, (q[0] + 1) * 0.5 * (spec.nx - 1)));
  const gy = Math.max(0, Math.min(spec.ny - 1, (q[1] + 1) * 0.5 * (spec.ny - 1)));
  const ix = Math.min(Math.floor(gx), spec.nx - 2), iy = Math.min(Math.floor(gy), spec.ny - 2);
  const fx = gx - ix, fy = gy - iy;
  const gz = spec.dim === 3 ? Math.max(0, Math.min(spec.nz - 1, (q[2] + 1) * 0.5 * (spec.nz - 1))) : 0;
  const iz = spec.dim === 3 ? Math.min(Math.floor(gz), spec.nz - 2) : 0;
  const fz = spec.dim === 3 ? gz - iz : 0;
  const kMax = spec.dim === 3 ? 8 : 4;
  let v = 0;
  for (let k = 0; k < kMax; k++) {
    const ox = k & 1, oy = (k >> 1) & 1, oz = k >> 2;
    const w = (ox ? fx : 1 - fx) * (oy ? fy : 1 - fy) * (spec.dim === 3 ? (oz ? fz : 1 - fz) : 1);
    if (w > 0) {
      const val = V[((iz + oz) * spec.ny + (iy + oy)) * spec.nx + (ix + ox)];
      if (val < 0) return -1;
      v += w * val;
    }
  }
  return v;
}

function interpControlPaperF64(elite, q, spec) {
  const gx = Math.max(0, Math.min(spec.nx - 1, (q[0] + 1) * 0.5 * (spec.nx - 1)));
  const gy = Math.max(0, Math.min(spec.ny - 1, (q[1] + 1) * 0.5 * (spec.ny - 1)));
  const ix = Math.min(Math.floor(gx), spec.nx - 2), iy = Math.min(Math.floor(gy), spec.ny - 2);
  const fx = gx - ix, fy = gy - iy;
  const gz = spec.dim === 3 ? Math.max(0, Math.min(spec.nz - 1, (q[2] + 1) * 0.5 * (spec.nz - 1))) : 0;
  const iz = spec.dim === 3 ? Math.min(Math.floor(gz), spec.nz - 2) : 0;
  const fz = spec.dim === 3 ? gz - iz : 0;
  const kMax = spec.dim === 3 ? 8 : 4;
  const u = [0, 0, 0];
  for (let k = 0; k < kMax; k++) {
    const ox = k & 1, oy = (k >> 1) & 1, oz = k >> 2;
    const w = (ox ? fx : 1 - fx) * (oy ? fy : 1 - fy) * (spec.dim === 3 ? (oz ? fz : 1 - fz) : 1);
    const off = 4 * (((iz + oz) * spec.ny + (iy + oy)) * spec.nx + (ix + ox));
    u[0] += w * elite[off]; u[1] += w * elite[off + 1]; u[2] += w * elite[off + 2];
  }
  return [Math.max(-1, Math.min(1, u[0])), Math.max(-1, Math.min(1, u[1])), spec.dim === 3 ? Math.max(-1, Math.min(1, u[2])) : 0];
}

// Independent f64 Gauss-Seidel fixed-policy oracle on the same 2D/3D mesh.
export function paperOracleF64(elite, spec, maxIter = 512, tol = 1e-10) {
  const n = spec.nx * spec.ny * spec.nz;
  const V = new Float64Array(n).fill(1.0);
  const posList = Array.from({ length: n }, (_, node) => [
    -1 + 2 * (node % spec.nx) / (spec.nx - 1),
    -1 + 2 * (Math.floor(node / spec.nx) % spec.ny) / (spec.ny - 1),
    spec.dim === 3 ? -1 + 2 * Math.floor(node / (spec.nx * spec.ny)) / (spec.nz - 1) : 0,
  ]);
  for (let i = 0; i < n; i++) {
    if (inObstacleF64(posList[i], spec)) V[i] = -1;
    else if (inTargetF64(posList[i], spec)) V[i] = 0;
  }
  for (let it = 0; it < maxIter; it++) {
    let res = 0;
    for (let i = 0; i < n; i++) {
      const q = posList[i];
      if (inObstacleF64(q, spec) || inTargetF64(q, spec)) continue;
      const u = [elite[4 * i], elite[4 * i + 1], elite[4 * i + 2]];
      const f0 = rhsPaperF64(q, u, spec);
      const q1 = [q[0] + spec.dt * f0[0], q[1] + spec.dt * f0[1], q[2] + spec.dt * f0[2]];
      let vNew;
      if (!inDomainF64(q1, spec)) vNew = -1;
      else {
        const f1 = rhsPaperF64(q1, u, spec);
        const qn = [q[0] + 0.5 * spec.dt * (f0[0] + f1[0]), q[1] + 0.5 * spec.dt * (f0[1] + f1[1]), q[2] + 0.5 * spec.dt * (f0[2] + f1[2])];
        if (!inDomainF64(qn, spec)) vNew = -1;
        else {
          const vn = interpScalarPaperF64(V, qn, spec);
          if (vn < 0) vNew = -1;
          else {
            const u2 = spec.dim === 3 ? u[0] ** 2 + u[1] ** 2 + u[2] ** 2 : u[0] ** 2 + u[1] ** 2;
            const g = spec.dt * (spec.c0 + spec.ru * u2);
            const a = g * (1 - vn);
            vNew = (vn + a) / (1 + a);
          }
        }
      }
      res = Math.max(res, Math.abs(vNew - V[i]));
      V[i] = vNew;
    }
    if (res <= tol) return { values: V, converged: true, iterations: it + 1 };
  }
  return { values: V, converged: false, iterations: maxIter };
}

// Independent f64 Discrete Value Iteration reference (9 actions in 2D, 27 actions in 3D).
export function discreteVIReferenceF64(spec, maxIter = 256, tol = 1e-7) {
  const n = spec.nx * spec.ny * spec.nz;
  const actions = [];
  const levels = [-1, 0, 1];
  for (const ax of levels) for (const ay of levels) {
    if (spec.dim === 2) actions.push([ax, ay, 0]);
    else for (const az of levels) actions.push([ax, ay, az]);
  }
  const V = new Float64Array(n).fill(1.0);
  const policy = new Float32Array(4 * n);
  const posList = Array.from({ length: n }, (_, node) => [
    -1 + 2 * (node % spec.nx) / (spec.nx - 1),
    -1 + 2 * (Math.floor(node / spec.nx) % spec.ny) / (spec.ny - 1),
    spec.dim === 3 ? -1 + 2 * Math.floor(node / (spec.nx * spec.ny)) / (spec.nz - 1) : 0,
  ]);
  for (let i = 0; i < n; i++) {
    if (inObstacleF64(posList[i], spec)) V[i] = -1;
    else if (inTargetF64(posList[i], spec)) V[i] = 0;
  }
  for (let it = 0; it < maxIter; it++) {
    let res = 0;
    for (let i = 0; i < n; i++) {
      const q = posList[i];
      if (inObstacleF64(q, spec) || inTargetF64(q, spec)) continue;
      let best = 1.0, bestU = [0, 0, 0];
      for (const u of actions) {
        const f0 = rhsPaperF64(q, u, spec);
        const q1 = [q[0] + spec.dt * f0[0], q[1] + spec.dt * f0[1], q[2] + spec.dt * f0[2]];
        if (!inDomainF64(q1, spec)) continue;
        const f1 = rhsPaperF64(q1, u, spec);
        const qn = [q[0] + 0.5 * spec.dt * (f0[0] + f1[0]), q[1] + 0.5 * spec.dt * (f0[1] + f1[1]), q[2] + 0.5 * spec.dt * (f0[2] + f1[2])];
        if (!inDomainF64(qn, spec)) continue;
        const vn = interpScalarPaperF64(V, qn, spec);
        if (vn < 0) continue;
        const u2 = spec.dim === 3 ? u[0] ** 2 + u[1] ** 2 + u[2] ** 2 : u[0] ** 2 + u[1] ** 2;
        const g = spec.dt * (spec.c0 + spec.ru * u2);
        const a = g * (1 - vn);
        const cand = (vn + a) / (1 + a);
        if (cand < best) { best = cand; bestU = u; }
      }
      res = Math.max(res, Math.abs(best - V[i]));
      V[i] = best;
      policy.set([...bestU, 0], 4 * i);
    }
    if (res <= tol) return { values: V, policy, converged: true, iterations: it + 1 };
  }
  return { values: V, policy, converged: false, iterations: maxIter };
}

// Independent RK4 f64 closed-loop rollout checking arrivals, obstacle collisions, exits and permanence.
export function verifyPaperClosedLoopF64(elite, spec, starts, substeps = 4, staySteps = 6) {
  const h = spec.dt / substeps;
  let arrivals = 0, obstacleHits = 0, domainExits = 0, timeouts = 0, stayedCount = 0;
  let sumJ = 0, sumH = 0;
  for (const s0 of starts) {
    const q = [...s0];
    let J = 0, arrived = false, hitObs = false, exited = false;
    const rk4 = (u) => {
      for (let s = 0; s < substeps; s++) {
        const k1 = rhsPaperF64(q, u, spec);
        const q2 = [q[0] + 0.5 * h * k1[0], q[1] + 0.5 * h * k1[1], q[2] + 0.5 * h * k1[2]];
        const k2 = rhsPaperF64(q2, u, spec);
        const q3 = [q[0] + 0.5 * h * k2[0], q[1] + 0.5 * h * k2[1], q[2] + 0.5 * h * k2[2]];
        const k3 = rhsPaperF64(q3, u, spec);
        const q4 = [q[0] + h * k3[0], q[1] + h * k3[1], q[2] + h * k3[2]];
        const k4 = rhsPaperF64(q4, u, spec);
        q[0] += (h / 6) * (k1[0] + 2 * k2[0] + 2 * k3[0] + k4[0]);
        q[1] += (h / 6) * (k1[1] + 2 * k2[1] + 2 * k3[1] + k4[1]);
        q[2] += (h / 6) * (k1[2] + 2 * k2[2] + 2 * k3[2] + k4[2]);
        if (inObstacleF64(q, spec)) { hitObs = true; return false; }
        if (!inDomainF64(q, spec)) { exited = true; return false; }
      }
      return true;
    };
    for (let t = 0; t < spec.steps; t++) {
      if (inTargetF64(q, spec)) { arrived = true; break; }
      const u = interpControlPaperF64(elite, q, spec);
      if (!rk4(u)) break;
      const u2 = spec.dim === 3 ? u[0] ** 2 + u[1] ** 2 + u[2] ** 2 : u[0] ** 2 + u[1] ** 2;
      J += spec.dt * (spec.c0 + spec.ru * u2);
    }
    if (!arrived && !hitObs && !exited && inTargetF64(q, spec)) arrived = true;
    if (hitObs) { obstacleHits++; sumH += 1; }
    else if (exited) { domainExits++; sumH += 1; }
    else if (arrived) {
      arrivals++; sumJ += J; sumH += J / (1 + J);
      let stayed = true;
      for (let k = 0; k < staySteps; k++) {
        const u = interpControlPaperF64(elite, q, spec);
        if (!rk4(u)) { stayed = false; break; }
        const d0 = Math.abs(q[0] - spec.targetCenter[0]), d1 = Math.abs(q[1] - spec.targetCenter[1]);
        const d2 = spec.dim === 3 ? Math.abs(q[2] - spec.targetCenter[2]) : 0;
        if (d0 > spec.targetHalf[0] * 1.4 || d1 > spec.targetHalf[1] * 1.4 || (spec.dim === 3 && d2 > spec.targetHalf[2] * 1.4)) {
          stayed = false; break;
        }
      }
      if (stayed) stayedCount++;
    } else { timeouts++; sumH += 1; }
  }
  return {
    total: starts.length, arrivals, obstacleHits, domainExits, timeouts, stayedCount,
    meanPhysical: arrivals > 0 ? Number((sumJ / arrivals).toFixed(5)) : null,
    meanHarmonic: Number((sumH / starts.length).toFixed(5)),
  };
}
