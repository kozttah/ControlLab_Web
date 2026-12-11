/** Erros tipados e saneamento JSON estrito na fronteira Python/JavaScript. */
import { isArrayBufferDetached } from "./buffer_state.ts";
import { ERROR_CATEGORY_SET } from "./envelope.ts";
import type {
  ErrorCategory,
  TypedError,
} from "./envelope.ts";

export const PACKED_SPARSE_INT32_FIELDS = new Set<string>(["k_idx", "rows", "cols"]);

export const PACKED_SPARSE_FLOAT64_FIELDS = new Set<string>(["vals"]);

export class ControlLabBridgeError extends Error {
  public readonly typedError: TypedError;
  public readonly code: ErrorCategory;

  constructor(
    code: ErrorCategory,
    message: string,
    options?: {
      parameters?: Record<string, unknown>;
      next_step?: string;
      details?: Record<string, unknown>;
      cause?: unknown;
    },
  ) {
    super(`[${code}] ${message}`);
    this.name = "ControlLabBridgeError";
    this.code = code;
    const typed: TypedError = {
      code,
      message,
    };
    if (options?.parameters !== undefined) {
      typed.parameters = sanitizeOptionalRecord(options.parameters, "$.error.parameters");
    }
    if (options?.next_step !== undefined) {
      typed.next_step = options.next_step;
    }
    if (options?.details !== undefined) {
      typed.details = sanitizeOptionalRecord(options.details, "$.error.details");
    }
    this.typedError = typed;
    if (options?.cause !== undefined) {
      (this as { cause?: unknown }).cause = options.cause;
    }
  }
}

export function createTypedError(
  code: ErrorCategory,
  message: string,
  options?: {
    parameters?: Record<string, unknown>;
    next_step?: string;
    details?: Record<string, unknown>;
  },
): TypedError {
  if (!ERROR_CATEGORY_SET.has(code)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `Categoria de erro inválida: ${String(code)}`,
      { parameters: { code } },
    );
  }
  if (typeof message !== "string" || message.trim().length === 0) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      "TypedError.message deve ser uma string não vazia.",
    );
  }
  const out: TypedError = { code, message };
  if (options?.parameters !== undefined) {
    out.parameters = sanitizeOptionalRecord(options.parameters, "$.error.parameters");
  }
  if (options?.next_step !== undefined) {
    if (typeof options.next_step !== "string") {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        "TypedError.next_step deve ser string.",
      );
    }
    out.next_step = options.next_step;
  }
  if (options?.details !== undefined) {
    out.details = sanitizeOptionalRecord(options.details, "$.error.details");
  }
  return out;
}

export function isPlainObject(value: unknown): value is Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    return false;
  }
  const proto = Object.getPrototypeOf(value);
  return proto === Object.prototype || proto === null;
}

export function isPyProxyLike(value: unknown): boolean {
  if ((typeof value !== "object" && typeof value !== "function") || value === null) {
    return false;
  }
  const rec = value as Record<string, unknown>;
  if (rec.__isPyProxy === true) {
    return true;
  }
  if (typeof rec.destroy === "function") {
    const ctorName =
      typeof (value as { constructor?: { name?: unknown } }).constructor?.name === "string"
        ? (value as { constructor: { name: string } }).constructor.name
        : "";
    if (
      "$$" in rec ||
      typeof rec.toJs === "function" ||
      ctorName.includes("PyProxy") ||
      rec[Symbol.toStringTag as unknown as string] === "PyProxy"
    ) {
      return true;
    }
  }
  return false;
}

export function sanitizeOptionalRecord(
  rec: Record<string, unknown>,
  path: string,
): Record<string, unknown> {
  if (!isPlainObject(rec)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `${path} deve ser um objeto JSON plano.`,
    );
  }
  return ensureFiniteJson(rec, path);
}

/**
 * Valida recursivamente que todos os números são finitos (sem NaN/Infinity),
 * sem referências circulares, sem PyProxy e sem tipos não serializáveis em JSON.
 */
export function ensureFiniteJson<T>(
  value: T,
  path = "$",
  seen: WeakSet<object> = new WeakSet<object>(),
  fromPythonProxy = false,
): T {
  if (value === null || typeof value === "boolean" || typeof value === "string") {
    return value;
  }
  if (typeof value === "number") {
    if (!Number.isFinite(value)) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `Valor numérico não finito proibido em ${path}: ${String(value)}`,
        {
          parameters: { path, value: String(value) },
          next_step: "Substitua NaN ou Infinity por números reais finitos antes de enviar RPC.",
        },
      );
    }
    return value;
  }
  if (typeof value === "undefined") {
    // PyProxy.toJs() representa Python None como undefined, inclusive em listas.
    if (fromPythonProxy) return null as T;
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `Valor undefined não serializável em ${path}.`,
      { parameters: { path } },
    );
  }
  if (
    typeof value === "bigint" ||
    typeof value === "symbol" ||
    typeof value === "function"
  ) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `Tipo não serializável em JSON (${typeof value}) em ${path}.`,
      { parameters: { path, type: typeof value } },
    );
  }
  if (isPyProxyLike(value)) {
    throw new ControlLabBridgeError(
      "INTERNAL_ERROR",
      `Objeto PyProxy não pode ser serializado no contrato RPC em ${path}.`,
      { parameters: { path } },
    );
  }
  if (value instanceof ArrayBuffer || ArrayBuffer.isView(value)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `Buffer binário bruto encontrado diretamente em JSON em ${path}; use BufferTensorRef + buffers transferíveis.`,
      { parameters: { path } },
    );
  }
  if (typeof value === "object") {
    const obj = value as object;
    if (seen.has(obj)) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `Referência circular detectada em ${path}.`,
        { parameters: { path } },
      );
    }
    seen.add(obj);
    try {
      if (Array.isArray(value)) {
        const outArr: unknown[] = [];
        for (let i = 0; i < value.length; i += 1) {
          outArr.push(ensureFiniteJson(value[i], `${path}[${i}]`, seen, fromPythonProxy));
        }
        return outArr as unknown as T;
      }
      if (!isPlainObject(value)) {
        throw new ControlLabBridgeError(
          "VALIDATION_ERROR",
          `Objeto não-plano não suportado em JSON em ${path}.`,
          { parameters: { path } },
        );
      }
      const outObj: Record<string, unknown> = {};
      for (const [k, v] of Object.entries(value)) {
        if (v === undefined && !fromPythonProxy) {
          continue;
        }
        if (k === "F_k_packed" && isPlainObject(v)) {
          outObj[k] = ensureFinitePackedSparseCoo(
            v,
            `${path}.${k}`,
            seen,
            fromPythonProxy,
          );
        } else {
          outObj[k] = ensureFiniteJson(v, `${path}.${k}`, seen, fromPythonProxy);
        }
      }
      return outObj as unknown as T;
    } finally {
      seen.delete(obj);
    }
  }
  throw new ControlLabBridgeError(
    "VALIDATION_ERROR",
    `Tipo inválido em ${path}.`,
    { parameters: { path } },
  );
}

export function validatePackedTypedArray(
  fieldName: string,
  value: Int32Array | Float64Array,
  path: string,
): Int32Array | Float64Array {
  if (!(value.buffer instanceof ArrayBuffer)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `Buffer de ${path} deve ser respaldado por ArrayBuffer transferível.`,
      { parameters: { path, field: fieldName } },
    );
  }
  if (isArrayBufferDetached(value.buffer)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `Buffer de ${path} já foi transferido/destacado (detached) e não pode ser reutilizado.`,
      {
        parameters: { path, field: fieldName, detached: true },
        next_step: "Use preserveSenderCopy: true se precisar manter acesso ao buffer após postMessage.",
      },
    );
  }
  if (value instanceof Float64Array) {
    for (let i = 0; i < value.length; i += 1) {
      if (!Number.isFinite(value[i])) {
        throw new ControlLabBridgeError(
          "VALIDATION_ERROR",
          `Valor numérico não finito proibido em ${path}[${i}]: ${String(value[i])}`,
          {
            parameters: { path: `${path}[${i}]`, value: String(value[i]) },
            next_step: "Substitua NaN ou Infinity por números reais finitos antes de enviar RPC.",
          },
        );
      }
    }
  }
  return value;
}

function ensureFinitePackedSparseCoo(
  packed: Record<string, unknown>,
  path: string,
  seen: WeakSet<object>,
  fromPythonProxy: boolean,
): Record<string, unknown> {
  if (seen.has(packed)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `Referência circular detectada em ${path}.`,
      { parameters: { path } },
    );
  }
  seen.add(packed);
  try {
    const outObj: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(packed)) {
      if (v === undefined && !fromPythonProxy) {
        continue;
      }
      if (PACKED_SPARSE_INT32_FIELDS.has(k) && v instanceof Int32Array) {
        outObj[k] = validatePackedTypedArray(k, v, `${path}.${k}`);
      } else if (PACKED_SPARSE_FLOAT64_FIELDS.has(k) && v instanceof Float64Array) {
        outObj[k] = validatePackedTypedArray(k, v, `${path}.${k}`);
      } else {
        outObj[k] = ensureFiniteJson(v, `${path}.${k}`, seen, fromPythonProxy);
      }
    }
    return outObj;
  } finally {
    seen.delete(packed);
  }
}

export function strictJsonStringify(value: unknown): string {
  const sanitized = ensureFiniteJson(value, "$");
  return JSON.stringify(sanitized);
}

export function strictJsonParse(raw: string): unknown {
  if (typeof raw !== "string") {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      "strictJsonParse exige uma string JSON.",
    );
  }
  // Rejeita tokens literais NaN / Infinity mesmo se houver extensão não-padrão
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch (err: unknown) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `JSON inválido: ${err instanceof Error ? err.message : String(err)}`,
      { cause: err },
    );
  }
  return ensureFiniteJson(parsed, "$");
}
