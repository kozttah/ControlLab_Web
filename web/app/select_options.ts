/** Workspace IDs, labels and revisions are data, never executable markup. */
export interface SelectChoice {
  readonly value: string;
  readonly label: string;
}

const populatedOptions = new WeakMap<HTMLSelectElement, string>();

export function syncSelectOptions(
  select: HTMLSelectElement,
  choices: readonly SelectChoice[],
  preferred = select.value,
): void {
  const signature = JSON.stringify(choices.map(({ value, label }) => [value, label]));
  const selected = choices.some(({ value }) => value === preferred) ? preferred : (choices[0]?.value ?? "");
  if (populatedOptions.get(select) !== signature) {
    const options = choices.map(({ value, label }) => {
      const node = select.ownerDocument.createElement("option");
      node.value = value;
      node.textContent = label;
      return node;
    });
    select.replaceChildren(...options);
    populatedOptions.set(select, signature);
  }
  if (select.value !== selected) select.value = selected;
}
