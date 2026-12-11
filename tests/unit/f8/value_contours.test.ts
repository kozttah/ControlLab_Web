import test from "node:test";
import assert from "node:assert/strict";
import { cartesianValueTriangles, contourPaths, harmonicLevels, indexedValueTriangles,
  triangleIsoline } from "../../../web/charts/value_contours.ts";
import type { ValueTriangle } from "../../../web/charts/value_contours.ts";

const identity = (v: number) => v;

function area(path: string) {
  return path.split("Z").filter(Boolean).map(poly => {
    const vertices = poly.substring(1).split("L").map(p => p.split(",").map(Number));
    return Math.abs(vertices.reduce((sum, [x,y], i) => {
      const [a,b] = vertices[(i + 1) % vertices.length];
      return sum + x*b-y*a;
    }, 0))/2;
  }).reduce((sum, value) => sum + value, 0);
}

test("affine field yields vertical connected levels and partitions area without grid rectangles", () => {
  const output = contourPaths(cartesianValueTriangles([0,1],[0,1],[[0,1],[0,1]]), identity, identity);
  assert.equal(output.isolines[4],
    "M0.500,0.000L0.500,0.500M0.500,0.500L0.500,1.000");
  for (const region of output.bands) assert.ok(Math.abs(area(region) - 0.1) < 1e-12);
});

test("Freudenthal diagonal, not bilinear interpolation, separates the low saddle corners", () => {
  const tri = [...cartesianValueTriangles([0,2],[0,2],[[0.8,0.2],[0.2,0.8]])];
  assert.deepEqual(triangleIsoline(tri[0], 0.5).map(v => v.map(n => Number(n.toFixed(10)))),
    [[1,0,0.5],[2,1,0.5]]);
  const out = contourPaths(tri, identity, identity);
  assert.equal(out.isolines[4],
    "M1.000,0.000L2.000,1.000M0.000,1.000L1.000,2.000");
  assert.ok(Math.abs(out.bands.reduce((sum,p) => sum+area(p), 0) - 4) < 1e-12);
});

test("irregular adaptive mesh intersects the true nodal slopes on both sides of its edge", () => {
  const triangles = indexedValueTriangles([[0,0],[3,0],[0,2],[3,4]], [[0,1,2],[2,1,3]], [0,1,0,1]);
  const out = contourPaths(triangles, identity, identity);
  assert.equal(out.isolines[4],
    "M1.500,0.000L1.500,1.000M1.500,1.000L1.500,3.000");
});

test("flat threshold is one band; repeated level edge is reported just once", () => {
  const flat: ValueTriangle = [[0,0,0.5],[1,0,0.5],[0,1,0.5]];
  const out = contourPaths([flat], identity, identity);
  assert.equal(out.isolines.filter(Boolean).length,0);
  assert.equal(out.bands.filter(Boolean).length,1);
  assert.equal(area(out.bands[5]),0.5);
  const tied: ValueTriangle[] = [[[0,0,0.5],[1,0,0.5],[0,1,0.1]],[[1,0,0.5],[0,0,0.5],[0,-1,0.1]]];
  assert.equal(contourPaths(tied,identity,identity).isolines[harmonicLevels.indexOf(0.5)],
    "M0.000,0.000L1.000,0.000");
  assert.deepEqual(triangleIsoline([[0,0,0.5],[1,0,0],[0,1,0]], 0.5), []);
});
