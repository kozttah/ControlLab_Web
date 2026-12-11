/**
 * Testes unitários de WP-PH15-04-F8-TAB3-STATESPACE-FULL-PARITY (F8: f8-ui-charts)
 *
 * Cobrem todas as 10 integrações RPC da Fase 15 na Aba 3 (Espaço de Estados):
 * 1. `statespace.design_pole_placement` (+ registro 1-clique StateFeedbackController no Workspace)
 * 2. `statespace.design_lqi` (+ registro 1-clique StateFeedbackController no Workspace)
 * 3. `statespace.design_kalman` (+ registro 1-clique do observador no Workspace)
 * 4. `statespace.discretize_zoh` (+ verificação de estabilidade |z|<1 e registro de StateSpace discreto)
 * 5. `statespace.check_pbh` (badges estruturais + tabela PBH modo a modo com λ_k, posto e σ_min)
 * 6. `statespace.gramians` (Wc, Wo, valores singulares de Hankel σ_H e resíduos de Lyapunov)
 * 7. `statespace.solve_care`, `statespace.solve_dare`, `statespace.solve_lyapunov`, `statespace.solve_sylvester`
 *    (visibilidade contextual de campos A/B/Q/R/C, matriz solução P/X, simetria, resíduo e autovalores MF)
 * 8. Escapamento estrito contra XSS (`escapeHtml`) em payloads dinâmicos de resposta.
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
import {
  parseMatrixTextareaInput,
} from "../../../web/features/views/statespace_phase15_helpers.ts";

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
    const decoded = txt
      .replaceAll("&amp;", "&")
      .replaceAll("&lt;", "<")
      .replaceAll("&gt;", ">")
      .replaceAll("&quot;", '"');
    this._textContent += decoded;
    if (this.tagName === "TEXTAREA") {
      this.value += decoded;
    }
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

  public querySelectorAll(selector: string): FakeElement[] {
    return this.body.querySelectorAll(selector);
  }

  public addEventListener(type: string, fn: (ev: unknown) => void): void {
    const list = this.listeners.get(type) ?? [];
    list.push(fn);
    this.listeners.set(type, list);
  }
}

async function flushMicrotasks(ticks = 12): Promise<void> {
  for (let i = 0; i < ticks; i += 1) {
    await new Promise<void>((resolve) => setTimeout(resolve, 2));
  }
}

class Phase15Tab3TestAdapter extends MockWorkerAdapter {
  public readonly recordedRequests: RpcRequest[] = [];
  public customHandlers = new Map<string, (req: RpcRequest) => RpcResponse>();

  protected override async dispatchRpc(
    request: RpcRequest,
  ): Promise<{ response: RpcResponse; buffers?: Record<string, ArrayBuffer> }> {
    this.recordedRequests.push(request);
    const custom = this.customHandlers.get(request.operation);
    if (custom) {
      return { response: custom(request) };
    }
    return super.dispatchRpc(request);
  }
}

async function mountTab3App(): Promise<{
  doc: FakeDocument;
  root: FakeElement;
  client: Phase15Tab3TestAdapter;
  app: ReturnType<typeof mountControlLabApp>;
}> {
  const doc = new FakeDocument();
  const root = doc.createElement("div");
  root.setAttribute("id", "app");
  doc.body.appendChild(root);

  const client = new Phase15Tab3TestAdapter({ latencyMs: 0 });
  await client.init();

  const app = mountControlLabApp(root as unknown as HTMLElement, { client });
  app.shell.switchTab("statespace");
  await flushMicrotasks();
  return { doc, root, client, app };
}

test("Helper parseMatrixTextareaInput aceita JSON 2D e sintaxe MATLAB/ponto-e-vírgula", () => {
  assert.deepEqual(parseMatrixTextareaInput("[[0, 1], [-2, -0.5]]", "A"), [
    [0, 1],
    [-2, -0.5],
  ]);
  assert.deepEqual(parseMatrixTextareaInput("0, 1; -2, -0.5", "A"), [
    [0, 1],
    [-2, -0.5],
  ]);
  assert.deepEqual(parseMatrixTextareaInput("1 0\n0 1", "Q"), [
    [1, 0],
    [0, 1],
  ]);
  assert.throws(() => parseMatrixTextareaInput("", "A"), /VALIDATION_ERROR/);
  assert.throws(() => parseMatrixTextareaInput("[[1, 2], [3]]", "A"), /DIMENSION_MISMATCH/);
});

test("Aba 3 — Alocação de Polos (statespace.design_pole_placement) + registro no Workspace", async () => {
  const { root, client, app } = await mountTab3App();

  const ppPanel = root.querySelector("#ss-advanced-synthesis-panel");
  const polesInput = root.querySelector("#ss-pp-poles");
  const designBtn = root.querySelector("#btn-ss-design-pole-placement");
  const resultCard = root.querySelector("#ss-pp-result");
  const regBtn = root.querySelector("#btn-ss-register-pp");

  assert.ok(ppPanel && polesInput && designBtn && resultCard && regBtn);
  assert.equal(regBtn.disabled, true);

  polesInput.value = "-2+2j, -2-2j";
  designBtn.click();
  await flushMicrotasks();

  const req = client.recordedRequests.find((r) => r.operation === "statespace.design_pole_placement");
  assert.ok(req, "deve chamar statespace.design_pole_placement");
  assert.deepEqual(req.payload.poles, [
    { real: -2, imag: 2 },
    { real: -2, imag: -2 },
  ]);

  assert.ok(resultCard.innerHTML.includes("Ganho K"));
  assert.ok(resultCard.innerHTML.includes("6"));
  assert.ok(resultCard.innerHTML.includes("Erro máximo de alocação"));
  const activeRegBtn = root.querySelector("#btn-ss-register-pp");
  assert.ok(activeRegBtn);
  assert.equal(activeRegBtn.disabled, false);

  activeRegBtn.click();
  await flushMicrotasks();

  const registeredCtrls = app.shell
    .getTypedWorkspace()
    .listRegisteredObjects(["StateFeedbackController"]);
  assert.ok(registeredCtrls.length >= 1, "deve registrar StateFeedbackController no Workspace");
});

test("Aba 3 — LQI (statespace.design_lqi) exibe Kx, Ki, polos, resíduo e registra no Workspace", async () => {
  const { root, client, app } = await mountTab3App();

  const qInput = root.querySelector("#ss-lqi-q-diag");
  const rInput = root.querySelector("#ss-lqi-r-diag");
  const btn = root.querySelector("#btn-ss-design-lqi");
  const resultCard = root.querySelector("#ss-lqi-result");
  const regBtn = root.querySelector("#btn-ss-register-lqi");

  assert.ok(qInput && rInput && btn && resultCard && regBtn);
  qInput.value = "2, 1, 5";
  rInput.value = "0.5";

  btn.click();
  await flushMicrotasks();

  const req = client.recordedRequests.find((r) => r.operation === "statespace.design_lqi");
  assert.ok(req, "deve chamar statespace.design_lqi");
  assert.ok(resultCard.innerHTML.includes("Kx"));
  assert.ok(resultCard.innerHTML.includes("Ki"));
  assert.ok(resultCard.innerHTML.includes("Resíduo Riccati"));
  const activeRegBtn = root.querySelector("#btn-ss-register-lqi");
  assert.ok(activeRegBtn);
  assert.equal(activeRegBtn.disabled, false);

  activeRegBtn.click();
  await flushMicrotasks();

  const registeredCtrls = app.shell
    .getTypedWorkspace()
    .listRegisteredObjects(["StateFeedbackController"]);
  assert.ok(
    registeredCtrls.some((c) => c.id.includes("lqi")),
    "deve registrar controlador LQI no Workspace",
  );
});

test("Aba 3 — Filtro de Kalman (statespace.design_kalman) exibe L, P, polos e registra observador", async () => {
  const { root, client, app } = await mountTab3App();

  const qnInput = root.querySelector("#ss-kalman-qn-diag");
  const rnInput = root.querySelector("#ss-kalman-rn-diag");
  const btn = root.querySelector("#btn-ss-design-kalman");
  const resultCard = root.querySelector("#ss-kalman-result");
  const regBtn = root.querySelector("#btn-ss-register-kalman");

  assert.ok(qnInput && rnInput && btn && resultCard && regBtn);
  qnInput.value = "0.2, 0.2";
  rnInput.value = "0.05";

  btn.click();
  await flushMicrotasks();

  const req = client.recordedRequests.find((r) => r.operation === "statespace.design_kalman");
  assert.ok(req, "deve chamar statespace.design_kalman");
  assert.ok(resultCard.innerHTML.includes("Ganho de Kalman L"));
  assert.ok(resultCard.innerHTML.includes("Covariância de Erro P"));
  assert.ok(resultCard.innerHTML.includes("Polos do Estimador"));
  const activeRegBtn = root.querySelector("#btn-ss-register-kalman");
  assert.ok(activeRegBtn);
  assert.equal(activeRegBtn.disabled, false);

  activeRegBtn.click();
  await flushMicrotasks();

  const models = app.shell.getTypedWorkspace().listRegisteredObjects(["StateSpace"]);
  assert.ok(
    models.some((m) => m.id.includes("kalman")),
    "deve registrar observador de Kalman no Workspace",
  );
});

test("Aba 3 — Discretização ZOH (statespace.discretize_zoh) exibe matrizes, estabilidade |z|<1 e registra modelo discreto", async () => {
  const { root, client, app } = await mountTab3App();

  client.customHandlers.set("statespace.discretize_zoh", (req) => ({
    api_version: RPC_API_VERSION,
    request_id: req.request_id,
    project_id: req.project_id,
    project_revision: req.project_revision,
    status: "success",
    result: {
      discrete_plant: {
        kind: "StateSpace",
        schema_version: "1.0.0",
        id: "plant-zoh-test",
        revision: 0,
        A: { shape: [2, 2], dtype: "float64", order: "C", data: [0.99, 0.09, -0.18, 0.94] },
        B: { shape: [2, 1], dtype: "float64", order: "C", data: [0.005, 0.095] },
        C: { shape: [1, 2], dtype: "float64", order: "C", data: [1, 0] },
        D: { shape: [1, 1], dtype: "float64", order: "C", data: [0] },
        dt: 0.1,
      },
      poles: { real: [0.96, 0.96], imag: [0.12, -0.12] },
      dt: 0.1,
    },
    assumptions: { method: "zoh", dt: 0.1 },
    diagnostics: { spectral_radius: 0.9675 },
    provenance: { algorithm: "scipy.linalg.expm.zoh", lib_versions: {} },
    warnings: [],
    error: null,
  }));

  const zohPanel = root.querySelector("#ss-zoh-panel");
  const dtInput = root.querySelector("#ss-zoh-dt");
  const btn = root.querySelector("#btn-ss-discretize-zoh");
  const resultCard = root.querySelector("#ss-zoh-result");
  const regBtn = root.querySelector("#btn-ss-register-zoh");

  assert.ok(zohPanel && dtInput && btn && resultCard && regBtn);
  dtInput.value = "0.1";

  btn.click();
  await flushMicrotasks();

  const req = client.recordedRequests.find((r) => r.operation === "statespace.discretize_zoh");
  assert.ok(req, "deve chamar statespace.discretize_zoh");
  assert.equal(req.payload.dt, 0.1);
  assert.ok(resultCard.innerHTML.includes("Ad:"));
  assert.ok(resultCard.innerHTML.includes("Bd:"));
  assert.ok(resultCard.innerHTML.includes("Estável (|z| &lt; 1)"));
  const activeRegBtn = root.querySelector("#btn-ss-register-zoh");
  assert.ok(activeRegBtn);
  assert.equal(activeRegBtn.disabled, false);

  activeRegBtn.click();
  await flushMicrotasks();

  const discreteModels = app.shell
    .getTypedWorkspace()
    .listRegisteredObjects(["StateSpace"])
    .filter((m) => m.id === "plant-zoh-test");
  assert.equal(discreteModels.length, 1);
  assert.equal((discreteModels[0].value as { dt?: number }).dt, 0.1);
});

test("Aba 3 — Diagnóstico PBH modo a modo (statespace.check_pbh) e Gramianos/Hankel (statespace.gramians)", async () => {
  const { root, client } = await mountTab3App();

  const structPanel = root.querySelector("#ss-structural-panel");
  const pbhBtn = root.querySelector("#btn-ss-check-pbh");
  const pbhResult = root.querySelector("#ss-pbh-result");
  const gramBtn = root.querySelector("#btn-ss-compute-gramians");
  const gramResult = root.querySelector("#ss-gramians-result");

  assert.ok(structPanel && pbhBtn && pbhResult && gramBtn && gramResult);

  pbhBtn.click();
  await flushMicrotasks();

  assert.ok(client.recordedRequests.some((r) => r.operation === "statespace.check_pbh"));
  assert.ok(pbhResult.innerHTML.includes("Controlável: Sim"));
  assert.ok(pbhResult.innerHTML.includes("Observável: Sim"));
  assert.ok(pbhResult.innerHTML.includes("Estabilizável: Sim"));
  assert.ok(pbhResult.innerHTML.includes("Detectável: Sim"));
  assert.ok(pbhResult.innerHTML.includes("<table"), "deve renderizar tabela PBH modo a modo");
  assert.ok(pbhResult.innerHTML.includes("Posto PBH Ctrl"));
  assert.ok(pbhResult.innerHTML.includes("σ_min Obs"));

  gramBtn.click();
  await flushMicrotasks();

  assert.ok(client.recordedRequests.some((r) => r.operation === "statespace.gramians"));
  assert.ok(gramResult.innerHTML.includes("Gramiano de Controlabilidade Wc"));
  assert.ok(gramResult.innerHTML.includes("Gramiano de Observabilidade Wo"));
  assert.ok(gramResult.innerHTML.includes("Valores Singulares de Hankel"));
  assert.ok(gramResult.innerHTML.includes("0,51"));
});

test("Aba 3 — Calculadora de Equações Matriciais: CARE, DARE, Lyapunov e Sylvester", async () => {
  const { root, client } = await mountTab3App();

  const eqPanel = root.querySelector("#ss-matrix-eq-panel");
  const eqType = root.querySelector("#ss-eq-type");
  const fieldB = root.querySelector("#ss-eq-field-b");
  const fieldQ = root.querySelector("#ss-eq-field-q");
  const fieldR = root.querySelector("#ss-eq-field-r");
  const fieldC = root.querySelector("#ss-eq-field-c");
  const eqA = root.querySelector("#ss-eq-a");
  const eqB = root.querySelector("#ss-eq-b");
  const eqQ = root.querySelector("#ss-eq-q");
  const eqR = root.querySelector("#ss-eq-r");
  const eqC = root.querySelector("#ss-eq-c");
  const solveBtn = root.querySelector("#btn-ss-solve-matrix-eq");
  const eqResult = root.querySelector("#ss-matrix-eq-result");

  assert.ok(
    eqPanel && eqType && fieldB && fieldQ && fieldR && fieldC && eqA && eqB && eqQ && eqR && eqC && solveBtn && eqResult,
  );

  // 1. CARE
  eqType.value = "care";
  eqType.dispatchEvent("change");
  assert.equal(fieldB.hasAttribute("hidden"), false);
  assert.equal(fieldQ.hasAttribute("hidden"), false);
  assert.equal(fieldR.hasAttribute("hidden"), false);
  assert.equal(fieldC.hasAttribute("hidden"), true);

  solveBtn.click();
  await flushMicrotasks();
  assert.ok(client.recordedRequests.some((r) => r.operation === "statespace.solve_care"));
  assert.ok(eqResult.innerHTML.includes("CARE"));
  assert.ok(eqResult.innerHTML.includes("Resíduo relativo verificado"));
  assert.ok(eqResult.innerHTML.includes("Autovalores em malha fechada"));

  // 2. DARE
  eqType.value = "dare";
  eqType.dispatchEvent("change");
  solveBtn.click();
  await flushMicrotasks();
  assert.ok(client.recordedRequests.some((r) => r.operation === "statespace.solve_dare"));
  assert.ok(eqResult.innerHTML.includes("DARE"));

  // 3. Lyapunov
  eqType.value = "lyapunov";
  eqType.dispatchEvent("change");
  assert.equal(fieldB.hasAttribute("hidden"), true);
  assert.equal(fieldQ.hasAttribute("hidden"), false);
  assert.equal(fieldR.hasAttribute("hidden"), true);
  assert.equal(fieldC.hasAttribute("hidden"), true);

  solveBtn.click();
  await flushMicrotasks();
  assert.ok(client.recordedRequests.some((r) => r.operation === "statespace.solve_lyapunov"));
  assert.ok(eqResult.innerHTML.includes("LYAPUNOV"));
  assert.ok(eqResult.innerHTML.includes("Solução X"));

  // 4. Sylvester
  eqType.value = "sylvester";
  eqType.dispatchEvent("change");
  assert.equal(fieldB.hasAttribute("hidden"), false);
  assert.equal(fieldQ.hasAttribute("hidden"), true);
  assert.equal(fieldR.hasAttribute("hidden"), true);
  assert.equal(fieldC.hasAttribute("hidden"), false);

  eqB.value = "[[-3]]";
  eqC.value = "[[1], [0]]";
  solveBtn.click();
  await flushMicrotasks();
  const sylvReq = client.recordedRequests.find((r) => r.operation === "statespace.solve_sylvester");
  assert.ok(sylvReq, "deve chamar statespace.solve_sylvester");
  assert.deepEqual(sylvReq.payload.Q, [[1], [0]]);
  assert.ok(eqResult.innerHTML.includes("SYLVESTER"));
  assert.ok(eqResult.innerHTML.includes("Solução X"));
});

test("Aba 3 — Escapamento XSS estrito (escapeHtml) em strings dinâmicas de PBH e Alocação de Polos", async () => {
  const { root, client } = await mountTab3App();

  client.customHandlers.set("statespace.design_pole_placement", (req) => ({
    api_version: RPC_API_VERSION,
    request_id: req.request_id,
    project_id: req.project_id,
    project_revision: req.project_revision,
    status: "success",
    result: {
      K: { shape: [1, 2], dtype: "float64", order: "C", data: [1, 2] },
      closed_loop_poles: { real: [-2, -3], imag: [0, 0] },
    },
    assumptions: {},
    diagnostics: { pole_placement_error: 0 },
    provenance: { algorithm: `<script>alert("xss")</script>`, lib_versions: {} },
    warnings: [],
    error: null,
  }));

  client.customHandlers.set("statespace.check_pbh", (req) => ({
    api_version: RPC_API_VERSION,
    request_id: req.request_id,
    project_id: req.project_id,
    project_revision: req.project_revision,
    status: "success",
    result: {
      controllable: true,
      stabilizable: true,
      observable: true,
      detectable: true,
      modes: [
        {
          real: -1,
          imag: 0,
          controllability_rank: `<img src=x onerror=alert(1)>`,
          controllability_min_sv: 0.5,
          observability_rank: "2/2",
          observability_min_sv: 0.5,
        },
      ],
    },
    assumptions: {},
    diagnostics: {},
    provenance: { algorithm: "statespace.check_pbh", lib_versions: {} },
    warnings: [],
    error: null,
  }));

  root.querySelector("#btn-ss-design-pole-placement")?.click();
  root.querySelector("#btn-ss-check-pbh")?.click();
  await flushMicrotasks();

  const ppHtml = root.querySelector("#ss-pp-result")?.innerHTML ?? "";
  const pbhHtml = root.querySelector("#ss-pbh-result")?.innerHTML ?? "";

  assert.equal(ppHtml.includes("<script>"), false, "não deve injetar <script> sem escape");
  assert.ok(ppHtml.includes("&lt;script&gt;"), "deve escapar <script> com escapeHtml");
  assert.equal(pbhHtml.includes("<img "), false, "não deve injetar <img> sem escape");
  assert.ok(pbhHtml.includes("&lt;img "), "deve escapar <img> com escapeHtml");
});
