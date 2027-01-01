import { runPrivateMP, type MPOptions } from "./optimal_webgpu_mp_session.ts";
import { pointCRefitCapability, pointDRefitCapability, pointERefitCapability, pointJointViCapability, pointViTrainIntent, SCIENTIFIC_WASM_PYTHON_ADAPTER, STAGE_KERNELS_PYTHON_ADAPTER } from "./scientific_wasm.ts";
import { GRID_WASM_PYTHON_ADAPTER } from "./grid_wasm.ts";
import { isMimoRobustOperation, type MimoRobustProgressEvent } from "../bridge/mimo_robustness.ts";
import { MESHLESS_WASM_PYTHON_ADAPTER } from "./meshless_wasm.ts";
import { OptimalRustDispatcher } from "./optimal_rust_dispatch.ts";
import { wantsExplicitConventionalGnBatches } from "./conventional_gn_intent.ts";
import { adaptiveDeadlineCheck } from "../bridge/optimal_deadline.ts";
/**
 * Web Worker (type="module") do ControlLab Web:
 * integra WorkerModelStore, PyProxyRegistry, protocolo RPC v1.0, política estrita
 * de rede offline/origens permitidas, transferência binária de ArrayBuffer e
 * cancelamento cooperativo (CL-DIR-001 Seções 8.1–8.4, 11.1–11.3, 12.2, 13.9).
 */

import {
  buildFailureRpcResponse,
  containsExtractablePackedSparse,
  ControlLabBridgeError,
  ensureFiniteJson,
  extractTensorsToBinaryBuffers,
  generateUuid,
  isPlainObject,
  rehydrateBinaryBufferToTensor,
  RPC_API_VERSION,
  checkExperimentResponse,
  EXPERIMENT_OPERATIONS,
  OPTIMAL_CONTROL_OPERATIONS,
  MESHLESS_OPERATIONS,
  MESHLESS_WEBGPU_OPERATIONS,
  isMeshlessOperation,
  isMeshlessHiddenLayers,
  MESHLESS_ARCHITECTURE_LIMITS,
  MESHLESS_BATTERY_ACTION_LIMITS,
  MESHLESS_TRAINING_LIMITS,
  invalidMeshlessActorLossField,
  parseMeshlessProgress,
  type MeshlessProgressEvent,
  isOptimalControlOperation,
  isOptimalPostTrainingOperation,
  optimalControlToken,
  parseOptimalControlProgress,
  type OptimalControlProgressEvent,
  type ExperimentProgressEvent,
  validateRpcRequest,
  validateRpcResponse,
  validateWireBinaryBuffer,
  type CapabilityDescriptor,
  type ErrorCategory,
  type RpcRequest,
  type RpcResponse,
  type SolverProgress,
  type WireBinaryBuffer,
} from "../bridge/protocol.ts";
import { materializePayloadReferences } from "./payload_references.ts";
import { isTsModelingOperation, TS_MODELING_OPERATIONS, type TsModelingProgressEvent } from "../bridge/ts_modeling.ts";
import { checkNamedResample, checkTsModelingEnvelope, oversizedNamedResamples } from "./ts_modeling_envelope.ts";
import type { StoredProjectSnapshot } from "../storage/indexeddb_store.ts";
import {
  WorkerModelStore,
  type WorkerModelStoreOptions,
  type WorkerModelStoreSnapshot,
  type WorkerModelStoreStats,
} from "./model_store.ts";
import {
  PyProxyRegistry,
  safeWorkerPostMessage,
  withPyProxy,
  type PyProxyLike,
  type PyProxyRegistryStats,
} from "./pyproxy_guard.ts";

/**
 * Contrato do entrypoint Python RPC: módulo `control_lab.core.rpc` expõe
 * `dispatch(input) -> dict`, onde `input` é um PyProxy de
 * `{request, payload}` (criado por toPy) e o retorno é um RpcResponse
 * (PyProxy de dict ou valor JS). Invocado via pyimport, nunca via execução
 * de string. O dispatcher e sua validação pertencem à F1.
 */
export const PY_RPC_ENTRYPOINT_MODULE = "control_lab.core.rpc";
export const PY_RPC_ENTRYPOINT_FUNCTION = "dispatch";

export interface PyRpcDispatchLike {
  (input: PyProxyLike): unknown;
  callKwargs?: (input: PyProxyLike, kwargs: Record<string, unknown>) => unknown;
  destroy?: () => void;
}

export interface PyRpcEntrypointModuleLike {
  dispatch?: PyRpcDispatchLike;
  destroy?: () => void;
  [key: string]: unknown;
}

export interface PyodideGlobalsLike {
  get(name: string): unknown;
  set(name: string, value: unknown): void;
  delete?(name: string): void;
}

export interface PyodideInterfaceLike {
  version?: string;
  globals?: PyodideGlobalsLike;
  loadPackage?(names: string | string[]): Promise<unknown>;
  runPythonAsync(code: string): Promise<unknown>;
  toPy?(value: unknown): PyProxyLike;
  pyimport?(name: string): PyRpcEntrypointModuleLike;
  setInterruptBuffer?(buffer: Uint8Array): void;
}

export type PyodideLoaderFn = (config: {
  indexURL: string;
  packages: string[];
  signal?: AbortSignal;
}) => Promise<{
  pyodide: PyodideInterfaceLike;
  libVersions: Record<string, string>;
  downloadMs?: number;
  initMs?: number;
  importMs?: number;
}>;

export interface WorkerInitConfig {
  indexURL?: string;
  packages?: string[];
  allowedOrigins?: string[];
  offlineOnly?: boolean;
  storeOptions?: WorkerModelStoreOptions;
  pyodideLoader?: PyodideLoaderFn;
  executionDelayMs?: number;
  initTimeoutMs?: number;
}

export type WorkerInboundMessage =
  | {
      kind: "init";
      msg_id: string;
      config?: Omit<WorkerInitConfig, "pyodideLoader">;
    }
  | {
      kind: "rpc_request";
      request: RpcRequest;
      buffers?: Record<string, WireBinaryBuffer>;
      interrupt_buffer?: SharedArrayBuffer;
      /** Private bridge stamp; not part of the scientific RPC DTO. */
      soft_deadline_at_ms?: number;
    }
  | {
      kind: "cancel";
      request_id: string;
      reason?: string;
    }
  | {
      kind: "register_object";
      msg_id: string;
      project_id: string;
      object_id: string;
      revision: number;
      value: Record<string, unknown>;
      object_kind?: string;
      pin_project?: boolean;
    }
  | {
      kind: "get_object";
      msg_id: string;
      project_id: string;
      object_id: string;
      revision: number;
    }
  | {
      kind: "rehydrate_snapshot";
      msg_id: string;
      snapshots: StoredProjectSnapshot[];
      pin_projects?: boolean;
    }
  | {
      kind: "export_snapshot";
      msg_id: string;
      project_id?: string;
    }
  | {
      kind: "get_stats";
      msg_id: string;
    }
  | {
      kind: "ping";
      msg_id: string;
    };

export type WorkerOutboundMessage =
  | {
      kind: "init_ok";
      msg_id: string;
      worker_id: string;
      store_instance_id: string;
      capabilities: CapabilityDescriptor;
      timings: {
        download_ms: number;
        init_pyodide_ms: number;
        import_packages_ms: number;
      };
    }
  | {
      kind: "init_error";
      msg_id: string;
      error: ReturnType<typeof buildFailureRpcResponse>["error"];
    }
  | {
      kind: "rpc_response";
      response: RpcResponse;
      buffers?: Record<string, WireBinaryBuffer>;
      timings: {
        execution_ms: number;
        bridge_serialize_ms: number;
      };
    }
  | {
      kind: "control_ok";
      msg_id: string;
      data: Record<string, unknown>;
    }
  | {
      kind: "control_error";
      msg_id: string;
      error: NonNullable<ReturnType<typeof buildFailureRpcResponse>["error"]>;
    };

export interface WorkerProgressMessage {
  type: "progress";
  request_id: string;
  progress: SolverProgress;
}

export interface WorkerTsModelingProgressMessage extends TsModelingProgressEvent {
  type: "ts_modeling_progress";
}

export interface WorkerOptimalControlProgressMessage extends OptimalControlProgressEvent {
  type: "optimal_control_progress";
}

export interface WorkerExperimentProgressMessage extends ExperimentProgressEvent {
  type: "experiment_progress";
}


export interface WorkerRuntimeOptions {
  origin?: string;
  optimalWasmBase?: string;
  allowedOrigins?: readonly string[];
  offlineOnly?: boolean;
  storeOptions?: WorkerModelStoreOptions;
  pyodideLoader?: PyodideLoaderFn;
  postMessage: (message: unknown, transfer?: ArrayBuffer[]) => void;
}

export interface NetworkPolicyCheck {
  allowed: boolean;
  reason?: string;
  resolvedUrl: string;
}

export function checkWorkerNetworkPolicy(
  rawUrl: string,
  origin: string,
  allowedOrigins: ReadonlySet<string>,
  offlineOnly: boolean,
): NetworkPolicyCheck {
  if (typeof rawUrl !== "string" || rawUrl.trim().length === 0) {
    return {
      allowed: false,
      reason: "URL de recurso vazia ou inválida.",
      resolvedUrl: "",
    };
  }
  let parsed: URL;
  try {
    parsed = new URL(rawUrl, origin);
  } catch {
    return {
      allowed: false,
      reason: `URL malformada: ${rawUrl}`,
      resolvedUrl: rawUrl,
    };
  }
  if (parsed.protocol !== "https:" && parsed.protocol !== "http:") {
    return {
      allowed: false,
      reason: `Protocolo não permitido no Worker: ${parsed.protocol}`,
      resolvedUrl: parsed.toString(),
    };
  }
  if (
    parsed.protocol === "http:" &&
    parsed.hostname !== "localhost" &&
    parsed.hostname !== "127.0.0.1" &&
    parsed.hostname !== "[::1]"
  ) {
    return {
      allowed: false,
      reason: `http: não permitido fora de localhost: ${parsed.origin}`,
      resolvedUrl: parsed.toString(),
    };
  }
  if (!allowedOrigins.has(parsed.origin)) {
    return {
      allowed: false,
      reason: `Origem CDN/externa não autorizada no Worker: ${parsed.origin}`,
      resolvedUrl: parsed.toString(),
    };
  }
  if (
    offlineOnly &&
    (parsed.pathname.includes("telemetry") ||
      parsed.pathname.includes("analytics"))
  ) {
    return {
      allowed: false,
      reason: `Telemetria externa proibida no Worker: ${parsed.pathname}`,
      resolvedUrl: parsed.toString(),
    };
  }
  return {
    allowed: true,
    resolvedUrl: parsed.toString(),
  };
}

function nowMs(): number {
  if (typeof performance !== "undefined" && typeof performance.now === "function") {
    return performance.now();
  }
  return Date.now();
}

function delayWithSignal(ms: number, signal: AbortSignal): Promise<void> {
  if (ms <= 0) {
    return Promise.resolve();
  }
  return new Promise<void>((resolve, reject) => {
    if (signal.aborted) {
      reject(
        new ControlLabBridgeError("CANCELLED", "Operação cancelada no Worker."),
      );
      return;
    }
    const timer = setTimeout(() => {
      signal.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      clearTimeout(timer);
      reject(
        new ControlLabBridgeError("CANCELLED", "Operação cancelada no Worker."),
      );
    };
    signal.addEventListener("abort", onAbort, { once: true });
  });
}

function toBridgeError(err: unknown): ControlLabBridgeError {
  if (err instanceof ControlLabBridgeError) {
    return err;
  }
  if (err instanceof Error) {
    return new ControlLabBridgeError("INTERNAL_ERROR", err.message, {
      cause: err,
    });
  }
  return new ControlLabBridgeError("INTERNAL_ERROR", String(err));
}

export class PyodideWorkerRuntime {
  public readonly workerId: string;
  public readonly modelStore: WorkerModelStore;
  public readonly pyproxyRegistry: PyProxyRegistry;
  public readonly optimalRust: OptimalRustDispatcher;

  private readonly origin: string;
  private readonly allowedOrigins: Set<string>;
  private readonly offlineOnly: boolean;
  private readonly postFn: (message: unknown, transfer?: ArrayBuffer[]) => void;
  private pyodideLoader: PyodideLoaderFn | null;
  private pyodide: PyodideInterfaceLike | null = null;
  private libVersions: Record<string, string> = {};
  private pythonOperations: string[] = [];
  private initialized = false;
  private readonly activeRequests = new Map<
    string,
    {
      abortController: AbortController;
      projectId: string;
      projectRevision: number;
      interrupt?: Uint8Array;
    }
  >();
  private interruptBuffer: Uint8Array | null = null;
  private pythonQueue = Promise.resolve();
  private activePythonRequest: string | null = null;
  private optimalControlLease: { token: string; projectId: string; revision: number } | null = null;

  constructor(options: WorkerRuntimeOptions) {
    this.workerId = `pw-${generateUuid()}`;
    this.origin = options.origin ?? "https://controllab.local";
    this.allowedOrigins = new Set([
      this.origin,
      ...(options.allowedOrigins ?? []),
    ]);
    this.offlineOnly = options.offlineOnly ?? true;
    this.postFn = options.postMessage;
    this.pyodideLoader = options.pyodideLoader ?? null;
    this.modelStore = new WorkerModelStore(options.storeOptions);
    this.pyproxyRegistry = new PyProxyRegistry();
    this.optimalRust = new OptimalRustDispatcher({ baseUrl: options.optimalWasmBase ?? this.origin });
  }

  /** Internal experimental entrypoint; never registered in handleMessage or public RPC. */
  public async runPrivateWebGpuMp(problem: Record<string, unknown>, options: MPOptions = {}): Promise<unknown> {
    const previous = this.pythonQueue;
    let release = () => {};
    this.pythonQueue = new Promise<void>((resolve) => { release = resolve; });
    await previous;
    try {
      if (!this.initialized || !this.pyodide) {
        throw new ControlLabBridgeError("SOLVER_UNAVAILABLE", "Worker não inicializado.");
      }
      return await runPrivateMP(this.pyodide, this.pyproxyRegistry, problem, options);
    } finally {
      try { this.pyproxyRegistry.destroyAll(); } finally { release(); }
    }
  }

  public getCapabilities(): CapabilityDescriptor {
    const operations = ["worker.ping", "worker.get_stats", ...this.pythonOperations];
    return {
      api_version: RPC_API_VERSION,
      engine_kind: "pyodide",
      runtime_id: this.workerId,
      operations: Array.from(new Set(operations)).sort(),
      // Importabilidade não comprova aprovação de backend/gate Wasm.
      backends: {
        numpy_scipy: { available: this.initialized && !!this.libVersions.numpy && !!this.libVersions.scipy, maturity: "beta" },
        clarabel_cvxpy: { available: false, maturity: "unavailable_wasm" },
        scipy_linprog: { available: this.initialized, maturity: "beta" },
        native_primal_dual: { available: this.initialized && this.pythonOperations.includes("optimization.solve"), maturity: "beta" },
      },
      supports_transferables: true,
      supports_cooperative_cancel: this.interruptBuffer !== null,
      // CacheStorage readiness is attested by the window bridge after this handshake.
      offline_ready: false,
      max_memory_bytes: this.modelStore.getStats().max_bytes,
      maturity: Object.fromEntries(this.pythonOperations.map((operation) => [
        operation, operation===MESHLESS_WEBGPU_OPERATIONS.train||operation===MESHLESS_WEBGPU_OPERATIONS.prepare?"experimental":"beta",
      ])),
      lib_versions: { ...this.libVersions },
    };
  }

  public getDiagnosticsStats(): {
    worker_id: string;
    store: WorkerModelStoreStats;
    pyproxy: PyProxyRegistryStats;
    active_request_ids: string[];
  } {
    return {
      worker_id: this.workerId,
      store: this.modelStore.getStats(),
      pyproxy: this.pyproxyRegistry.getStats(),
      active_request_ids: Array.from(this.activeRequests.keys()),
    };
  }

  private emit(message: WorkerOutboundMessage | WorkerProgressMessage | WorkerTsModelingProgressMessage | WorkerExperimentProgressMessage | WorkerOptimalControlProgressMessage | (MeshlessProgressEvent & { type: "meshless_progress" }) | (MimoRobustProgressEvent & { type: "mimo_robust_progress" }), transfer?: ArrayBuffer[]): void {
    safeWorkerPostMessage(
      this.postFn,
      message,
      transfer,
      this.pyproxyRegistry,
    );
  }

  public async handleMessage(rawMessage: unknown): Promise<void> {
    if (!isPlainObject(rawMessage) || typeof rawMessage.kind !== "string") {
      this.emit({
        kind: "control_error",
        msg_id: "unknown",
        error: {
          code: "VALIDATION_ERROR",
          message: "Mensagem recebida pelo Worker inválida (campo 'kind' ausente).",
        },
      });
      return;
    }

    const msg = rawMessage as unknown as WorkerInboundMessage;

    switch (msg.kind) {
      case "init":
        await this.handleInit(msg);
        return;
      case "ping":
        this.emit({
          kind: "control_ok",
          msg_id: msg.msg_id,
          data: {
            pong: true,
            worker_id: this.workerId,
            store_instance_id: this.modelStore.storeInstanceId,
            initialized: this.initialized,
          },
        });
        return;
      case "cancel":
        this.handleCancel(msg);
        return;
      case "register_object":
        this.handleRegisterObject(msg);
        return;
      case "get_object":
        this.handleGetObject(msg);
        return;
      case "rehydrate_snapshot":
        this.handleRehydrateSnapshot(msg);
        return;
      case "export_snapshot":
        this.handleExportSnapshot(msg);
        return;
      case "get_stats":
        this.emit({
          kind: "control_ok",
          msg_id: msg.msg_id,
          data: this.getDiagnosticsStats(),
        });
        return;
      case "rpc_request":
        await this.handleRpcRequest(msg);
        return;
      default:
        this.emit({
          kind: "control_error",
          msg_id: "unknown",
          error: {
            code: "VALIDATION_ERROR",
            message: `Tipo de mensagem desconhecido no Worker: ${String((rawMessage as Record<string, unknown>).kind)}`,
          },
        });
    }
  }

  private async provisionPackages(py: PyodideInterfaceLike, packages: string[]): Promise<void> {
    if (typeof py.loadPackage !== "function") {
      throw new ControlLabBridgeError("SOLVER_UNAVAILABLE", "Runtime sem loadPackage().");
    }
    const pureWheels = packages.filter((name) => /-py3-none-any\.whl$/.test(name));
    const distributionPackages = packages.filter((name) => !pureWheels.includes(name));
    if (distributionPackages.length > 0) await py.loadPackage(distributionPackages);
    if (pureWheels.length === 0) return;
    // A API nativa instala wheels locais sem resolução PyPI. No micropip 0.8.0,
    // deps=false devolve o controle antes de completar o download do wheel.
    for (const wheel of pureWheels) await py.loadPackage(new URL(wheel, this.origin).href);
  }

  private async handleInit(
    msg: Extract<WorkerInboundMessage, { kind: "init" }>,
  ): Promise<void> {
    try {
      const indexURL = msg.config?.indexURL ?? "/pyodide/";
      const packages = msg.config?.packages ?? [
        "numpy", "scipy",
        "/wheels/control_lab-1.0.0-py3-none-any.whl",
      ];
      // BUG-2: msg.config.allowedOrigins é ignorado; a allowlist é fixada
      // na construção do Worker e não pode ser ampliada via mensagem init.

      const indexCheck = checkWorkerNetworkPolicy(
        indexURL,
        this.origin,
        this.allowedOrigins,
        this.offlineOnly,
      );
      if (!indexCheck.allowed) {
        throw new ControlLabBridgeError(
          "IMPORT_UNTRUSTED_CODE",
          indexCheck.reason ?? "indexURL bloqueado pela política offline do Worker.",
          { parameters: { indexURL } },
        );
      }

      for (const pkg of packages) {
        if (pkg.includes("://") || pkg.startsWith("/")) {
          const pkgCheck = checkWorkerNetworkPolicy(
            pkg,
            this.origin,
            this.allowedOrigins,
            this.offlineOnly,
          );
          if (!pkgCheck.allowed) {
            throw new ControlLabBridgeError(
              "IMPORT_UNTRUSTED_CODE",
              pkgCheck.reason ?? "Pacote externo não autorizado.",
              { parameters: { package: pkg } },
            );
          }
        }
      }

      let downloadMs = 0;
      let initPyodideMs = 0;
      let importPackagesMs = 0;

      if (this.pyodideLoader) {
        const t0 = nowMs();
        const loaded = await this.pyodideLoader({
          indexURL: indexCheck.resolvedUrl,
          packages,
        });
        const t1 = nowMs();
        this.pyodide = loaded.pyodide;
        this.libVersions = { ...loaded.libVersions };
        downloadMs = loaded.downloadMs ?? 0;
        initPyodideMs = loaded.initMs ?? Math.max(0.01, t1 - t0);
        importPackagesMs = loaded.importMs ?? 0;

      } else {
        // Verifica loader global em navegador se loadPyodide foi pré-carregado
        const globalLoader = (
          globalThis as {
            loadPyodide?: (opts: { indexURL: string }) => Promise<PyodideInterfaceLike>;
          }
        ).loadPyodide;
        if (typeof globalLoader === "function") {
          const t0 = nowMs();
          this.pyodide = await globalLoader({ indexURL: indexCheck.resolvedUrl });
          const t1 = nowMs();
          initPyodideMs = t1 - t0;
          if (this.pyodide.loadPackage) {
            const t2 = nowMs();
            await this.provisionPackages(this.pyodide, packages);
            importPackagesMs = nowMs() - t2;
          }
        } else {
          // Worker module não herda loadPyodide da janela: carregar o módulo local.
          // indexURL e packages já foram validados contra a política de origem.
          let loaderModule: { loadPyodide?: (opts: { indexURL: string }) => Promise<PyodideInterfaceLike> };
          try {
            loaderModule = await import(new URL("pyodide.mjs", indexCheck.resolvedUrl).href);
          } catch (cause: unknown) {
            throw new ControlLabBridgeError("SOLVER_UNAVAILABLE", "Runtime Pyodide local indisponível; nenhum resultado científico será simulado.", {
              parameters: { indexURL: indexCheck.resolvedUrl },
              next_step: "Provisione pyodide.mjs, Wasm e wheels locais antes de inicializar o Worker.",
              cause,
            });
          }
          if (typeof loaderModule.loadPyodide !== "function") {
            throw new ControlLabBridgeError("SOLVER_UNAVAILABLE", "Módulo local sem loadPyodide().");
          }
          const start = nowMs();
          this.pyodide = await loaderModule.loadPyodide({ indexURL: indexCheck.resolvedUrl });
          initPyodideMs = nowMs() - start;
          if (typeof this.pyodide.loadPackage !== "function") {
            throw new ControlLabBridgeError("SOLVER_UNAVAILABLE", "Runtime sem loadPackage(): pacote científico não provisionado.");
          }
          const importStart = nowMs();
          await this.provisionPackages(this.pyodide, packages);
          importPackagesMs = nowMs() - importStart;
        }
      }

      if (this.pyodide === null) {
        throw new ControlLabBridgeError("SOLVER_UNAVAILABLE", "Loader não forneceu runtime Pyodide.");
      }
      if (typeof SharedArrayBuffer !== "undefined" && this.pyodide.setInterruptBuffer) {
        try {
          this.interruptBuffer = new Uint8Array(new SharedArrayBuffer(1));
          this.pyodide.setInterruptBuffer(this.interruptBuffer);
        } catch {
          this.interruptBuffer = null;
        }
      }
      if (typeof this.pyodide.version === "string") {
        this.libVersions.pyodide = this.pyodide.version;
      }
      const capabilityRequest: RpcRequest = {
        api_version: RPC_API_VERSION,
        request_id: `capabilities-${generateUuid()}`,
        project_id: "runtime-capabilities",
        project_revision: 0,
        operation: "core.capabilities",
        payload: {}, options: {}, timeout_policy: { hard_timeout_ms: msg.config?.initTimeoutMs ?? 120000 },
      };
      const observed = validateRpcResponse(await this.executeOperation(capabilityRequest, {}, new AbortController().signal));
      if (observed.status !== "success" || !Array.isArray(observed.result?.supported_operations) ||
          !observed.result.supported_operations.every((op) => typeof op === "string" && /^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$/.test(op))) {
        throw new ControlLabBridgeError("SOLVER_UNAVAILABLE", "Dispatcher Python não confirmou suas capacidades.");
      }
      this.pythonOperations = observed.result.supported_operations as string[];
      this.libVersions = { ...this.libVersions, ...observed.provenance.lib_versions };
      this.initialized = true;
      this.emit({
        kind: "init_ok",
        msg_id: msg.msg_id,
        worker_id: this.workerId,
        store_instance_id: this.modelStore.storeInstanceId,
        capabilities: this.getCapabilities(),
        timings: {
          download_ms: downloadMs,
          init_pyodide_ms: initPyodideMs,
          import_packages_ms: importPackagesMs,
        },
      });
    } catch (err: unknown) {
      this.initialized = false;
      this.pyodide = null;
      this.pythonOperations = [];
      this.libVersions = {};
      this.interruptBuffer = null;
      this.pyproxyRegistry.destroyAll();
      const bridgeErr = err instanceof ControlLabBridgeError ? err : new ControlLabBridgeError(
        "SOLVER_UNAVAILABLE", err instanceof Error ? err.message : String(err), { cause: err },
      );
      this.emit({
        kind: "init_error",
        msg_id: msg.msg_id,
        error: bridgeErr.typedError,
      });
    }
  }

  private handleCancel(
    msg: Extract<WorkerInboundMessage, { kind: "cancel" }>,
  ): void {
    const active = this.activeRequests.get(msg.request_id);
    if (!active) {
      return;
    }
    if (active.interrupt) {
      // Byte 1 survives Pyodide's consumption of SIGINT from byte 0.
      Atomics.store(active.interrupt, 1, 1);
      Atomics.store(active.interrupt, 0, 2);
    } else if (this.interruptBuffer && this.activePythonRequest === msg.request_id) {
      this.interruptBuffer[0] = 2; // SIGINT cooperativo Pyodide
    }
    active.abortController.abort();
  }

  private handleRegisterObject(
    msg: Extract<WorkerInboundMessage, { kind: "register_object" }>,
  ): void {
    try {
      if (msg.pin_project) {
        this.modelStore.pinProject(msg.project_id);
      }
      const stored = this.modelStore.put(
        msg.project_id,
        msg.object_id,
        msg.revision,
        msg.value,
        { kind: msg.object_kind },
      );
      this.emit({
        kind: "control_ok",
        msg_id: msg.msg_id,
        data: {
          store_instance_id: this.modelStore.storeInstanceId,
          project_id: stored.project_id,
          object_id: stored.object_id,
          revision: stored.revision,
          byte_size: stored.byte_size,
        },
      });
    } catch (err: unknown) {
      const bErr = toBridgeError(err);
      this.emit({
        kind: "control_error",
        msg_id: msg.msg_id,
        error: bErr.typedError,
      });
    }
  }

  private handleGetObject(
    msg: Extract<WorkerInboundMessage, { kind: "get_object" }>,
  ): void {
    try {
      const found = this.modelStore.get(
        msg.project_id,
        msg.object_id,
        msg.revision,
      );
      this.emit({
        kind: "control_ok",
        msg_id: msg.msg_id,
        data: {
          found: found !== null,
          entry: found,
        },
      });
    } catch (err: unknown) {
      const bErr = toBridgeError(err);
      this.emit({
        kind: "control_error",
        msg_id: msg.msg_id,
        error: bErr.typedError,
      });
    }
  }

  private handleRehydrateSnapshot(
    msg: Extract<WorkerInboundMessage, { kind: "rehydrate_snapshot" }>,
  ): void {
    try {
      let restoredObjects = 0;
      const restoredProjects: string[] = [];
      for (const snap of msg.snapshots) {
        restoredObjects += this.modelStore.rehydrateFromIndexedDBSnapshot(
          snap,
          { pinProject: msg.pin_projects ?? true },
        );
        restoredProjects.push(snap.project_id);
      }
      this.emit({
        kind: "control_ok",
        msg_id: msg.msg_id,
        data: {
          store_instance_id: this.modelStore.storeInstanceId,
          restored_objects: restoredObjects,
          restored_projects: restoredProjects,
        },
      });
    } catch (err: unknown) {
      const bErr = toBridgeError(err);
      this.emit({
        kind: "control_error",
        msg_id: msg.msg_id,
        error: bErr.typedError,
      });
    }
  }

  private handleExportSnapshot(
    msg: Extract<WorkerInboundMessage, { kind: "export_snapshot" }>,
  ): void {
    try {
      const snap: WorkerModelStoreSnapshot = this.modelStore.exportSnapshot(
        msg.project_id,
      );
      this.emit({
        kind: "control_ok",
        msg_id: msg.msg_id,
        data: { snapshot: snap },
      });
    } catch (err: unknown) {
      const bErr = toBridgeError(err);
      this.emit({
        kind: "control_error",
        msg_id: msg.msg_id,
        error: bErr.typedError,
      });
    }
  }

  private async handleRpcRequest(
    msg: Extract<WorkerInboundMessage, { kind: "rpc_request" }>,
  ): Promise<void> {
    const rawReq = msg.request as unknown;
    const reqMeta = isPlainObject(rawReq) ? rawReq : {};
    const fallbackReqId =
      typeof reqMeta.request_id === "string" && reqMeta.request_id.length > 0
        ? reqMeta.request_id
        : "invalid-request";
    const fallbackProjectId =
      typeof reqMeta.project_id === "string" && reqMeta.project_id.length > 0
        ? reqMeta.project_id
        : "unknown-project";
    const fallbackRevision =
      typeof reqMeta.project_revision === "number" &&
      Number.isInteger(reqMeta.project_revision) &&
      reqMeta.project_revision >= 0
        ? reqMeta.project_revision
        : 0;

    let request: RpcRequest;
    try {
      request = validateRpcRequest(rawReq);
    } catch (err: unknown) {
      const bErr = toBridgeError(err);
      this.emit({
        kind: "rpc_response",
        response: buildFailureRpcResponse({
          request_id: fallbackReqId,
          project_id: fallbackProjectId,
          project_revision: fallbackRevision,
          code: bErr.code,
          message: bErr.message,
          parameters: bErr.typedError.parameters,
          next_step: bErr.typedError.next_step,
          lib_versions: this.libVersions,
        }),
        timings: { execution_ms: 0, bridge_serialize_ms: 0 },
      });
      return;
    }

    const tsModeling = isTsModelingOperation(request.operation);
    const experiment = request.operation === EXPERIMENT_OPERATIONS.run;
    const mimoRobust = isMimoRobustOperation(request.operation);
    const reportsProgress = tsModeling || experiment || mimoRobust;
    const shared = msg.interrupt_buffer;
    const interrupt = (reportsProgress || isOptimalControlOperation(request.operation)) && typeof SharedArrayBuffer !== "undefined" &&
      shared instanceof SharedArrayBuffer && shared.byteLength === 2 ? new Uint8Array(shared) : undefined;
    const abortController = new AbortController();
    this.activeRequests.set(request.request_id, {
      abortController,
      projectId: request.project_id,
      projectRevision: request.project_revision,
      interrupt,
    });
    this.modelStore.pinProject(request.project_id);

    const execStart = nowMs();
    const cancelled = () => abortController.signal.aborted || (interrupt !== undefined && Atomics.load(interrupt, 1) !== 0);
    const progress = (stage: WorkerTsModelingProgressMessage["progress"]["stage"]) => {
      this.emit({
        type: mimoRobust ? "mimo_robust_progress" : experiment ? "experiment_progress" : "ts_modeling_progress",
        request_id: request.request_id,
        progress: { stage, elapsed_ms: Math.max(0, nowMs() - execStart) },
      });
    };
    try {
      if (reportsProgress) {
        progress("validating");
        if (tsModeling) checkTsModelingEnvelope(request.operation, request.payload);
        // Give the Worker queue a task boundary to process a cancellation
        // before synchronous NumPy/SciPy dispatch, even without shared memory.
        await delayWithSignal(1, abortController.signal);
        if (cancelled()) throw new ControlLabBridgeError("CANCELLED", "Solicitação cancelada antes do cálculo.");
      }
      const simError = request.options.__simulate_error;
      if (typeof simError === "string") {
        throw new ControlLabBridgeError(
          simError as ErrorCategory,
          `Falha simulada pelo Worker (${simError}).`,
          { parameters: { simulated: true, operation: request.operation } },
        );
      }

      if (typeof request.options.__delay_ms === "number" && request.options.__delay_ms > 0) {
        await delayWithSignal(request.options.__delay_ms, abortController.signal);
      }

      // Reidratar buffers binários transferíveis recebidos via postMessage.
      // Blocos esparsos empacotados (F_k_packed) preservam BufferTensorRef e seguem
      // zero-copy como Uint8Array -> Pyodide memoryview no envelope `buffers`.
      let resolvedPayload: Record<string, unknown> = structuredClone(
        request.payload,
      );
      let dispatchRequest: RpcRequest = request;
      const packedBuffers: Record<string, Uint8Array> = {};
      if (msg.buffers) {
        const packedRefIds = new Set<string>();
        collectPackedSparseBufferRefs(resolvedPayload, packedRefIds);
        const rehydratedTensors: Record<string, unknown> = {};
        for (const [refName, wireBuf] of Object.entries(msg.buffers)) {
          if (packedRefIds.has(refName) || wireBuf.packed_sparse === true) {
            validateWireBinaryBuffer(wireBuf);
            packedBuffers[refName] = new Uint8Array(wireBuf.buffer);
          } else {
            rehydratedTensors[refName] = rehydrateBinaryBufferToTensor(wireBuf);
          }
        }
        if (Object.keys(rehydratedTensors).length > 0) {
          replaceBufferRefsInObject(resolvedPayload, rehydratedTensors);
        }
      }
      if (containsExtractablePackedSparse(resolvedPayload)) {
        const extractedInline = extractTensorsToBinaryBuffers(
          resolvedPayload,
          `${request.request_id}-packed`,
          { packedSparseOnly: true },
        );
        resolvedPayload = extractedInline.replaced;
        dispatchRequest = {
          ...request,
          payload: extractedInline.replaced,
        };
        for (const [refName, wireBuf] of Object.entries(extractedInline.buffers)) {
          packedBuffers[refName] = new Uint8Array(wireBuf.buffer);
        }
      }

      const canonicalPayload = materializePayloadReferences(dispatchRequest, resolvedPayload, this.modelStore);
      if (request.operation === TS_MODELING_OPERATIONS.exportTsDerivationScript) {
        checkTsModelingEnvelope(request.operation, canonicalPayload);
      }

      const rawResult = await this.executeOperation(
        dispatchRequest,
        canonicalPayload,
        abortController.signal,
        packedBuffers,
        interrupt,
        reportsProgress ? () => progress("computing") : undefined,
        adaptiveDeadlineCheck(dispatchRequest, canonicalPayload, execStart, msg.soft_deadline_at_ms),
      );
      if (cancelled()) throw new ControlLabBridgeError("CANCELLED", "Solicitação cancelada durante o cálculo.");

      const tSer0 = nowMs();
      const parsedResponse = validateRpcResponse(rawResult);
      if (parsedResponse.request_id !== request.request_id || parsedResponse.project_id !== request.project_id || parsedResponse.project_revision !== request.project_revision) {
        throw new ControlLabBridgeError("VALIDATION_ERROR", "Dispatcher retornou identidade/revisão divergente da requisição.");
      }
      checkExperimentResponse(dispatchRequest, parsedResponse);
      const validResponse: RpcResponse = { ...parsedResponse, diagnostics: {
        ...parsedResponse.diagnostics,
        worker_id: this.workerId,
        store_instance_id: this.modelStore.storeInstanceId,
      } };
      const tSer1 = nowMs();
      const execElapsed = Math.max(0, tSer0 - execStart);
      const serElapsed = Math.max(0, tSer1 - tSer0);

      if (reportsProgress && (validResponse.status === "success" || validResponse.status === "warning")) {
        progress("completed");
      }

      if (
        request.options.return_binary_buffers === true &&
        validResponse.result !== null
      ) {
        const extractedOut = extractTensorsToBinaryBuffers(
          validResponse.result,
          request.request_id,
        );
        const binaryResp: RpcResponse = {
          ...validResponse,
          result: extractedOut.replaced,
        };
        this.emit(
          {
            kind: "rpc_response",
            response: binaryResp,
            buffers: extractedOut.buffers,
            timings: {
              execution_ms: execElapsed,
              bridge_serialize_ms: serElapsed,
            },
          },
          extractedOut.transferList,
        );
      } else {
        this.emit({
          kind: "rpc_response",
          response: validResponse,
          timings: {
            execution_ms: execElapsed,
            bridge_serialize_ms: serElapsed,
          },
        });
      }
    } catch (err: unknown) {
      const bErr = toBridgeError(err);
      const failResp = buildFailureRpcResponse({
        request_id: request.request_id,
        project_id: request.project_id,
        project_revision: request.project_revision,
        code: cancelled() ? "CANCELLED" : bErr.code,
        message: cancelled()
          ? `Requisição '${request.request_id}' cancelada no Worker.`
          : bErr.message,
        parameters: bErr.typedError.parameters,
        next_step: bErr.typedError.next_step,
        details: bErr.typedError.details,
        algorithm: request.operation,
        lib_versions: this.libVersions,
      });
      this.emit({
        kind: "rpc_response",
        response: failResp,
        timings: {
          execution_ms: Math.max(0, nowMs() - execStart),
          bridge_serialize_ms: 0,
        },
      });
    } finally {
      this.activeRequests.delete(request.request_id);
    }
  }

  private async executeOperation(
    request: RpcRequest,
    resolvedPayload: Record<string, unknown>,
    signal: AbortSignal,
    packedBuffers?: Record<string, Uint8Array>,
    interrupt?: Uint8Array,
    onCompute?: () => void,
    gridDeadlineCheck?: () => boolean,
  ): Promise<RpcResponse> {
    // Dispatch uses one Python interpreter, progress callback, signal buffer
    // and proxy registry. Own them through the entire invocation and cleanup.
    const previous = this.pythonQueue;
    let release = () => {};
    this.pythonQueue = new Promise<void>((resolve) => { release = resolve; });
    await previous;
    this.activePythonRequest = request.request_id;
    if (this.interruptBuffer) Atomics.store(this.interruptBuffer, 0, 0);
    try {
      if (!signal.aborted && (!interrupt || Atomics.load(interrupt, 1) === 0)) {
        onCompute?.();
      }
      const optimalSolve = request.operation === OPTIMAL_CONTROL_OPERATIONS.solve;
      if (optimalSolve || request.operation === "io.import_ctrlab") this.optimalControlLease = null;
      if (request.operation === OPTIMAL_CONTROL_OPERATIONS.rollout ||
          request.operation === OPTIMAL_CONTROL_OPERATIONS.valueView) {
        const lease = this.optimalControlLease;
        if (!lease || lease.token !== resolvedPayload.solution_token || lease.projectId !== request.project_id ||
          lease.revision !== request.project_revision) {
          throw new ControlLabBridgeError("VALIDATION_ERROR", "Resultado sem síntese ativa para esta revisão. Recalcule.", {
            parameters: { field: "solution_token", requires_recalculation: true },
          });
        }
      }
      if (isOptimalPostTrainingOperation(request.operation) && Object.hasOwn(resolvedPayload, "engine")) {
        throw new ControlLabBridgeError("VALIDATION_ERROR", "A inspeção pós-treino não seleciona motor de síntese.", {
          parameters: { field: "engine" },
        });
      }
      if (isOptimalControlOperation(request.operation)) {
        const problem = resolvedPayload.problem;
        const target = isPlainObject(problem) ? problem.target : undefined;
        if (isPlainObject(target) && target.kind === "point_lqr") {
          const states = isPlainObject(problem) ? problem.states : undefined;
          const point = target.point;
          const references = target.constant_references;
          const invalidField = !Array.isArray(states) || !Array.isArray(point) ||
            point.length !== states.length || !point.every(x => typeof x === "number" && Number.isFinite(x))
            ? "point"
            : Object.hasOwn(target, "constant_references") && (!Array.isArray(references) ||
                references.length > states.length || !references.every(name => typeof name === "string"))
              ? "constant_references"
              : Object.hasOwn(target, "terminal_value") && target.terminal_value !== "zero" &&
                  target.terminal_value !== "quadratic"
                ? "terminal_value"
                : Object.hasOwn(target, "use_local_lqr") && typeof target.use_local_lqr !== "boolean"
                  ? "use_local_lqr" : undefined;
          if (invalidField) {
            throw new ControlLabBridgeError("VALIDATION_ERROR", "Configuração inválida do alvo por ponto.", {
              parameters: { field: `target.${invalidField}` },
            });
          }
        }
      }
      if (isMeshlessOperation(request.operation)) {
        const problem = resolvedPayload.problem;
        if (!isPlainObject(problem) || !Array.isArray(problem.states) ||
          problem.states.length < 6 || problem.states.length > 20) {
          throw new ControlLabBridgeError("VALIDATION_ERROR", "O modo sem malha aceita de 6 a 20 estados.", {
            parameters: { field: "problem.states" },
          });
        }
        const method = problem.training_method;
        const direct = method === "direct_gpi";
        const harmonicVi = method === "harmonic_vi";
        const failTraining = (field: string, message: string): never => {
          throw new ControlLabBridgeError("VALIDATION_ERROR", message, { parameters: { field } });
        };
        if (Object.hasOwn(problem, "training_method") && method !== "gpi" && !direct && !harmonicVi) {
          failTraining("training_method", "Informe gpi, direct_gpi ou harmonic_vi.");
        }
        const { legacyMaxActions, directMaxActions, directBlockSizes } = MESHLESS_TRAINING_LIMITS;
        const maxActions = direct || harmonicVi ? directMaxActions : legacyMaxActions;
        if (Array.isArray(problem.actions) && (problem.actions.length < 1 || problem.actions.length > maxActions)) {
          failTraining("actions", `Declare de 1 a ${maxActions} ações.`);
        }
        if (direct || harmonicVi) {
          if (direct && Object.hasOwn(problem, "use_gauss_newton") && problem.use_gauss_newton !== false) {
            failTraining("use_gauss_newton", "Gauss–Newton não se aplica ao GPI direto.");
          }
          const training = problem.training;
          if (isPlainObject(training)) {
            if (Object.hasOwn(training, "warmup") && training.warmup !== 0) {
              failTraining("training.warmup", "Este método não usa aquecimento.");
            }
            if (direct && Object.hasOwn(training, "block_size") && training.block_size !== directBlockSizes[0] &&
                training.block_size !== directBlockSizes[1]) {
              failTraining("training.block_size", "O GPI direto exige bloco de 1 ou 5 épocas.");
            }
          }
        }
        if (Object.hasOwn(problem, "actor_loss")) {
          if (!harmonicVi) failTraining("actor_loss", "A perda configurável é exclusiva da VI harmônica.");
          const invalid = invalidMeshlessActorLossField(problem.actor_loss);
          if (invalid) failTraining(invalid, "Configuração inválida da perda do ator.");
        }
        if ((request.operation === MESHLESS_OPERATIONS.prepare || request.operation === MESHLESS_OPERATIONS.train) &&
          Object.hasOwn(resolvedPayload, "phase")) {
          const phase = resolvedPayload.phase;
          if (!harmonicVi || (phase !== "critic" && phase !== "actor")) {
            failTraining("phase", "As etapas critic e actor são exclusivas da VI harmônica.");
          }
          const hasWeights = Object.hasOwn(resolvedPayload, "weights");
          if ((phase === "critic" && hasWeights) ||
            (phase === "actor" && request.operation === MESHLESS_OPERATIONS.train && !hasWeights)) {
            failTraining("weights", phase === "critic"
              ? "O treino do crítico não recebe pesos."
              : "Treine o crítico antes do ator e informe o snapshot obtido.");
          }
        }
        if (harmonicVi && request.operation === MESHLESS_OPERATIONS.train && Object.hasOwn(resolvedPayload, "weights")) {
          const weights = resolvedPayload.weights;
          if (!isPlainObject(weights)) {
            failTraining("weights", "Informe o snapshot do crítico a reutilizar.");
          } else {
            for (const field of ["critic_config_hash", "critic_weights_hash"] as const) {
              const hash = weights[field];
              if (typeof hash !== "string" || !/^[a-f0-9]{64}$/.test(hash)) {
                failTraining(`weights.${field}`, "A assinatura do crítico deve ser um SHA-256 hexadecimal.");
              }
            }
          }
        }
        for (const field of ["actor_hidden_layers", "critic_hidden_layers"] as const) {
          if (Object.hasOwn(problem, field) && !isMeshlessHiddenLayers(problem[field])) {
            const { maxHiddenLayers, maxHiddenWidth } = MESHLESS_ARCHITECTURE_LIMITS;
            throw new ControlLabBridgeError("VALIDATION_ERROR",
              `Informe de 1 a ${maxHiddenLayers} camadas ocultas, com 1 a ${maxHiddenWidth} neurônios por camada.`, {
                parameters: { field },
              });
          }
        }
        const battery = problem.test_battery;
        if (isPlainObject(battery)) {
          const { action_selection: selection, action_points: points } = battery;
          const { maxJointActions, defaultActionPoints, actionPoints } = MESHLESS_BATTERY_ACTION_LIMITS;
          if (Object.hasOwn(battery, "action_selection") && selection !== "actor" && selection !== "enumeration") {
            throw new ControlLabBridgeError("VALIDATION_ERROR", "Selecione ator ou enumeração.", {
              parameters: { field: "test_battery.action_selection" },
            });
          }
          if (Object.hasOwn(battery, "action_points") && points !== actionPoints[0] && points !== actionPoints[1]) {
            throw new ControlLabBridgeError("VALIDATION_ERROR", "Informe 3 ou 5 pontos por atuador.", {
              parameters: { field: "test_battery.action_points" },
            });
          }
          if (selection === "enumeration" && Array.isArray(problem.actions)) {
            const pointsPerAction = points === actionPoints[1] ? points : defaultActionPoints;
            const jointActions = pointsPerAction ** problem.actions.length;
            if (jointActions > maxJointActions) {
              throw new ControlLabBridgeError("RESOURCE_LIMIT", "A enumeração excede o limite de ações conjuntas.", {
                parameters: { field: "test_battery.action_points", ...(Number.isSafeInteger(jointActions) ? { joint_actions: jointActions } : {}), max_joint_actions: maxJointActions },
              });
            }
          }
        }
      }
      let result:RpcResponse;
      if(request.operation===MESHLESS_WEBGPU_OPERATIONS.prepare||request.operation===MESHLESS_WEBGPU_OPERATIONS.train){
        if(Object.keys(resolvedPayload).length!==1||!isPlainObject(resolvedPayload.problem)||Object.keys(packedBuffers??{}).length!==0){
          throw new ControlLabBridgeError("VALIDATION_ERROR","WebGPU experimental aceita somente o problema completo.");
        }
      }
      if(request.operation===MESHLESS_WEBGPU_OPERATIONS.train){
        if(this.pyodide===null)throw new ControlLabBridgeError("SOLVER_UNAVAILABLE","Runtime científico indisponível.");
        const canonical={...request,payload:resolvedPayload};
        const prepared=validateRpcResponse(await this.executePython({...canonical,operation:MESHLESS_WEBGPU_OPERATIONS.prepare},
          resolvedPayload,signal,undefined,interrupt));
        const {trainExplicitWebGpu}=await import("./optimal_webgpu_product_train.ts");
        result=await trainExplicitWebGpu(this.pyodide,this.pyproxyRegistry,canonical,prepared,signal,
          this.modelStore.getStats().max_bytes,interrupt,(completed,total)=>{
            if(!signal.aborted&&(!interrupt||Atomics.load(interrupt,1)===0)){
              this.emit({type:"meshless_progress",request_id:request.request_id,progress:{kind:"meshless_train",completed,total}});
            }
          });
      } else result = await this.executePython(request, resolvedPayload, signal, packedBuffers, interrupt, gridDeadlineCheck);
      if (optimalSolve && !signal.aborted && (!interrupt || Atomics.load(interrupt, 1) === 0)) {
        const validated = validateRpcResponse(result);
        const token = optimalControlToken(validated);
        if (token && validated.request_id === request.request_id && validated.project_id === request.project_id &&
          validated.project_revision === request.project_revision) {
          this.optimalControlLease = { token, projectId: request.project_id, revision: request.project_revision };
        }
      }
      if (this.pyproxyRegistry.activeProxies !== 0) {
        throw new ControlLabBridgeError("INTERNAL_ERROR", "PyProxy ativo residual detectado após término de execução RPC.");
      }
      return result;
    } finally {
      try {
        this.pyproxyRegistry.destroyAll();
      } finally {
        this.activePythonRequest = null;
        release();
      }
    }
  }

  private async executePython(
    request: RpcRequest,
    resolvedPayload: Record<string, unknown>,
    signal: AbortSignal,
    packedBuffers?: Record<string, Uint8Array>,
    interrupt?: Uint8Array,
    gridDeadlineCheck?: () => boolean,
  ): Promise<RpcResponse> {
    if (signal.aborted || (interrupt && Atomics.load(interrupt, 1) !== 0)) {
      throw new ControlLabBridgeError(
        "CANCELLED",
        "Execução abortada antes de invocar o motor.",
      );
    }

    // Se há runtime Pyodide configurado, executa sempre sob PyProxyRegistry + withPyProxy
    if (this.pyodide !== null) {
      const py = this.pyodide;
      if (request.operation === TS_MODELING_OPERATIONS.deriveTsTpmt) {
        await this.checkNamedTpmtResampling(py, resolvedPayload);
      }
      return withPyProxy(
        this.pyproxyRegistry,
        async () => {
          // Nunca executa JSON como código Python: sem toPy não há ponte segura.
          if (typeof py.toPy !== "function") {
            throw new ControlLabBridgeError(
              "SOLVER_UNAVAILABLE",
              "Runtime Pyodide sem toPy(): ponte de dados segura indisponível.",
              { parameters: { operation: request.operation } },
            );
          }
          const hasPackedBuffers =
            packedBuffers !== undefined && Object.keys(packedBuffers).length > 0;
          return py.toPy(
            hasPackedBuffers
              ? { request, payload: resolvedPayload, buffers: packedBuffers }
              : { request, payload: resolvedPayload },
          );
        },
        async (proxy, abortSig) => {
          if (abortSig?.aborted) {
            throw new ControlLabBridgeError("CANCELLED", "Cancelado durante ponte PyProxy.");
          }
          // Contrato do entrypoint Python (ver PyRpcEntrypointModuleLike):
          // módulo F1 `control_lab.core.rpc` com `dispatch(input: dict) -> dict`.
          // Os dados trafegam apenas como PyProxy (toPy), nunca como código.
          if (typeof py.pyimport !== "function") {
            throw new ControlLabBridgeError(
              "SOLVER_UNAVAILABLE",
              `Runtime Pyodide sem pyimport(): entrypoint '${PY_RPC_ENTRYPOINT_MODULE}.${PY_RPC_ENTRYPOINT_FUNCTION}' inacessível.`,
              { parameters: { module: PY_RPC_ENTRYPOINT_MODULE } },
            );
          }
          const installProgressCallback =
            request.operation === "optimization.solve" &&
            py.globals !== undefined &&
            typeof py.runPythonAsync === "function";

          let outRaw: unknown;
          let mod: PyRpcEntrypointModuleLike | undefined;
          let dispatch: PyRpcDispatchLike | undefined;
          let kernelMap: PyProxyLike | undefined;
          let gridMap: PyProxyLike | undefined;
          let scientificBridge: Awaited<ReturnType<OptimalRustDispatcher["openScientificBridge"]>>;
          let gridBridge: Awaited<ReturnType<OptimalRustDispatcher["openGridBridge"]>>;
          let kernelBridge: Awaited<ReturnType<OptimalRustDispatcher["openMeshlessBridge"]>>;
          try {
            const problem = resolvedPayload.problem;
            // This raw check only avoids loading Wasm on known Python-only paths.
            // Python validates the problem and makes the final dispatch decision.
            const explicitStages = resolvedPayload.engine === "rust_wasm" && isOptimalControlOperation(request.operation) &&
              !isOptimalPostTrainingOperation(request.operation);
            const task = { taskId: request.request_id, signal: { get aborted() {
              return signal.aborted || (interrupt !== undefined && Atomics.load(interrupt, 1) !== 0);
            } } };
            const autoCandidate = resolvedPayload.engine === "auto" &&
              isPlainObject(problem) && problem.training_method === "harmonic_vi" &&
              !(isPlainObject(problem.target) && problem.target.kind === "point_lqr");
            const meshlessRust = (request.operation === MESHLESS_OPERATIONS.train ||
              request.operation === MESHLESS_OPERATIONS.prepare) &&
              (resolvedPayload.engine === "rust_wasm" || autoCandidate);
            const explicitPointTrain = explicitStages && request.operation === MESHLESS_OPERATIONS.train &&
              isPlainObject(problem) && isPlainObject(problem.target) && problem.target.kind === "point_lqr";
            const trainingMethod = isPlainObject(problem) ? problem.training_method : undefined;
            const pointVi = explicitPointTrain && trainingMethod === "harmonic_vi";
            // Only explicit point VI TRAIN can open a joint or refit domain bridge.
            // F1 decides from normalized phase, signature and active loss terms.
            const pointViIntent = pointVi ? pointViTrainIntent(resolvedPayload) : undefined;
            const pointRefitAttempted = pointViIntent === "refit";
            const pointJointAttempted = pointViIntent === "joint";
            // Legacy conventional GPI payloads omit the method; F1 confirms the normalized route.
            const pointGpiAttempted = explicitPointTrain && resolvedPayload.phase === undefined &&
              (trainingMethod === undefined || trainingMethod === "gpi");
            const pointDirectAttempted = explicitPointTrain && resolvedPayload.phase === undefined &&
              trainingMethod === "direct_gpi";
            const allowDomain = pointViIntent === "critic" || pointRefitAttempted || pointJointAttempted ||
              pointGpiAttempted || pointDirectAttempted;
            // Only constant internal names are interpolated into the trusted Python adapter.
            const conventionalGnAttempted = wantsExplicitConventionalGnBatches(request.operation, resolvedPayload);
            const pointIntent = pointJointAttempted ? ", point_joint_vi_attempted=True"
              : pointRefitAttempted ? ", point_refit_rb_attempted=True"
              : pointGpiAttempted ? ", point_gpi_attempted=True"
              : pointDirectAttempted ? ", point_direct_gpi_attempted=True" : "";
            const meshlessIntent = pointIntent +
              (conventionalGnAttempted ? ", conventional_gn_batches_attempted=True" : "");
            if (meshlessRust && py.globals?.delete) {
              kernelBridge = await this.optimalRust.openMeshlessBridge(task, !explicitStages, allowDomain);
              if (kernelBridge) {
                py.globals.set("_cl_meshless_bridge", kernelBridge);
                kernelMap = (await py.runPythonAsync(MESHLESS_WASM_PYTHON_ADAPTER)) as PyProxyLike;
              }
            }
            const adaptiveGrid = isPlainObject(problem) && isPlainObject(problem.grid) && problem.grid.kind === "adaptive";
            const pointGrid = isPlainObject(problem) && isPlainObject(problem.target) && problem.target.kind === "point_lqr";
            const gridRust = request.operation === OPTIMAL_CONTROL_OPERATIONS.solve &&
              (resolvedPayload.engine === "rust_wasm" || (resolvedPayload.engine === "auto" && !pointGrid)) &&
              isPlainObject(problem) && isPlainObject(problem.grid) &&
              (problem.grid.kind === undefined || problem.grid.kind === "uniform" || adaptiveGrid);
            if (gridRust) {
              // Point targets use the advance ABI; Python reassembles stencils for their terminal geometry.
              gridBridge = py.globals?.delete
                ? await this.optimalRust.openGridBridge(task, adaptiveGrid || pointGrid)
                : undefined;
              if (gridBridge && py.globals) {
                py.globals.set("_cl_grid_bridge", gridBridge);
                gridMap = (await py.runPythonAsync(GRID_WASM_PYTHON_ADAPTER)) as PyProxyLike;
              } else {
                gridMap = py.toPy?.(adaptiveGrid ? { adaptive_attempted: true } : { uniform_attempted: true }) as PyProxyLike;
              }
            }
            if (explicitStages) {
              scientificBridge = py.globals?.delete ? await this.optimalRust.openScientificBridge(task) : undefined;
              const marker = { stages_attempted: true,
                ...(pointRefitAttempted ? { point_refit_rb_attempted: true } : {}),
                ...(pointJointAttempted ? { point_joint_vi_attempted: true } : {}),
                ...(pointGpiAttempted ? { point_gpi_attempted: true } : {}),
                ...(pointDirectAttempted ? { point_direct_gpi_attempted: true } : {}),
                ...(conventionalGnAttempted ? { conventional_gn_batches_attempted: true } : {}),
                ...(gridRust && !gridBridge ? adaptiveGrid ? { adaptive_attempted: true } : { uniform_attempted: true } : {}) };
              if (scientificBridge && py.globals) {
                const discard = async (source: string) => {
                  const proxy = await py.runPythonAsync(source) as PyProxyLike | undefined;
                  proxy?.destroy?.();
                };
                py.globals.set("_cl_scientific_bridge", scientificBridge);
                await discard(SCIENTIFIC_WASM_PYTHON_ADAPTER);
                if (!kernelBridge) await discard("_cl_meshless_kernels = {}");
                await discard(STAGE_KERNELS_PYTHON_ADAPTER);
                const flags = gridRust && !gridBridge
                  ? adaptiveGrid ? ", adaptive_attempted=True" : ", uniform_attempted=True" : "";
                if (isMeshlessOperation(request.operation)) {
                  // Runtime checks the real Wasm ABI when it opens these bridges.
                  // F1 alone selects C/R+B+C from validated weights and checks
                  // the literal private marker and the complete kernel group.
                  const cIntent = pointRefitAttempted && pointCRefitCapability(kernelBridge, scientificBridge) === 1
                    ? ", point_refit_c_attempted=True, point_refit_c_version=1" : "";
                  // D/RBCD uses its own private capability version. The
                  // trajectory fusion is optional; F1 validates the exact
                  // selected loss terms and completed D work by stage.
                  const dIntent = pointRefitAttempted && pointDRefitCapability(kernelBridge, scientificBridge) === 1
                    ? ", point_refit_d_attempted=True, point_refit_d_version=1" : "";
                  // E/RBCDE has its own v1 marker derived solely from live
                  // bridges. F1 validates the terms and score-specific work;
                  // neither an auxiliary stage nor a payload field can attest it.
                  const eIntent = pointRefitAttempted && pointERefitCapability(kernelBridge, scientificBridge) === 1
                    ? ", point_refit_e_attempted=True, point_refit_e_version=1" : "";
                  const jointVersion = pointJointAttempted && pointJointViCapability(kernelBridge, scientificBridge) === 1
                    ? ", point_joint_vi_version=1" : "";
                  kernelMap?.destroy?.();
                  kernelMap = undefined;
                  kernelMap = (await py.runPythonAsync(
                    `dict(_cl_meshless_kernels, **_cl_stage_kernels, stages_attempted=True${meshlessIntent}${cIntent}${dIntent}${eIntent}${jointVersion})`,
                  )) as PyProxyLike;
                } else {
                  gridMap?.destroy?.();
                  gridMap = undefined;
                  const base = gridBridge ? "_cl_grid_kernels" : "{}";
                  gridMap = (await py.runPythonAsync(
                    `dict(${base}, **_cl_stage_kernels, stages_attempted=True${flags})`,
                  )) as PyProxyLike;
                }
              } else if (isMeshlessOperation(request.operation)) {
                if (!kernelMap) kernelMap = py.toPy?.(marker) as PyProxyLike;
                else if (meshlessIntent) {
                  // A missing scientific bridge is a capability failure, not permission to omit intent.
                  kernelMap.destroy?.();
                  kernelMap = undefined;
                  kernelMap = (await py.runPythonAsync(
                    `dict(_cl_meshless_kernels, stages_attempted=True${meshlessIntent})`,
                  )) as PyProxyLike;
                }
              } else if (!gridMap || !gridBridge) {
                gridMap?.destroy?.();
                gridMap = py.toPy?.(marker) as PyProxyLike;
              }
            }
            if (installProgressCallback) {
              const emitProgress = (rawJson: string): void => {
                if (typeof rawJson !== "string") {
                  return;
                }
                try {
                  const parsed: unknown = JSON.parse(rawJson);
                  if (!isPlainObject(parsed)) {
                    return;
                  }
                  const progress = ensureFiniteJson(parsed, "$.progress") as unknown as SolverProgress;
                  this.emit({
                    type: "progress",
                    request_id: request.request_id,
                    progress,
                  });
                } catch {
                  // Ignora evento de progresso malformado sem interromper o solver
                }
              };
              py.globals!.set("__controllab_emit_progress", emitProgress);
              const setupRes = await py.runPythonAsync(
                "import json\nfrom control_lab.optimization.backends.native_core import set_progress_callback as _cl_set_cb\n_cl_set_cb(lambda entry: __controllab_emit_progress(json.dumps(entry)))\ndel _cl_set_cb\n",
              );
              if (setupRes && typeof (setupRes as PyProxyLike).destroy === "function") {
                (setupRes as PyProxyLike).destroy();
              }
            }

            mod = py.pyimport(PY_RPC_ENTRYPOINT_MODULE);
            dispatch = mod?.[PY_RPC_ENTRYPOINT_FUNCTION];
            if (typeof dispatch !== "function") {
              throw new ControlLabBridgeError(
                "SOLVER_UNAVAILABLE",
                `Entrypoint Python '${PY_RPC_ENTRYPOINT_MODULE}.${PY_RPC_ENTRYPOINT_FUNCTION}' ausente.`,
                { parameters: { module: PY_RPC_ENTRYPOINT_MODULE } },
              );
            }
            // Pyodide's scientific dispatcher is synchronous. Keep its signal
            // buffer bound only during that call, never across event-loop turns.
            // CPython checks SIGINT at Python checkpoints, which can be after a
            // native NumPy/SciPy kernel completes.
            const invoke = () => {
              if (!isOptimalControlOperation(request.operation)) return dispatch!.call(mod, proxy);
              if (typeof dispatch?.callKwargs !== "function") {
                throw new ControlLabBridgeError("SOLVER_UNAVAILABLE", "Pyodide não expõe os callbacks do motor.");
              }
              const cancelled = () => signal.aborted || (interrupt !== undefined && Atomics.load(interrupt, 1) !== 0);
              let lastMeshlessAt = -Infinity;
              let lastMeshlessStage: string | undefined;
              let lastPolicyAt = -Infinity;
              let lastPolicyLevel = -1;
              const progress = (entry: unknown) => {
                if (cancelled() || (request.operation !== OPTIMAL_CONTROL_OPERATIONS.solve &&
                  request.operation !== MESHLESS_OPERATIONS.train && request.operation !== MESHLESS_OPERATIONS.diagnose)) return;
                try {
                  // Borrowed callback arguments must not escape to asynchronous listeners.
                  const isProxy = entry !== null && typeof entry === "object" && typeof (entry as PyProxyLike).toJs === "function";
                  const value = isProxy
                    ? (entry as PyProxyLike).toJs?.({ dict_converter: Object.fromEntries, create_pyproxies: false })
                    : entry;
                  if (isMeshlessOperation(request.operation)) {
                    const row = parseMeshlessProgress(value, request.operation);
                    if (row && !cancelled()) {
                      const now = nowMs();
                      if (row.kind !== lastMeshlessStage || row.completed === row.total || now - lastMeshlessAt >= 32) {
                        lastMeshlessAt = now;
                        lastMeshlessStage = row.kind;
                        this.emit({ type: "meshless_progress", request_id: request.request_id, progress: row });
                      }
                    }
                    return;
                  }
                  const row = parseOptimalControlProgress(value);
                  if (row && !cancelled()) {
                    if (row.kind === "policy") {
                      const now = nowMs();
                      if (row.level === lastPolicyLevel && now - lastPolicyAt < 32) return;
                      lastPolicyAt = now;
                      lastPolicyLevel = row.level;
                    }
                    const event: WorkerOptimalControlProgressMessage = {
                      type: "optimal_control_progress", request_id: request.request_id, progress: row,
                    };
                    this.emit(event);
                  }
                } catch { /* Ignore malformed progress without infecting the calculation. */ }
              };
              return dispatch.callKwargs(proxy, { progress, cancel_check: cancelled,
                ...(gridDeadlineCheck ? { grid_deadline_check: gridDeadlineCheck } : {}),
                ...(kernelMap ? { meshless_rust_kernels: kernelMap } : {}),
                ...(gridMap ? { grid_rust_kernels: gridMap } : {}),
              });
            };
            if (interrupt && this.interruptBuffer && py.setInterruptBuffer) {
              if (Atomics.load(interrupt, 1) !== 0) {
                throw new ControlLabBridgeError("CANCELLED", "Solicitação cancelada antes de invocar o motor.");
              }
              py.setInterruptBuffer(interrupt);
              try {
                outRaw = invoke();
              } finally {
                py.setInterruptBuffer(this.interruptBuffer);
              }
              outRaw = await outRaw;
            } else {
              outRaw = await invoke();
            }
          } finally {
            try {
              try { gridMap?.destroy?.(); }
              finally {
                if (gridBridge && py.globals) {
                  try {
                    py.globals?.delete?.("_cl_grid_kernels");
                    py.globals?.delete?.("_cl_grid_bridge");
                  } finally { gridBridge.close(); }
                }
              }
              try { kernelMap?.destroy?.(); }
              finally {
                if (kernelBridge) {
                  try {
                    py.globals?.delete?.("_cl_meshless_kernels");
                    py.globals?.delete?.("_cl_meshless_bridge");
                  } finally { kernelBridge.close(); }
                }
              }
            } finally {
              if (scientificBridge) {
                try {
                  for (const name of ["_cl_stage_kernels", "_cl_scientific_kernels", "_cl_scientific_bridge",
                    ...(kernelBridge ? [] : ["_cl_meshless_kernels"])]) py.globals?.delete?.(name);
                } finally {
                  scientificBridge.close();
                }
              }
            }
            if (installProgressCallback) {
              try {
                const clearRes = await py.runPythonAsync(
                  "from control_lab.optimization.backends.native_core import clear_progress_callback as _cl_clear_cb\ntry:\n    _cl_clear_cb()\nfinally:\n    del _cl_clear_cb\n",
                );
                if (clearRes && typeof (clearRes as PyProxyLike).destroy === "function") {
                  (clearRes as PyProxyLike).destroy();
                }
              } catch {
                // ignore
              } finally {
                try {
                  py.globals?.delete?.("__controllab_emit_progress");
                } catch {
                  // ignore
                }
              }
            }
            try {
              dispatch?.destroy?.();
            } catch {
              // ignore
            }
            try {
              mod?.destroy?.();
            } catch {
              // ignore
            }
          }
          const traceResponse = (response: RpcResponse): RpcResponse => {
            if (!kernelBridge || request.operation !== MESHLESS_OPERATIONS.train) return response;
            const evidence = response.result?.engine_provenance;
            if (!isPlainObject(evidence) || !isPlainObject(evidence.stages)) return response;
            const totals = evidence.operation_counts;
            if (!isPlainObject(totals)) return response;
            for (const [name, stage] of Object.entries(evidence.stages)) {
              if (name !== "critic_vi" && name !== "critic_teacher" && name !== "actor_refine") continue;
              if (!isPlainObject(stage) || !isPlainObject(stage.operation_counts)) continue;
              const counts = kernelBridge.counts(name === "actor_refine" ? "actor" : "critic");
              for (const [key, value] of Object.entries(counts)) {
                stage.operation_counts[key] = value;
                totals[key] = (typeof totals[key] === "number" ? totals[key] : 0) + value;
              }
            }
            return response;
          };
          let jsVal: unknown;
          if (outRaw && typeof (outRaw as PyProxyLike).destroy === "function") {
            return await withPyProxy(
              this.pyproxyRegistry,
              outRaw as PyProxyLike,
              (outP) => {
                // Acquire the already-created output proxy before checking
                // cancellation so it is destroyed on every return path.
                if (abortSig?.aborted || (interrupt && Atomics.load(interrupt, 1) !== 0)) {
                  throw new ControlLabBridgeError("CANCELLED", "Cancelado antes de converter o resultado PyProxy.");
                }
                return traceResponse(ensureFiniteJson(
                  outP.toJs?.({ dict_converter: Object.fromEntries, create_pyproxies: false }),
                  "$.pyodide_result", new WeakSet(), true,
                ) as RpcResponse);
              },
              { label: "rpc_output_proxy" },
            );
          } else {
            jsVal = outRaw;
          }
          return traceResponse(ensureFiniteJson(jsVal, "$.pyodide_result") as RpcResponse);
        },
        { label: `rpc:${request.operation}`, signal },
      );
    }

    throw new ControlLabBridgeError(
      "SOLVER_UNAVAILABLE",
      `Operação '${request.operation}' requer runtime Pyodide carregado no Worker.`,
      {
        parameters: { operation: request.operation },
        next_step: "Inicialize o Pyodide Worker com assets WASM locais.",
      },
    );
  }

  private async checkNamedTpmtResampling(py: PyodideInterfaceLike, payload: Record<string, unknown>): Promise<void> {
    const oversized = oversizedNamedResamples(payload);
    if (oversized.size === 0 || !py.pyimport) return;

    // Python ignores settings for inactive axes. Consult the canonical parser
    // only when a named resampling request might exceed the preallocation cap.
    const symbolic = py.pyimport("control_lab.fuzzy.symbolic_qlpv");
    const active = new Set<string>();
    try {
      const extract = symbolic.extract_active_variables;
      if (typeof extract !== "function") return;
      const channels = isPlainObject(payload.generalized_channels) ? Object.values(payload.generalized_channels) : [];
      for (const matrix of [payload.A_expr, payload.B_expr, payload.C_expr, payload.D_expr, ...channels]) {
        if (!Array.isArray(matrix)) continue;
        for (const row of matrix) {
          if (!Array.isArray(row)) continue;
          for (const expr of row) {
            if (typeof expr !== "string") continue;
            const variables = await withPyProxy(
              this.pyproxyRegistry,
              extract(expr) as PyProxyLike,
              (tuple) => tuple.toJs?.({ create_pyproxies: false }) as string[],
              { label: "tpmt_active_variables" },
            );
            for (const variable of variables) active.add(variable);
          }
        }
      }
    } catch {
      // Return the canonical dispatcher validation diagnostics for invalid ASTs.
      return;
    } finally {
      symbolic.destroy?.();
    }
    for (const [axis, count] of oversized) {
      if (active.has(axis)) checkNamedResample(axis, count);
    }
  }

}

function collectPackedSparseBufferRefs(
  node: unknown,
  out: Set<string>,
): void {
  if (Array.isArray(node)) {
    for (let i = 0; i < node.length; i += 1) {
      collectPackedSparseBufferRefs(node[i], out);
    }
    return;
  }
  if (!isPlainObject(node)) {
    return;
  }
  for (const [k, v] of Object.entries(node)) {
    if (k === "F_k_packed" && isPlainObject(v)) {
      for (const fieldVal of Object.values(v)) {
        if (
          isPlainObject(fieldVal) &&
          typeof fieldVal.buffer_ref === "string" &&
          Object.keys(fieldVal).length === 4
        ) {
          out.add(fieldVal.buffer_ref);
        }
      }
    } else {
      collectPackedSparseBufferRefs(v, out);
    }
  }
}

function replaceBufferRefsInObject(
  node: unknown,
  resolvedMap: Record<string, unknown>,
): unknown {
  if (Array.isArray(node)) {
    for (let i = 0; i < node.length; i += 1) {
      node[i] = replaceBufferRefsInObject(node[i], resolvedMap);
    }
    return node;
  }
  if (isPlainObject(node)) {
    if (
      typeof node.buffer_ref === "string" &&
      node.buffer_ref in resolvedMap &&
      Object.keys(node).length === 4
    ) {
      return resolvedMap[node.buffer_ref];
    }
    for (const [k, v] of Object.entries(node)) {
      node[k] = replaceBufferRefsInObject(v, resolvedMap);
    }
  }
  return node;
}

export interface WorkerLikeTransport {
  postMessage(message: unknown, transfer?: ArrayBuffer[]): void;
  terminate(): void;
  addEventListener(type: "message" | "error", listener: (ev: { data?: unknown; message?: string }) => void): void;
  removeEventListener(type: "message" | "error", listener: (ev: { data?: unknown; message?: string }) => void): void;
}

/**
 * Cria um transporte de Web Worker compatível usando MessageChannel nativo
 * (funciona em navegadores e Node 24 com transferência real de posse de ArrayBuffer).
 */
export function createMessageChannelWorkerTransport(
  options?: Omit<WorkerRuntimeOptions, "postMessage">,
): {
  worker: WorkerLikeTransport;
  runtime: PyodideWorkerRuntime;
} {
  const channel = new MessageChannel();
  let terminated = false;

  const runtime = new PyodideWorkerRuntime({
    ...options,
    postMessage: (message, transfer) => {
      if (terminated) {
        return;
      }
      if (transfer && transfer.length > 0) {
        channel.port2.postMessage(message, transfer);
      } else {
        channel.port2.postMessage(message);
      }
    },
  });

  const messageListeners = new Set<(ev: { data?: unknown; message?: string }) => void>();
  const errorListeners = new Set<(ev: { data?: unknown; message?: string }) => void>();

  channel.port1.onmessage = (ev: MessageEvent) => {
    if (terminated) return;
    for (const fn of messageListeners) {
      fn({ data: ev.data });
    }
  };

  channel.port2.onmessage = (ev: MessageEvent) => {
    if (terminated) return;
    void runtime.handleMessage(ev.data);
  };

  const worker: WorkerLikeTransport = {
    postMessage(message: unknown, transfer?: ArrayBuffer[]): void {
      if (terminated) {
        throw new ControlLabBridgeError(
          "WORKER_RESTARTED",
          "Worker já foi encerrado via terminate().",
        );
      }
      if (transfer && transfer.length > 0) {
        channel.port1.postMessage(message, transfer);
      } else {
        channel.port1.postMessage(message);
      }
    },
    terminate(): void {
      if (terminated) return;
      terminated = true;
      messageListeners.clear();
      errorListeners.clear();
      channel.port1.close();
      channel.port2.close();
    },
    addEventListener(type, listener): void {
      if (type === "message") {
        messageListeners.add(listener);
      } else if (type === "error") {
        errorListeners.add(listener);
      }
    },
    removeEventListener(type, listener): void {
      if (type === "message") {
        messageListeners.delete(listener);
      } else if (type === "error") {
        errorListeners.delete(listener);
      }
    },
  };

  return { worker, runtime };
}

// Auto-anexação segura quando carregado dentro de um DedicatedWorkerGlobalScope real
interface DedicatedWorkerGlobalLike {
  location?: { origin?: string; href?: string };
  document?: unknown;
  importScripts?: unknown;
  postMessage?: (message: unknown, transfer?: ArrayBuffer[]) => void;
  addEventListener?: (type: string, listener: (ev: { data?: unknown }) => void) => void;
}

const maybeWorkerGlobal = globalThis as unknown as DedicatedWorkerGlobalLike;
if (
  typeof maybeWorkerGlobal.document === "undefined" &&
  typeof maybeWorkerGlobal.postMessage === "function" &&
  typeof maybeWorkerGlobal.addEventListener === "function" &&
  typeof maybeWorkerGlobal.importScripts === "function"
) {
  const postBound = maybeWorkerGlobal.postMessage.bind(maybeWorkerGlobal);
  const runtime = new PyodideWorkerRuntime({
    optimalWasmBase: maybeWorkerGlobal.location?.href ? new URL("../", maybeWorkerGlobal.location.href).href : undefined,
    origin: maybeWorkerGlobal.location?.origin ?? "https://controllab.local",
    postMessage: (msg, transfer) => {
      if (transfer && transfer.length > 0) {
        postBound(msg, transfer);
      } else {
        postBound(msg);
      }
    },
  });
  maybeWorkerGlobal.addEventListener("message", (ev: { data?: unknown }) => {
    void runtime.handleMessage(ev.data);
  });
}
