/**
 * Catálogo e carregador estritamente passivo para a Galeria de Exemplos Prontos (.ctrlab)
 * da Fase 14 sob a política de passividade da ADR-013.
 *
 * - Lista fechada (whitelist) de projetos didáticos por ID canônico;
 * - Resolução segura apenas de caminhos relativos (bloqueia URLs externas arbitrárias e traversal);
 * - Validação de limite de bytes, cabeçalho mágico ZIP (PK\x03\x04) e integridade SHA-256 opcional;
 * - Delegação estrita a `io.import_ctrlab` passivo (`passive_import: true`, `code_executed: false`).
 *
 * Zero dependências de Node.js; compatível com navegador, Web Worker e `erasableSyntaxOnly`.
 */

import {
  ControlLabBridgeError,
  generateUuid,
  RPC_API_VERSION,
  sha256Hex,
  type RpcResponse,
  type TimeoutPolicy,
} from "../bridge/protocol.ts";
import type { ControlLabEngineClient, ExecuteOptions } from "../bridge/client.ts";

export const DEFAULT_MAX_GALLERY_CTRLAB_BYTES = 16 * 1024 * 1024;
export const ZIP_LOCAL_FILE_HEADER_MAGIC = [0x50, 0x4b, 0x03, 0x04] as const;

export const EXAMPLE_PROJECT_IDS = [
  "pendulo-ts-pdc",
  "mimo-hinf-2x2",
  "anfis-multi-saida",
  "identificacao-arx-subespacos",
] as const;

export type ExampleProjectId = (typeof EXAMPLE_PROJECT_IDS)[number];

export interface ExampleProjectDescriptor {
  readonly id: ExampleProjectId;
  readonly path: string;
  readonly title: string;
  readonly summary: string;
  readonly target_tabs: readonly string[];
  readonly domain_tags: readonly string[];
  readonly sha256?: string;
}

export const EXAMPLE_PROJECT_CATALOG: readonly ExampleProjectDescriptor[] = Object.freeze([
  Object.freeze({
    id: "pendulo-ts-pdc",
    path: "examples/pendulo_pdc_setor.ctrlab",
    title: "Pêndulo Amortecido TS/PDC Setorial",
    summary:
      "Modelo não linear do pêndulo amortecido derivado por não-linearidade setorial com controlador PDC estabilizante e exportação PathView.",
    target_tabs: Object.freeze(["tab-6-lmi", "tab-7-ts-pdc"]),
    domain_tags: Object.freeze(["TS", "PDC", "LMI", "PathView"]),
  }),
  Object.freeze({
    id: "mimo-hinf-2x2",
    path: "examples/mimo_hinf_2x2.ctrlab",
    title: "Planta MIMO 2×2 e Síntese H∞",
    summary:
      "Planta multivariável 2×2 acoplada com análise de valores singulares, RGA, desacoplamento e síntese H∞.",
    target_tabs: Object.freeze(["tab-4-mimo"]),
    domain_tags: Object.freeze(["MIMO", "RGA", "H-infinity"]),
  }),
  Object.freeze({
    id: "anfis-multi-saida",
    path: "examples/anfis_multi_saida.ctrlab",
    title: "Controle Fuzzy e ANFIS Multi-Saída",
    summary:
      "Sistema neuro-fuzzy ANFIS multi-entrada/multi-saída treinado por passo híbrido com visualização de superfícies de controle.",
    target_tabs: Object.freeze(["tab-5-fuzzy"]),
    domain_tags: Object.freeze(["Fuzzy", "ANFIS", "Multi-Output"]),
  }),
  Object.freeze({
    id: "identificacao-arx-subespacos",
    path: "examples/identificacao_arx_subespacos.ctrlab",
    title: "Identificação ARX e Subespaços",
    summary:
      "Conjunto de dados PRBS com separação treino/validação, estimação ARX e MOESP/N4SID, critérios AIC/BIC e análise de resíduos.",
    target_tabs: Object.freeze(["tab-1-identification"]),
    domain_tags: Object.freeze(["ARX", "Subspace", "PRBS", "Validation"]),
  }),
]);

const CATALOG_BY_ID: ReadonlyMap<string, ExampleProjectDescriptor> = new Map(
  EXAMPLE_PROJECT_CATALOG.map((entry) => [entry.id, entry]),
);

const URI_SCHEME_RE = /^[a-zA-Z][a-zA-Z0-9+.-]*:/;
const SHA256_HEX_RE = /^[0-9a-f]{64}$/i;
const BASE64_ALPHABET =
  "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

export function isExampleProjectId(id: string): id is ExampleProjectId {
  return CATALOG_BY_ID.has(id);
}

export function getExampleProjectDescriptor(
  id: string,
): ExampleProjectDescriptor | null {
  return CATALOG_BY_ID.get(id) ?? null;
}

export function encodeUint8ArrayToBase64(bytes: Uint8Array): string {
  let out = "";
  const len = bytes.length;
  for (let i = 0; i < len; i += 3) {
    const b0 = bytes[i];
    const b1 = i + 1 < len ? bytes[i + 1] : 0;
    const b2 = i + 2 < len ? bytes[i + 2] : 0;
    const triple = (b0 << 16) | (b1 << 8) | b2;
    out += BASE64_ALPHABET[(triple >> 18) & 0x3f];
    out += BASE64_ALPHABET[(triple >> 12) & 0x3f];
    out += i + 1 < len ? BASE64_ALPHABET[(triple >> 6) & 0x3f] : "=";
    out += i + 2 < len ? BASE64_ALPHABET[triple & 0x3f] : "=";
  }
  return out;
}

export function hasValidZipMagicHeader(bytes: Uint8Array): boolean {
  if (bytes.byteLength < ZIP_LOCAL_FILE_HEADER_MAGIC.length) {
    return false;
  }
  return (
    bytes[0] === ZIP_LOCAL_FILE_HEADER_MAGIC[0] &&
    bytes[1] === ZIP_LOCAL_FILE_HEADER_MAGIC[1] &&
    bytes[2] === ZIP_LOCAL_FILE_HEADER_MAGIC[2] &&
    bytes[3] === ZIP_LOCAL_FILE_HEADER_MAGIC[3]
  );
}

export function resolveGalleryExampleUrl(
  id: string,
  baseUrl = "",
): { descriptor: ExampleProjectDescriptor; url: string } {
  const descriptor = getExampleProjectDescriptor(id);
  if (!descriptor) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `Projeto de exemplo desconhecido na galeria: '${id}'.`,
      {
        parameters: { example_id: id, allowed_ids: [...EXAMPLE_PROJECT_IDS] },
        next_step: "Selecione um ID válido do catálogo EXAMPLE_PROJECT_CATALOG.",
      },
    );
  }

  const relPath = descriptor.path;
  if (
    !relPath.startsWith("examples/") ||
    !relPath.endsWith(".ctrlab") ||
    relPath.includes("..") ||
    relPath.includes("\\") ||
    URI_SCHEME_RE.test(relPath)
  ) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `Caminho relativo inválido no catálogo da galeria: '${relPath}'.`,
      { parameters: { example_id: descriptor.id, path: relPath } },
    );
  }

  const trimmedBase = baseUrl.trim();
  if (trimmedBase.length === 0) {
    return { descriptor, url: relPath };
  }
  if (
    trimmedBase.startsWith("//") ||
    URI_SCHEME_RE.test(trimmedBase) ||
    trimmedBase.includes("..") ||
    trimmedBase.includes("\\")
  ) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `baseUrl da galeria deve ser um caminho relativo seguro (URL externa/esquema proibido): '${trimmedBase}'.`,
      {
        parameters: { example_id: descriptor.id, base_url: trimmedBase },
        next_step: "Use um prefixo relativo como '', './' ou '/assets/'.",
      },
    );
  }

  const normalizedBase = trimmedBase.replace(/\/+$/, "");
  return {
    descriptor,
    url: `${normalizedBase}/${relPath}`,
  };
}

export interface GalleryFetchResponseLike {
  readonly ok: boolean;
  readonly status: number;
  readonly statusText?: string;
  readonly headers?: {
    get(name: string): string | null;
  };
  arrayBuffer(): Promise<ArrayBuffer>;
}

export type GalleryFetchFn = (
  input: string,
  init?: { cache?: RequestCache; credentials?: RequestCredentials },
) => Promise<GalleryFetchResponseLike>;

export interface PassiveCtrlabImportInput {
  readonly descriptor: ExampleProjectDescriptor;
  readonly url: string;
  readonly bytes: Uint8Array;
  readonly bytes_base64: string;
  readonly size_bytes: number;
  readonly sha256: string;
  readonly passive_import: true;
  readonly code_executed: false;
}

export type PassiveCtrlabImportFn<TImport = RpcResponse> = (
  input: PassiveCtrlabImportInput,
) => Promise<TImport> | TImport;

export interface LoadGalleryExampleOptions<TImport = RpcResponse> {
  readonly baseUrl?: string;
  readonly maxBytes?: number;
  readonly expectedSha256?: string;
  readonly fetchImpl?: GalleryFetchFn;
  readonly importCtrlab?: PassiveCtrlabImportFn<TImport>;
  readonly client?: ControlLabEngineClient;
  readonly projectId?: string;
  readonly projectRevision?: number;
  readonly requestId?: string;
  readonly timeoutPolicy?: TimeoutPolicy;
  readonly executeOptions?: ExecuteOptions;
}

export interface LoadedGalleryExampleResult<TImport = RpcResponse> {
  readonly descriptor: ExampleProjectDescriptor;
  readonly url: string;
  readonly size_bytes: number;
  readonly sha256: string;
  readonly passive_import: true;
  readonly code_executed: false;
  readonly import_result: TImport;
}

/**
 * Carrega um projeto didático `.ctrlab` da galeria por ID de forma estritamente passiva:
 * valida whitelist de ID, URL relativa, limite de bytes, assinatura ZIP (`PK\x03\x04`)
 * e hash SHA-256 opcional, delegando exclusivamente para `io.import_ctrlab` (sem executar código).
 */
export async function loadGalleryExampleProject<TImport = RpcResponse>(
  id: string,
  options: LoadGalleryExampleOptions<TImport>,
): Promise<LoadedGalleryExampleResult<TImport>> {
  const { descriptor, url } = resolveGalleryExampleUrl(id, options.baseUrl ?? "");

  const maxBytes = options.maxBytes ?? DEFAULT_MAX_GALLERY_CTRLAB_BYTES;
  if (!Number.isInteger(maxBytes) || maxBytes < ZIP_LOCAL_FILE_HEADER_MAGIC.length) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `maxBytes inválido para carregamento da galeria: ${String(maxBytes)}.`,
      { parameters: { max_bytes: maxBytes } },
    );
  }

  if (!options.importCtrlab && !options.client) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      "loadGalleryExampleProject exige 'importCtrlab' ou 'client' para delegação passiva.",
      { parameters: { example_id: descriptor.id } },
    );
  }

  const expectedHash = options.expectedSha256 ?? descriptor.sha256;
  if (expectedHash !== undefined && !SHA256_HEX_RE.test(expectedHash.trim())) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `expectedSha256 inválido para '${descriptor.id}': deve conter 64 dígitos hexadecimais.`,
      { parameters: { example_id: descriptor.id } },
    );
  }

  const fetchFn: GalleryFetchFn | undefined =
    options.fetchImpl ??
    (typeof globalThis.fetch === "function"
      ? (input, init) => globalThis.fetch(input, init)
      : undefined);

  if (!fetchFn) {
    throw new ControlLabBridgeError(
      "INTERNAL_ERROR",
      "fetch não está disponível neste ambiente e nenhum fetchImpl foi fornecido.",
      { parameters: { example_id: descriptor.id, url } },
    );
  }

  let response: GalleryFetchResponseLike;
  try {
    response = await fetchFn(url, { credentials: "same-origin" });
  } catch (err: unknown) {
    throw new ControlLabBridgeError(
      "INTERNAL_ERROR",
      `Falha ao baixar exemplo '${descriptor.id}' em '${url}': ${err instanceof Error ? err.message : String(err)}`,
      {
        parameters: { example_id: descriptor.id, url },
        cause: err,
      },
    );
  }

  if (!response.ok) {
    throw new ControlLabBridgeError(
      response.status === 413 ? "RESOURCE_LIMIT" : "INTERNAL_ERROR",
      `Erro HTTP ${response.status} ao carregar exemplo '${descriptor.id}' (${url}).`,
      {
        parameters: {
          example_id: descriptor.id,
          url,
          http_status: response.status,
          status_text: response.statusText ?? "",
        },
      },
    );
  }

  const rawContentLength = response.headers?.get("content-length");
  if (rawContentLength !== null && rawContentLength !== undefined && rawContentLength.trim() !== "") {
    const declaredBytes = Number(rawContentLength);
    if (Number.isFinite(declaredBytes) && declaredBytes > maxBytes) {
      throw new ControlLabBridgeError(
        "RESOURCE_LIMIT",
        `Arquivo .ctrlab '${descriptor.id}' excede o limite permitido (${declaredBytes} > ${maxBytes} bytes).`,
        {
          parameters: {
            example_id: descriptor.id,
            declared_bytes: declaredBytes,
            max_bytes: maxBytes,
          },
        },
      );
    }
  }

  const arrayBuffer = await response.arrayBuffer();
  const bytes = new Uint8Array(arrayBuffer);

  if (bytes.byteLength === 0) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `Arquivo .ctrlab '${descriptor.id}' está vazio.`,
      { parameters: { example_id: descriptor.id, url, size_bytes: 0 } },
    );
  }

  if (bytes.byteLength > maxBytes) {
    throw new ControlLabBridgeError(
      "RESOURCE_LIMIT",
      `Arquivo .ctrlab '${descriptor.id}' excede o limite de ${maxBytes} bytes (recebido ${bytes.byteLength}).`,
      {
        parameters: {
          example_id: descriptor.id,
          size_bytes: bytes.byteLength,
          max_bytes: maxBytes,
        },
      },
    );
  }

  if (!hasValidZipMagicHeader(bytes)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `Arquivo '${descriptor.id}' não possui cabeçalho mágico ZIP válido (PK\\x03\\x04).`,
      {
        parameters: {
          example_id: descriptor.id,
          url,
          reason: "invalid_zip_magic",
          header_hex: Array.from(bytes.slice(0, 4))
            .map((b) => b.toString(16).padStart(2, "0"))
            .join(""),
        },
      },
    );
  }

  const actualSha256 = sha256Hex(bytes);
  if (
    expectedHash !== undefined &&
    actualSha256.toLowerCase() !== expectedHash.trim().toLowerCase()
  ) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `Integridade SHA-256 inválida para exemplo '${descriptor.id}'.`,
      {
        parameters: {
          example_id: descriptor.id,
          expected_sha256: expectedHash.trim().toLowerCase(),
          actual_sha256: actualSha256,
        },
      },
    );
  }

  const bytesBase64 = encodeUint8ArrayToBase64(bytes);

  const passiveInput: PassiveCtrlabImportInput = {
    descriptor,
    url,
    bytes,
    bytes_base64: bytesBase64,
    size_bytes: bytes.byteLength,
    sha256: actualSha256,
    passive_import: true,
    code_executed: false,
  };

  let importResult: TImport;
  if (options.importCtrlab) {
    importResult = await options.importCtrlab(passiveInput);
  } else {
    const client = options.client!;
    const requestId = options.requestId ?? `gallery-${descriptor.id}-${generateUuid()}`;
    const projectId = options.projectId ?? `gallery-${descriptor.id}`;
    const projectRevision = options.projectRevision ?? 1;
    const rpcResponse = client.importCtrlab
      ? await client.importCtrlab(
          {
            request_id: requestId,
            project_id: projectId,
            project_revision: projectRevision,
            options: { passive_import: true, gallery_example_id: descriptor.id },
            timeout_policy: options.timeoutPolicy,
          },
          { bytes_base64: bytesBase64 },
          { commitOnSuccess: false, ...options.executeOptions },
        )
      : await client.execute(
          {
            api_version: RPC_API_VERSION,
            request_id: requestId,
            project_id: projectId,
            project_revision: projectRevision,
            operation: "io.import_ctrlab",
            payload: { bytes_base64: bytesBase64 },
            options: { passive_import: true, gallery_example_id: descriptor.id },
            timeout_policy: options.timeoutPolicy ?? {
              hard_timeout_ms: 60_000,
              cancel_on_supersede: true,
            },
          },
          { commitOnSuccess: false, ...options.executeOptions },
        );
    importResult = rpcResponse as unknown as TImport;
  }

  return {
    descriptor,
    url,
    size_bytes: bytes.byteLength,
    sha256: actualSha256,
    passive_import: true,
    code_executed: false,
    import_result: importResult,
  };
}
