// Independent f64 reference oracle for Campos, Neto & Macharet (arXiv:2403.16859, p. 15)
// Value Switching (pointwise lower envelope) and Policy Switching (greedy harmonic Bellman improvement).

export function harmonicUpdateF64(w, g) {
  if (w < 0 || w > 1 || !Number.isFinite(w) || !Number.isFinite(g) || g < 0) return -1;
  const a = (1 - w) * g;
  return (w + a) / (1 + a);
}

// Pointwise lower envelope W(x_i) = min_{p in subset} V_p(x_i) over valid values in [0, 1].
export function buildEnvelopeF64(scores, n, p, subset = null) {
  const cols = subset ?? Array.from({ length: p }, (_, j) => j);
  const W = new Float64Array(n);
  for (let i = 0; i < n; i++) {
    let best = 2.0;
    for (const j of cols) {
      const v = scores[i * p + j];
      if (v >= 0 && v <= 1 && v < best) best = v;
    }
    W[i] = best <= 1.0 ? best : -1.0;
  }
  return W;
}

// Bilinear interpolation of nodal envelope W on unit grid [0..nx-1] x [0..ny-1] x [0..nz-1].
export function interpEnvelopeGridF64(W, nx, ny, qx, qy, layer) {
  if (qx < 0 || qy < 0 || qx > nx - 1 || qy > ny - 1) return -1.0;
  const bx = Math.floor(qx), by = Math.floor(qy);
  const fx = qx - bx, fy = qy - by;
  let v = 0.0;
  for (let k = 0; k < 4; k++) {
    const ox = k & 1, oy = k >> 1;
    const wx = ox ? fx : 1 - fx;
    const wy = oy ? fy : 1 - fy;
    const w = wx * wy;
    if (w > 0) {
      const cx = Math.min(bx + ox, nx - 1);
      const cy = Math.min(by + oy, ny - 1);
      const z = W[(layer * ny + cy) * nx + cx];
      if (z < 0) return -1.0;
      v += w * z;
    }
  }
  return Math.max(0, Math.min(1, v));
}

// One-step harmonic Bellman operator (T_pi W)(x) on the unit grid.
export function bellmanBackupGridF64(W, nx, ny, node, ux, uy, g, origin = false) {
  const x = node % nx;
  const y = Math.floor(node / nx) % ny;
  const layer = Math.floor(node / (nx * ny));
  const terminal = origin ? node === 0 : x === 0;
  if (terminal) return 0.0;
  const nextLayer = Math.max(layer, 1) - 1;
  const w = interpEnvelopeGridF64(W, nx, ny, x + ux, y + uy, nextLayer);
  if (w < 0) return -1.0;
  return harmonicUpdateF64(w, g);
}

// Exact f64 Policy Switching (piG) vs legacy argmin (piS) on unit grid + Bellman inequality verification.
export function compareGridOperatorsF64(scores, actions, { nx, ny, nz = 1, p, g = 1, origin = false, subset = null }) {
  const n = nx * ny * nz;
  const cols = subset ?? Array.from({ length: p }, (_, j) => j);
  const W = buildEnvelopeF64(scores, n, p, cols);
  const ownersG = new Int32Array(n).fill(-1);
  const ownersS = new Int32Array(n).fill(-1);
  const actionsG = new Float64Array(2 * n);
  const actionsS = new Float64Array(2 * n);
  const TpiG_W = new Float64Array(n).fill(-1);
  const TpiS_W = new Float64Array(n).fill(-1);

  for (let i = 0; i < n; i++) {
    // Legacy piS: argmin of current-state value
    let bestV = 2.0, winS = -1;
    for (const j of cols) {
      const v = scores[i * p + j];
      if (v >= 0 && v <= 1 && v < bestV) { bestV = v; winS = j; }
    }
    ownersS[i] = winS;
    if (winS >= 0) {
      const ux = actions[2 * (i * p + winS)];
      const uy = actions[2 * (i * p + winS) + 1];
      actionsS[2 * i] = ux; actionsS[2 * i + 1] = uy;
      TpiS_W[i] = bellmanBackupGridF64(W, nx, ny, i, ux, uy, g, origin);
    }

    // Correct piG: greedy harmonic Bellman improvement using nodal envelope W
    const x = i % nx;
    const terminal = origin ? i === 0 : x === 0;
    if (terminal) {
      ownersG[i] = winS;
      if (winS >= 0) {
        actionsG[2 * i] = actionsS[2 * i];
        actionsG[2 * i + 1] = actionsS[2 * i + 1];
        TpiG_W[i] = 0.0;
      }
      continue;
    }
    let bestQ = 2.0, winG = -1;
    for (const j of cols) {
      const ux = actions[2 * (i * p + j)];
      const uy = actions[2 * (i * p + j) + 1];
      const q = bellmanBackupGridF64(W, nx, ny, i, ux, uy, g, origin);
      if (q >= 0 && q <= 1 && q < bestQ) { bestQ = q; winG = j; }
    }
    ownersG[i] = winG;
    if (winG >= 0) {
      actionsG[2 * i] = actions[2 * (i * p + winG)];
      actionsG[2 * i + 1] = actions[2 * (i * p + winG) + 1];
      TpiG_W[i] = bestQ;
    }
  }

  // Verify T_piG W <= T_piS W <= W on every reachable node
  let maxViolationGvsS = 0, maxViolationSvsW = 0, strictImprovements = 0;
  for (let i = 0; i < n; i++) {
    if (W[i] < 0) continue;
    if (TpiG_W[i] >= 0 && TpiS_W[i] >= 0) {
      maxViolationGvsS = Math.max(maxViolationGvsS, TpiG_W[i] - TpiS_W[i]);
      if (TpiG_W[i] < TpiS_W[i] - 1e-12) strictImprovements++;
    }
    if (TpiS_W[i] >= 0) {
      maxViolationSvsW = Math.max(maxViolationSvsW, TpiS_W[i] - W[i]);
    }
  }

  return {
    W, ownersG, ownersS, actionsG, actionsS, TpiG_W, TpiS_W,
    maxViolationGvsS, maxViolationSvsW, strictImprovements,
  };
}

// Demonstrates that interpolating the nodal minimum I(min(V_A, V_B)) differs from min(I V_A, I V_B).
export function interpMinVsMinInterpCheckF64() {
  // 2x2 unit grid: V_A = [0, 1, 0, 1], V_B = [1, 0, 1, 0]
  const Va = new Float64Array([0, 1, 0, 1]);
  const Vb = new Float64Array([1, 0, 1, 0]);
  const W = new Float64Array([0, 0, 0, 0]); // pointwise min at nodes
  const interpOfMin = interpEnvelopeGridF64(W, 2, 2, 0.5, 0.5, 0); // 0.0
  const interpA = interpEnvelopeGridF64(Va, 2, 2, 0.5, 0.5, 0);    // 0.5
  const interpB = interpEnvelopeGridF64(Vb, 2, 2, 0.5, 0.5, 0);    // 0.5
  const minOfInterps = Math.min(interpA, interpB);                  // 0.5
  return {
    interpOfMin,
    minOfInterps,
    distinct: Math.abs(interpOfMin - minOfInterps) > 0.25,
  };
}
