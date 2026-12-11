/** Validação do envelope no fio e construção das respostas de falha. */
import {
  ERROR_CATEGORY_SET,
  OPERATION_NAME_RE,
  RESULT_STATUS_SET,
  RPC_API_VERSION,
} from "./envelope.ts";
import type {
  ErrorCategory,
  Provenance,
  ResultStatus,
  RpcRequest,
  RpcResponse,
  TypedError,
  WarningEntry,
  WarningItem,
} from "./envelope.ts";
import {
  ControlLabBridgeError,
  createTypedError,
  ensureFiniteJson,
  isPlainObject,
  sanitizeOptionalRecord,
} from "./json.ts";
import {
  assertNonEmptyString,
  assertNonNegativeInt,
  assertPositiveInt,
} from "./scalar_checks.ts";

const RPC_REQUEST_KEYS = new Set([
  "api_version",
  "request_id",
  "project_id",
  "project_revision",
  "operation",
  "payload",
  "options",
  "timeout_policy",
]);

export function validateRpcRequest(raw: unknown): RpcRequest {
  if (!isPlainObject(raw)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      "RpcRequest deve ser um objeto JSON plano.",
    );
  }
  for (const key of Object.keys(raw)) {
    if (!RPC_REQUEST_KEYS.has(key)) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `Campo adicional proibido em RpcRequest: '${key}'`,
        { parameters: { field: key } },
      );
    }
  }
  for (const reqKey of RPC_REQUEST_KEYS) {
    if (!(reqKey in raw)) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `Campo obrigatório ausente em RpcRequest: '${reqKey}'`,
        { parameters: { field: reqKey } },
      );
    }
  }

  if (raw.api_version !== RPC_API_VERSION) {
    throw new ControlLabBridgeError(
      "SCHEMA_UNSUPPORTED",
      `api_version não suportada em RpcRequest: ${String(raw.api_version)} (esperado '${RPC_API_VERSION}').`,
      { parameters: { api_version: String(raw.api_version), expected: RPC_API_VERSION } },
    );
  }

  const request_id = assertNonEmptyString(raw.request_id, "request_id");
  const project_id = assertNonEmptyString(raw.project_id, "project_id");
  const project_revision = assertNonNegativeInt(raw.project_revision, "project_revision");

  const operation = assertNonEmptyString(raw.operation, "operation");
  if (!OPERATION_NAME_RE.test(operation)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `Operação RPC inválida '${operation}'; esperado padrão namespace.acao (^[a-z][a-z0-9_]*(\\.[a-z][a-z0-9_]*)+$).`,
      { parameters: { operation } },
    );
  }

  if (!isPlainObject(raw.payload)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      "RpcRequest.payload deve ser um objeto JSON.",
    );
  }
  const payload = ensureFiniteJson(raw.payload, "$.payload");

  if (!isPlainObject(raw.options)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      "RpcRequest.options deve ser um objeto JSON.",
    );
  }
  const options = ensureFiniteJson(raw.options, "$.options");

  if (!isPlainObject(raw.timeout_policy)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      "RpcRequest.timeout_policy deve ser um objeto JSON.",
    );
  }
  const tpRaw = ensureFiniteJson(raw.timeout_policy, "$.timeout_policy");
  if (!("hard_timeout_ms" in tpRaw)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      "RpcRequest.timeout_policy requer 'hard_timeout_ms'.",
    );
  }
  const hard_timeout_ms = assertPositiveInt(
    tpRaw.hard_timeout_ms,
    "timeout_policy.hard_timeout_ms",
  );
  if (tpRaw.soft_timeout_ms !== undefined) {
    assertPositiveInt(tpRaw.soft_timeout_ms, "timeout_policy.soft_timeout_ms");
  }
  if (
    tpRaw.cancel_on_supersede !== undefined &&
    typeof tpRaw.cancel_on_supersede !== "boolean"
  ) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      "timeout_policy.cancel_on_supersede deve ser boolean.",
    );
  }

  return {
    api_version: RPC_API_VERSION,
    request_id,
    project_id,
    project_revision,
    operation,
    payload,
    options,
    timeout_policy: {
      ...tpRaw,
      hard_timeout_ms,
    },
  };
}

export function validateTypedError(raw: unknown, path = "$.error"): TypedError {
  if (!isPlainObject(raw)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `${path} deve ser um objeto TypedError.`,
    );
  }
  const allowed = new Set([
    "code",
    "message",
    "parameters",
    "next_step",
    "details",
  ]);
  for (const k of Object.keys(raw)) {
    if (!allowed.has(k)) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `Campo não permitido em TypedError (${path}): '${k}'`,
        { parameters: { field: k } },
      );
    }
  }
  if (typeof raw.code !== "string" || !ERROR_CATEGORY_SET.has(raw.code)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `Categoria de erro inválida em ${path}.code: ${String(raw.code)}`,
      { parameters: { code: String(raw.code) } },
    );
  }
  const message = assertNonEmptyString(raw.message, `${path}.message`);
  const out: TypedError = {
    code: raw.code as ErrorCategory,
    message,
  };
  if (raw.parameters !== undefined) {
    out.parameters = sanitizeOptionalRecord(
      raw.parameters as Record<string, unknown>,
      `${path}.parameters`,
    );
  }
  if (raw.next_step !== undefined) {
    if (typeof raw.next_step !== "string") {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `${path}.next_step deve ser string.`,
      );
    }
    out.next_step = raw.next_step;
  }
  if (raw.details !== undefined) {
    out.details = sanitizeOptionalRecord(
      raw.details as Record<string, unknown>,
      `${path}.details`,
    );
  }
  return out;
}

export function validateProvenance(raw: unknown, path = "$.provenance"): Provenance {
  if (!isPlainObject(raw)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `${path} deve ser um objeto Provenance.`,
    );
  }
  const clean = ensureFiniteJson(raw, path);
  const algorithm = assertNonEmptyString(clean.algorithm, `${path}.algorithm`);
  if (!isPlainObject(clean.lib_versions)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `${path}.lib_versions deve ser um objeto mapeando string -> string.`,
    );
  }
  const libVersions: Record<string, string> = {};
  for (const [k, v] of Object.entries(clean.lib_versions)) {
    if (typeof v !== "string") {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `${path}.lib_versions['${k}'] deve ser string.`,
      );
    }
    libVersions[k] = v;
  }
  if (clean.seed !== undefined && clean.seed !== null) {
    if (typeof clean.seed !== "number" || !Number.isInteger(clean.seed)) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `${path}.seed deve ser inteiro ou null.`,
      );
    }
  }
  if (clean.tolerances !== undefined && !isPlainObject(clean.tolerances)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `${path}.tolerances deve ser objeto JSON.`,
    );
  }
  if (clean.model_revision !== undefined && clean.model_revision !== null) {
    assertNonNegativeInt(clean.model_revision, `${path}.model_revision`);
  }
  if (clean.timestamp !== undefined && typeof clean.timestamp !== "string") {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `${path}.timestamp deve ser string.`,
    );
  }
  return {
    ...clean,
    algorithm,
    lib_versions: libVersions,
  };
}

const RPC_RESPONSE_KEYS = new Set([
  "api_version",
  "request_id",
  "project_id",
  "project_revision",
  "status",
  "result",
  "assumptions",
  "diagnostics",
  "provenance",
  "warnings",
  "error",
]);

export function validateRpcResponse(raw: unknown): RpcResponse {
  if (!isPlainObject(raw)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      "RpcResponse deve ser um objeto JSON plano.",
    );
  }
  for (const key of Object.keys(raw)) {
    if (!RPC_RESPONSE_KEYS.has(key)) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `Campo adicional proibido em RpcResponse: '${key}'`,
        { parameters: { field: key } },
      );
    }
  }
  for (const reqKey of RPC_RESPONSE_KEYS) {
    if (!(reqKey in raw)) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `Campo obrigatório ausente em RpcResponse: '${reqKey}'`,
        { parameters: { field: reqKey } },
      );
    }
  }

  if (raw.api_version !== RPC_API_VERSION) {
    throw new ControlLabBridgeError(
      "SCHEMA_UNSUPPORTED",
      `api_version não suportada em RpcResponse: ${String(raw.api_version)} (esperado '${RPC_API_VERSION}').`,
      { parameters: { api_version: String(raw.api_version), expected: RPC_API_VERSION } },
    );
  }

  const request_id = assertNonEmptyString(raw.request_id, "request_id");
  const project_id = assertNonEmptyString(raw.project_id, "project_id");
  const project_revision = assertNonNegativeInt(raw.project_revision, "project_revision");

  if (typeof raw.status !== "string" || !RESULT_STATUS_SET.has(raw.status)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `ResultStatus inválido em RpcResponse: ${String(raw.status)}`,
      { parameters: { status: String(raw.status) } },
    );
  }
  const status = raw.status as ResultStatus;

  let result: Record<string, unknown> | null = null;
  if (raw.result !== null) {
    if (!isPlainObject(raw.result)) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        "RpcResponse.result deve ser objeto JSON ou null.",
      );
    }
    result = ensureFiniteJson(raw.result, "$.result");
  }

  if (!isPlainObject(raw.assumptions)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      "RpcResponse.assumptions deve ser objeto JSON.",
    );
  }
  const assumptions = ensureFiniteJson(raw.assumptions, "$.assumptions");

  if (!isPlainObject(raw.diagnostics)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      "RpcResponse.diagnostics deve ser objeto JSON.",
    );
  }
  const diagnostics = ensureFiniteJson(raw.diagnostics, "$.diagnostics");

  const provenance = validateProvenance(raw.provenance, "$.provenance");

  if (!Array.isArray(raw.warnings)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      "RpcResponse.warnings deve ser um array.",
    );
  }
  const warnings: WarningEntry[] = [];
  for (let i = 0; i < raw.warnings.length; i += 1) {
    const w = raw.warnings[i];
    if (typeof w === "string") {
      if (w.length === 0) {
        throw new ControlLabBridgeError(
          "VALIDATION_ERROR",
          `RpcResponse.warnings[${i}] string não pode ser vazia.`,
        );
      }
      warnings.push(w);
    } else if (isPlainObject(w)) {
      const cleanW = ensureFiniteJson(w, `$.warnings[${i}]`);
      const code = assertNonEmptyString(cleanW.code, `warnings[${i}].code`);
      const message = assertNonEmptyString(cleanW.message, `warnings[${i}].message`);
      if (cleanW.details !== undefined && !isPlainObject(cleanW.details)) {
        throw new ControlLabBridgeError(
          "VALIDATION_ERROR",
          `warnings[${i}].details deve ser objeto JSON.`,
        );
      }
      warnings.push({
        ...cleanW,
        code,
        message,
      } as WarningItem);
    } else {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `RpcResponse.warnings[${i}] deve ser string ou WarningItem.`,
      );
    }
  }

  const error = raw.error === null ? null : validateTypedError(raw.error, "$.error");

  if (status === "failure" && error === null) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      "Invariante violada: RpcResponse com status='failure' exige error !== null.",
    );
  }
  if (status === "success" && error !== null) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      "Invariante violada: RpcResponse com status='success' exige error === null.",
    );
  }

  return {
    api_version: RPC_API_VERSION,
    request_id,
    project_id,
    project_revision,
    status,
    result,
    assumptions,
    diagnostics,
    provenance,
    warnings,
    error,
  };
}

export function buildFailureRpcResponse(params: {
  request_id: string;
  project_id: string;
  project_revision: number;
  code: ErrorCategory;
  message: string;
  parameters?: Record<string, unknown>;
  next_step?: string;
  details?: Record<string, unknown>;
  algorithm?: string;
  lib_versions?: Record<string, string>;
  assumptions?: Record<string, unknown>;
  diagnostics?: Record<string, unknown>;
  warnings?: WarningEntry[];
  model_revision?: number | null;
}): RpcResponse {
  const err = createTypedError(params.code, params.message, {
    parameters: params.parameters,
    next_step: params.next_step,
    details: params.details,
  });
  return validateRpcResponse({
    api_version: RPC_API_VERSION,
    request_id: params.request_id || "unknown-request",
    project_id: params.project_id || "unknown-project",
    project_revision:
      typeof params.project_revision === "number" &&
      Number.isInteger(params.project_revision) &&
      params.project_revision >= 0
        ? params.project_revision
        : 0,
    status: "failure",
    result: null,
    assumptions: params.assumptions ?? {},
    diagnostics: params.diagnostics ?? {},
    provenance: {
      algorithm: params.algorithm ?? "controllab.bridge",
      lib_versions: params.lib_versions ?? {},
      model_revision: params.model_revision ?? null,
      timestamp: new Date().toISOString(),
    },
    warnings: params.warnings ?? [],
    error: err,
  });
}
