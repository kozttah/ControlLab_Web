import assert from "node:assert/strict";
import { test } from "node:test";
import { setElHidden, toggleElCssClass } from "../../../web/app/dom_state.ts";
import { makeFloat64Tensor } from "../../../web/features/tensor_payload.ts";
import * as states from "../../../web/features/views/statespace_input.ts";
import * as phase15 from "../../../web/features/views/statespace_phase15_helpers.ts";

test("shared DOM state preserves boolean hidden attribute and unrelated class tokens", () => {
  const attrs = new Map([["class", "tool-section  warning"]]);
  const fixture = {
    getAttribute: (key: string) => attrs.get(key) ?? null,
    setAttribute: (key: string, val: string) => attrs.set(key, val),
    removeAttribute: (key: string) => attrs.delete(key),
  };
  const element = fixture as unknown as Element;
  setElHidden(null, true);
  setElHidden(element, true);
  assert.equal(attrs.get("hidden"), "true");
  setElHidden(element, false);
  assert.equal(attrs.has("hidden"), false);
  toggleElCssClass(element, "warning", true);
  assert.equal(attrs.get("class"), "tool-section  warning");
  toggleElCssClass(element, "ready", true);
  assert.equal(attrs.get("class"), "tool-section warning ready");
  toggleElCssClass(element, "warning", false);
  assert.equal(attrs.get("class"), "tool-section ready");
});

test("shared tensor constructor preserves dtype, layout, references, and old exports", () => {
  const shape = [1, 2], data = [0.125, -0.25];
  const t = makeFloat64Tensor(shape, data);
  assert.deepEqual(t, { shape, data, dtype: "float64", order: "C" });
  assert.equal(t.shape, shape);
  assert.equal(t.data, data);
  assert.equal(states.makeFloat64Tensor, makeFloat64Tensor);
  assert.equal(phase15.makeFloat64TensorHelper, makeFloat64Tensor);
});
