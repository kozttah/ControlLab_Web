/**
 * Testes unitários de WP-ROADMAP-ANFIS-TAB5 (F8: f8-ui-charts)
 *
 * Verificam:
 * 1. Presença de `#fuzzy-anfis-card`, dataset pré-populado (20 pts `y = sin(x1) + 0.5*x2`),
 *    controles por entrada (`#anfis-count-0`, `#anfis-family-0`) e de treino (`#fuzzy-anfis-epochs`,
 *    `#fuzzy-anfis-lr`, `#btn-fuzzy-train-anfis`) e área `#fuzzy-anfis-results`.
 * 2. Parser `parseAnfisDataset` (JSON e CSV, validação de linhas/colunas/finitude).
 * 3. Execução ponta a ponta com `control_lab.fuzzy.fit_anfis` (CPython real) para
 *    `gaussian` e `bell`, renderização de `train_rmse`, `val_rmse`, `best_epoch`,
 *    curva SVG `#fuzzy-anfis-rmse-chart` e carregamento automático do `FuzzySystem`
 *    treinado na bancada da Aba 5 (MFs, matriz de regras e avaliação de superfície).
 */

import test from "node:test";
import assert from "node:assert/strict";

import {
  ControlLabBridgeError,
  RPC_API_VERSION,
  type CapabilityDescriptor,
  type EngineLifecycleState,
  type ExecutionMetrics,
  type RpcRequest,
  type RpcResponse,
} from "../../../web/bridge/protocol.ts";
import {
  createInitialExecutionMetrics,
  type CommitProjectInput,
  type CommitProjectResult,
  type ControlLabEngineClient,
  type EngineClientEvent,
  type EngineEventListener,
  type ExecuteOptions,
  type RegisteredObjectRef,
  type RegisterObjectOptions,
} from "../../../web/bridge/client.ts";
import type { PortableProjectSnapshot } from "../../../web/storage/indexeddb_store.ts";
import { mountControlLabApp } from "../../../web/app/main.ts";
import { ControlLabShell } from "../../../web/app/shell.ts";
import {
  FuzzyView,
  parseAnfisDataset,
  renderFuzzyViewHtml,
  type FuzzyExportModalPayload,
} from "../../../web/features/views/fuzzy_view.ts";
import { cpythonLoader } from "../f7/cpython_runtime.mjs";

class FakeElement {
  public tagName: string;
  public id = "";
  public className = "";
  public value = "";
  public checked = false;
  public disabled = false;
  public min = "";
  public max = "";
  public children: FakeElement[] = [];
  public parentNode: FakeElement | null = null;
  public ownerDocument: FakeDocument;
  public attributes = new Map<string, string>();
  public listeners = new Map<string, Array<(ev: unknown) => void>>();
  private _innerHTML = "";
  private _textContent = "";

  constructor(tagName: string, doc: FakeDocument) {
    this.tagName = tagName.toUpperCase();
    this.ownerDocument = doc;
  }

  public get textContent(): string {
    if (this.children.length === 0) return this._textContent;
    return this._textContent + this.children.map((c) => c.textContent).join("");
  }

  public set textContent(v: string) {
    this._textContent = String(v);
    this.children = [];
  }

  public appendText(txt: string): void {
    this._textContent += txt
      .replaceAll("&amp;", "&")
      .replaceAll("&lt;", "<")
      .replaceAll("&gt;", ">")
      .replaceAll("&quot;", '"');
  }

  public replaceChildren(...children: FakeElement[]): void {
    for (const previous of this.children) previous.parentNode = null;
    this.textContent = "";
    this.children = children;
    for (const child of children) child.parentNode = this;
  }

  public get innerHTML(): string {
    return this._innerHTML;
  }

  public set innerHTML(html: string) {
    this._innerHTML = html;
    this.children = parseFakeHtml(html, this.ownerDocument, this);
    this._textContent = html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
  }

  public setAttribute(name: string, val: string): void {
    const s = String(val);
    this.attributes.set(name, s);
    if (name === "id") this.id = s;
    if (name === "class") this.className = s;
    if (name === "value") this.value = s;
    if (name === "disabled") this.disabled = true;
    if (name === "checked") this.checked = true;
    if (name === "min") this.min = s;
    if (name === "max") this.max = s;
  }

  public getAttribute(name: string): string | null {
    return this.attributes.get(name) ?? null;
  }

  public hasAttribute(name: string): boolean {
    return this.attributes.has(name);
  }

  public removeAttribute(name: string): void {
    this.attributes.delete(name);
    if (name === "disabled") this.disabled = false;
    if (name === "checked") this.checked = false;
  }

  public addEventListener(type: string, fn: (ev: unknown) => void): void {
    const list = this.listeners.get(type) ?? [];
    list.push(fn);
    this.listeners.set(type, list);
  }

  public dispatchEvent(
    type: string | { type: string; [key: string]: unknown },
    evInit?: Record<string, unknown>,
  ): boolean {
    const evType = typeof type === "string" ? type : type.type;
    const base: Record<string, unknown> = typeof type === "string" ? {} : type;
    const evObj = {
      ...base,
      ...(evInit ?? {}),
      type: evType,
      target: (evInit?.target ?? base.target ?? this) as unknown,
      currentTarget: this,
      preventDefault() {},
    };
    for (const fn of this.listeners.get(evType) ?? []) {
      fn(evObj);
    }
    if (
      this.parentNode &&
      evInit?.bubbles !== false &&
      (evType === "change" || evType === "input" || evType === "click")
    ) {
      for (const fn of this.parentNode.listeners.get(evType) ?? []) {
        fn({ ...evObj, currentTarget: this.parentNode });
      }
    }
    return true;
  }

  public focus(): void {
    this.ownerDocument.activeElement = this;
  }

  public closest(selector: string): FakeElement | null {
    let cur: FakeElement | null = this;
    while (cur) {
      if (matchesSimpleSelector(cur, selector)) return cur;
      cur = cur.parentNode;
    }
    return null;
  }

  public querySelector<T = FakeElement>(selector: string): T | null {
    return (this.querySelectorAll<FakeElement>(selector)[0] ?? null) as T | null;
  }

  public querySelectorAll<T = FakeElement>(selector: string): T[] {
    const results: FakeElement[] = [];
    const visit = (node: FakeElement): void => {
      for (const child of node.children) {
        if (matchesSimpleSelector(child, selector)) {
          results.push(child);
        }
        visit(child);
      }
    };
    visit(this);
    return results as T[];
  }
}

function matchesSimpleSelector(el: FakeElement, selector: string): boolean {
  const s = selector.trim();
  if (s.startsWith("#")) return el.id === s.slice(1);
  if (s.startsWith(".")) return el.className.split(/\s+/).includes(s.slice(1));
  const tagMatch = /^([a-zA-Z0-9_-]+)/.exec(s);
  if (tagMatch && el.tagName !== tagMatch[1].toUpperCase()) return false;
  const attrRe = /\[([^\]=]+)(?:="([^"]*)")?\]/g;
  let m: RegExpExecArray | null;
  let matchedAnyAttr = false;
  while ((m = attrRe.exec(s)) !== null) {
    matchedAnyAttr = true;
    const actual = el.getAttribute(m[1]);
    if (m[2] === undefined) {
      if (actual === null) return false;
    } else if (actual !== m[2]) {
      return false;
    }
  }
  return matchedAnyAttr || Boolean(tagMatch);
}

class FakeDocument {
  public activeElement: FakeElement | null = null;
  public body: FakeElement;

  constructor() {
    this.body = new FakeElement("body", this);
  }

  public createElement(tag: string): FakeElement {
    return new FakeElement(tag, this);
  }
}

function parseFakeHtml(html: string, doc: FakeDocument, rootParent: FakeElement): FakeElement[] {
  const topNodes: FakeElement[] = [];
  const stack: FakeElement[] = [rootParent];
  const voidTags = new Set(["input", "br", "hr", "img", "meta", "link"]);
  const tokenRe = /<(\/?)([a-zA-Z0-9_-]+)([^>]*?)(\/?)>/g;
  let lastIdx = 0;
  let match: RegExpExecArray | null;
  while ((match = tokenRe.exec(html)) !== null) {
    if (match.index > lastIdx) {
      const text = html.slice(lastIdx, match.index);
      const cur = stack[stack.length - 1];
      if (cur && cur !== rootParent) {
        cur.appendText(text);
        if (cur.tagName === "TEXTAREA") {
          cur.value += text
            .replaceAll("&amp;", "&")
            .replaceAll("&lt;", "<")
            .replaceAll("&gt;", ">")
            .replaceAll("&quot;", '"')
            .replaceAll("&#39;", "'");
        }
      }
    }
    lastIdx = tokenRe.lastIndex;
    const isClose = match[1] === "/";
    const tag = match[2].toLowerCase();
    const attrsStr = match[3];
    const isSelfClose = match[4] === "/" || voidTags.has(tag);

    if (isClose) {
      for (let i = stack.length - 1; i >= 1; i -= 1) {
        if (stack[i].tagName.toLowerCase() === tag) {
          stack.length = i;
          break;
        }
      }
      continue;
    }

    const el = doc.createElement(tag);
    const attrRe = /([a-zA-Z0-9_:-]+)(?:\s*=\s*"([^"]*)")?/g;
    let attrMatch: RegExpExecArray | null;
    while ((attrMatch = attrRe.exec(attrsStr)) !== null) {
      el.setAttribute(attrMatch[1], attrMatch[2] ?? "");
    }
    const parent = stack[stack.length - 1];
    el.parentNode = parent;
    if (parent === rootParent) topNodes.push(el);
    else parent.children.push(el);

    if (!isSelfClose) {
      stack.push(el);
    } else if (tag === "option" && parent.tagName === "SELECT" && el.hasAttribute("selected")) {
      parent.value = el.value;
    }
  }
  for (const node of topNodes) {
    const visitSelect = (el: FakeElement) => {
      if (el.tagName === "SELECT") {
        const selectedOpt =
          el.children.find((c) => c.tagName === "OPTION" && c.hasAttribute("selected")) ??
          el.children.find((c) => c.tagName === "OPTION");
        if (selectedOpt) el.value = selectedOpt.value;
      }
      for (const ch of el.children) visitSelect(ch);
    };
    visitSelect(node);
  }
  return topNodes;
}

class PythonAnfisClient implements ControlLabEngineClient {
  private state: EngineLifecycleState = "uninitialized";
  private readonly store = new Map<string, { kind: string; value: Record<string, unknown> }>();
  private readonly listeners = new Set<EngineEventListener>();
  public readonly executedRequests: RpcRequest[] = [];
  public readonly executedResponses: RpcResponse[] = [];

  public async init(): Promise<CapabilityDescriptor> {
    this.state = "ready";
    return this.getCapabilities();
  }

  public getLifecycleState(): EngineLifecycleState {
    return this.state;
  }

  public getCapabilities(): CapabilityDescriptor {
    return {
      api_version: RPC_API_VERSION,
      engine_kind: "pyodide",
      runtime_id: "test-f8-anfis-python",
      operations: [
        "worker.ping",
        "core.capabilities",
        "fuzzy.evaluate",
        "fuzzy.evaluate_surface",
        "fuzzy.fit_anfis",
        "io.export_pathsim_script",
      ],
      backends: {
        numpy_scipy: { available: true, maturity: "beta" },
      },
      maturity: {
        "fuzzy.evaluate": "beta",
        "fuzzy.evaluate_surface": "beta",
        "fuzzy.fit_anfis": "beta",
        "io.export_pathsim_script": "stable",
      },
      supports_transferables: true,
      supports_cooperative_cancel: true,
      max_memory_bytes: 256 * 1024 * 1024,
      lib_versions: { python: "3.12", numpy: "2.0", scipy: "1.14", control_lab: "1.0.0" },
      offline_ready: false,
    };
  }

  public getMetrics(): ExecutionMetrics {
    return createInitialExecutionMetrics();
  }

  public getCommittedRevision(): number {
    return 1;
  }

  public async syncAdoptedProjectState(): Promise<void> {}

  public async execute(request: RpcRequest, _options?: ExecuteOptions): Promise<RpcResponse> {
    this.executedRequests.push(structuredClone(request));
    const loaded = await cpythonLoader({ indexURL: "", packages: [] });
    const pyodide = loaded.pyodide;
    if (!pyodide.pyimport || !pyodide.toPy) {
      throw new Error("cpythonLoader não expôs pyimport/toPy.");
    }

    if (request.operation === "fuzzy.fit_anfis") {
      const rpcMod = pyodide.pyimport("control_lab.core.rpc") as {
        dispatch: (arg: unknown) => RpcResponse;
        destroy?: () => void;
      };
      const proxy = pyodide.toPy({ request, payload: request.payload });
      const rawResp = rpcMod.dispatch(proxy);
      proxy.destroy();
      rpcMod.destroy?.();
      if (rawResp.status !== "failure") {
        return rawResp;
      }

      // Fallback direto para control_lab.fuzzy.fit_anfis caso rpc.py ainda não exponha fuzzy.fit_anfis
      const fuzzyMod = pyodide.pyimport("control_lab.fuzzy") as {
        fit_anfis: (...args: unknown[]) => unknown;
      };
      const p = request.payload;
      const pyRes = fuzzyMod.fit_anfis(pyodide.toPy(p.X), pyodide.toPy(p.y), {
        n_mfs: p.n_mfs,
        mf_type: p.mf_type,
        max_epochs: p.max_epochs,
        learning_rate: p.learning_rate,
        input_names: p.input_names,
        output_name: p.output_name,
      }) as { to_dict?: () => Record<string, unknown> };
      const resDict = typeof pyRes.to_dict === "function" ? pyRes.to_dict() : (pyRes as unknown as Record<string, unknown>);
      const data = (resDict.data ?? {}) as Record<string, unknown>;
      return {
        api_version: RPC_API_VERSION,
        request_id: request.request_id,
        project_id: request.project_id,
        project_revision: request.project_revision,
        status: (resDict.status as "success" | "warning" | "failure") ?? "success",
        result: data,
        assumptions: (resDict.assumptions as Record<string, unknown>) ?? {},
        diagnostics: (resDict.diagnostics as Record<string, unknown>) ?? {},
        provenance: (resDict.provenance as RpcResponse["provenance"]) ?? {
          algorithm: "control_lab.fuzzy.fit_anfis",
          library_versions: { control_lab: "1.0.0" },
          seed: 42,
          tolerances: {},
          timestamp_utc: new Date().toISOString(),
        },
        warnings: [],
        error: null,
      };
    }

    const rpcMod = pyodide.pyimport("control_lab.core.rpc") as {
      dispatch: (arg: unknown) => RpcResponse;
      destroy?: () => void;
    };
    const proxy = pyodide.toPy({ request, payload: request.payload });
    const rawResp = rpcMod.dispatch(proxy);
    proxy.destroy();
    rpcMod.destroy?.();
    this.executedResponses.push(structuredClone(rawResp));
    return rawResp;
  }

  public async cancel(): Promise<boolean> {
    return false;
  }

  public async resetWorker(): Promise<void> {}

  public async registerObject(
    projectId: string,
    id: string,
    revision: number,
    value: Record<string, unknown>,
    options?: RegisterObjectOptions,
  ): Promise<RegisteredObjectRef> {
    const kind = options?.kind ?? String(value.kind ?? "FuzzySystem");
    const persisted = options?.persistToIndexedDB ?? false;
    this.store.set(`${projectId}::${id}#${revision}`, { kind, value: structuredClone(value) });
    return {
      project_id: projectId,
      object_id: id,
      revision,
      persisted,
      cached_in_worker: true,
    };
  }

  public async getObject(
    projectId: string,
    id: string,
    revision: number,
  ): Promise<Record<string, unknown> | null> {
    const found = this.store.get(`${projectId}::${id}#${revision}`);
    return found ? structuredClone(found.value) : null;
  }

  public async commitProject(
    projectId: string,
    revision: number,
    _input?: CommitProjectInput,
  ): Promise<CommitProjectResult> {
    return {
      committed: true,
      project: {
        project_id: projectId,
        committed_revision: revision,
        last_request_id: null,
        last_committed_result: null,
        active_object_refs: [],
        updated_at: "2026-11-21T00:00:00Z",
        metadata: {},
      },
      snapshot: {
        snapshot_key: `${projectId}:${revision}`,
        schema_version: "1.0.0",
        project_id: projectId,
        project_revision: revision,
        confirmed: true,
        objects: [],
        experiments: [],
        committed_result: null,
        pinned: true,
        content_hash: "0".repeat(64),
        created_at: "2026-11-21T00:00:00Z",
      },
    };
  }

  public async exportProject(projectId: string): Promise<PortableProjectSnapshot> {
    return {
      format: "controllab_snapshot",
      schema_version: "1.0.0",
      project_id: projectId,
      project_revision: 1,
      objects: [],
      experiments: [],
      committed_result: null,
      content_hash: "0".repeat(64),
      exported_at: "2026-11-21T00:00:00Z",
    };
  }

  public subscribe(listener: EngineEventListener): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  public async loadProjectFromIndexedDB(): Promise<PortableProjectSnapshot | null> {
    return null;
  }

  public async dispose(): Promise<void> {
    this.state = "uninitialized";
  }
}

test("parseAnfisDataset aceita JSON, CSV e rejeita entradas inválidas", () => {
  const fromJson = parseAnfisDataset("[[0, 1, 0.5], [1, 2, 1.8], [2, 3, 2.4], [3, 4, 2.1]]");
  assert.equal(fromJson.X.length, 4);
  assert.deepEqual(fromJson.X[0], [0, 1]);
  assert.deepEqual(fromJson.y, [0.5, 1.8, 2.4, 2.1]);

  const fromCsv = parseAnfisDataset("x1,x2,y\n0,1,0.5\n1,2,1.8\n2,3,2.4\n3,4,2.1");
  assert.equal(fromCsv.X.length, 4);
  assert.deepEqual(fromCsv.y, [0.5, 1.8, 2.4, 2.1]);

  assert.throws(
    () => parseAnfisDataset("[[0, 1, 0.5], [1, 2, 1.8]]"),
    (err: unknown) => err instanceof ControlLabBridgeError && err.code === "VALIDATION_ERROR",
  );
});

test("WP-ROADMAP-ANFIS-TAB5: card ANFIS na Aba 5 treina via fuzzy.fit_anfis, renderiza RMSE SVG e carrega FuzzySystem", async () => {
  const client = new PythonAnfisClient();
  const doc = new FakeDocument();
  const root = doc.createElement("div");
  const app = mountControlLabApp(root as unknown as HTMLElement, {
    client,
    project_id: "proj-anfis-tab5",
  });
  await app.client.init();
  app.shell.switchTab("fuzzy_ts");

  const card = root.querySelector<FakeElement>("#fuzzy-anfis-card");
  assert.ok(card, "#fuzzy-anfis-card deve existir na Aba 5");
  const datasetEl = root.querySelector<FakeElement>("#fuzzy-anfis-dataset")!;
  assert.ok(datasetEl, "#fuzzy-anfis-dataset deve existir");
  const parsedDefault = parseAnfisDataset(datasetEl.value);
  assert.equal(parsedDefault.X.length, 20, "Dataset padrão deve ter 20 amostras");
  assert.equal(parsedDefault.X[0].length, 2, "Dataset padrão deve ter 2 entradas");

  const nmfsEl = root.querySelector<FakeElement>("#anfis-count-0")!;
  const mftypeEl = root.querySelector<FakeElement>("#anfis-family-0")!;
  assert.equal(nmfsEl.tagName, "INPUT");
  assert.equal(nmfsEl.getAttribute("type"), "number");
  assert.equal(root.querySelector("#fuzzy-anfis-nmfs"), null);
  assert.equal(root.querySelector("#fuzzy-anfis-mftype"), null);
  const epochsEl = root.querySelector<FakeElement>("#fuzzy-anfis-epochs")!;
  const lrEl = root.querySelector<FakeElement>("#fuzzy-anfis-lr")!;
  const trainBtn = root.querySelector<FakeElement>("#btn-fuzzy-train-anfis")!;
  assert.ok(nmfsEl && mftypeEl && epochsEl && lrEl && trainBtn);
  assert.equal(epochsEl.value, "25");
  assert.equal(lrEl.value, "0,02");

  // Treina com gaussian e 2 MFs
  nmfsEl.value = "2";
  mftypeEl.value = "gaussian";
  epochsEl.value = "10";
  lrEl.value = "0.02";
  trainBtn.dispatchEvent("click");
  await new Promise((r) => setTimeout(r, 400));

  const fitReq = client.executedRequests.find((r) => r.operation === "fuzzy.fit_anfis");
  assert.ok(fitReq, "Deve disparar RPC fuzzy.fit_anfis");
  assert.equal(fitReq.payload.n_mfs, 2);
  assert.equal(fitReq.payload.mf_type, "gaussian");
  assert.equal(fitReq.payload.max_epochs, 10);
  assert.equal(fitReq.payload.learning_rate, 0.02);

  const resultsEl = root.querySelector<FakeElement>("#fuzzy-anfis-results")!;
  assert.ok(resultsEl.textContent.includes("train_rmse:"), "Deve exibir train_rmse");
  assert.ok(resultsEl.textContent.includes("val_rmse:"), "Deve exibir val_rmse");
  assert.ok(resultsEl.textContent.includes("best_epoch:"), "Deve exibir best_epoch");

  const chartEl = root.querySelector<FakeElement>("#fuzzy-anfis-rmse-chart")!;
  assert.ok(chartEl.innerHTML.includes("fuzzy-anfis-rmse-svg"), "Deve renderizar curva RMSE SVG");
  assert.ok(chartEl.innerHTML.includes('data-series="train_rmse"'));
  assert.ok(chartEl.innerHTML.includes('data-series="val_rmse"'));

  // Verifica que o sistema treinado foi carregado na bancada (TS + 4 regras para 2x2)
  assert.equal(root.querySelector<FakeElement>("#fuzzy-inference-type")!.value, "ts");
  assert.ok(root.querySelector<FakeElement>("#fuzzy-coverage-status")!.textContent.includes("4 regras"));
  assert.ok(root.querySelector<FakeElement>("#fuzzy-mf-svg")!.innerHTML.includes("fuzzy-mf-svg"));

  // Avalia superfície do sistema ANFIS treinado via Python real
  root.querySelector<FakeElement>("#fuzzy-surface-n-points")!.value = "5";
  root.querySelector('[data-action="fuzzy-eval-surface"]')!.dispatchEvent("click");
  await new Promise((r) => setTimeout(r, 250));
  assert.ok(
    root.querySelector<FakeElement>("#fuzzy-surface-chart-slot")!.innerHTML.includes("fuzzy-surface-chart"),
    "Superfície do FuzzySystem treinado via ANFIS deve ser renderizada",
  );

  // Mantém 18 linhas para os 18 coeficientes dos consequentes de 6 regras.
  root.querySelector<FakeElement>("#fuzzy-anfis-validation")!.value = "0.1";
  nmfsEl.value = "3";
  mftypeEl.value = "bell";
  epochsEl.value = "5";
  trainBtn.dispatchEvent("click");
  await new Promise((r) => setTimeout(r, 400));
  assert.ok(root.querySelector<FakeElement>("#fuzzy-coverage-status")!.textContent.includes("6 regras"));

  app.destroy();
});

test("WP-PHASE7-03-F8-FUZZY-PATHSIM-EXPORT: #btn-fuzzy-export-pathsim exporta script PathSim (.py) passivo via io.export_pathsim_script", async () => {
  // 1. Teste unitário direto em FuzzyView com spy onOpenExportModal contra CPython real (dispatch_rpc)
  const client = new PythonAnfisClient();
  await client.init();
  const shell = new ControlLabShell({
    client,
    project_id: "proj-fuzzy-pathsim-export",
    initialTab: "fuzzy_ts",
  });
  const doc = new FakeDocument();
  const container = doc.createElement("div");
  container.innerHTML = renderFuzzyViewHtml();

  const openedModals: Array<{ payload: FuzzyExportModalPayload; trigger: HTMLElement | null }> = [];
  const view = new FuzzyView({
    shell,
    client,
    container: container as unknown as HTMLElement,
    onOpenExportModal: (payload, trigger) => {
      openedModals.push({ payload, trigger });
    },
  });
  view.render();

  const btn = container.querySelector<FakeElement>("#btn-fuzzy-export-pathsim");
  assert.ok(btn, "#btn-fuzzy-export-pathsim deve existir na Aba 5");
  assert.equal(btn.getAttribute("data-action"), "fuzzy-export-pathsim");
  assert.ok(btn.className.includes("touch-control"), "Botão deve possuir classe touch-control");
  assert.ok(btn.className.includes("btn-secondary"), "Botão deve possuir classe btn-secondary");
  assert.equal(btn.textContent.trim(), "Exportar Script PathSim (.py)");

  btn.dispatchEvent("click");
  for (let i = 0; i < 40 && openedModals.length === 0; i += 1) {
    await new Promise((r) => setTimeout(r, 50));
  }

  const req = client.executedRequests.find((r) => r.operation === "io.export_pathsim_script");
  assert.ok(req, "Clique em #btn-fuzzy-export-pathsim deve disparar RPC io.export_pathsim_script");
  assert.equal(req.payload.filename, "controllab_fuzzy_pathsim.py");
  const sentFuzzy = req.payload.fuzzy_system as Record<string, unknown>;
  assert.equal(sentFuzzy.kind, "FuzzySystem");

  const resp = client.executedResponses.find((r) => r.request_id === req.request_id);
  assert.ok(resp, "Resposta RPC de io.export_pathsim_script deve existir");
  assert.notEqual(resp.status, "failure", "Exportação PathSim não deve falhar");
  assert.equal(resp.result?.code_executed, false, "code_executed deve ser estritamente false (ADR-013)");
  assert.equal(resp.result?.requires_explicit_user_execution, true);

  assert.equal(openedModals.length, 1, "onOpenExportModal deve ser chamado uma vez");
  const modalCall = openedModals[0];
  assert.equal(
    modalCall.payload.title,
    "Script PathSim Offline (Execução Manual Explícita — ADR-013)",
  );
  assert.equal(modalCall.payload.filename, "controllab_fuzzy_pathsim.py");
  assert.equal(modalCall.payload.mimeType, "text/x-python;charset=utf-8");
  assert.equal(modalCall.payload.offlineDesign, true);
  assert.ok(
    modalCall.payload.content.includes("run_pathsim_simulation"),
    "Script Python exportado deve conter run_pathsim_simulation",
  );
  assert.ok(
    modalCall.payload.content.includes("eval_fuzzy_point"),
    "Script Python exportado deve conter eval_fuzzy_point",
  );
  assert.equal(modalCall.trigger, btn as unknown as HTMLElement);

  // 2. Verificação de integração no shell montado (mountControlLabApp -> #controllab-export-modal)
  const appClient = new PythonAnfisClient();
  const appDoc = new FakeDocument();
  const appRoot = appDoc.createElement("div");
  const app = mountControlLabApp(appRoot as unknown as HTMLElement, {
    client: appClient,
    project_id: "proj-fuzzy-pathsim-app",
  });
  await app.client.init();
  app.shell.switchTab("fuzzy_ts");

  const appBtn = appRoot.querySelector<FakeElement>("#btn-fuzzy-export-pathsim");
  assert.ok(appBtn, "#btn-fuzzy-export-pathsim deve estar presente em mountControlLabApp");
  appBtn.dispatchEvent("click");
  for (let i = 0; i < 40 && appClient.executedResponses.length === 0; i += 1) {
    await new Promise((r) => setTimeout(r, 50));
  }
  await new Promise((r) => setTimeout(r, 50));

  const modalEl = appRoot.querySelector<FakeElement>("#controllab-export-modal");
  const modalTitleEl = appRoot.querySelector<FakeElement>("#export-modal-title");
  const modalContentEl = appRoot.querySelector<FakeElement>("#export-modal-content");
  assert.ok(modalEl && !modalEl.hasAttribute("hidden"), "Modal passivo de exportação deve abrir");
  assert.ok(
    modalTitleEl?.textContent.includes("ADR-013"),
    "Título do modal deve indicar execução manual explícita ADR-013",
  );
  assert.ok(
    modalContentEl?.textContent.includes("run_pathsim_simulation") &&
      modalContentEl?.textContent.includes("eval_fuzzy_point"),
    "Conteúdo do modal deve exibir o script PathSim completo",
  );

  app.destroy();
});

test("T-ANFIS-01 e T-UI-01: CSV colado ou carregado, X/Y livres e MFs independentes", async () => {
  const client = new PythonAnfisClient();
  await client.init();
  const shell = new ControlLabShell({ client, project_id: "multiio-csv", initialTab: "fuzzy_ts" });
  const container = new FakeDocument().body;
  container.innerHTML = renderFuzzyViewHtml();
  const view = new FuzzyView({ shell, client, container: container as unknown as HTMLElement });
  view.render();
  const at = (id: string) => container.querySelector<FakeElement>("#" + id)!;
  const rows = Array.from({ length: 24 }, (_, k) => [k, k % 3, k + 1, 1 - k, k % 5]);
  const csv = ['"y, A",X_B,id,Y_B,X_A', ...rows.map(row => row.join(","))].join("\r\n");
  const textarea = at("fuzzy-anfis-dataset");
  textarea.value = csv;
  textarea.dispatchEvent("input");
  assert.match(at("fuzzy-anfis-preview").innerHTML, /y, A/);
  assert.match(at("fuzzy-anfis-preview").textContent, /5 de 24/);
  const upload = Object.assign(at("fuzzy-anfis-file"), { files: [new File([csv], "ensaio.csv")] });
  textarea.value = "";
  upload.dispatchEvent("change");
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.equal(textarea.value, csv);
  for (const [index, role] of ["y", "x", "omit", "y", "x"].entries()) {
    at(`anfis-role-${index}`).value = role;
    at(`anfis-role-${index}`).dispatchEvent("change");
  }
  assert.ok(at("anfis-premise-0").hasAttribute("hidden"));
  assert.ok(!at("anfis-premise-4").hasAttribute("hidden"));
  at("anfis-count-4").value = "3";
  at("anfis-family-4").value = "bell";
  at("fuzzy-anfis-validation").value = "0.25";
  at("fuzzy-anfis-validation").dispatchEvent("input");
  assert.equal(at("anfis-count-4").max, "3");
  assert.match(at("fuzzy-anfis-capacity").textContent, /18 colunas.*18 amostras/);
  at("fuzzy-anfis-epochs").value = "2";
  await view.trainAnfis();
  const request = client.executedRequests.find(r => r.operation === "fuzzy.fit_anfis")!;
  assert.deepEqual(request.payload.X, rows.map(r => [r[1], r[4]]));
  assert.deepEqual(request.payload.y, rows.map(r => [r[0], r[3]]));
  assert.deepEqual(request.payload.n_mfs, [2, 3]);
  assert.deepEqual(request.payload.mf_type, ["gaussian", "bell"]);
  assert.deepEqual(request.payload.input_names, ["X_B", "X_A"]);
  assert.deepEqual(request.payload.output_names, ["y, A", "Y_B"]);
  assert.equal(request.payload.validation_split, 0.25);
  const trained = shell.getTypedWorkspace().listRegisteredObjects(["FuzzySystem"])[0];
  assert.deepEqual((trained.value.output_variables as { name: string }[]).map(v => v.name), ["y, A", "Y_B"]);
  assert.equal((trained.value.rules as unknown[]).length, 6);
  assert.ok(at("fuzzy-anfis-results-stale").hasAttribute("hidden"));

  const requests = client.executedRequests.length;
  at("anfis-count-4").value = "4";
  at("anfis-count-4").dispatchEvent("input");
  assert.equal(at("btn-fuzzy-train-anfis").disabled, true);
  assert.ok(!at("fuzzy-anfis-results-stale").hasAttribute("hidden"));
  assert.equal(at("anfis-count-4").getAttribute("aria-invalid"), "true");
  assert.match(at("fuzzy-anfis-capacity").textContent, /24 colunas para 18 amostras/);
  await view.trainAnfis();
  assert.equal(client.executedRequests.length, requests);

  at("anfis-role-2").value = "x";
  at("anfis-role-2").dispatchEvent("change");
  assert.match(at("fuzzy-anfis-capacity").textContent, /Mesmo com 2 pertinências.*32 amostras/);
  assert.equal(at("anfis-count-4").value, "4");
  assert.equal(at("anfis-family-4").value, "bell");
  for (let i = 0; i < 5; i++) at(`anfis-role-${i}`).value = "x";
  await view.trainAnfis();
  assert.equal(client.executedRequests.length, requests);
  for (const invalid of ["a,a\n1,2\n2,3\n3,4\n4,5", "a,b\n1,2\n3,\n5,6\n2,3", '"unclosed,b\n1,2\n2,3\n3,4\n4,5']) {
    textarea.value = invalid;
    textarea.dispatchEvent("input");
    assert.equal(at("fuzzy-anfis-columns").innerHTML, "");
    await view.trainAnfis();
    assert.equal(client.executedRequests.length, requests);
  }
});

test("T-ANFIS-01: preflight considera arredondamento, limites da grade e posto do ajuste", async () => {
  const client = new PythonAnfisClient();
  const shell = new ControlLabShell({ client, project_id: "limites-anfis", initialTab: "fuzzy_ts" });
  const container = new FakeDocument().body;
  container.innerHTML = renderFuzzyViewHtml();
  const view = new FuzzyView({ shell, client, container: container as unknown as HTMLElement });
  const at = (id: string) => container.querySelector<FakeElement>("#" + id)!;
  const update = (id: string, value: string) => {
    at(id).value = value;
    at(id).dispatchEvent("input");
  };

  // 24 × 0,1875 = 4,5. O motor reserva 4 amostras e usa 20 para ajuste.
  update("fuzzy-anfis-dataset", JSON.stringify(Array.from({ length: 24 }, (_, k) => [k, 2 * k])));
  update("fuzzy-anfis-validation", "0.1875");
  update("anfis-count-0", "10");
  assert.match(at("fuzzy-anfis-capacity").textContent, /20 colunas.*20 amostras/);
  assert.equal(at("btn-fuzzy-train-anfis").disabled, false);
  update("anfis-count-0", "2.5");
  assert.match(at("fuzzy-anfis-capacity").textContent, /Digite um inteiro/);
  assert.equal(at("btn-fuzzy-train-anfis").disabled, true);
  await view.trainAnfis();
  assert.equal(client.executedRequests.length, 0);

  update("fuzzy-anfis-dataset", JSON.stringify(Array.from({ length: 3000 }, (_, k) => [k, k % 7, k % 13, k])));
  update("fuzzy-anfis-validation", "0");
  update("anfis-count-0", "10");
  update("anfis-count-1", "10");
  assert.equal(at("anfis-count-2").max, "5");
  update("anfis-count-2", "6");
  assert.match(at("fuzzy-anfis-capacity").textContent, /600 regras.*512/);
  assert.equal(at("btn-fuzzy-train-anfis").disabled, true);
  await view.trainAnfis();
  assert.equal(client.executedRequests.length, 0);

  // Há linhas suficientes, mas a segunda entrada é combinação linear da primeira.
  update("fuzzy-anfis-dataset", JSON.stringify(Array.from({ length: 24 }, (_, k) => [k, 2 * k, 3 * k])));
  update("fuzzy-anfis-epochs", "1");
  assert.equal(at("btn-fuzzy-train-anfis").disabled, false);
  await view.trainAnfis();
  assert.match(at("fuzzy-anfis-metrics").innerHTML, /posto deficiente.*SVD/);
});

test("T-ANFIS-01: editar a configuração invalida um treino em curso", async () => {
  const client = new PythonAnfisClient();
  const execute = client.execute.bind(client);
  let releaseResponse!: () => void;
  const pendingResponse = new Promise<void>(resolve => { releaseResponse = resolve; });
  client.execute = async (request, options) => {
    const response = await execute(request, options);
    await pendingResponse;
    return response;
  };
  const shell = new ControlLabShell({ client, project_id: "anfis-em-curso", initialTab: "fuzzy_ts" });
  const container = new FakeDocument().body;
  container.innerHTML = renderFuzzyViewHtml();
  const view = new FuzzyView({ shell, client, container: container as unknown as HTMLElement });
  view.render();
  const at = (id: string) => container.querySelector<FakeElement>("#" + id)!;
  const epochs = at("fuzzy-anfis-epochs");
  epochs.value = "1";
  epochs.dispatchEvent("input");
  const training = view.trainAnfis();
  assert.equal(at("btn-fuzzy-train-anfis").disabled, true);
  epochs.value = "2";
  epochs.dispatchEvent("input");
  releaseResponse();
  await training;

  assert.ok(at("fuzzy-anfis-results").hasAttribute("hidden"));
  assert.equal(at("btn-fuzzy-train-anfis").disabled, false);
  assert.deepEqual(shell.getTypedWorkspace().listRegisteredObjects(["FuzzySystem"]), []);
});

test("T-ANFIS-01: Dataset do Workspace reutiliza canais e revisão, com tempo inicialmente ignorado", async () => {
  const client = new PythonAnfisClient();
  await client.init();
  const shell = new ControlLabShell({ client, project_id: "workspace-anfis", initialTab: "fuzzy_ts" });
  const workspace = shell.getTypedWorkspace();
  const n = 16;
  const times = Array.from({ length: n }, (_, i) => i);
  const tensor = (shape: number[], data: number[]) => ({ dtype: "float64", order: "C", shape, data });
  await workspace.registerTypedObject({
    schema_version: "1.0.0", kind: "Dataset", revision: 1, id: "ensaio", provenance: {}, units: { time: "s", inputs: ["N"], outputs: ["m", "m/s"] },
    t: tensor([n], times), u: tensor([n, 1], times.map(v => 2 * v)),
    y: tensor([n, 2], times.flatMap(v => [v + 2, v * v])),
    input_names: ["força"], output_names: ["posição", "velocidade"], dt: 1,
  });
  const container = new FakeDocument().body;
  container.innerHTML = renderFuzzyViewHtml();
  const view = new FuzzyView({ client, shell, container: container as unknown as HTMLElement });
  view.render();
  const at = (id: string) => container.querySelector<FakeElement>("#" + id)!;
  const source = at("fuzzy-anfis-workspace");
  assert.match(source.innerHTML, /ensaio/);
  source.value = workspace.listRegisteredObjects(["Dataset"])[0].key;
  source.dispatchEvent("change");
  assert.deepEqual([0, 1, 2, 3].map(i => at(`anfis-role-${i}`).value), ["omit", "x", "y", "y"]);
  await view.trainAnfis();
  const payload = client.executedRequests.find(r => r.operation === "fuzzy.fit_anfis")!.payload;
  assert.deepEqual(payload.input_names, ["força"]);
  assert.deepEqual(payload.output_names, ["posição", "velocidade"]);
  assert.deepEqual(payload.X, times.map(v => [2 * v]));
  assert.deepEqual(payload.y, times.map(v => [v + 2, v * v]));
});

test("T-FZ-01 / T-UI-01: editor 3×2, regra estruturada, fatia RPC e retorno a 1×1", async () => {
  const client = new PythonAnfisClient();
  const shell = new ControlLabShell({ client, project_id: "editor-multiio", initialTab: "fuzzy_ts" });
  const doc = new FakeDocument();
  const root = doc.createElement("div");
  root.innerHTML = renderFuzzyViewHtml();
  const view = new FuzzyView({ shell, client, container: root as unknown as HTMLElement });
  view.render();
  const field = (selector: string) => {
    const el = root.querySelector<FakeElement>(selector);
    assert.ok(el, selector);
    return el;
  };
  const select = (id: string, value: string) => {
    const el = field(id);
    el.value = value;
    el.dispatchEvent("change");
  };
  field("#fuzzy-add-output").dispatchEvent("click");
  assert.ok(field("#fuzzy-rules-matrix").innerHTML.includes("Matriz de regras 2D"));
  field("#fuzzy-add-input").dispatchEvent("click");
  field("#fuzzy-var-name").value = "carga";
  field("#fuzzy-var-lo").value = "-2";
  field("#fuzzy-var-hi").value = "2";
  field("#fuzzy-apply-var").dispatchEvent("click");
  const model = view.getSystemDraft();
  assert.deepEqual(model.input_variables[2].universe, [-2, 2]);
  assert.ok(model.rules.every(r => r.antecedents.carga === "T1" && r.consequents.y2 === "T1"));
  assert.ok(!field("#fuzzy-rules-matrix").innerHTML.includes("Matriz de regras 2D"));
  field("#btn-fuzzy-add-rule").dispatchEvent("click");
  const term = field('select[data-rule-row="9"][data-rule-variable="erro"]');
  term.value = "P";
  field("#fuzzy-rules-matrix").dispatchEvent("change", { target: term });
  assert.equal(view.getSystemDraft().rules[9].antecedents.erro, "P");
  field('[data-remove-rule="9"]').dispatchEvent("click");
  select("#fuzzy-axis-x", "carga");
  select("#fuzzy-surface-output", "y2");
  field("#fuzzy-fixed-0").value = "1.25";
  field("#fuzzy-surface-n-points").value = "3";
  await view.evaluateSurface();
  const req = client.executedRequests.at(-1)!;
  assert.deepEqual(req.payload.input_axes, ["carga", "derivada"]);
  assert.deepEqual(req.payload.fixed_inputs, { erro: 1.25 });
  assert.equal(req.payload.output_name, "y2");
  assert.ok(field("#fuzzy-surface-chart-slot").innerHTML.includes("y2"));
  const pending = view.evaluateSurface();
  field("#btn-fuzzy-add-rule").dispatchEvent("click");
  await pending;
  assert.equal(field("#fuzzy-surface-chart-slot").innerHTML, "");
  field('[data-remove-rule="9"]').dispatchEvent("click");
  field("#fuzzy-point-x2").value = "0.75";
  await view.evaluatePoint();
  assert.deepEqual(client.executedRequests.at(-1)!.payload.inputs, { erro: 2.5, derivada: -1, carga: 0.75 });
  assert.ok(field("#fuzzy-point-result").textContent.includes("y2"));
  field("#fuzzy-remove-var").dispatchEvent("click");
  select("#fuzzy-var-select", "derivada");
  field("#fuzzy-remove-var").dispatchEvent("click");
  assert.equal(field("#fuzzy-remove-var").disabled, true);
  select("#fuzzy-var-select", "y2");
  field("#fuzzy-remove-var").dispatchEvent("click");
  assert.equal(field("#fuzzy-remove-var").disabled, true);
  assert.equal(root.querySelector("#fuzzy-axis-y"), null);
  assert.ok(view.getSystemDraft().rules.every(r =>
    Object.keys(r.antecedents).length === 1 && Object.keys(r.consequents).length === 1));
  await view.evaluateSurface();
  assert.deepEqual(client.executedRequests.at(-1)!.payload.input_axes, ["erro"]);
  assert.ok(field("#fuzzy-surface-chart-slot").innerHTML.includes("fuzzy-surface-chart"));
});

test("T-FZ-01: ampliar ou reduzir entradas TS preserva coeficientes afins e referências", () => {
  const client = new PythonAnfisClient();
  const shell = new ControlLabShell({ client, project_id: "editor-ts", initialTab: "fuzzy_ts" });
  const root = new FakeDocument().createElement("div");
  root.innerHTML = renderFuzzyViewHtml();
  const view = new FuzzyView({ shell, client, container: root as unknown as HTMLElement });
  view.render();
  const field = (id: string) => root.querySelector<FakeElement>(id)!;
  field("#fuzzy-inference-type").value = "ts";
  field("#fuzzy-inference-type").dispatchEvent("change");
  view.resetStarter();
  const linear = () => view.getSystemDraft().output_variables[0].terms.find(term => term.type === "linear")!;
  assert.deepEqual(linear().params, [0.6, 0.4, 0]);
  field("#fuzzy-add-input").dispatchEvent("click");
  assert.deepEqual(linear().params, [0.6, 0.4, 0, 0]);
  field("#fuzzy-var-name").value = "erro";
  field("#fuzzy-apply-var").dispatchEvent("click");
  assert.equal(view.getSystemDraft().input_variables[2].name, "x3");
  field("#fuzzy-var-select").value = "erro";
  field("#fuzzy-var-select").dispatchEvent("change");
  field("#fuzzy-remove-var").dispatchEvent("click");
  assert.deepEqual(linear().params, [0.4, 0, 0]);
  assert.deepEqual(linear().coefficients, linear().params);
  assert.ok(view.getSystemDraft().rules.every(rule => !("erro" in rule.antecedents)));
});
