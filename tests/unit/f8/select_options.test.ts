import assert from "node:assert/strict";
import { test } from "node:test";
import { syncSelectOptions } from "../../../web/app/select_options.ts";

function selectFixture() {
  const createElement = (tagName: string) => ({ tagName, value: "", textContent: "" });
  type Option = ReturnType<typeof createElement>;
  const element = {
    value: "",
    children: [] as Option[],
    focused: true,
    ownerDocument: { createElement },
    replaceChildren(...children: Option[]) {
      this.children = children;
      this.value = children[0]?.value ?? "";
    },
  };
  return { element, select: element as unknown as HTMLSelectElement };
}

test("Workspace option text and values remain literal while preserving order and selection", () => {
  const { element, select } = selectFixture();
  const note = 'modelo de <exemplo> com aspas " e &';
  const key = 'modelo & "versão"#2';
  const options = [
    { value: "", label: "Selecione" },
    { value: key, label: note },
    { value: "outro#1", label: "Outro" },
  ];
  syncSelectOptions(select, options, key);
  assert.deepEqual(element.children.map(({ value, textContent }) => [value, textContent]), [
    ["", "Selecione"], [key, note], ["outro#1", "Outro"],
  ]);
  assert.ok(element.children.every(({ tagName }) => tagName === "option"));
  assert.equal(element.value, key);
  assert.equal(element.focused, true);

  const before = element.children;
  element.value = "outro#1"; // native select changed via user interaction
  syncSelectOptions(select, options);
  assert.equal(element.children, before);
  assert.equal(element.value, "outro#1");

  syncSelectOptions(select, [{ ...options[0]! }, { ...options[1]!, label: "Nova descrição" }]);
  assert.notEqual(element.children, before);
  assert.equal(element.value, "");
  assert.equal(element.focused, true);
});

test("a preferred revision is selected without rebuilding unchanged options", () => {
  const { element, select } = selectFixture();
  const options = [
    { value: "sistema#1", label: "Sistema — revisão 1" },
    { value: "sistema#2", label: "Sistema — revisão 2" },
  ];
  syncSelectOptions(select, options);
  const before = element.children;
  assert.equal(element.value, "sistema#1");
  syncSelectOptions(select, options, "sistema#2");
  assert.equal(element.value, "sistema#2");
  assert.equal(element.children, before);
  syncSelectOptions(select, []);
  assert.equal(element.value, "");
  assert.deepEqual(element.children, []);
});
