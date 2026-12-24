/**
 * Referência escalar determinística para validação do seletor em malha fechada
 * com memória (N0 / WP-EPI-17).
 *
 * Portado integralmente (somente leitura) de:
 *   kozttah/pesquisa @ 71a1c6142db488a1c22bd2027850a25baea196f0
 *   Agentic Developments/ControleOtimo_EPI_MEPI/neon_epi_mono/oraculo_mono.mjs
 *
 * O arquivo é escolhido para expor uma falha de chaveamento sem memória.
 * Não há treino. J é físico, positivo até a chegada; +Infinity codifica falha.
 */
export const actors = [
  [1, 0.25, 0.5, 0.25],   // C
  [0.25, 1, 0.25, 0.75],  // A
  [0.75, 1, 1, 1],        // B
];

export const names = ["C", "A", "B"];

export function harmonic(j) {
  if (j === Infinity) return 1;
  if (!Number.isFinite(j) || j < 0) throw new RangeError("custo inválido");
  return j / (1 + j);
}

export function bellman(g, w) {
  if (!Number.isFinite(g) || g < 0 || !(w >= 0 && w <= 1)) {
    throw new RangeError("entrada inválida");
  }
  const a = g * (1 - w);
  return (w + a) / (1 + a);
}

export function paired(parent, child) {
  if (!parent.length || parent.length !== child.length) {
    throw new RangeError("pares inválidos");
  }
  let losses = 0;
  let gains = 0;
  let lostArrivals = 0;
  for (let i = 0; i < parent.length; ++i) {
    const delta = harmonic(child[i]) - harmonic(parent[i]);
    losses += Math.max(0, delta);
    gains += Math.max(0, -delta);
    if (parent[i] !== Infinity && child[i] === Infinity) lostArrivals++;
  }
  return { L: losses / parent.length, G: gains / parent.length, lostArrivals };
}

// Filtro matemático do piloto. Na bancada, aplicar também as guardas físicas.
export function promotes({ L, G }, eta = 0.01) {
  return L <= eta * G + 1e-14 && G - L > 1e-12;
}

export function common({ L, G }, t, M, draw, eta = 0.1, T0 = 0.005) {
  if (
    ![t, M].every(Number.isInteger) ||
    t < 0 ||
    t >= M ||
    !(draw > 0 && draw < 1) ||
    !Number.isFinite(T0) ||
    T0 < 0
  ) {
    throw new RangeError("sorteio ou cronograma");
  }
  const T = T0 * 0.01 ** (t / Math.max(1, M - 1));
  const D = Math.max(0, L - eta * G - 1e-14);
  return { T, D, accept: D === 0 || D <= -T * Math.log(draw) };
}

function check(x) {
  if (!Number.isFinite(x) || x < 0 || x > 8) throw new RangeError("estado inválido");
}

function region(x) {
  return Math.min(7, Math.floor(x));
}

function step(i, x) {
  const u = Math.min(x, actors[i][Math.min(3, Math.floor(x / 2))]);
  return { u, g: 1 + 6 * u * u, next: x - u };
}

export function value(i, x, left = 32) {
  check(x);
  let j = 0;
  while (x > 0 && left-- > 0) {
    const { next, g } = step(i, x);
    j += g;
    x = next;
  }
  return x === 0 ? j : Infinity;
}

const mean = (a) => a.reduce((s, x) => s + x, 0) / a.length;
const ids = actors.map((_, i) => i);

export function classify() {
  const X = Array.from({ length: 48 }, (_, i) => (i + 0.5) / 6);
  const H = ids.map((i) => X.map((x) => harmonic(value(i, x))));
  const global = H.map(mean);
  const order = ids.slice().sort((a, b) => global[a] - global[b] || a - b);
  const regional = Array.from({ length: 8 }, (_, r) =>
    H.map((row) => mean(row.filter((_, k) => region(X[k]) === r)))
  );
  function rank(row, pool) {
    return pool.reduce((a, b) => (row[b] < row[a] ? b : a));
  }
  return {
    global,
    regional,
    champ: order[0],
    local: regional.map((row) => rank(row, order.slice(1))),
    withChamp: regional.map((row) => rank(row, order)),
  };
}

export const archive = classify();
export const modes = ["champ", "origin", "region", "duel", "memory", "fixed", "switch"];

export function decide(options, active, cost) {
  const sorted = [...new Set(options)].sort((a, b) => a - b);
  const costs = sorted.map(cost);
  if (costs.some((v) => !(v >= 0))) throw new RangeError("valor inválido");
  const low = Math.min(...costs);
  if (!Number.isFinite(low)) return null;
  const best = sorted.filter((_, k) => costs[k] <= low + 1e-13);
  return best.includes(active) ? active : best[0];
}

export function simulate(x, mode = "memory") {
  check(x);
  if (!modes.includes(mode)) throw new RangeError("modo inválido");
  const { champ, local, withChamp } = archive;
  const trace = [];
  let active = champ;
  let J = 0;
  let queries = 0;
  for (let left = 32; x > 0 && left > 0; --left) {
    const r = region(x);
    let chosen = active;
    if (mode === "region" || (mode === "origin" && !trace.length)) chosen = withChamp[r];
    if (
      mode === "duel" ||
      mode === "memory" ||
      mode === "switch" ||
      (mode === "fixed" && !trace.length)
    ) {
      const pool =
        mode === "duel"
          ? [champ, local[r]]
          : mode === "memory"
            ? [champ, local[r], active]
            : ids;
      // No duelo descartável a prioridade de empate volta à campeã.
      chosen = decide(pool, mode === "duel" ? champ : active, (i) => {
        queries++;
        return value(i, x, left);
      });
      if (chosen === null) throw new Error("nenhuma continuação viável");
    }
    const { u, g, next } = step(chosen, x);
    trace.push({ x, id: names[chosen], u, g, next });
    J += g;
    active = chosen;
    x = next;
  }
  if (x > 0) throw new Error("timeout");
  return { J, H: harmonic(J), queries, trace };
}
