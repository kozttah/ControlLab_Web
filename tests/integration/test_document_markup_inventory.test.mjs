import assert from "node:assert/strict";
import test from "node:test";
import { collectDomSinks } from "../../scripts/check_web_dom_sinks.mjs";

const collect = (input) => collectDomSinks("web/sample.ts", input).map((entry) => entry.kind);

test("DOM inventory includes methods read from document bindings only", () => {
  assert.deepEqual(collect(`
    const {write: render, ["write" + "ln"]: renderLine} = (window.document);
    const {doc: {write: printDoc} = document} = options;
    const {write: printText} = textStream;
    const {write} = options.logger;
  `), ["reference:write", "reference:writeln", "reference:write"]);
});
