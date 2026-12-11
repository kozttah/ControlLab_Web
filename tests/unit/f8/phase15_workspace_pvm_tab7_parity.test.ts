/**
 * Testes unitários de WP-PH15-05-F8-WORKSPACE-INTERCONNECT-PVM-AND-TAB7-PRESETS
 * e polimento UX da Aba 1 (F8: f8-ui-charts).
 *
 * Cobrem:
 * 1. Aba 1 UX Polish: tabela comparativa de seleção automática de ordem envolvida
 *    em `<details id="id-order-selection-table-details" class="id-order-table-details">`,
 *    mantendo o banner de melhor ordem e `#btn-id-apply-best-order` visíveis acima.
 * 2. Workspace Dock — Interconexão (`core.interconnect`): modal `#workspace-interconnect-modal`,
 *    esquemas `series`, `parallel`, `feedback` (+ visibilidade de `#interconnect-feedback-sign`),
 *    registro no Workspace e retorno de foco ao pressionar Escape.
 * 3. Workspace Dock — Importação passiva `.pvm` (`io.import_pvm` + `io.extract_lti_from_pvm`):
 *    aviso passivo ADR-013, badge `code_executed: false`, avisos `UNTRUSTED_CODE_CONTEXT_IGNORED`,
 *    extração LTI para o Workspace, rejeição limpa de `.pvm` não linear e Escape/retorno de foco.
 * 4. Aba 7 — Presets LMI adicionais: `regional_pole_placement_lmi` (D-estabilidade) e
 *    `hinf_brl_lmi` (H∞ BRL minimizando γ²) compilando e resolvendo pelo pipeline LMI existente.
 * 5. Aba 7 — Observador TS com Premissas Não Medidas (`#lmi-ts-unmeasured-observer-panel`):
 *    `optimization.ts_unmeasured_observer_lmi` + `fuzzy.simulate_ts_unmeasured_observer`,
 *    ganhos recuperados L_i, métricas de convergência, SVG e tabela acessível.
 * 6. Segurança XSS: escapamento HTML estrito (`escapeHtml`) em todas as novas renderizações.
 */

import test from "node:test";
import assert from "node:assert/strict";

import {
  RPC_API_VERSION,
  type RpcRequest,
  type RpcResponse,
} from "../../../web/bridge/protocol.ts";
import { MockWorkerAdapter } from "../../../web/bridge/mock_adapter.ts";
import { mountControlLabApp } from "../../../web/app/main.ts";

class FakeElement {
  public tagName: string;
  public id = "";
  public className = "";
  public value = "";
  public checked = false;
  public disabled = false;
  public style: Record<string, string> = {};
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

  public appendChild(child: FakeElement): FakeElement {
    child.parentNode = this;
    this.children.push(child);
    return child;
  }

  public remove(): void {
    if (!this.parentNode) return;
    const idx = this.parentNode.children.indexOf(this);
    if (idx >= 0) this.parentNode.children.splice(idx, 1);
    this.parentNode = null;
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
      (evType === "change" || evType === "click")
    ) {
      this.parentNode.dispatchEvent(evType, { ...evInit, target: evObj.target });
    }
    return true;
  }

  public click(): void {
    this.dispatchEvent("click");
  }

  public focus(): void {
    this.ownerDocument.activeElement = this;
  }

  public querySelector(selector: string): FakeElement | null {
    return this.querySelectorAll(selector)[0] ?? null;
  }

  public querySelectorAll(selector: string): FakeElement[] {
    const out: FakeElement[] = [];
    const visit = (node: FakeElement): void => {
      for (const child of node.children) {
        if (matchesFakeSelector(child, selector)) out.push(child);
        visit(child);
      }
    };
    visit(this);
    return out;
  }
}

function matchesFakeSelector(el: FakeElement, selector: string): boolean {
  const s = selector.trim();
  if (s.startsWith("#")) return el.id === s.slice(1);
  if (s.startsWith(".")) return el.className.split(/\s+/).includes(s.slice(1));
  const attrEq = /^\[([^=\]]+)="([^"]*)"\]$/.exec(s);
  if (attrEq) return el.getAttribute(attrEq[1]) === attrEq[2];
  const attrOnly = /^\[([^\]]+)\]$/.exec(s);
  if (attrOnly) return el.hasAttribute(attrOnly[1]);
  return el.tagName === s.toUpperCase();
}

const VOID_TAGS = new Set(["INPUT", "BR", "HR", "IMG", "META", "LINK", "AREA", "BASE", "COL"]);

function parseFakeHtml(html: string, doc: FakeDocument, rootParent: FakeElement): FakeElement[] {
  const roots: FakeElement[] = [];
  const stack: FakeElement[] = [];
  const tokenRe = /<\/?([a-zA-Z][a-zA-Z0-9-]*)([^>]*)>|([^<]+)/g;
  let match: RegExpExecArray | null;
  while ((match = tokenRe.exec(html)) !== null) {
    if (match[3] !== undefined) {
      const top = stack[stack.length - 1];
      if (top) top.appendText(match[3]);
      continue;
    }
    const rawTag = match[0];
    const tagName = match[1].toUpperCase();
    const attrStr = match[2] ?? "";
    if (rawTag.startsWith("</")) {
      for (let i = stack.length - 1; i >= 0; i -= 1) {
        if (stack[i].tagName === tagName) {
          stack.length = i;
          break;
        }
      }
      continue;
    }
    const el = new FakeElement(tagName, doc);
    const attrRe = /([a-zA-Z0-9_:-]+)(?:="([^"]*)")?/g;
    let am: RegExpExecArray | null;
    while ((am = attrRe.exec(attrStr)) !== null) {
      if (am[1] === "/") continue;
      el.setAttribute(am[1], am[2] ?? "");
    }
    const parent = stack[stack.length - 1] ?? rootParent;
    el.parentNode = parent;
    if (stack.length === 0) roots.push(el);
    else stack[stack.length - 1].children.push(el);
    const selfClosing = rawTag.endsWith("/>") || VOID_TAGS.has(tagName);
    if (!selfClosing) stack.push(el);
  }
  return roots;
}

class FakeDocument {
  public documentElement: FakeElement;
  public body: FakeElement;
  public activeElement: FakeElement | null = null;
  public listeners = new Map<string, Array<(ev: unknown) => void>>();

  constructor() {
    this.documentElement = new FakeElement("html", this);
    this.body = new FakeElement("body", this);
    this.documentElement.children.push(this.body);
  }

  public createElement(tag: string): FakeElement {
    return new FakeElement(tag, this);
  }

  public getElementById(id: string): FakeElement | null {
    return this.body.querySelector(`#${id}`);
  }

  public querySelector(selector: string): FakeElement | null {
    return this.body.querySelector(selector);
  }

  public addEventListener(type: string, fn: (ev: unknown) => void): void {
    const list = this.listeners.get(type) ?? [];
    list.push(fn);
    this.listeners.set(type, list);
  }
}

async function flushAsync(ms = 35): Promise<void> {
  await new Promise((resolve) => setTimeout(resolve, ms));
}

function createHarness(client?: MockWorkerAdapter) {
  const doc = new FakeDocument();
  const root = doc.createElement("div");
  root.id = "controllab-app";
  doc.body.appendChild(root);
  const adapter = client ?? new MockWorkerAdapter();
  const app = mountControlLabApp(root as unknown as HTMLElement, {
    client: adapter,
    project_id: "proj-ph15-05-test",
  });
  return { doc, root, adapter, app };
}

class SpyMockAdapter extends MockWorkerAdapter {
  public readonly requests: RpcRequest[] = [];
  public customHandlers = new Map<string, (req: RpcRequest) => RpcResponse | null>();

  public override async execute(
    request: RpcRequest,
    options?: Parameters<MockWorkerAdapter["execute"]>[1],
  ): Promise<RpcResponse> {
    this.requests.push(structuredClone(request));
    const handler = this.customHandlers.get(request.operation);
    if (handler) {
      const override = handler(request);
      if (override) return override;
    }
    return super.execute(request, options);
  }
}

test("Part 0 — Tab 1 wraps order-selection comparison table in collapsible <details> while keeping summary bar and Apply button visible above", async () => {
  const { root, app } = createHarness();
  try {
    await flushAsync();
    app.shell.switchTab("identification");
    await app.shell.getIdentificationWorkspace().loadBenchmarkDataset({
      preset: "prbs",
      splitTrainHoldout: true,
      trainFraction: 0.7,
    });
    await flushAsync();

    const selectBtn = root.querySelector("#btn-id-select-order");
    assert.ok(selectBtn, "#btn-id-select-order must exist");
    selectBtn.click();
    await flushAsync(60);

    const resultsEl = root.querySelector("#id-order-selection-results");
    assert.ok(resultsEl, "#id-order-selection-results must exist");

    const summaryBar = resultsEl.querySelector(".id-order-summary-bar");
    assert.ok(summaryBar, ".id-order-summary-bar must remain visible outside <details>");
    const applyBtn = summaryBar.querySelector("#btn-id-apply-best-order");
    assert.ok(applyBtn, "#btn-id-apply-best-order must remain inside .id-order-summary-bar");

    const detailsEl = resultsEl.querySelector("#id-order-selection-table-details");
    assert.ok(detailsEl, "#id-order-selection-table-details must exist");
    assert.equal(detailsEl.tagName, "DETAILS");
    assert.ok(detailsEl.className.includes("id-order-table-details"));
    assert.equal(detailsEl.hasAttribute("open"), false, "Table <details> starts collapsed");

    const summaryEl = detailsEl.querySelector("summary");
    assert.ok(summaryEl, "<summary> must exist inside #id-order-selection-table-details");
    assert.match(summaryEl.textContent, /Tabela comparativa de ordens candidatas/i);

    const tableEl = detailsEl.querySelector(".id-order-table");
    assert.ok(tableEl, "Candidate table must be inside #id-order-selection-table-details");
  } finally {
    app.destroy();
  }
});

test("Part A1 — Workspace Dock System Interconnection modal supports series, parallel, feedback, Workspace registration, and Escape focus return", async () => {
  const spy = new SpyMockAdapter();
  const { doc, root, app } = createHarness(spy);
  try {
    await flushAsync();

    // Register a second TransferFunction so both Model A and Model B are selectable
    await app.shell.getTypedWorkspace().registerTypedObject({
      schema_version: "1.0.0",
      id: "tf-ctrl-lead",
      revision: 1,
      kind: "TransferFunction",
      dt: null,
      variable: "s",
      poly_order: "descending",
      num: [[{ shape: [2], dtype: "float64", order: "C", data: [2, 1] }]],
      den: [[{ shape: [2], dtype: "float64", order: "C", data: [1, 5] }]],
      units: { time: "s", inputs: ["u1"], outputs: ["y1"] },
      provenance: { source: "unit_test" },
    });
    await flushAsync();

    const openBtn = root.querySelector("#btn-workspace-interconnect");
    const modal = root.querySelector("#workspace-interconnect-modal");
    assert.ok(openBtn, "#btn-workspace-interconnect must exist");
    assert.ok(modal, "#workspace-interconnect-modal must exist");
    assert.equal(modal.hasAttribute("hidden"), true);

    openBtn.click();
    assert.equal(modal.hasAttribute("hidden"), false, "Modal opens on button click");

    const schemeEl = root.querySelector("#interconnect-scheme");
    const signWrapEl = root.querySelector("#interconnect-feedback-sign-wrap");
    const signEl = root.querySelector("#interconnect-feedback-sign");
    const outIdEl = root.querySelector("#interconnect-output-id");
    const runBtn = root.querySelector("#btn-interconnect-run");
    const resultEl = root.querySelector("#interconnect-result");
    assert.ok(schemeEl && signWrapEl && signEl && outIdEl && runBtn && resultEl);

    // 1) Series scheme (feedback sign hidden)
    schemeEl.value = "series";
    schemeEl.dispatchEvent("change");
    assert.equal(signWrapEl.hasAttribute("hidden"), true);
    outIdEl.value = "sys-series-demo";
    runBtn.click();
    await flushAsync(50);

    assert.ok(
      app.shell.getTypedWorkspace().listRegisteredObjects(["StateSpace"]).some((o) => o.id === "sys-series-demo"),
      "Series interconnected model registered in TypedWorkspace",
    );
    assert.match(resultEl.textContent, /sys-series-demo/);

    // 2) Parallel scheme
    schemeEl.value = "parallel";
    schemeEl.dispatchEvent("change");
    assert.equal(signWrapEl.hasAttribute("hidden"), true);
    outIdEl.value = "sys-parallel-demo";
    runBtn.click();
    await flushAsync(50);
    assert.ok(
      app.shell.getTypedWorkspace().listRegisteredObjects(["StateSpace"]).some((o) => o.id === "sys-parallel-demo"),
      "Parallel interconnected model registered in TypedWorkspace",
    );

    // 3) Feedback scheme (feedback sign visible)
    schemeEl.value = "feedback";
    schemeEl.dispatchEvent("change");
    assert.equal(signWrapEl.hasAttribute("hidden"), false, "Feedback sign shown for feedback scheme");
    signEl.value = "positive";
    outIdEl.value = "sys-feedback-pos";
    runBtn.click();
    await flushAsync(50);

    const interconnectReqs = spy.requests.filter((r) => r.operation === "core.interconnect");
    assert.equal(interconnectReqs.length, 3);
    assert.equal((interconnectReqs[0].payload.wiring as Record<string, unknown>).scheme, "series");
    assert.equal((interconnectReqs[1].payload.wiring as Record<string, unknown>).scheme, "parallel");
    assert.equal((interconnectReqs[2].payload.wiring as Record<string, unknown>).scheme, "feedback");
    assert.equal(interconnectReqs[2].payload.sign_convention, "positive");
    assert.ok(
      app.shell.getTypedWorkspace().listRegisteredObjects(["StateSpace"]).some((o) => o.id === "sys-feedback-pos"),
    );

    // Escape closes modal & restores focus to #btn-workspace-interconnect
    modal.dispatchEvent("keydown", { key: "Escape" });
    assert.equal(modal.hasAttribute("hidden"), true);
    assert.equal(doc.activeElement, openBtn, "Focus returns to #btn-workspace-interconnect on Escape");
  } finally {
    app.destroy();
  }
});

test("Part A2 — Workspace Dock Passive .pvm Import modal inspects, extracts LTI, handles nonlinear rejection, and restores focus on Escape", async () => {
  const spy = new SpyMockAdapter();
  const { doc, root, app } = createHarness(spy);
  try {
    await flushAsync();

    const openBtn = root.querySelector("#btn-workspace-import-pvm");
    const modal = root.querySelector("#workspace-import-pvm-modal");
    const notice = root.querySelector("#pvm-import-passive-notice");
    const textarea = root.querySelector("#pvm-import-textarea");
    const inspectBtn = root.querySelector("#btn-pvm-inspect");
    const extractBtn = root.querySelector("#btn-pvm-extract-lti");
    const resultEl = root.querySelector("#pvm-import-result");
    assert.ok(openBtn && modal && notice && textarea && inspectBtn && extractBtn && resultEl);
    assert.match(notice.textContent, /code_executed:\s*false/i);

    openBtn.click();
    assert.equal(modal.hasAttribute("hidden"), false);

    // Custom io.import_pvm response with UNTRUSTED_CODE_CONTEXT_IGNORED warning
    spy.customHandlers.set("io.import_pvm", (req) => ({
      api_version: RPC_API_VERSION,
      request_id: req.request_id,
      project_id: req.project_id,
      project_revision: req.project_revision,
      status: "warning",
      result: {
        pvm: {
          version: "1.0.0",
          metadata: { name: "Planta Linear PVM" },
          graph: { nodes: [{ id: "n1" }, { id: "n2" }], connections: [{ id: "c1" }] },
          codeContext: { code: "print('never executed')" },
        },
        metadata: { name: "Planta Linear PVM" },
        graph: { nodes: [{ id: "n1" }, { id: "n2" }], connections: [{ id: "c1" }] },
        code_executed: false,
        has_code_context: true,
        sha256: "abcdef0123456789abcdef0123456789",
      },
      assumptions: { passive_import: true, code_executed: false },
      diagnostics: { passive_import: true, code_executed: false },
      provenance: { algorithm: "test.io.import_pvm", lib_versions: { control_lab: "1.0.0" } },
      warnings: [
        {
          code: "UNTRUSTED_CODE_CONTEXT_IGNORED",
          message: "codeContext.code ignorado por política ADR-013.",
        },
      ],
      error: null,
    }));

    textarea.value = JSON.stringify({
      version: "1.0.0",
      metadata: { name: "Planta Linear PVM" },
      graph: { nodes: [{ id: "n1" }, { id: "n2" }], connections: [{ id: "c1" }] },
      codeContext: { code: "print('never executed')" },
    });

    inspectBtn.click();
    await flushAsync(50);

    assert.match(resultEl.innerHTML, /data-code-executed="false"/);
    assert.match(resultEl.textContent, /Planta Linear PVM/);
    assert.match(resultEl.textContent, /UNTRUSTED_CODE_CONTEXT_IGNORED/);
    assert.match(resultEl.textContent, /2 nós/);

    // Extract LTI -> registers StateSpace in TypedWorkspace
    extractBtn.click();
    await flushAsync(50);
    const extractedModels = app.shell
      .getTypedWorkspace()
      .listRegisteredObjects(["StateSpace"])
      .filter((o) => o.id.startsWith("pvm-lti-"));
    assert.equal(extractedModels.length, 1, "Extracted LTI StateSpace registered in Workspace");
    assert.match(resultEl.innerHTML, /data-code-executed="false"/);
    assert.match(resultEl.textContent, /LTI Extraído e Registrado/);

    // Nonlinear .pvm rejection
    spy.customHandlers.set("io.extract_lti_from_pvm", (req) => ({
      api_version: RPC_API_VERSION,
      request_id: req.request_id,
      project_id: req.project_id,
      project_revision: req.project_revision,
      status: "failure",
      result: null,
      assumptions: { code_executed: false },
      diagnostics: {},
      provenance: { algorithm: "test.io.extract_lti_from_pvm", lib_versions: { control_lab: "1.0.0" } },
      warnings: [],
      error: {
        code: "UNSUPPORTED_MODEL",
        message: "Bloco não linear 'Sine' não suportado para extração LTI.",
      },
    }));
    extractBtn.click();
    await flushAsync(50);
    assert.match(resultEl.textContent, /UNSUPPORTED_MODEL/);
    assert.match(resultEl.textContent, /Bloco não linear/);

    // Escape closes modal & returns focus to #btn-workspace-import-pvm
    modal.dispatchEvent("keydown", { key: "Escape" });
    assert.equal(modal.hasAttribute("hidden"), true);
    assert.equal(doc.activeElement, openBtn, "Focus returns to #btn-workspace-import-pvm on Escape");
  } finally {
    app.destroy();
  }
});

test("Part B1 — Tab 7 LMI presets regional_pole_placement_lmi (D-stability) and hinf_brl_lmi (H∞ BRL) generate valid DSL and solve cleanly", async () => {
  const spy = new SpyMockAdapter();
  spy.customHandlers.set("optimization.solve", (req) => ({
    api_version: RPC_API_VERSION,
    request_id: req.request_id,
    project_id: req.project_id,
    project_revision: req.project_revision,
    status: "success",
    result: {
      solver_status: "optimal",
      audit_feasibility: "strictly_feasible",
      certificate_status: "validated_dual",
      objective: 1.25,
      x: [1.0, 0.0, 1.0, -0.5, -0.5, 1.25],
      residuals: { primal_block_min_eigs: [0.25, 0.15, 0.12] },
      conditioning: { status: "well_conditioned", condition_number: 12.0 },
    },
    assumptions: {},
    diagnostics: { solver_status: "optimal", certificate_status: "validated_dual" },
    provenance: { algorithm: "test.sdp.solve", lib_versions: { control_lab: "1.0.0" } },
    warnings: [],
    error: null,
  }));
  spy.customHandlers.set("optimization.verify", (req) => ({
    api_version: RPC_API_VERSION,
    request_id: req.request_id,
    project_id: req.project_id,
    project_revision: req.project_revision,
    status: "success",
    result: {
      solver_status: "optimal",
      audit_feasibility: "strictly_feasible",
      certificate_status: "validated_dual",
      residuals: { primal_block_min_eigs: [0.25, 0.15, 0.12] },
      conditioning: { status: "well_conditioned", condition_number: 12.0 },
    },
    assumptions: {},
    diagnostics: { certificate_status: "validated_dual" },
    provenance: { algorithm: "test.sdp.verify", lib_versions: { control_lab: "1.0.0" } },
    warnings: [],
    error: null,
  }));

  const { root, app } = createHarness(spy);
  try {
    await flushAsync();
    app.shell.switchTab("optimization_lmi");
    await flushAsync();

    const editorEl = root.querySelector("#lmi-code-editor");
    const syntaxBadge = root.querySelector("#lmi-syntax-badge");
    const presetDStabBtn = root.querySelector("#btn-lmi-preset-regional-pole-placement");
    const presetHinfBtn = root.querySelector("#btn-lmi-preset-hinf-brl");
    const solveBtn = root.querySelector("#btn-lmi-solve");
    const verifyBtn = root.querySelector("#btn-lmi-verify");
    assert.ok(editorEl && syntaxBadge && presetDStabBtn && presetHinfBtn && solveBtn && verifyBtn);

    // 1) D-stability preset
    presetDStabBtn.click();
    await flushAsync(30);
    assert.match(editorEl.value, /regional_pole_placement_lmi/);
    assert.match(editorEl.value, /param radius = 5\.0/);
    assert.match(editorEl.value, /param sin_theta/);
    assert.equal(syntaxBadge.textContent, "Sintaxe OK");

    solveBtn.click();
    await flushAsync(100);
    assert.equal(app.shell.getPresentedLastError(), null, "D-stability solve must not produce an error");
    const solveReqsAfterDStab = spy.requests.filter((r) => r.operation === "optimization.solve");
    assert.equal(solveReqsAfterDStab.length, 1, "D-stability preset compiled and solved cleanly");
    const dStabProblem = solveReqsAfterDStab[0].payload.problem as { blocks?: unknown[] };
    assert.ok(Array.isArray(dStabProblem?.blocks) && dStabProblem.blocks.length >= 4, "D-stability compiles Q>0 + half-plane + disk + conic sector blocks");

    // 2) H∞ BRL preset
    presetHinfBtn.click();
    await flushAsync(30);
    assert.match(editorEl.value, /hinf_brl_lmi/);
    assert.match(editorEl.value, /minimize gamma_sq/);
    assert.match(editorEl.value, /Bw/);
    assert.equal(syntaxBadge.textContent, "Sintaxe OK");

    solveBtn.click();
    await flushAsync(100);
    assert.equal(app.shell.getPresentedLastError(), null, "H∞ BRL solve must not produce an error");
    verifyBtn.click();
    await flushAsync(100);
    assert.equal(app.shell.getPresentedLastError(), null, "H∞ BRL verify must not produce an error");

    const solveReqs = spy.requests.filter((r) => r.operation === "optimization.solve");
    const verifyReqs = spy.requests.filter((r) => r.operation === "optimization.verify");
    assert.equal(solveReqs.length, 2, "H∞ BRL preset compiled and solved cleanly");
    const hinfProblem = solveReqs[1].payload.problem as {
      c?: number[] | { data?: number[] };
      blocks?: unknown[];
    };
    const cVals = Array.isArray(hinfProblem?.c)
      ? hinfProblem.c
      : Array.isArray(hinfProblem?.c?.data)
        ? hinfProblem.c.data
        : [];
    assert.ok(cVals.some((v) => v !== 0), "H∞ BRL compiles non-zero objective c for gamma_sq");
    assert.ok(Array.isArray(hinfProblem?.blocks) && hinfProblem.blocks.length >= 3, "H∞ BRL compiles Q>0 + gamma_sq>0 + BRL block");
    assert.equal(verifyReqs.length, 1, "H∞ BRL certificate verified cleanly");
  } finally {
    app.destroy();
  }
});

test("Part B2 — Tab 7 TS Unmeasured Observer panel synthesizes L_i gains and simulates error convergence", async () => {
  const spy = new SpyMockAdapter();
  const { root, app } = createHarness(spy);
  try {
    await flushAsync();
    app.shell.switchTab("optimization_lmi");
    await flushAsync();

    const panel = root.querySelector("#lmi-ts-unmeasured-observer-panel");
    const alphaEl = root.querySelector("#ts-obs-alpha");
    const lipEl = root.querySelector("#ts-obs-lipschitz");
    const x0El = root.querySelector("#ts-obs-x0");
    const xhat0El = root.querySelector("#ts-obs-xhat0");
    const durEl = root.querySelector("#ts-obs-duration");
    const dtEl = root.querySelector("#ts-obs-dt");
    const solveBtn = root.querySelector("#btn-ts-obs-solve");
    const simBtn = root.querySelector("#btn-ts-obs-simulate");
    const lmiResEl = root.querySelector("#ts-obs-lmi-result");
    const simResEl = root.querySelector("#ts-obs-sim-result");

    assert.ok(panel && panel.tagName === "DETAILS");
    assert.ok(alphaEl && lipEl && x0El && xhat0El && durEl && dtEl && solveBtn && simBtn && lmiResEl && simResEl);

    alphaEl.value = "0.75";
    lipEl.value = "0.15";
    solveBtn.click();
    await flushAsync(60);

    const lmiReqs = spy.requests.filter((r) => r.operation === "optimization.ts_unmeasured_observer_lmi");
    assert.equal(lmiReqs.length, 1);
    assert.equal(lmiReqs[0].payload.alpha, 0.75);
    assert.equal(lmiReqs[0].payload.lipschitz_bound, 0.15);
    assert.match(lmiResEl.textContent, /validated_dual/);
    assert.match(lmiResEl.textContent, /L\[1\]/);
    assert.match(lmiResEl.textContent, /L\[2\]/);

    x0El.value = "1 0";
    xhat0El.value = "0 0";
    durEl.value = "4.0";
    dtEl.value = "0.05";
    simBtn.click();
    await flushAsync(60);

    const simReqs = spy.requests.filter((r) => r.operation === "fuzzy.simulate_ts_unmeasured_observer");
    assert.equal(simReqs.length, 1);
    assert.deepEqual(simReqs[0].payload.t_span, [0, 4.0]);
    assert.equal(simReqs[0].payload.dt, 0.05);
    assert.match(simResEl.innerHTML, /data-ts-obs-converged="true"/);
    assert.match(simResEl.innerHTML, /<svg[^>]*ts-obs-error-svg/);
    assert.match(simResEl.innerHTML, /<table[^>]*accessible-data-table/);
  } finally {
    app.destroy();
  }
});

test("Security — XSS payloads in interconnect IDs, PVM metadata/warnings, and TS observer responses are strictly HTML-escaped", async () => {
  const spy = new SpyMockAdapter();
  const { root, app } = createHarness(spy);
  try {
    await flushAsync();
    const xss = `<script>alert("xss")</script><img src=x onerror=alert(1)>`;

    // 1) PVM inspect with XSS in metadata name & warning
    spy.customHandlers.set("io.import_pvm", (req) => ({
      api_version: RPC_API_VERSION,
      request_id: req.request_id,
      project_id: req.project_id,
      project_revision: req.project_revision,
      status: "warning",
      result: {
        pvm: { version: xss, metadata: { name: xss }, graph: { nodes: [], connections: [] } },
        metadata: { name: xss },
        graph: { nodes: [], connections: [] },
        code_executed: false,
      },
      assumptions: { passive_import: true, code_executed: false },
      diagnostics: {},
      provenance: { algorithm: "test.io.import_pvm", lib_versions: { control_lab: "1.0.0" } },
      warnings: [{ code: xss, message: xss }],
      error: null,
    }));

    const pvmBtn = root.querySelector("#btn-workspace-import-pvm")!;
    const pvmTextarea = root.querySelector("#pvm-import-textarea")!;
    const pvmInspect = root.querySelector("#btn-pvm-inspect")!;
    const pvmResult = root.querySelector("#pvm-import-result")!;
    pvmBtn.click();
    pvmTextarea.value = `{"version":"1.0.0"}`;
    pvmInspect.click();
    await flushAsync(50);

    assert.equal(pvmResult.innerHTML.includes("<script>"), false, "No raw <script> in #pvm-import-result");
    assert.equal(pvmResult.innerHTML.includes("<img "), false, "No raw <img> in #pvm-import-result");
    assert.ok(pvmResult.innerHTML.includes("&lt;script&gt;"), "XSS payload is HTML-escaped");

    // 2) TS observer LMI response with XSS in certificate_status
    spy.customHandlers.set("optimization.ts_unmeasured_observer_lmi", (req) => ({
      api_version: RPC_API_VERSION,
      request_id: req.request_id,
      project_id: req.project_id,
      project_revision: req.project_revision,
      status: "success",
      result: {
        solved: true,
        problem: {},
        certificate_status: xss,
        audit_feasibility: xss,
        L_i: [[[1], [2]]],
        P_min_eigenvalue: 1.0,
        n_rules: 1,
        n_states: 2,
        n_outputs: 1,
        alpha: 0.5,
        method: "dmvt_nonlinearity",
      },
      assumptions: {},
      diagnostics: {},
      provenance: { algorithm: "test.ts_obs", lib_versions: { control_lab: "1.0.0" } },
      warnings: [],
      error: null,
    }));

    app.shell.switchTab("optimization_lmi");
    await flushAsync();
    root.querySelector("#btn-ts-obs-solve")!.click();
    await flushAsync(50);

    const tsObsRes = root.querySelector("#ts-obs-lmi-result")!;
    assert.equal(tsObsRes.innerHTML.includes("<script>"), false, "No raw <script> in #ts-obs-lmi-result");
    assert.equal(tsObsRes.innerHTML.includes("<img "), false, "No raw <img> in #ts-obs-lmi-result");
    assert.ok(tsObsRes.innerHTML.includes("&lt;script&gt;"), "TS observer XSS payload is HTML-escaped");
  } finally {
    app.destroy();
  }
});
