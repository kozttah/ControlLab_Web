/**
 * MockWorkerAdapter compatível com ControlLabEngineClient e contrato RPC v1.0:
 * consome fixtures certificadas com verificação SHA-256 e proveniência,
 * simula latência configurável, respostas fora de ordem, cancelamento,
 * todas as 12 categorias de erro e recuperação pós-terminate() via IndexedDB
 * (CL-DIR-001 Seção 8.3, R-17, T-RPC-01, T-RPC-02).
 */

import {
  BaseEngineClient,
  type CancelOptions,
  type EngineInitOptions,
  type ExecuteOptions,
  type RegisterObjectOptions,
  type RegisteredObjectRef,
} from "./client.ts";
import {
  buildFailureRpcResponse,
  ControlLabBridgeError,
  ensureFiniteJson,
  extractTransferableBuffers,
  isPlainObject,
  rehydrateBinaryBufferToTensor,
  RPC_API_VERSION,
  sha256Hex,
  strictJsonParse,
  validateRpcResponse,
  verifyPostTransferDetachment,
  type CapabilityDescriptor,
  type ErrorCategory,
  type ExportPvmDiagnostics,
  type IdentificationDiagnosticsSummary,
  type InformationCriteriaDiagnostics,
  type PersistenceOfExcitationDiagnostics,
  type RealTensor,
  type ResidualConfidenceDiagnostics,
  type RpcRequest,
  type RpcResponse,
  type TsPdcTrackingMode,
  type WireBinaryBuffer,
} from "./protocol.ts";
import { isTsModelingOperation, TS_MODELING_OPERATIONS } from "./ts_modeling.ts";
import { makeMockTsModelingResult } from "./mock_ts_modeling.ts";
import {
  IndexedDBProjectStore,
  type IndexedDBProjectStoreOptions,
} from "../storage/indexeddb_store.ts";
import { materializePayloadReferences } from "../worker/payload_references.ts";
import {
  WorkerModelStore,
  type WorkerModelStoreOptions,
  type WorkerModelStoreStats,
} from "../worker/model_store.ts";

export interface GoldenFixtureInput {
  rawJson: string;
  expectedSha256?: string;
}

export interface MockFixtureBundle {
  "B-CARE-02"?: GoldenFixtureInput | Record<string, unknown>;
  "B-CARE-12x3"?: GoldenFixtureInput | Record<string, unknown>;
  "B-SDP-A-D"?: GoldenFixtureInput | Record<string, unknown>;
}

export interface MockWorkerAdapterOptions {
  store?: IndexedDBProjectStore;
  storeOptions?: IndexedDBProjectStoreOptions;
  workerStoreOptions?: WorkerModelStoreOptions;
  latencyMs?: number;
  latencyByOperation?: Record<string, number>;
  latencyResolver?: (request: RpcRequest) => number;
  fixtures?: MockFixtureBundle;
  libVersions?: Record<string, string>;
}

interface ParsedGoldenFixture {
  fixture_id: string;
  provenance: Record<string, unknown>;
  tolerances: Record<string, number>;
  data: Record<string, unknown>;
  sha256: string;
}

const BUILTIN_B_CARE_02: ParsedGoldenFixture = {
  fixture_id: "B-CARE-02",
  provenance: {
    oracle: "closed_form_analytical_algebra",
    generated_by: "scripts/generate_golden_fixtures.py",
    python_version: "3.11.2",
    lib_versions: { numpy: "2.4.6", scipy: "1.17.1" },
    seed: null,
  },
  tolerances: {
    rCARE_max: 1e-12,
    symmetry_error_max: 1e-14,
  },
  data: {
    feedback_sign: "negative",
    expected: {
      P: { shape: [2, 2], dtype: "float64", order: "C", data: [6.0, 2.0, 2.0, 3.0] },
      K: { shape: [1, 2], dtype: "float64", order: "C", data: [2.0, 3.0] },
      closed_loop_poles: { real: [-2.0, -1.0], imag: [0.0, 0.0] },
      optimal_cost: 13.0,
      rCARE: 0.0,
      symmetry_error: 0.0,
    },
  },
  sha256: "builtin",
};

const BUILTIN_B_CARE_12X3_POLES = {
  real: [
    -2.0817763457266225,
    -1.926643763849002,
    -1.357750048635302,
    -1.1252128780228765,
    -1.1252128780228765,
    -1.119938291857983,
    -1.119938291857983,
    -0.446660755257946,
    -0.446660755257946,
    -0.4138559794842961,
    -0.3700840351985709,
    -0.3700840351985709,
  ],
  imag: [
    0.0,
    0.0,
    0.0,
    -1.950233802490095,
    1.950233802490095,
    -2.3081647974592108,
    2.3081647974592108,
    -1.1619977182149155,
    1.1619977182149155,
    0.0,
    -1.622711637365418,
    1.622711637365418,
  ],
};

function parseCertifiedFixture(
  expectedId: string,
  input: GoldenFixtureInput | Record<string, unknown>,
): ParsedGoldenFixture {
  let parsed: Record<string, unknown>;
  let actualHash: string;

  if ("rawJson" in input && typeof input.rawJson === "string") {
    actualHash = sha256Hex(input.rawJson);
    if (
      typeof input.expectedSha256 === "string" &&
      input.expectedSha256.trim().toLowerCase() !== actualHash
    ) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `Checksum SHA-256 inválido para fixture certificada '${expectedId}'.`,
        {
          parameters: {
            fixture_id: expectedId,
            expected: input.expectedSha256,
            actual: actualHash,
          },
        },
      );
    }
    const rawParsed = strictJsonParse(input.rawJson);
    if (!isPlainObject(rawParsed)) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `Fixture '${expectedId}' deve ser objeto JSON.`,
      );
    }
    parsed = rawParsed;
  } else {
    parsed = ensureFiniteJson(input as Record<string, unknown>, `$.fixture['${expectedId}']`);
    actualHash = sha256Hex(JSON.stringify(parsed));
  }

  if (parsed.fixture_id !== expectedId) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `fixture_id divergente: esperado '${expectedId}', recebido '${String(parsed.fixture_id)}'.`,
    );
  }
  return {
    fixture_id: String(parsed.fixture_id),
    provenance: isPlainObject(parsed.provenance) ? parsed.provenance : {},
    tolerances: isPlainObject(parsed.tolerances)
      ? (parsed.tolerances as Record<string, number>)
      : {},
    data: isPlainObject(parsed.data) ? parsed.data : {},
    sha256: actualHash,
  };
}

function delayCancellable(ms: number, signal: AbortSignal): Promise<void> {
  if (ms <= 0) {
    return Promise.resolve();
  }
  return new Promise<void>((resolve, reject) => {
    if (signal.aborted) {
      reject(new ControlLabBridgeError("CANCELLED", "Requisição cancelada no MockWorkerAdapter."));
      return;
    }
    const timer = setTimeout(() => {
      signal.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      clearTimeout(timer);
      reject(new ControlLabBridgeError("CANCELLED", "Requisição cancelada no MockWorkerAdapter."));
    };
    signal.addEventListener("abort", onAbort, { once: true });
  });
}

export class MockWorkerAdapter extends BaseEngineClient {
  private readonly defaultLatencyMs: number;
  private readonly latencyByOperation: Record<string, number>;
  private readonly latencyResolver?: (request: RpcRequest) => number;
  private readonly workerStoreOptions?: WorkerModelStoreOptions;
  private readonly libVersions: Record<string, string>;
  private readonly fixtures = new Map<string, ParsedGoldenFixture>();
  private workerStore: WorkerModelStore;
  private workerGeneration = 0;
  private readonly inFlight = new Map<
    string,
    { abortController: AbortController; request: RpcRequest }
  >();

  constructor(options?: MockWorkerAdapterOptions) {
    super(options?.store ?? new IndexedDBProjectStore(options?.storeOptions));
    this.defaultLatencyMs = options?.latencyMs ?? 0;
    this.latencyByOperation = options?.latencyByOperation ?? {};
    this.latencyResolver = options?.latencyResolver;
    this.workerStoreOptions = options?.workerStoreOptions;
    this.libVersions = options?.libVersions ?? {
      numpy: "2.4.6",
      scipy: "1.17.1",
    };
    this.workerStore = new WorkerModelStore(this.workerStoreOptions);
    this.fixtures.set("B-CARE-02", BUILTIN_B_CARE_02);
    if (options?.fixtures) {
      this.loadCertifiedFixtures(options.fixtures);
    }
  }

  public loadCertifiedFixtures(bundle: MockFixtureBundle): void {
    if (bundle["B-CARE-02"]) {
      this.fixtures.set(
        "B-CARE-02",
        parseCertifiedFixture("B-CARE-02", bundle["B-CARE-02"]),
      );
    }
    if (bundle["B-CARE-12x3"]) {
      this.fixtures.set(
        "B-CARE-12x3",
        parseCertifiedFixture("B-CARE-12x3", bundle["B-CARE-12x3"]),
      );
    }
    if (bundle["B-SDP-A-D"]) {
      this.fixtures.set(
        "B-SDP-A-D",
        parseCertifiedFixture("B-SDP-A-D", bundle["B-SDP-A-D"]),
      );
    }
  }

  public getWorkerGeneration(): number {
    return this.workerGeneration;
  }

  public getWorkerStoreStats(): WorkerModelStoreStats {
    return this.workerStore.getStats();
  }

  public getCapabilities(): CapabilityDescriptor {
    return {
      api_version: RPC_API_VERSION,
      engine_kind: "mock",
      runtime_id: `mock-worker-gen-${this.workerGeneration}`,
      operations: [
        "statespace.design_lqr",
        "statespace.analyze",
        "statespace.check_pbh",
        "statespace.solve_care",
        "statespace.solve_dare",
        "statespace.solve_lyapunov",
        "statespace.simulate_lti",
        "optimization.solve",
        "optimization.verify",
        "identification.fit_arx",
        "identification.fit_oe",
        "identification.fit_subspace",
        "identification.validate_model",
        "io.export_pvm",
        "io.import_ctrlab",
        "worker.ping",
        "worker.get_stats",
        ...Object.values(TS_MODELING_OPERATIONS),
      ],
      backends: {
        mock_certified_fixtures: { available: true, maturity: "beta" },
        clarabel_cvxpy: { available: false, maturity: "unavailable_wasm" },
      },
      supports_transferables: true,
      supports_cooperative_cancel: true,
      offline_ready: false,
      max_memory_bytes: this.workerStore.getStats().max_bytes,
      maturity: {
        "statespace.design_lqr": "beta",
        "statespace.analyze": "beta",
        "statespace.check_pbh": "beta",
        "statespace.solve_care": "beta",
        "statespace.solve_dare": "beta",
        "statespace.solve_lyapunov": "beta",
        "statespace.simulate_lti": "beta",
        "optimization.solve": "beta",
        "optimization.verify": "beta",
        "identification.fit_arx": "stable",
        "identification.fit_oe": "stable",
        "identification.fit_subspace": "stable",
        "identification.validate_model": "stable",
        "io.export_pvm": "stable",
        "io.import_ctrlab": "stable",
        ...Object.fromEntries(Object.values(TS_MODELING_OPERATIONS).map(operation => [operation, "beta"])),
      },
      lib_versions: { ...this.libVersions },
    };
  }

  public async init(options?: EngineInitOptions): Promise<CapabilityDescriptor> {
    if (this.getLifecycleState() === "ready") {
      return this.getCapabilities();
    }
    this.setLifecycleState("loading", "init_mock_adapter");
    try {
      await this.store.open();
      if (options?.maxMemoryBytes !== undefined || options?.maxEntries !== undefined) {
        this.workerStore = new WorkerModelStore({
          maxBytes: options.maxMemoryBytes,
          maxEntries: options.maxEntries,
        });
      }
      this.workerGeneration += 1;
      await this.rehydrateAllFromStore();
      await this.syncCoordinatorFromStore();
      this.metrics.T_download = 0;
      this.metrics.T_init_pyodide = 0;
      this.metrics.T_import_packages = 0;
      this.setLifecycleState("ready", "mock_ready");
      return this.getCapabilities();
    } catch (err: unknown) {
      this.setLifecycleState("error", err instanceof Error ? err.message : String(err));
      throw err;
    }
  }

  public async registerObject(
    projectId: string,
    objectId: string,
    revision: number,
    value: Record<string, unknown>,
    options?: RegisterObjectOptions,
  ): Promise<RegisteredObjectRef> {
    if (this.getLifecycleState() === "uninitialized") {
      await this.init();
    }
    if (options?.pinProject !== false) {
      this.workerStore.pinProject(projectId);
    }
    this.workerStore.put(projectId, objectId, revision, value, {
      kind: options?.kind,
    });
    let persisted = false;
    if (options?.persistToIndexedDB !== false) {
      await this.store.putObject(projectId, objectId, revision, value, {
        kind: options?.kind,
      });
      persisted = true;
    }
    return {
      project_id: projectId,
      object_id: objectId,
      revision,
      persisted,
      cached_in_worker: true,
    };
  }

  public async getObject(
    projectId: string,
    objectId: string,
    revision: number,
  ): Promise<Record<string, unknown> | null> {
    if (this.getLifecycleState() === "uninitialized") {
      await this.init();
    }
    const cached = this.workerStore.get(projectId, objectId, revision);
    if (cached) {
      return cached.value;
    }
    const persisted = await this.store.getObject(projectId, objectId, revision);
    if (persisted) {
      this.workerStore.put(projectId, objectId, revision, persisted.value, {
        kind: persisted.kind,
        createdAt: persisted.created_at,
      });
      return persisted.value;
    }
    return null;
  }

  public async cancel(
    requestId: string,
    options?: CancelOptions,
  ): Promise<boolean> {
    const active = this.inFlight.get(requestId);
    if (!active) {
      return false;
    }
    active.abortController.abort();
    this.emitEvent({
      type: "request_cancelled",
      project_id: active.request.project_id,
      request_id: requestId,
      reason: options?.reason ?? "cancelled_by_caller",
      timestamp: new Date().toISOString(),
    });
    if (options?.forceTerminate) {
      await this.resetWorker(options.reason ?? "forced_cancel_terminate");
    }
    return true;
  }

  public override dispose(): void {
    super.dispose();
    for (const item of this.inFlight.values()) {
      item.abortController.abort();
    }
    this.inFlight.clear();
  }

  public async resetWorker(reason = "worker_terminated_and_restarted"): Promise<void> {
    this.coalescer.cancelAll();
    this.setLifecycleState("recovering", reason);

    // Interrompe todas as requisições em voo com erro tipado WORKER_RESTARTED
    for (const [reqId, item] of Array.from(this.inFlight.entries())) {
      item.abortController.abort(
        new ControlLabBridgeError(
          "WORKER_RESTARTED",
          `MockWorker encerrado durante execução (${reason}).`,
          { parameters: { request_id: reqId, reason } },
        ),
      );
    }
    this.inFlight.clear();

    // Simula perda completa de RAM do Worker e recriação do WorkerModelStore vazio
    this.workerStore = new WorkerModelStore(this.workerStoreOptions);
    this.workerGeneration += 1;

    const { restoredProjects, restoredObjects } = await this.rehydrateAllFromStore();
    await this.syncCoordinatorFromStore();

    this.setLifecycleState("ready", reason);
    this.emitEvent({
      type: "worker_recovered",
      generation: this.workerGeneration,
      restored_projects: restoredProjects,
      restored_objects: restoredObjects,
      timestamp: new Date().toISOString(),
    });
  }

  private async rehydrateAllFromStore(): Promise<{
    restoredProjects: string[];
    restoredObjects: number;
  }> {
    const snapshots = await this.store.getAllLatestConfirmedSnapshots();
    let restoredObjects = 0;
    const restoredProjects: string[] = [];
    for (const snap of snapshots) {
      restoredObjects += this.workerStore.rehydrateFromIndexedDBSnapshot(snap, {
        pinProject: true,
      });
      restoredProjects.push(snap.project_id);
    }
    return { restoredProjects, restoredObjects };
  }

  protected async dispatchRpc(
    request: RpcRequest,
    options?: ExecuteOptions,
  ): Promise<{ response: RpcResponse; bridgeTransferMs?: number }> {
    const tBridge0 =
      typeof performance !== "undefined" && typeof performance.now === "function"
        ? performance.now()
        : Date.now();

    let resolvedBuffers: Record<string, WireBinaryBuffer> = {};
    if (options?.buffers) {
      const extracted = extractTransferableBuffers(options.buffers, {
        preserveSenderCopy: options.preserveSenderCopy,
      });
      const cloned = structuredClone(extracted.binaryEntries, {
        transfer: extracted.transferList,
      });
      verifyPostTransferDetachment(extracted);
      resolvedBuffers = cloned;
    }

    const tBridge1 =
      typeof performance !== "undefined" && typeof performance.now === "function"
        ? performance.now()
        : Date.now();
    const bridgeTransferMs = Math.max(0, tBridge1 - tBridge0);

    const abortController = new AbortController();
    this.inFlight.set(request.request_id, {
      abortController,
      request,
    });

    const configuredLatency =
      typeof request.options.__delay_ms === "number"
        ? request.options.__delay_ms
        : this.latencyResolver
          ? this.latencyResolver(request)
          : (this.latencyByOperation[request.operation] ?? this.defaultLatencyMs);

    const hardTimeoutMs = request.timeout_policy.hard_timeout_ms;
    let timedOut = false;
    const timeoutTimer = setTimeout(() => {
      timedOut = true;
      abortController.abort(
        new ControlLabBridgeError(
          "RESOURCE_LIMIT",
          `Hard timeout de ${hardTimeoutMs} ms excedido para '${request.request_id}'.`,
          { parameters: { hard_timeout_ms: hardTimeoutMs } },
        ),
      );
    }, hardTimeoutMs);

    const isTsModeling = isTsModelingOperation(request.operation);
    try {
      if (isTsModeling) {
        this.emitTsModelingProgress({ request_id: request.request_id, progress: { stage: "validating", elapsed_ms: 0 } });
      }
      await delayCancellable(configuredLatency, abortController.signal);
      if (isTsModeling && !abortController.signal.aborted) {
        this.emitTsModelingProgress({
          request_id: request.request_id,
          progress: { stage: "computing", elapsed_ms: configuredLatency },
        });
      }

      if (abortController.signal.aborted) {
        throw abortController.signal.reason instanceof ControlLabBridgeError
          ? abortController.signal.reason
          : new ControlLabBridgeError(
              "CANCELLED",
              `Requisição '${request.request_id}' cancelada.`,
            );
      }

      const simError = request.options.__simulate_error;
      if (typeof simError === "string") {
        throw new ControlLabBridgeError(
          simError as ErrorCategory,
          `Erro simulado '${simError}' no MockWorkerAdapter.`,
          {
            parameters: { simulated: true, operation: request.operation },
            next_step: "Verifique os parâmetros ou estado simulado.",
          },
        );
      }

      const simStaleRev = request.options.__simulate_stale_revision;
      const responseRevision =
        typeof simStaleRev === "number" && Number.isInteger(simStaleRev) && simStaleRev >= 0
          ? simStaleRev
          : request.project_revision;

      const resolvedPayload = this.resolvePayloadWithBuffersAndStore(
        request,
        resolvedBuffers,
      );

      const response = this.computeMockResponse(
        request,
        responseRevision,
        resolvedPayload,
      );
      if (isTsModeling && response.status !== "failure") {
        this.emitTsModelingProgress({
          request_id: request.request_id,
          progress: { stage: "completed", elapsed_ms: configuredLatency },
        });
        if (abortController.signal.aborted) throw abortController.signal.reason;
      }
      return { response: validateRpcResponse(response), bridgeTransferMs };
    } catch (err: unknown) {
      const reason = abortController.signal.reason;
      const bridgeErr = timedOut
        ? new ControlLabBridgeError(
            "RESOURCE_LIMIT",
            `Timeout rígido (${hardTimeoutMs} ms) excedido.`,
            { parameters: { hard_timeout_ms: hardTimeoutMs } },
          )
        : reason instanceof ControlLabBridgeError
          ? reason
          : err instanceof ControlLabBridgeError
            ? err
            : new ControlLabBridgeError(
                "INTERNAL_ERROR",
                err instanceof Error ? err.message : String(err),
              );

      return {
        response: buildFailureRpcResponse({
          request_id: request.request_id,
          project_id: request.project_id,
          project_revision: request.project_revision,
          code: bridgeErr.code,
          message: bridgeErr.message,
          parameters: bridgeErr.typedError.parameters,
          next_step: bridgeErr.typedError.next_step,
          details: bridgeErr.typedError.details,
          algorithm: request.operation,
          lib_versions: { ...this.libVersions },
        }),
        bridgeTransferMs,
      };
    } finally {
      clearTimeout(timeoutTimer);
      this.inFlight.delete(request.request_id);
    }
  }

  private resolvePayloadWithBuffersAndStore(
    request: RpcRequest,
    buffers: Record<string, WireBinaryBuffer>,
  ): Record<string, unknown> {
    const resolved = structuredClone(request.payload);
    const tensorMap: Record<string, unknown> = {};
    for (const [k, wb] of Object.entries(buffers)) {
      tensorMap[k] = rehydrateBinaryBufferToTensor(wb);
    }
    const replaceRefs = (node: unknown): unknown => {
      if (Array.isArray(node)) {
        return node.map(replaceRefs);
      }
      if (isPlainObject(node)) {
        if (
          typeof node.buffer_ref === "string" &&
          node.buffer_ref in tensorMap &&
          Object.keys(node).length === 4
        ) {
          return tensorMap[node.buffer_ref];
        }
        const out: Record<string, unknown> = {};
        for (const [k, v] of Object.entries(node)) {
          out[k] = replaceRefs(v);
        }
        return out;
      }
      return node;
    };
    const withBuffers = replaceRefs(resolved) as Record<string, unknown>;

    return materializePayloadReferences(request, withBuffers, this.workerStore);
  }

  private computeMockResponse(
    request: RpcRequest,
    responseRevision: number,
    payload: Record<string, unknown>,
  ): RpcResponse {
    if (isTsModelingOperation(request.operation)) {
      return {
        api_version: RPC_API_VERSION,
        request_id: request.request_id,
        project_id: request.project_id,
        project_revision: responseRevision,
        status: "success",
        result: makeMockTsModelingResult(request.operation, payload),
        assumptions: { simulated: true },
        diagnostics: { simulated: true },
        provenance: { algorithm: request.operation, lib_versions: { ...this.libVersions }, mock: true },
        warnings: [],
        error: null,
      };
    }

    if (request.operation === "worker.ping") {
      return {
        api_version: RPC_API_VERSION,
        request_id: request.request_id,
        project_id: request.project_id,
        project_revision: responseRevision,
        status: "success",
        result: {
          pong: true,
          engine_kind: "mock",
          worker_generation: this.workerGeneration,
          store_instance_id: this.workerStore.storeInstanceId,
        },
        assumptions: {},
        diagnostics: { store_stats: this.workerStore.getStats() },
        provenance: {
          algorithm: "worker.ping",
          lib_versions: { ...this.libVersions },
        },
        warnings: [],
        error: null,
      };
    }

    if (request.operation === "statespace.design_lqr") {
      return this.runMockDesignLqr(request, responseRevision, payload);
    }

    if (
      request.operation === "statespace.analyze" ||
      request.operation === "statespace.check_pbh"
    ) {
      return this.runMockAnalyze(request, responseRevision, payload);
    }

    if (
      request.operation === "optimization.solve" ||
      request.operation === "optimization.verify"
    ) {
      return this.runMockOptimization(request, responseRevision, payload);
    }

    if (
      request.operation === "statespace.solve_care" ||
      request.operation === "statespace.solve_dare" ||
      request.operation === "statespace.solve_lyapunov" ||
      request.operation === "statespace.simulate_lti"
    ) {
      const bCare02 = this.fixtures.get("B-CARE-02") ?? BUILTIN_B_CARE_02;
      const expected = bCare02.data.expected as Record<string, unknown>;
      return {
        api_version: RPC_API_VERSION,
        request_id: request.request_id,
        project_id: request.project_id,
        project_revision: responseRevision,
        status: "success",
        result: ensureFiniteJson(expected, "$.result"),
        assumptions: { stabilizable: true, detectable: true },
        diagnostics: { residual_rel: 0.0, symmetry_error: 0.0 },
        provenance: {
          algorithm: request.operation,
          lib_versions: { ...this.libVersions },
          fixture_id: bCare02.fixture_id,
          fixture_sha256: bCare02.sha256,
        },
        warnings: [],
        error: null,
      };
    }

    if (request.operation === "io.export_pvm") {
      return this.runMockExportPvm(request, responseRevision, payload);
    }

    if (request.operation === "io.import_ctrlab") {
      return this.runMockImportCtrlab(request, responseRevision, payload);
    }

    if (
      request.operation === "identification.fit_arx" ||
      request.operation === "identification.fit_oe" ||
      request.operation === "identification.fit_subspace" ||
      request.operation === "identification.validate_model"
    ) {
      return this.runMockIdentification(request, responseRevision, payload);
    }

    throw new ControlLabBridgeError(
      "UNSUPPORTED_MODEL",
      `Operação '${request.operation}' não suportada pelo MockWorkerAdapter.`,
      { parameters: { operation: request.operation } },
    );
  }

  private runMockDesignLqr(
    request: RpcRequest,
    responseRevision: number,
    payload: Record<string, unknown>,
  ): RpcResponse {
    if (request.options.uncontrollable_mode === true) {
      throw new ControlLabBridgeError(
        "HYPOTHESIS_VIOLATED",
        "Par (A, B) não é estabilizável segundo teste PBH.",
        {
          parameters: { stabilizable: false },
          next_step: "Verifique a controlabilidade dos modos instáveis.",
        },
      );
    }

    const qObj = payload.Q as Partial<RealTensor> | undefined;
    const rObj = payload.R as Partial<RealTensor> | undefined;
    if (qObj && Array.isArray(qObj.shape)) {
      if (qObj.shape.length !== 2 || qObj.shape[0] !== qObj.shape[1]) {
        throw new ControlLabBridgeError(
          "DIMENSION_MISMATCH",
          `Matriz Q deve ser quadrada (n, n), recebido shape [${qObj.shape.join(",")}].`,
        );
      }
    }
    if (rObj && Array.isArray(rObj.data) && rObj.data.length > 0 && rObj.data[0] <= 0) {
      throw new ControlLabBridgeError(
        "HYPOTHESIS_VIOLATED",
        "Matriz R não é definida positiva (R > 0 requerido para LQR).",
      );
    }

    const nStates =
      qObj && Array.isArray(qObj.shape) && typeof qObj.shape[0] === "number"
        ? qObj.shape[0]
        : 12;

    const plantRef = payload.plant as
      | { id?: string; revision?: number }
      | undefined;
    const modelRev = typeof plantRef?.revision === "number" ? plantRef.revision : 3;

    if (nStates === 12) {
      const f12 = this.fixtures.get("B-CARE-12x3");
      const poles = f12
        ? ((f12.data.expected as Record<string, unknown>).closed_loop_poles as Record<
            string,
            unknown
          >)
        : BUILTIN_B_CARE_12X3_POLES;
      const rCare = f12
        ? ((f12.data.expected as Record<string, unknown>).rCARE as number)
        : 1.2913794169329007e-15;
      const symErr = f12
        ? ((f12.data.expected as Record<string, unknown>).symmetry_error as number)
        : 0.0;

      return {
        api_version: RPC_API_VERSION,
        request_id: request.request_id,
        project_id: request.project_id,
        project_revision: responseRevision,
        status: "success",
        result: {
          controller_ref: {
            id: "ctrl-lqr-001",
            revision: 1,
          },
          controller_kind: "StateFeedbackController",
          feedback_sign: "negative",
          closed_loop_poles: poles,
        },
        assumptions: {
          stabilizable: true,
          detectable: true,
          R_positive_definite: true,
        },
        diagnostics: {
          care_residual_rel: rCare,
          symmetry_error: symErr,
        },
        provenance: {
          algorithm: "mock.certified_fixture.care",
          lib_versions: { ...this.libVersions },
          model_revision: modelRev,
          ...(f12 ? { fixture_id: f12.fixture_id, fixture_sha256: f12.sha256 } : {}),
        },
        warnings: [],
        error: null,
      };
    }

    const f02 = this.fixtures.get("B-CARE-02") ?? BUILTIN_B_CARE_02;
    const exp02 = f02.data.expected as Record<string, unknown>;
    return {
      api_version: RPC_API_VERSION,
      request_id: request.request_id,
      project_id: request.project_id,
      project_revision: responseRevision,
      status: "success",
      result: {
        controller_ref: {
          id: `ctrl-lqr-rev${responseRevision}`,
          revision: 1,
        },
        controller_kind: "StateFeedbackController",
        feedback_sign: "negative",
        K: exp02.K,
        P: exp02.P,
        closed_loop_poles: exp02.closed_loop_poles,
        optimal_cost: exp02.optimal_cost,
      },
      assumptions: {
        stabilizable: true,
        detectable: true,
        R_positive_definite: true,
      },
      diagnostics: {
        care_residual_rel: exp02.rCARE ?? 0.0,
        symmetry_error: exp02.symmetry_error ?? 0.0,
      },
      provenance: {
        algorithm: "mock.certified_fixture.care",
        lib_versions: { ...this.libVersions },
        model_revision: modelRev,
        fixture_id: f02.fixture_id,
        fixture_sha256: f02.sha256,
      },
      warnings: [],
      error: null,
    };
  }

  private runMockAnalyze(
    request: RpcRequest,
    responseRevision: number,
    payload: Record<string, unknown>,
  ): RpcResponse {
    const f12 = this.fixtures.get("B-CARE-12x3");
    const openLoopPoles =
      f12 && isPlainObject(f12.data.expected) && f12.data.expected.open_loop_poles
        ? f12.data.expected.open_loop_poles
        : { real: [0.0, 0.0], imag: [0.0, 0.0] };
    const plantRef = payload.plant as { revision?: number } | undefined;
    return {
      api_version: RPC_API_VERSION,
      request_id: request.request_id,
      project_id: request.project_id,
      project_revision: responseRevision,
      status: "success",
      result: {
        open_loop_poles: openLoopPoles,
        controllable: true,
        stabilizable: true,
        observable: true,
        detectable: true,
      },
      assumptions: {
        domain: "continuous",
        stabilizable: true,
        detectable: true,
      },
      diagnostics: {
        min_sv_controllability: 0.1,
        min_sv_observability: 0.1,
      },
      provenance: {
        algorithm: request.operation,
        lib_versions: { ...this.libVersions },
        model_revision: plantRef?.revision ?? null,
      },
      warnings: [],
      error: null,
    };
  }

  private runMockOptimization(
    request: RpcRequest,
    responseRevision: number,
    payload: Record<string, unknown>,
  ): RpcResponse {
    const sdpFixture = this.fixtures.get("B-SDP-A-D");
    if (!sdpFixture) {
      throw new ControlLabBridgeError(
        "SOLVER_UNAVAILABLE",
        "Fixture certificada B-SDP-A-D não carregada no MockWorkerAdapter.",
      );
    }
    const cases = isPlainObject(sdpFixture.data.cases)
      ? (sdpFixture.data.cases as Record<string, unknown>)
      : {};
    const caseId =
      typeof payload.case_id === "string" ? payload.case_id : "T-SDP-C1";
    const selectedCase = cases[caseId];
    if (!isPlainObject(selectedCase)) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `Caso SDP desconhecido na fixture B-SDP-A-D: '${caseId}'.`,
      );
    }
    const expected = isPlainObject(selectedCase.expected)
      ? selectedCase.expected
      : {};
    return {
      api_version: RPC_API_VERSION,
      request_id: request.request_id,
      project_id: request.project_id,
      project_revision: responseRevision,
      status: "success",
      result: ensureFiniteJson(expected, "$.result"),
      assumptions: {
        case_id: caseId,
        level: selectedCase.level ?? "C",
      },
      diagnostics: {
        solver_status: expected.solver_status ?? "optimal",
        audit_feasibility: expected.audit_feasibility ?? "approximately_feasible",
        certificate_status: expected.certificate_status ?? "validated_dual",
        controller_validity: expected.controller_validity ?? "not_applicable",
      },
      provenance: {
        algorithm: "mock.b_sdp_a_d_fixture",
        lib_versions: { ...this.libVersions },
        fixture_id: sdpFixture.fixture_id,
        fixture_sha256: sdpFixture.sha256,
      },
      warnings: [],
      error: null,
    };
  }

  private runMockExportPvm(
    request: RpcRequest,
    responseRevision: number,
    payload: Record<string, unknown>,
  ): RpcResponse {
    const plant = isPlainObject(payload.plant) ? payload.plant : null;
    if (!plant) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        "io.export_pvm requer plant canônico no payload.",
      );
    }
    const runtimeProfile =
      typeof payload.runtime_profile === "string" ? payload.runtime_profile : "official";
    const scenario = isPlainObject(payload.scenario) ? payload.scenario : {};
    const dtVal = typeof plant.dt === "number" && Number.isFinite(plant.dt) ? plant.dt : null;
    const timeDomain = dtVal !== null ? "discrete" : "continuous";

    let trackingMode: TsPdcTrackingMode = "regulation";
    if (
      scenario.tracking_mode === "regulation" ||
      scenario.tracking_mode === "feedforward" ||
      scenario.tracking_mode === "integral"
    ) {
      trackingMode = scenario.tracking_mode;
    } else if (
      scenario.integral_gains !== undefined ||
      scenario.integral_gain !== undefined ||
      scenario.integral_initial_state !== undefined
    ) {
      trackingMode = "integral";
    } else if (
      scenario.reference !== undefined ||
      scenario.feedforward_gain !== undefined ||
      scenario.N_bar !== undefined
    ) {
      trackingMode = "feedforward";
    }

    const membershipSpec = isPlainObject(plant.membership_spec) ? plant.membership_spec : {};
    const repKind =
      typeof membershipSpec.representation_kind === "string"
        ? membershipSpec.representation_kind
        : "sector_nonlinearity";

    const codePreview =
      runtimeProfile === "ts_pdc"
        ? `# Mock TS/PDC (${repKind}, ${timeDomain}, ${trackingMode})\nimport numpy as np\n`
        : `# Mock official LTI PVM (${timeDomain})\nimport numpy as np\n`;

    const mockPvmDoc = {
      version: "1.0.0",
      metadata: {
        created: "2026-11-13T00:00:00Z",
        modified: "2026-11-13T00:00:00Z",
        name: typeof payload.name === "string" ? payload.name : `Mock ${runtimeProfile}`,
        runtime_profile: runtimeProfile,
        representation_kind: runtimeProfile === "ts_pdc" ? repKind : undefined,
        time_domain: timeDomain,
        dt: dtVal,
        tracking_mode: runtimeProfile === "ts_pdc" ? trackingMode : undefined,
        external_pathview_verified: false,
      },
      graph: { nodes: [], connections: [] },
      events: [],
      codeContext: { code: codePreview },
      simulationSettings: {
        duration: "10.0",
        dt: dtVal !== null ? String(dtVal) : "0.01",
        solver: "RKCK54",
        adaptive: dtVal === null,
        atol: "1e-6",
        rtol: "1e-4",
        ftol: "1e-9",
        dt_min: "",
        dt_max: "",
        ghostTraces: 0,
        plotResults: true,
      },
    };
    const pvmJson = JSON.stringify(ensureFiniteJson(mockPvmDoc, "$.mock_pvm"));
    const utf8Bytes = new TextEncoder().encode(pvmJson);
    const bytesBase64 = encodeBytesBase64(utf8Bytes);
    const sha256 = sha256Hex(utf8Bytes);

    const diagnostics: ExportPvmDiagnostics = {
      external_pathview_verified: false,
      validation_gate: "G-0D",
      validation_scope: "per_file_execution",
      block_registry_version: "1.0.0",
      runtime_profile: runtimeProfile,
      time_domain: timeDomain,
      dt: dtVal,
      code_executed: false,
      ...(runtimeProfile === "ts_pdc"
        ? {
            adapter_profile: "controllab.pathview.ts_pdc.v1",
            interconnection_kind: "ts_pdc",
            representation_kind: repKind,
            tracking_mode: trackingMode,
            code_preview: codePreview,
            pathview_target_version: "0.21.0",
            pathsim_target_version: "0.31.0",
          }
        : {}),
    };

    return {
      api_version: RPC_API_VERSION,
      request_id: request.request_id,
      project_id: request.project_id,
      project_revision: responseRevision,
      status: "warning",
      result: {
        bytes_base64: bytesBase64,
        size_bytes: utf8Bytes.byteLength,
        sha256,
        media_type: "application/json",
      },
      assumptions: {
        external_pathview_verified: false,
        code_executed: false,
        ...(runtimeProfile === "ts_pdc" ? { requires_explicit_user_execution: true } : {}),
      },
      diagnostics,
      provenance: {
        algorithm: "mock.io.export_pvm",
        lib_versions: { ...this.libVersions },
        mock: true,
      },
      warnings: [
        {
          code: "EXTERNAL_PATHVIEW_NOT_VERIFIED",
          message: "Exportação .pvm mock ainda requer verificação externa no PathView.",
        },
      ],
      error: null,
    };
  }

  private runMockImportCtrlab(
    request: RpcRequest,
    responseRevision: number,
    payload: Record<string, unknown>,
  ): RpcResponse {
    const encoded = payload.bytes_base64;
    if (typeof encoded !== "string" || encoded.trim().length === 0) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        "io.import_ctrlab requer bytes_base64 não vazio.",
      );
    }
    return {
      api_version: RPC_API_VERSION,
      request_id: request.request_id,
      project_id: request.project_id,
      project_revision: responseRevision,
      status: "success",
      result: {
        project_id: request.project_id,
        project_revision: responseRevision,
        models: [],
        controllers: [],
        experiments: [],
        datasets: {},
        passive_import: true,
        code_executed: false,
        archive_sha256: sha256Hex(encoded),
      },
      assumptions: {
        passive_import: true,
        code_executed: false,
      },
      diagnostics: {
        passive_import: true,
        code_executed: false,
        encoded_length: encoded.length,
      },
      provenance: {
        algorithm: "mock.io.import_ctrlab",
        lib_versions: { ...this.libVersions },
        mock: true,
      },
      warnings: [],
      error: null,
    };
  }

  private runMockIdentification(
    request: RpcRequest,
    responseRevision: number,
    payload: Record<string, unknown>,
  ): RpcResponse {
    const family =
      request.operation === "identification.fit_oe"
        ? "OE"
        : request.operation === "identification.fit_subspace"
          ? "SUBSPACE"
          : "ARX";
    const hasValidation =
      payload.val_dataset !== undefined || request.operation === "identification.validate_model";

    const informationCriteria: InformationCriteriaDiagnostics = {
      aic: -1245.4,
      aicc: -1245.1,
      bic: -1231.8,
      mdl: -1231.8,
      fpe: 0.00042,
      rss: 0.081,
      n_params: 4,
      n_eff: 196,
      n_parameters: 4,
      n_effective_samples: 196,
    };

    const peDiagnostics: PersistenceOfExcitationDiagnostics = {
      is_persistently_exciting: true,
      order: 4,
      numerical_rank: 4,
      max_order_satisfied: 4,
      condition_number: 1.42,
      covariance_eigenvalues: [1.08, 1.01, 0.94, 0.76],
      rank_rtol: 1e-10,
      n_inputs: 1,
      n_effective_samples: 197,
      expected_rank: 4,
      rank_raw: 4,
      rank_dynamic: 4,
      rank_deficient: false,
      condition_raw: 1.45,
      condition_dynamic: 1.42,
    };

    const residualDiagnostics: ResidualConfidenceDiagnostics = {
      autocorr: [1.0, 0.03, -0.02, 0.01, -0.04, 0.02],
      crosscorr: [-0.01, 0.02, -0.03, 0.01, 0.02, -0.02, 0.01, -0.01, 0.03, -0.02, 0.01],
      autocorrelation: [1.0, 0.03, -0.02, 0.01, -0.04, 0.02],
      crosscorrelation_u_e: [-0.01, 0.02, -0.03, 0.01, 0.02, -0.02, 0.01, -0.01, 0.03, -0.02, 0.01],
      conf_95: 0.14,
      conf_99: 0.184,
      bound_95: 0.14,
      bound_99: 0.184,
      confidence_bounds: { bound_95: 0.14, bound_99: 0.184 },
      ljung_box_q: 3.12,
      ljung_box_pvalue: 0.68,
      ljung_box_p_value: 0.68,
      ljung_box_df: 5,
      autocorr_exceeding_95_lags: [],
      autocorr_exceeding_95_fraction: 0.0,
      crosscorr_exceeding_95_lags: [],
      crosscorr_exceeding_95_fraction: 0.0,
      whiteness_within_95_fraction: 1.0,
      whiteness_within_99_fraction: 1.0,
      uncorrelated_input_within_95_fraction: 1.0,
      uncorrelated_input_within_99_fraction: 1.0,
      whiteness_passed: true,
      independence_passed: true,
      n_effective_samples: 196,
      max_lag: 5,
    };

    const trainMetrics = {
      partition: "train",
      n_samples: 200,
      one_step_prediction: {
        evaluation_mode: "one_step_prediction",
        fit_percent: 96.2,
        r2: 0.9985,
        rmse: 0.0203,
        nrmse: 0.038,
      },
      free_simulation: {
        evaluation_mode: "free_simulation",
        fit_percent: 94.8,
        r2: 0.9973,
        rmse: 0.0278,
        nrmse: 0.052,
      },
    };

    const valMetrics = hasValidation
      ? {
          partition: "validation",
          n_samples: 100,
          one_step_prediction: {
            evaluation_mode: "one_step_prediction",
            fit_percent: 95.1,
            r2: 0.9976,
            rmse: 0.0241,
            nrmse: 0.049,
          },
          free_simulation: {
            evaluation_mode: "free_simulation",
            fit_percent: 93.4,
            r2: 0.9956,
            rmse: 0.0324,
            nrmse: 0.066,
          },
        }
      : null;

    const diagnosticsSummary: IdentificationDiagnosticsSummary = {
      family,
      stable: true,
      pe_satisfied: true,
      whiteness_passed: true,
      independence_passed: true,
      has_validation: hasValidation,
      ready_for_publication: true,
      train: trainMetrics,
      validation: valMetrics,
      train_metrics: trainMetrics,
      val_metrics: valMetrics,
      information_criteria: informationCriteria,
      persistence_of_excitation: peDiagnostics,
      residuals: {
        train: residualDiagnostics,
        validation: hasValidation ? residualDiagnostics : null,
      },
      stability: {
        is_stable: true,
        spectral_radius: 0.72,
      },
      readiness: {
        ready_for_publication: true,
        checks: {
          stable: true,
          pe_satisfied: true,
          whiteness_passed: true,
          independence_passed: true,
          has_validation: hasValidation,
        },
      },
    };

    return {
      api_version: RPC_API_VERSION,
      request_id: request.request_id,
      project_id: request.project_id,
      project_revision: responseRevision,
      status: "success",
      result: {
        identified_model: {
          kind: "IdentifiedModel",
          schema_version: "1.0.0",
          id: `mock-id-${family.toLowerCase()}-rev${responseRevision}`,
          revision: 1,
          algorithm: request.operation,
        },
        metrics: {
          information_criteria: informationCriteria,
          train: trainMetrics,
          ...(valMetrics ? { validation: valMetrics } : {}),
        },
        pe_diagnostics: peDiagnostics,
        residual_diagnostics: residualDiagnostics,
        diagnostics_summary: diagnosticsSummary,
        spectral_radius: 0.72,
        is_stable: true,
      },
      assumptions: {
        pe_satisfied: true,
        separate_holdout_validation: hasValidation,
      },
      diagnostics: {
        information_criteria: informationCriteria,
        pe_diagnostics: peDiagnostics,
        residual_diagnostics: residualDiagnostics,
        diagnostics_summary: diagnosticsSummary,
        spectral_radius: 0.72,
        is_stable: true,
      },
      provenance: {
        algorithm: `mock.${request.operation}`,
        lib_versions: { ...this.libVersions },
        mock: true,
      },
      warnings: [],
      error: null,
    };
  }
}

const BASE64_ALPHABET =
  "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

function encodeBytesBase64(bytes: Uint8Array): string {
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
