/**
 * Compilador seguro AST -> WGSL e avaliador independente f64 (WP-EPI-23 / N6 / INT-01).
 *
 * Alinhado estritamente à gramática simbólica de `control_lab/core/optimal_rust_contract.py`
 * (`OPCODE_TO_ID`):
 *  - operadores binários: +, -, *, /, ^
 *  - operadores unários: +, -
 *  - funções permitidas: sin, cos, tan, asin, acos, atan, sinh, cosh, tanh,
 *    exp, log, sqrt, abs, sign, sinc_rad, cos1m_div_u
 *  - constantes: pi, e
 *  - variáveis: estritamente os nomes declarados em `stateNames` e `actionNames`
 *
 * Nunca usa `eval` ou `Function`. Rejeita injeção de código, identificadores
 * desconhecidos, literais não finitos, profundidade excessiva ou excesso de nós.
 */

export const AST_COMPILER_LIMITS = {
  maxExprLength: 2048,
  maxNodesPerExpr: 512,
  maxDepth: 48,
  maxStates: 20,
  maxActions: 8,
};

export const ALLOWED_FUNCTIONS = new Set([
  "sin",
  "cos",
  "tan",
  "asin",
  "acos",
  "atan",
  "sinh",
  "cosh",
  "tanh",
  "exp",
  "log",
  "sqrt",
  "abs",
  "sign",
  "sinc_rad",
  "cos1m_div_u",
]);

const CONSTANTS = {
  pi: Math.PI,
  e: Math.E,
};

const IDENT_RE = /^[A-Za-z_][A-Za-z0-9_]*$/;

function tokenize(source) {
  if (typeof source !== "string") {
    throw new RangeError("Expressão simbólica deve ser string");
  }
  if (source.length === 0 || source.length > AST_COMPILER_LIMITS.maxExprLength) {
    throw new RangeError(`Comprimento da expressão fora de [1, ${AST_COMPILER_LIMITS.maxExprLength}]`);
  }
  const tokens = [];
  let i = 0;
  const n = source.length;
  while (i < n) {
    const ch = source[i];
    if (ch === " " || ch === "\t" || ch === "\n" || ch === "\r") {
      i++;
      continue;
    }
    if ((ch >= "0" && ch <= "9") || (ch === "." && i + 1 < n && source[i + 1] >= "0" && source[i + 1] <= "9")) {
      const start = i;
      let hasDot = ch === ".";
      i++;
      while (i < n) {
        const c = source[i];
        if (c >= "0" && c <= "9") {
          i++;
        } else if (c === "." && !hasDot) {
          hasDot = true;
          i++;
        } else {
          break;
        }
      }
      if (i < n && (source[i] === "e" || source[i] === "E")) {
        let j = i + 1;
        if (j < n && (source[j] === "+" || source[j] === "-")) j++;
        if (j < n && source[j] >= "0" && source[j] <= "9") {
          i = j + 1;
          while (i < n && source[i] >= "0" && source[i] <= "9") i++;
        } else {
          throw new SyntaxError(`Expoente numérico malformado na posição ${i}`);
        }
      }
      const raw = source.slice(start, i);
      const val = Number(raw);
      if (!Number.isFinite(val)) {
        throw new RangeError(`Literal numérico não finito: ${raw}`);
      }
      tokens.push({ type: "number", value: val, raw });
      continue;
    }
    if ((ch >= "A" && ch <= "Z") || (ch >= "a" && ch <= "z") || ch === "_") {
      const start = i;
      i++;
      while (
        i < n &&
        ((source[i] >= "A" && source[i] <= "Z") ||
          (source[i] >= "a" && source[i] <= "z") ||
          (source[i] >= "0" && source[i] <= "9") ||
          source[i] === "_")
      ) {
        i++;
      }
      tokens.push({ type: "ident", value: source.slice(start, i) });
      continue;
    }
    if (ch === "*" && i + 1 < n && source[i + 1] === "*") {
      tokens.push({ type: "op", value: "^" });
      i += 2;
      continue;
    }
    if ("+-*/^(),".includes(ch)) {
      tokens.push({ type: ch === "(" || ch === ")" || ch === "," ? ch : "op", value: ch });
      i++;
      continue;
    }
    throw new SyntaxError(`Caractere não permitido na gramática segura: ${JSON.stringify(ch)}`);
  }
  tokens.push({ type: "eof", value: "" });
  return tokens;
}

/**
 * Analisa uma expressão simbólica em AST validada contra `symbolMap`.
 */
export function parseSafeExpression(source, symbolMap) {
  const tokens = tokenize(source);
  let pos = 0;
  let nodeCount = 0;

  const bump = () => {
    nodeCount++;
    if (nodeCount > AST_COMPILER_LIMITS.maxNodesPerExpr) {
      throw new RangeError(`Expressão excede o limite de ${AST_COMPILER_LIMITS.maxNodesPerExpr} nós AST`);
    }
  };
  const checkDepth = (depth) => {
    if (depth > AST_COMPILER_LIMITS.maxDepth) {
      throw new RangeError(`Profundidade da AST excede ${AST_COMPILER_LIMITS.maxDepth}`);
    }
  };
  const peek = () => tokens[pos];
  const consume = (expectedType) => {
    const t = tokens[pos];
    if (expectedType && t.type !== expectedType) {
      throw new SyntaxError(`Esperado ${expectedType}, encontrado ${t.type} (${t.value})`);
    }
    pos++;
    return t;
  };

  function parseAddSub(depth) {
    checkDepth(depth);
    let left = parseMulDiv(depth + 1);
    while (peek().type === "op" && (peek().value === "+" || peek().value === "-")) {
      const op = consume("op").value;
      const right = parseMulDiv(depth + 1);
      bump();
      left = { kind: "binary", op, left, right };
    }
    return left;
  }

  function parseMulDiv(depth) {
    checkDepth(depth);
    let left = parseUnary(depth + 1);
    while (peek().type === "op" && (peek().value === "*" || peek().value === "/")) {
      const op = consume("op").value;
      const right = parseUnary(depth + 1);
      bump();
      left = { kind: "binary", op, left, right };
    }
    return left;
  }

  function parseUnary(depth) {
    checkDepth(depth);
    if (peek().type === "op" && (peek().value === "+" || peek().value === "-")) {
      const op = consume("op").value;
      const arg = parseUnary(depth + 1);
      bump();
      return { kind: "unary", op, arg };
    }
    return parsePow(depth + 1);
  }

  function parsePow(depth) {
    checkDepth(depth);
    const base = parsePrimary(depth + 1);
    if (peek().type === "op" && peek().value === "^") {
      consume("op");
      const exp = parseUnary(depth + 1); // associativo à direita, suporta a^-2
      bump();
      return { kind: "binary", op: "^", left: base, right: exp };
    }
    return base;
  }

  function parsePrimary(depth) {
    checkDepth(depth);
    const t = peek();
    if (t.type === "number") {
      consume("number");
      bump();
      return { kind: "number", value: t.value };
    }
    if (t.type === "ident") {
      consume("ident");
      if (peek().type === "(") {
        if (!ALLOWED_FUNCTIONS.has(t.value)) {
          throw new SyntaxError(`Função não autorizada na gramática segura: ${t.value}`);
        }
        consume("(");
        const arg = parseAddSub(depth + 1);
        consume(")");
        bump();
        return { kind: "call", fn: t.value, arg };
      }
      if (Object.prototype.hasOwnProperty.call(CONSTANTS, t.value)) {
        bump();
        return { kind: "number", value: CONSTANTS[t.value] };
      }
      const sym = symbolMap.get(t.value);
      if (!sym) {
        throw new SyntaxError(`Símbolo desconhecido ou não declarado: ${t.value}`);
      }
      bump();
      return { kind: "symbol", group: sym.group, index: sym.index, name: t.value };
    }
    if (t.type === "(") {
      consume("(");
      const expr = parseAddSub(depth + 1);
      consume(")");
      return expr;
    }
    throw new SyntaxError(`Token inesperado na expressão: ${t.type} (${t.value})`);
  }

  const root = parseAddSub(0);
  if (peek().type !== "eof") {
    throw new SyntaxError(`Tokens excedentes no fim da expressão: ${peek().value}`);
  }
  return { root, nodeCount };
}

function evalNodeF64(node, x, u) {
  switch (node.kind) {
    case "number":
      return node.value;
    case "symbol":
      return node.group === "x" ? x[node.index] : u[node.index];
    case "unary": {
      const v = evalNodeF64(node.arg, x, u);
      return node.op === "-" ? -v : v;
    }
    case "binary": {
      const a = evalNodeF64(node.left, x, u);
      const b = evalNodeF64(node.right, x, u);
      switch (node.op) {
        case "+": return a + b;
        case "-": return a - b;
        case "*": return a * b;
        case "/": return a / b;
        case "^": return Math.pow(a, b);
        default: throw new SyntaxError(`Operador inválido: ${node.op}`);
      }
    }
    case "call": {
      const v = evalNodeF64(node.arg, x, u);
      switch (node.fn) {
        case "sin": return Math.sin(v);
        case "cos": return Math.cos(v);
        case "tan": return Math.tan(v);
        case "asin": return Math.asin(v);
        case "acos": return Math.acos(v);
        case "atan": return Math.atan(v);
        case "sinh": return Math.sinh(v);
        case "cosh": return Math.cosh(v);
        case "tanh": return Math.tanh(v);
        case "exp": return Math.exp(v);
        case "log": return Math.log(v);
        case "sqrt": return Math.sqrt(v);
        case "abs": return Math.abs(v);
        case "sign": return Math.sign(v);
        case "sinc_rad": {
          if (Math.abs(v) < 1e-4) {
            const v2 = v * v;
            return 1 - v2 / 6 + (v2 * v2) / 120;
          }
          return Math.sin(v) / v;
        }
        case "cos1m_div_u": {
          if (Math.abs(v) < 1e-4) {
            const v2 = v * v;
            return v * (0.5 - v2 / 24 + (v2 * v2) / 720);
          }
          const s = Math.sin(0.5 * v);
          return (2 * s * s) / v;
        }
        default: throw new SyntaxError(`Função inválida: ${node.fn}`);
      }
    }
    default:
      throw new SyntaxError(`Nó AST inválido: ${node.kind}`);
  }
}

function formatWgslFloat(v) {
  const f = Math.fround(v);
  if (!Number.isFinite(f)) throw new RangeError(`Constante não representável em f32: ${v}`);
  let s = String(f);
  if (!s.includes(".") && !s.includes("e") && !s.includes("E")) s += ".0";
  return `${s}f`;
}

function emitNodeWGSL(node) {
  switch (node.kind) {
    case "number":
      return formatWgslFloat(node.value);
    case "symbol":
      return node.group === "x" ? `(*x)[${node.index}u]` : `(*u)[${node.index}u]`;
    case "unary": {
      const a = emitNodeWGSL(node.arg);
      return node.op === "-" ? `(-(${a}))` : `(${a})`;
    }
    case "binary": {
      const l = emitNodeWGSL(node.left);
      const r = emitNodeWGSL(node.right);
      if (node.op === "^") {
        // Potência inteira pequena em [-6, 6] evita indefinição de pow(negativo, n) em WGSL.
        // Nota: expoentes não inteiros ou |n| > 6 com base negativa seguem semântica WGSL (pow indefinido).
        const litExp =
          node.right.kind === "number"
            ? node.right.value
            : node.right.kind === "unary" && node.right.op === "-" && node.right.arg.kind === "number"
              ? -node.right.arg.value
              : null;
        if (litExp !== null && Number.isInteger(litExp) && Math.abs(litExp) <= 6) {
          if (litExp === 0) return "1.0f";
          const absP = Math.abs(litExp);
          const posExpr = absP === 1 ? `(${l})` : `cl_ipow_${absP}(${l})`;
          return litExp > 0 ? posExpr : `(1.0f / ${posExpr})`;
        }
        return `pow(${l}, ${r})`;
      }
      return `((${l}) ${node.op} (${r}))`;
    }
    case "call": {
      const a = emitNodeWGSL(node.arg);
      if (node.fn === "sinc_rad") return `cl_sinc_rad(${a})`;
      if (node.fn === "cos1m_div_u") return `cl_cos1m_div_u(${a})`;
      return `${node.fn}(${a})`;
    }
    default:
      throw new SyntaxError(`Nó AST não suportado para WGSL: ${node.kind}`);
  }
}

const WGSL_HELPERS = `
fn cl_ipow_2(v: f32) -> f32 { return v * v; }
fn cl_ipow_3(v: f32) -> f32 { return v * v * v; }
fn cl_ipow_4(v: f32) -> f32 { let v2 = v * v; return v2 * v2; }
fn cl_ipow_5(v: f32) -> f32 { let v2 = v * v; return v2 * v2 * v; }
fn cl_ipow_6(v: f32) -> f32 { let v2 = v * v; return v2 * v2 * v2; }
fn cl_sinc_rad(v: f32) -> f32 {
  if (abs(v) < 5e-2f) {
    let v2 = v * v;
    return 1.0f - v2 / 6.0f + (v2 * v2) / 120.0f;
  }
  return sin(v) / v;
}
fn cl_cos1m_div_u(v: f32) -> f32 {
  if (abs(v) < 5e-2f) {
    let v2 = v * v;
    return v * (0.5f - v2 / 24.0f + (v2 * v2) / 720.0f);
  }
  let s = sin(0.5f * v);
  return (2.0f * s * s) / v;
}
`;

/**
 * Compila um problema simbólico da bancada (`states`, `actions`, `dynamics`, `cost`)
 * em código WGSL seguro + avaliador independente `f64` derivado da mesma AST.
 */
export function compileUserSystemToWGSL({
  stateNames,
  actionNames,
  dynamics,
  costExpr = "1.0",
}) {
  if (!Array.isArray(stateNames) || stateNames.length < 1 || stateNames.length > AST_COMPILER_LIMITS.maxStates) {
    throw new RangeError(`Número de estados fora de [1, ${AST_COMPILER_LIMITS.maxStates}]`);
  }
  if (!Array.isArray(actionNames) || actionNames.length < 1 || actionNames.length > AST_COMPILER_LIMITS.maxActions) {
    throw new RangeError(`Número de ações fora de [1, ${AST_COMPILER_LIMITS.maxActions}]`);
  }
  if (!Array.isArray(dynamics) || dynamics.length !== stateNames.length) {
    throw new RangeError("Número de equações de dinâmica deve coincidir com o número de estados");
  }

  const symbolMap = new Map();
  for (let i = 0; i < stateNames.length; i++) {
    const name = stateNames[i];
    if (typeof name !== "string" || !IDENT_RE.test(name) || ALLOWED_FUNCTIONS.has(name) || name in CONSTANTS) {
      throw new RangeError(`Nome de estado inválido ou reservado: ${name}`);
    }
    if (symbolMap.has(name)) throw new RangeError(`Símbolo duplicado: ${name}`);
    symbolMap.set(name, { group: "x", index: i });
  }
  for (let i = 0; i < actionNames.length; i++) {
    const name = actionNames[i];
    if (typeof name !== "string" || !IDENT_RE.test(name) || ALLOWED_FUNCTIONS.has(name) || name in CONSTANTS) {
      throw new RangeError(`Nome de ação inválido ou reservado: ${name}`);
    }
    if (symbolMap.has(name)) throw new RangeError(`Símbolo duplicado: ${name}`);
    symbolMap.set(name, { group: "u", index: i });
  }

  const dynAsts = dynamics.map((expr) => parseSafeExpression(expr, symbolMap));
  const costAst = parseSafeExpression(costExpr, symbolMap);

  const d = stateNames.length;
  const m = actionNames.length;
  const rhsLines = dynAsts.map((ast, i) => `  out[${i}u] = ${emitNodeWGSL(ast.root)};`).join("\n");
  const costWgslExpr = emitNodeWGSL(costAst.root);

  const wgslModule = [
    WGSL_HELPERS.trim(),
    `fn user_rhs(x: ptr<function, array<f32, ${d}>>, u: ptr<function, array<f32, ${m}>>) -> array<f32, ${d}> {`,
    `  var out: array<f32, ${d}>;`,
    rhsLines,
    `  return out;`,
    `}`,
    `fn user_cost_rate(x: ptr<function, array<f32, ${d}>>, u: ptr<function, array<f32, ${m}>>) -> f32 {`,
    `  return ${costWgslExpr};`,
    `}`,
  ].join("\n");

  const evalRhsF64 = (x, u) => {
    const out = new Float64Array(d);
    for (let i = 0; i < d; i++) out[i] = evalNodeF64(dynAsts[i].root, x, u);
    return out;
  };
  const evalCostRateF64 = (x, u) => evalNodeF64(costAst.root, x, u);

  return {
    d,
    m,
    stateNames: stateNames.slice(),
    actionNames: actionNames.slice(),
    totalAstNodes: dynAsts.reduce((s, a) => s + a.nodeCount, 0) + costAst.nodeCount,
    wgslModule,
    evalRhsF64,
    evalCostRateF64,
  };
}
