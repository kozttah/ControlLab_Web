export function element<K extends keyof HTMLElementTagNameMap>(doc: Document, tag: K, value?: string, cls?: string): HTMLElementTagNameMap[K] {
  const node = doc.createElement(tag);
  if (value !== undefined) node.textContent = value;
  if (cls) node.className = cls;
  return node;
}

export const show = (value: number | null | undefined): string => value == null ? "—" :
  (Math.abs(value) > 0 && Math.abs(value) < 0.0001 ? value.toExponential(2).replace(".", ",") :
    new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 6 }).format(value));
