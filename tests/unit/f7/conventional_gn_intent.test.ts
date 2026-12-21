import assert from "node:assert/strict";
import test from "node:test";
import { MESHLESS_OPERATIONS } from "../../../web/bridge/protocol.ts";
import { wantsExplicitConventionalGnBatches } from "../../../web/worker/conventional_gn_intent.ts";

const { train, prepare, diagnose } = MESHLESS_OPERATIONS;

test("only explicit conventional GPI with GN on asks for its private batch path", () => {
  const check = (problem: Record<string, unknown>, options: Record<string, unknown> = {}, operation: string = train) =>
    wantsExplicitConventionalGnBatches(operation, { engine: "rust_wasm", problem, ...options });
  const want = { use_gauss_newton: true };
  assert.equal(check(want), true, "legacy conventional payload omits method");
  assert.equal(check({ ...want, training_method: "gpi" }), true);
  assert.equal(check({ ...want, target: { kind: "point_lqr" } }), true);
  assert.equal(check({}), false);
  for (const training_method of ["direct_gpi", "harmonic_vi", null]) {
    assert.equal(check({ ...want, training_method }), false);
  }
  for (const use_gauss_newton of [undefined, false, null, 1, "true"]) {
    assert.equal(check({ use_gauss_newton }), false);
  }
  for (const engine of [undefined, "python", "auto"]) {
    assert.equal(check(want, { engine }), false);
  }
  for (const operation of [prepare, diagnose]) {
    assert.equal(check(want, {}, operation), false);
  }
  assert.equal(check(want, { phase: "critic" }), false);
  assert.equal(check(want, { phase: "actor" }), false);
  assert.equal(check(want, { phase: null }), false);
  assert.equal(wantsExplicitConventionalGnBatches(train, { engine: "rust_wasm", problem: [want] }), false);
  assert.equal(check({ ...want, conventional_gn_batches: false }), true,
    "payload fields cannot set or suppress the internal policy");
  assert.equal(check({ use_gauss_newton: false, conventional_gn_batches: true }), false,
    "private marker-looking payload fields are ignored");
});
