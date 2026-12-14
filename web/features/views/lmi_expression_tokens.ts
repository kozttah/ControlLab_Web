/** Scanner compartilhado; cada modo mantém a gramática que já aceitava. */
export interface LmiExpressionToken {
  type: "num" | "id" | "op" | "lparen" | "rparen" | "lbracket" | "rbracket" | "comma" | "semi" | "quote" | "dotT" | "star";
  val: string;
  pos: number;
}

type ExpressionMode = "compile" | "recover" | "membership";

const COMMON_PUNCTUATION = new Map<string, LmiExpressionToken["type"]>([
  ["(", "lparen"], [")", "rparen"], [",", "comma"],
]);
const MATRIX_PUNCTUATION = new Map<string, LmiExpressionToken["type"]>([
  ["[", "lbracket"], ["]", "rbracket"], ["'", "quote"],
]);
const MATRIX_NUMBER = /^\d+(?:\.\d+)?(?:[eE][+-]?\d+)?/;
const SCALAR_NUMBER = /^(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?/;
const IDENTIFIER = /^[A-Za-z_][A-Za-z0-9_]*/;

export function tokenizeLmiExpression(expr: string, mode: ExpressionMode): LmiExpressionToken[] {
  const tokens: LmiExpressionToken[] = [];
  const scalar = mode === "membership";
  const number = scalar ? SCALAR_NUMBER : MATRIX_NUMBER;
  const operators = scalar ? "+-*/^" : "+-*@/";
  let pos = 0;
  while (pos < expr.length) {
    const ch = expr[pos];
    if (" \t\n\r".includes(ch)) {
      pos += 1;
      continue;
    }
    const punctuation = COMMON_PUNCTUATION.get(ch) ??
      (mode === "compile" && ch === ";" ? "semi" : undefined) ??
      (scalar ? undefined : MATRIX_PUNCTUATION.get(ch));
    if (punctuation) {
      tokens.push({ type: punctuation, val: ch, pos });
      pos += 1;
      continue;
    }
    if (mode === "compile" && ch === "*") {
      const previous = tokens.at(-1)?.type;
      const next = expr.slice(pos + 1).trimStart()[0];
      if ((!previous || previous === "comma" || previous === "semi" || previous === "lbracket") &&
          (next === "," || next === ";" || next === "]")) {
        tokens.push({ type: "star", val: ch, pos });
        pos += 1;
        continue;
      }
    }
    if (operators.includes(ch)) {
      tokens.push({ type: "op", val: ch, pos });
      pos += 1;
      continue;
    }
    if (!scalar && expr.startsWith(".T", pos) && !/[A-Za-z0-9_]/.test(expr[pos + 2] ?? "")) {
      tokens.push({ type: "dotT", val: ".T", pos });
      pos += 2;
      continue;
    }
    const rest = expr.slice(pos);
    const num = number.exec(rest)?.[0];
    const id = num === undefined ? IDENTIFIER.exec(rest)?.[0] : undefined;
    const val = num ?? id;
    if (val !== undefined) {
      tokens.push({ type: num === undefined ? "id" : "num", val, pos });
      pos += val.length;
      continue;
    }
    const context = scalar ? "" : ` da expressão '${expr}'`;
    throw new Error(`Caractere inesperado '${ch}' na posição ${pos}${context}.`);
  }
  return tokens;
}
