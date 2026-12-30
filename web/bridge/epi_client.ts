/**
 * Cliente F7 do Worker dedicado EPI WebGPU (`web/worker/epi_worker.ts`).
 *
 * Gerencia execução assíncrona fora da thread principal, progresso por geração,
 * cancelamento cooperativo com fallback de encerramento do Worker e diagnóstico
 * de indisponibilidade WebGPU sem substituição silenciosa de algoritmo.
 */

import {
  handleEpiWorkerRequest,
  type EpiWorkerDependencies,
} from "../worker/epi_worker.ts";
import type {
  EpiDeviceDiagnostic,
  EpiExportResult,
  EpiPreparedEstimate,
  EpiProgressNotification,
  EpiSelectorComparisonResult,
  EpiSimulationSummary,
  EpiTrainedBundle,
  EpiTrainingConfig,
  EpiWorkerOutboundMessage,
  EpiWorkerRequest,
  EpiWorkerResponse,
} from "../worker/epi_protocol.ts";
import type {
  EpiSerializedArchive,
  EpiUserProblemInput,
  EpiWorkbenchSelectorMode,
} from "../worker/epi/index.mjs";

export class EpiClientError extends Error {
  public readonly code: Extract<EpiWorkerResponse, { type: "error" }>["code"];
  public readonly detail?: string;

  constructor(
    code: Extract<EpiWorkerResponse, { type: "error" }>["code"],
    message: string,
    detail?: string,
  ) {
    super(message);
    this.name = "EpiClientError";
    this.code = code;
    this.detail = detail;
  }
}

interface EpiPayloadByOperation {
  readonly probe: EpiDeviceDiagnostic;
  readonly prepare: EpiPreparedEstimate;
  readonly train: EpiTrainedBundle;
  readonly simulate: EpiSimulationSummary;
  readonly compare_selectors: EpiSelectorComparisonResult;
  readonly export_scientific: EpiExportResult;
}

interface PendingCall {
  resolve: (response: EpiWorkerResponse) => void;
  reject: (error: unknown) => void;
  onProgress?: (progress: EpiProgressNotification) => void;
}

export interface EpiClientOptions {
  readonly workerUrl?: string | URL;
  readonly workerFactory?: () => Worker;
  /** Usado apenas em testes Node/in-process sem Web Worker real. */
  readonly inProcessDeps?: EpiWorkerDependencies;
}

export class EpiWebGpuClient {
  private readonly opts: EpiClientOptions;
  private worker: Worker | null = null;
  private pending = new Map<string, PendingCall>();
  private activeAbortController: AbortController | null = null;
  private activeRequestId: string | null = null;
  private disposed = false;

  constructor(opts: EpiClientOptions = {}) {
    this.opts = opts;
  }

  private resolveWorkerUrl(): URL | string {
    if (this.opts.workerUrl) return this.opts.workerUrl;
    const baseHref =
      typeof globalThis.location?.href === "string"
        ? globalThis.location.href
        : import.meta.url;
    return new URL("worker/epi_worker.js", baseHref);
  }

  private canUseDedicatedWorker(): boolean {
    if (this.opts.inProcessDeps) return false;
    if (this.opts.workerFactory) return true;
    return typeof globalThis.Worker === "function";
  }

  private ensureWorker(): Worker {
    if (this.worker) return this.worker;
    const worker = this.opts.workerFactory
      ? this.opts.workerFactory()
      : new Worker(this.resolveWorkerUrl(), { type: "module" });
    worker.addEventListener("message", (event: MessageEvent<EpiWorkerOutboundMessage>) => {
      const msg = event.data;
      if (!msg || typeof msg !== "object") return;
      if (msg.type === "progress") {
        this.pending.get(msg.requestId)?.onProgress?.(msg);
        return;
      }
      const entry = this.pending.get(msg.requestId);
      if (!entry) return;
      this.pending.delete(msg.requestId);
      if (this.activeRequestId === msg.requestId) this.activeRequestId = null;
      entry.resolve(msg);
    });
    worker.addEventListener("error", (event: ErrorEvent) => {
      const message = event.message || "Erro inesperado no Worker EPI WebGPU.";
      this.rejectAllPending(new EpiClientError("INTERNAL_ERROR", message));
      this.terminateWorker();
    });
    this.worker = worker;
    return worker;
  }

  private rejectAllPending(error: Error): void {
    for (const [, entry] of this.pending) {
      entry.reject(error);
    }
    this.pending.clear();
    this.activeRequestId = null;
  }

  private terminateWorker(): void {
    if (!this.worker) return;
    try {
      this.worker.terminate();
    } catch {
      /* best-effort */
    }
    this.worker = null;
  }

  private nextId(prefix: string): string {
    const rand =
      typeof globalThis.crypto?.randomUUID === "function"
        ? globalThis.crypto.randomUUID()
        : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
    return `${prefix}-${rand}`;
  }

  private async send(
    request: EpiWorkerRequest,
    onProgress?: (progress: EpiProgressNotification) => void,
  ): Promise<EpiWorkerResponse> {
    if (this.disposed) {
      throw new EpiClientError("CANCELLED", "Cliente EPI encerrado.");
    }
    this.activeRequestId = request.requestId;

    if (!this.canUseDedicatedWorker()) {
      const ctrl = new AbortController();
      this.activeAbortController = ctrl;
      try {
        return await handleEpiWorkerRequest(request, {
          ...this.opts.inProcessDeps,
          signal: ctrl.signal,
          emitProgress: onProgress,
        });
      } finally {
        if (this.activeAbortController === ctrl) this.activeAbortController = null;
        if (this.activeRequestId === request.requestId) this.activeRequestId = null;
      }
    }

    const worker = this.ensureWorker();
    return new Promise<EpiWorkerResponse>((resolve, reject) => {
      this.pending.set(request.requestId, { resolve, reject, onProgress });
      try {
        worker.postMessage(request);
      } catch (error) {
        this.pending.delete(request.requestId);
        reject(error);
      }
    });
  }

  private unwrap<K extends keyof EpiPayloadByOperation>(
    response: EpiWorkerResponse,
    expectedOp: K,
  ): EpiPayloadByOperation[K] {
    if (response.type === "error") {
      throw new EpiClientError(response.code, response.message, response.detail);
    }
    if (response.operation !== expectedOp) {
      throw new EpiClientError(
        "INTERNAL_ERROR",
        `Resposta EPI inesperada: esperado '${expectedOp}', recebido '${response.operation}'.`,
      );
    }
    return response.payload as EpiPayloadByOperation[K];
  }

  public async probe(): Promise<EpiDeviceDiagnostic> {
    const res = await this.send({ type: "probe", requestId: this.nextId("epi-probe") });
    return this.unwrap(res, "probe");
  }

  public async prepare(
    problem: EpiUserProblemInput,
    config: EpiTrainingConfig,
  ): Promise<EpiPreparedEstimate> {
    const res = await this.send({
      type: "prepare",
      requestId: this.nextId("epi-prep"),
      problem,
      config,
    });
    return this.unwrap(res, "prepare");
  }

  public async train(
    params: {
      readonly problem: EpiUserProblemInput;
      readonly config: EpiTrainingConfig;
      readonly initialStates: readonly (readonly number[])[];
      readonly captureResearch?: boolean;
    },
    onProgress?: (progress: EpiProgressNotification) => void,
  ): Promise<EpiTrainedBundle> {
    const res = await this.send(
      {
        type: "train",
        requestId: this.nextId("epi-train"),
        problem: params.problem,
        config: params.config,
        initialStates: params.initialStates,
        captureResearch: params.captureResearch,
      },
      onProgress,
    );
    return this.unwrap(res, "train");
  }

  public async simulate(params: {
    readonly serializedArchive: EpiSerializedArchive;
    readonly serializedBellmanArchive?: Record<string, unknown>;
    readonly serializedGridController?: Record<string, unknown>;
    readonly criticsW: readonly number[];
    readonly config: EpiTrainingConfig;
    readonly selectorMode: EpiWorkbenchSelectorMode;
    readonly initialStates: readonly (readonly number[])[];
    readonly recordDetailedTrace?: boolean;
  }): Promise<EpiSimulationSummary> {
    const res = await this.send({
      type: "simulate",
      requestId: this.nextId("epi-sim"),
      ...params,
    });
    return this.unwrap(res, "simulate");
  }

  public async compareSelectors(params: {
    readonly serializedArchive: EpiSerializedArchive;
    readonly serializedBellmanArchive?: Record<string, unknown>;
    readonly criticsW: readonly number[];
    readonly config: EpiTrainingConfig;
    readonly modes: readonly EpiWorkbenchSelectorMode[];
    readonly initialStates: readonly (readonly number[])[];
  }): Promise<EpiSelectorComparisonResult> {
    const res = await this.send({
      type: "compare_selectors",
      requestId: this.nextId("epi-cmp"),
      ...params,
    });
    return this.unwrap(res, "compare_selectors");
  }

  public async exportScientific(params: {
    readonly format: "v1_json" | "v2_zip";
    readonly serializedArchive: EpiSerializedArchive;
    readonly criticsW: readonly number[];
    readonly config: EpiTrainingConfig;
    readonly initialStates: readonly (readonly number[])[];
    readonly trainingSummary: EpiTrainedBundle["trainingSummary"];
    readonly device: EpiDeviceDiagnostic;
    readonly provenance?: Record<string, unknown>;
  }): Promise<EpiExportResult> {
    const res = await this.send({
      type: "export_scientific",
      requestId: this.nextId("epi-exp"),
      ...params,
    });
    return this.unwrap(res, "export_scientific");
  }

  public async cancel(forceTerminate = false): Promise<void> {
    const targetId = this.activeRequestId;
    if (this.activeAbortController) {
      this.activeAbortController.abort();
      this.activeAbortController = null;
    }
    if (this.worker) {
      if (!forceTerminate && targetId) {
        try {
          this.worker.postMessage({
            type: "cancel",
            requestId: this.nextId("epi-cancel"),
            targetRequestId: targetId,
          } satisfies EpiWorkerRequest);
        } catch {
          /* fallback para encerramento abaixo */
        }
        // Aguarda resposta cooperativa breve antes de encerrar o Worker à força.
        await new Promise((resolve) => setTimeout(resolve, 150));
      }
      if (this.pending.size > 0 || forceTerminate) {
        this.rejectAllPending(new EpiClientError("CANCELLED", "Operação EPI cancelada pelo usuário."));
        this.terminateWorker();
      }
    }
  }

  public dispose(): void {
    this.disposed = true;
    this.activeAbortController?.abort();
    this.activeAbortController = null;
    this.rejectAllPending(new EpiClientError("CANCELLED", "Cliente EPI encerrado."));
    this.terminateWorker();
  }
}
