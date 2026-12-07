import assert from "node:assert/strict";
import test from "node:test";
import { collectDomSinks, compareDomBaseline } from "../../../scripts/check_web_dom_sinks.mjs";

const filename = "web/app/sample.ts";
const kinds = (source) => collectDomSinks(filename, source).map((finding) => finding.kind);

test("DOM sink inventory does not flag comments, strings, reads, or textContent", () => {
  assert.deepEqual(kinds(`
    // el.innerHTML = value;
    const description = "el.outerHTML";
    const contents = (el as Element).innerHTML;
    el.textContent = contents;
    el.setAttribute("role", "status");
  `), []);
});

test("DOM sink inventory sees static bracket keys, indirect markup APIs and related writes", () => {
  assert.deepEqual(kinds([
    'el.innerHTML = text;',
    'el["outer" + "HTML"] += text;',
    'el[`inner${"HTML"}`] ||= text;',
    'el["inner\\u0048TML"] = text;',
    '[el.innerHTML] = values;',
    '({ markup: el.innerHTML } = options);',
    'el["insertAdjacentHTML"]?.("beforeend", text);',
    'const {createContextualFragment: create} = range;',
    'document["write"](text);',
    'frame.setAttributeNS(null, "SrCdoC", text);',
    'Reflect.set(frame, "srcdoc", text);',
    'Object.defineProperty(el, "innerHTML", descriptor);',
    'Object.assign(el, { ["innerHTML"]: text });',
  ].join("\n")), [
    "write:innerHTML", "write:outerHTML", "write:innerHTML", "write:innerHTML",
    "write:innerHTML", "write:innerHTML", "reference:insertAdjacentHTML",
    "reference:createContextualFragment", "reference:write", "attribute:srcdoc",
    "set:srcdoc", "defineProperty:innerHTML", "literal:innerHTML",
  ]);
});

test("DOM baseline uses expression, file, scope and multiplicity, not source line", () => {
  const collect = (source, file = filename) => collectDomSinks(file, source);
  const baseline = collect('function render() { el.innerHTML = makeMarkup(text); }');
  const formatted = collect('\n/* unrelated */\nfunction render() {\n  el.innerHTML /* move */ = makeMarkup( text );\n}');
  assert.deepEqual(compareDomBaseline(formatted, baseline), { added: [], removed: [] });

  for (const next of [
    collect('function render() { el.innerHTML = makeMarkup(other); }'),
    collect('function render() { other.innerHTML = makeMarkup(text); }'),
    collect('function updated() { el.innerHTML = makeMarkup(text); }'),
    collect('function render() { el.innerHTML = makeMarkup(text); }', "web/app/other.ts"),
  ]) assert.deepEqual(compareDomBaseline(next, baseline), { added: next, removed: baseline });

  const duplicate = collect('function render() { el.innerHTML = makeMarkup(text); el.innerHTML = makeMarkup(text); }');
  assert.deepEqual(compareDomBaseline(duplicate, baseline), { added: duplicate.slice(1), removed: [] });
  assert.deepEqual(compareDomBaseline([], baseline), { added: [], removed: baseline });
  const insertion = collect('function render() { el.insertAdjacentHTML("afterbegin", makeMarkup(text)); }');
  const altered = collect('function render() { el.insertAdjacentHTML("afterbegin", makeMarkup(other)); }');
  assert.deepEqual(compareDomBaseline(altered, insertion), { added: altered, removed: insertion });
});
