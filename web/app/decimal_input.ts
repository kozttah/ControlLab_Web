/** Portuguese display/input only. Serialization and code editors keep their own grammar. */
const decimal = /^[+-]?(?:\d+(?:[.,]\d*)?|[.,]\d+)(?:[eE][+-]?\d+)?$/;

export function parseDecimalInput(raw: string | number): number {
  if (typeof raw === "number") return Number.isFinite(raw) ? raw : NaN;
  const token = raw.trim();
  if (!decimal.test(token)) return NaN;
  const value = Number(token.replace(",", "."));
  return Number.isFinite(value) ? value : NaN;
}

/** Keep the precision and exponent of the original representation. No thousands separator. */
export function decimalInputText(raw: string | number): string {
  const text = String(raw);
  return decimal.test(text) ? text.replace(".", ",") : text;
}

/** Use spaces or semicolons; legacy comma + space also separates entries. */
export function numericInputTokens(raw: string): string[] {
  return raw.trim().split(/[\s;]+|,(?=\s)/u).filter(Boolean);
}

export function numericInputListText(values: readonly number[]): string {
  return values.map(decimalInputText).join(" ");
}

export function numericInputMatrixText(rows: readonly (readonly number[])[]): string {
  return rows.map(numericInputListText).join("; ");
}
