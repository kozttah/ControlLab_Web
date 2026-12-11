/** Filled isolines of a continuous, piecewise-linear field on triangles. */
export type ValueVertex = readonly [x: number, y: number, value: number];
export type ValueTriangle = readonly [ValueVertex, ValueVertex, ValueVertex];
type Project = (value: number) => number;

export const harmonicLevels = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9] as const;
export const harmonicPalette = [
  "#f7fbff", "#e4eff9", "#cee3f3", "#b1d3e9", "#8ec1df",
  "#65a9d2", "#408ec3", "#246eb0", "#144d8b", "#082e61",
] as const;

export function* cartesianValueTriangles(
  xs: readonly number[], ys: readonly number[], vs: readonly (readonly number[])[],
): Generator<ValueTriangle> {
  for (let j = 1; j < ys.length; j++) {
    for (let i = 1; i < xs.length; i++) {
      const ll: ValueVertex = [xs[i - 1], ys[j - 1], vs[j - 1][i - 1]];
      const lr: ValueVertex = [xs[i], ys[j - 1], vs[j - 1][i]];
      const ur: ValueVertex = [xs[i], ys[j], vs[j][i]];
      const ul: ValueVertex = [xs[i - 1], ys[j], vs[j][i - 1]];
      // Freudenthal diagonal exactly as in CartesianMesh.stencils (LL to UR).
      yield [ll, lr, ur];
      yield [ll, ur, ul];
    }
  }
}

export function* indexedValueTriangles(
  nodes: readonly number[][], triangles: readonly number[][], values: readonly number[],
): Generator<ValueTriangle> {
  for (const [a, b, c] of triangles) {
    yield [[nodes[a][0], nodes[a][1], values[a]], [nodes[b][0], nodes[b][1], values[b]],
      [nodes[c][0], nodes[c][1], values[c]]];
  }
}

function crossing(a: ValueVertex, b: ValueVertex, level: number): ValueVertex {
  // Use the same orientation from both triangles so shared edges match.
  const [lo, hi] = a[2] < b[2] ? [a, b] : [b, a];
  if (level === lo[2]) return lo;
  if (level === hi[2]) return hi;
  const t = (level - lo[2]) / (hi[2] - lo[2]);
  return [lo[0] + t * (hi[0] - lo[0]), lo[1] + t * (hi[1] - lo[1]), level];
}

function clip(poly: readonly ValueVertex[], level: number, keepAbove: boolean): ValueVertex[] {
  const output: ValueVertex[] = [];
  if (!poly.length) return output;
  const inside = (p: ValueVertex) => keepAbove ? p[2] >= level : p[2] < level;
  let a = poly[poly.length - 1];
  for (const b of poly) {
    if (inside(a) !== inside(b)) output.push(crossing(a, b, level));
    if (inside(b)) output.push(b);
    a = b;
  }
  return output;
}

export function triangleIsoline(triangle: ValueTriangle, level: number): readonly ValueVertex[] {
  const corners: ValueVertex[] = [];
  for (let i = 0; i < 3; i++) {
    const a = triangle[i], b = triangle[(i + 1) % 3];
    if ((a[2] < level) !== (b[2] < level)) corners.push(crossing(a, b, level));
  }
  return corners.length === 2 && (corners[0][0] !== corners[1][0] || corners[0][1] !== corners[1][1])
    ? corners : [];
}

function band(value: number): number {
  let i = 0;
  while (i < harmonicLevels.length && value >= harmonicLevels[i]) i++;
  return i;
}

export function contourPaths(triangles: Iterable<ValueTriangle>, x: Project, y: Project) {
  const fills = harmonicPalette.map((): string[] => []);
  const isolines = harmonicLevels.map((): string[] => []);
  const drawnSegments = harmonicLevels.map(() => new Set<string>());
  const point = ([a, b]: ValueVertex) => `${x(a).toFixed(3)},${y(b).toFixed(3)}`;
  for (const tri of triangles) {
    const first = band(Math.min(tri[0][2], tri[1][2], tri[2][2]));
    const last = band(Math.max(tri[0][2], tri[1][2], tri[2][2]));
    for (let b = first; b <= last; b++) {
      const lower = b === first ? tri : clip(tri, harmonicLevels[b - 1], true);
      const poly = b === last ? lower : clip(lower, harmonicLevels[b], false);
      if (poly.length >= 3) {
        const points = [...new Set(poly.map(point))];
        if (points.length >= 3) fills[b].push(`M${points.join("L")}Z`);
      }
    }
    for (let k = first; k < last; k++) {
      const segment = triangleIsoline(tri, harmonicLevels[k]).map(point);
      if (segment.length !== 2 || segment[0] === segment[1]) continue;
      const [a, b] = segment.sort();
      const path = `M${a}L${b}`;
      if (!drawnSegments[k].has(path)) {
        drawnSegments[k].add(path);
        isolines[k].push(path);
      }
    }
  }
  return { bands: fills.map(group => group.join("")), isolines: isolines.map(group => group.join("")) };
}
