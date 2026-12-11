/**
 * Testes unitários de WP-PH15-05E-F8-TS-OBS-UI-AND-WORKSPACE-REG (F8: f8-ui-charts).
 *
 * Cobrem:
 * 1. TypedObjectWorkspace + WorkspaceDock:
 *    - isTypedObjectKind("PDCController") === true
 *    - Registro de PDCController e de DynamicController (observer_based + provenance.ts_observer)
 *    - Renderização visível na seção "Controladores Projetados" do Workspace Dock com badges
 *      "PDC (K[i])" e "Observador TS (L[i])".
 * 2. Painel #lmi-ts-unmeasured-panel na Aba 7:
 *    - 3 opções em #lmi-ts-obs-method (dmvt_nonlinearity, gradient_factorization, user_defined)
 *    - Wrapper #lmi-ts-obs-manual-fields (contendo #lmi-ts-obs-da / #lmi-ts-obs-dc) oculto
 *      (hidden === true) nos 2 modos automáticos e visível (hidden === false) apenas em user_defined
 *    - Invocação de fuzzy.derive_ts_unmeasured_observer_spec nos modos automáticos
 *    - #btn-lmi-generate-ts-observer gera DSL contendo Am[i], Cm[i], dA[k], dC[k] e
 *      recover L[i] = inv(P) * N[i].
 * 3. compileLmiDsl direto com measuredVertices (Nm = 2) + deltaVertices (K = 2) e N_plant = 4:
 *    - Aloca N[1] e N[2] (e não N[3] ou N[4])
 *    - Usa efetivamente as matrizes Am[i] nos blocos LMI compilados (não A[i] da planta).
 * 4. Fluxos completos de registro no Workspace na Aba 7:
 *    a) Síntese PDC (K[1], K[2]) -> #btn-lmi-register-controller / #btn-lmi-register-recovered ->
 *       PDCController registrado em TypedObjectWorkspace e listado no Workspace Dock.
 *    b) Síntese de Observador TS no editor LMI (L[1], L[2]) -> botão exibe
 *       "Registrar Observador no Workspace" -> clique registra DynamicController
 *       (observer_based + provenance.ts_observer) e lista no Workspace Dock.
 *    c) Painel #lmi-ts-unmeasured-observer-panel -> #btn-ts-obs-solve + #btn-ts-obs-register ->
 *       observador registrado em TypedObjectWorkspace e listado no Workspace Dock.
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
import { isTypedObjectKind } from "../../../web/features/typed_workspace.ts";
import { compileLmiDsl } from "../../../web/features/views/lmi_dsl_compiler.ts";

class FakeElement {
  public tagName: string;
  public id = "";
  public className = "";
  public value = "";
  public checked = false;
  public disabled = false;
  public hidden = false;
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
    if (name === "hidden") this.hidden = true;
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
    if (name === "hidden") this.hidden = false;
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

async function flushAsync(ms = 40): Promise<void> {
  await new Promise((resolve) => setTimeout(resolve, ms));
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

function createHarness(client?: MockWorkerAdapter) {
  const doc = new FakeDocument();
  const root = doc.createElement("div");
  root.id = "controllab-app";
  doc.body.appendChild(root);
  const adapter = client ?? new MockWorkerAdapter();
  const app = mountControlLabApp(root as unknown as HTMLElement, {
    client: adapter,
    project_id: "proj-ph15-05e-test",
  });
  return { doc, root, adapter, app };
}

function makeTsPartiallyObservedDto(id = "ts-unmeas-plant"): Record<string, unknown> {
  const makeMat = (rows: number, cols: number, data: number[]) => ({
    shape: [rows, cols],
    dtype: "float64",
    order: "C",
    data,
  });
  // 4-rule TS plant: z1 (measured) x z2 (unmeasured)
  const A1 = makeMat(2, 2, [-1.0, 1.0, -2.0, -3.0]);
  const A2 = makeMat(2, 2, [-1.0, 1.4, -2.0, -3.0]);
  const A3 = makeMat(2, 2, [-1.5, 1.0, -2.5, -3.5]);
  const A4 = makeMat(2, 2, [-1.5, 1.4, -2.5, -3.5]);
  const B = makeMat(2, 1, [0.0, 1.0]);
  const C = makeMat(1, 2, [1.0, 0.0]);
  const D = makeMat(1, 1, [0.0]);
  return {
    schema_version: "1.0.0",
    id,
    revision: 1,
    kind: "ts_partially_observed",
    dt: null,
    state_names: ["x1", "x2"],
    input_names: ["u1"],
    output_names: ["y1"],
    vertices: [
      { vertex_id: "v1", A: A1, B, C, D },
      { vertex_id: "v2", A: A2, B, C, D },
      { vertex_id: "v3", A: A3, B, C, D },
      { vertex_id: "v4", A: A4, B, C, D },
    ],
    premise_availability: {
      measured_premises: ["z1"],
      unmeasured_premises: ["z2"],
    },
    domain: {
      z1: [-1.0, 1.0],
      z2: [-1.0, 1.0],
    },
    units: {
      time: "s",
      inputs: ["u1"],
      outputs: ["y1"],
    },
    membership_spec: {
      version: "1.0.0",
      premise_variables: ["z1", "z2"],
      functions: [
        { bits: [0, 0] },
        { bits: [0, 1] },
        { bits: [1, 0] },
        { bits: [1, 1] },
      ],
    },
    provenance: { source: "unit_test" },
  };
}

function makeTsMeasuredDto(id = "ts-meas-plant"): Record<string, unknown> {
  const makeMat = (rows: number, cols: number, data: number[]) => ({
    shape: [rows, cols],
    dtype: "float64",
    order: "C",
    data,
  });
  const A1 = makeMat(2, 2, [-1.0, 1.0, -2.0, -3.0]);
  const A2 = makeMat(2, 2, [-1.5, 1.2, -2.5, -3.5]);
  const B = makeMat(2, 1, [0.0, 1.0]);
  const C = makeMat(1, 2, [1.0, 0.0]);
  const D = makeMat(1, 1, [0.0]);
  return {
    schema_version: "1.0.0",
    id,
    revision: 1,
    kind: "ts_measured",
    dt: null,
    state_names: ["x1", "x2"],
    input_names: ["u1"],
    output_names: ["y1"],
    vertices: [
      { vertex_id: "v1", A: A1, B, C, D },
      { vertex_id: "v2", A: A2, B, C, D },
    ],
    premise_availability: {
      measured_premises: ["z1"],
      unmeasured_premises: [],
    },
    domain: {
      z1: [-1.0, 1.0],
    },
    units: {
      time: "s",
      inputs: ["u1"],
      outputs: ["y1"],
    },
    membership_spec: {
      version: "1.0.0",
      premise_variables: ["z1"],
      functions: [{ bits: [0] }, { bits: [1] }],
    },
    provenance: { source: "unit_test" },
  };
}

test("1 — TypedObjectWorkspace + WorkspaceDock: PDCController and TS Observer DynamicController render in Controladores Projetados with expected badges", async () => {
  assert.equal(isTypedObjectKind("PDCController"), true, "PDCController must be a recognized TypedObjectKind");

  const { root, app } = createHarness();
  try {
    await flushAsync();
    const typed = app.shell.getTypedWorkspace();

    const pdcDto = {
      schema_version: "1.0.0",
      id: "pdc-demo",
      revision: 1,
      kind: "PDCController",
      feedback_sign: "negative",
      dt: null,
      K_i: [
        { shape: [1, 2], dtype: "float64", order: "C", data: [1.5, 0.8] },
        { shape: [1, 2], dtype: "float64", order: "C", data: [2.1, 1.1] },
      ],
      membership_ref: {
        model_id: "ts-meas-plant",
        model_revision: 1,
        membership_version: "1.0.0",
      },
      measurement_requirements: {
        required_premise_variables: ["z1"],
        requires_full_state: true,
        allowed_ts_kinds: ["ts_measured"],
      },
      provenance: { source: "unit_test" },
    };

    const tsObsDto = {
      schema_version: "1.0.0",
      id: "obs-ts-demo",
      revision: 1,
      kind: "DynamicController",
      feedback_sign: "negative",
      dt: null,
      Ac: { shape: [2, 2], dtype: "float64", order: "C", data: [-3, 1, -4, -3] },
      Bc: { shape: [2, 2], dtype: "float64", order: "C", data: [2, 0, 2, 1] },
      Cc: { shape: [2, 2], dtype: "float64", order: "C", data: [1, 0, 0, 1] },
      Dc: { shape: [2, 2], dtype: "float64", order: "C", data: [0, 0, 0, 0] },
      interconnection_scheme: "observer_based",
      ports: {
        inputs: [
          { name: "y", role: "y", size: 1 },
          { name: "u", role: "u_ff", size: 1 },
        ],
        outputs: [{ name: "x_hat", role: "aux", size: 2 }],
      },
      provenance: {
        source: "unit_test",
        ts_observer: {
          observer_kind: "TSUnmeasuredObserver",
          method: "dmvt_nonlinearity",
          n_measured_rules: 2,
          L_i: [[[2.0], [1.5]], [[2.4], [1.8]]],
        },
      },
    };

    await typed.registerTypedObject(pdcDto, { source: "manual" });
    await typed.registerTypedObject(tsObsDto, { source: "manual" });
    await flushAsync();

    const registered = typed.listRegisteredObjects(["PDCController", "DynamicController"]);
    assert.ok(registered.some((o) => o.id === "pdc-demo" && o.kind === "PDCController"));
    assert.ok(registered.some((o) => o.id === "obs-ts-demo" && o.kind === "DynamicController"));

    const dockHtml = root.querySelector("#workspace-dock-content")?.innerHTML ?? "";
    assert.match(dockHtml, /Controladores Projetados/i);
    assert.match(dockHtml, /pdc-demo/);
    assert.match(dockHtml, /PDC \(K\[i\]\)/);
    assert.match(dockHtml, /obs-ts-demo/);
    assert.match(dockHtml, /Observador TS \(L\[i\]\)/);
  } finally {
    app.destroy();
  }
});

test("2 — Tab 7 #lmi-ts-unmeasured-panel: 3 methods, manual dA/dC wrapper visibility, auto RPC invocation, and DSL generation", async () => {
  const spy = new SpyMockAdapter();
  spy.customHandlers.set("fuzzy.derive_ts_unmeasured_observer_spec", (req) => ({
    api_version: RPC_API_VERSION,
    request_id: req.request_id,
    project_id: req.project_id,
    project_revision: req.project_revision,
    status: "success",
    result: {
      method: req.payload.method ?? "dmvt_nonlinearity",
      ts_model_ref: { id: "fixture", revision: 1, perturbation_coverage: "numerical_experimental", decomposition_target: "symbolic_original" },
      measured_A_vertices: [
        [[-1.0, 1.2], [-2.0, -3.0]],
        [[-1.5, 1.2], [-2.5, -3.5]],
      ],
      measured_C_vertices: [
        [[1.0, 0.0]],
        [[1.0, 0.0]],
      ],
      delta_A_vertices: [
        [[0.0, -0.2], [0.0, 0.0]],
        [[0.0, 0.2], [0.0, 0.0]],
      ],
      delta_C_vertices: [
        [[0.0, 0.0]],
        [[0.0, 0.0]],
      ],
      measured_premises: ["z1"],
      unmeasured_premises: ["z2"],
      n_plant_rules: 4,
      n_measured_rules: 2,
      n_perturbations: 2,
      references: ["Zemouche & Boutayeb (2013)"],
    },
    assumptions: {},
    diagnostics: {},
    provenance: { algorithm: "test.derive_ts_obs_spec", lib_versions: { control_lab: "1.0.0" } },
    warnings: [],
    error: null,
  }));

  const { root, app } = createHarness(spy);
  try {
    await flushAsync();
    const typed = app.shell.getTypedWorkspace();
    const regTs = await typed.registerTypedObject(makeTsPartiallyObservedDto("ts-obs-auto-4r"), {
      source: "manual",
    });

    app.shell.switchTab("optimization_lmi");
    await flushAsync();

    // Select the ts_partially_observed plant in Tab 7
    const sysSelect = root.querySelector("#lmi-workspace-system-select");
    assert.ok(sysSelect, "#lmi-workspace-system-select must exist");
    sysSelect.value = regTs.key;
    sysSelect.dispatchEvent("change");
    await flushAsync(60);

    const panel = root.querySelector("#lmi-ts-unmeasured-panel");
    const methodSelect = root.querySelector("#lmi-ts-obs-method");
    const manualWrap = root.querySelector("#lmi-ts-obs-manual-fields");
    const daInput = root.querySelector("#lmi-ts-obs-da");
    const dcInput = root.querySelector("#lmi-ts-obs-dc");
    const genBtn = root.querySelector("#btn-lmi-generate-ts-observer");
    const editor = root.querySelector("#lmi-code-editor");

    assert.ok(panel && methodSelect && manualWrap && daInput && dcInput && genBtn && editor);
    assert.equal(panel.hidden, false, "#lmi-ts-unmeasured-panel must be visible for ts_partially_observed");
    assert.equal(root.querySelector("#ts-obs-panel-method"), null);
    assert.equal(root.querySelector("#ts-obs-panel-da"), null);
    const summary = root.querySelector("#lmi-ts-obs-auto-summary")?.innerHTML ?? "";
    assert.match(summary, /N = 4.*Nm = 2.*K = 2.*experimental.*modelo simbólico original/);

    // Verify all 3 method options exist
    const optionValues = methodSelect.querySelectorAll("option").map((o) => o.getAttribute("value"));
    assert.deepEqual(optionValues, [
      "dmvt_nonlinearity",
      "gradient_factorization",
      "user_defined",
    ]);

    // Mode 1: dmvt_nonlinearity (default) -> manual wrapper hidden, RPC invoked
    assert.equal(methodSelect.value, "dmvt_nonlinearity");
    assert.equal(manualWrap.hidden, true, "Manual dA/dC wrapper must be hidden in dmvt_nonlinearity mode");
    let deriveReqs = spy.requests.filter((r) => r.operation === "fuzzy.derive_ts_unmeasured_observer_spec");
    assert.ok(
      deriveReqs.some((r) => r.payload.method === "dmvt_nonlinearity"),
      "fuzzy.derive_ts_unmeasured_observer_spec must be invoked for dmvt_nonlinearity",
    );

    // Mode 2: gradient_factorization -> manual wrapper still hidden, RPC invoked
    methodSelect.value = "gradient_factorization";
    methodSelect.dispatchEvent("change");
    await flushAsync(60);
    assert.equal(manualWrap.hidden, true, "Manual dA/dC wrapper must be hidden in gradient_factorization mode");
    assert.match(root.querySelector("#lmi-ts-obs-auto-summary")?.innerHTML ?? "", /Gradiente \+ SVD por amostragem \(experimental\)/);
    deriveReqs = spy.requests.filter((r) => r.operation === "fuzzy.derive_ts_unmeasured_observer_spec");
    assert.ok(
      deriveReqs.some((r) => r.payload.method === "gradient_factorization"),
      "fuzzy.derive_ts_unmeasured_observer_spec must be invoked for gradient_factorization",
    );

    // Mode 3: user_defined -> manual wrapper visible (hidden === false)
    methodSelect.value = "user_defined";
    methodSelect.dispatchEvent("change");
    await flushAsync(40);
    assert.equal(manualWrap.hidden, false, "Manual dA/dC wrapper must be visible in user_defined mode");

    // Switch back to dmvt_nonlinearity and generate DSL
    methodSelect.value = "dmvt_nonlinearity";
    methodSelect.dispatchEvent("change");
    await flushAsync(40);
    assert.equal(manualWrap.hidden, true);

    genBtn.click();
    await flushAsync(50);

    const dsl = editor.value;
    assert.ok(dsl.includes("Am[i]"), "Generated TS observer DSL must reference Am[i]");
    assert.ok(dsl.includes("Cm[i]"), "Generated TS observer DSL must reference Cm[i]");
    assert.ok(dsl.includes("dA[k]"), "Generated TS observer DSL must reference dA[k]");
    assert.ok(dsl.includes("dC[k]"), "Generated TS observer DSL must reference dC[k]");
    assert.match(dsl, /index j in 1\.\.Nm/);
    assert.match(dsl, /forall i, j, k where j > i:/);
    assert.match(dsl, /N\[i\] \* \(Cm\[j\] \+ dC\[k\]\).*N\[j\] \* \(Cm\[i\] \+ dC\[k\]\)/);
    assert.match(dsl, /Am\[i\] \+ Am\[j\] \+ 2\*dA\[k\]/);
    assert.match(root.querySelector("#lmi-expanded-blocks-badge")?.textContent ?? "", /7 blocos LMI/);
    assert.match(root.querySelector("#lmi-sys-indices-summary")?.innerHTML ?? "", /i: 1\.\.Nm \(1\.\.2\).*k: 1\.\.K \(1\.\.2\)/);
    editor.value = editor.value.replace("alpha = 0.2", "alpha = 0.37");
    editor.dispatchEvent("input");
    root.querySelector("#btn-lmi-sync-dsl")!.click();
    assert.match(editor.value, /system ts \(unmeasured_observer\)/);
    assert.match(editor.value, /alpha = 0\.37/);
    assert.match(editor.value, /forall i, j, k where j > i:/);

    methodSelect.value = "user_defined";
    methodSelect.dispatchEvent("change");
    daInput.value = "inválido";
    daInput.dispatchEvent("input");
    const unconfirmed = root.querySelector("#lmi-ts-obs-auto-summary")?.innerHTML ?? "";
    assert.match(unconfirmed, /Nm e K aguardam confirmação do motor/);
    assert.doesNotMatch(unconfirmed, /Nm = [\d]+/);
    assert.ok(
      dsl.includes("recover L[i] = inv(P) * N[i]"),
      "Generated TS observer DSL must contain recover L[i] = inv(P) * N[i]",
    );
  } finally {
    app.destroy();
  }
});

test("3 — compileLmiDsl with measuredVertices (Nm=2) + deltaVertices (K=2) and N_plant=4 allocates only N[1], N[2] and uses Am[i]", () => {
  const dsl = [
    "system ts (unmeasured_observer)",
    "index i in 1..Nm",
    "index k in 1..K",
    "param alpha = 0.2",
    "var P sym(n)",
    "var N[i] rect(n, p)",
    "P > 0",
    "forall i, k:",
    "  He(P * (Am[i] + dA[k]) - N[i] * (Cm[i] + dC[k])) + 2*alpha*P < 0",
    "recover L[i] = inv(P) * N[i]",
  ].join("\n");

  const B = [[0], [1]];
  const C = [[1, 0]];
  const D = [[0]];

  // 4 plant vertices (N_plant = 4) with deliberately distinct A values (99 / -99)
  const plantVertices = [
    { A: [[-99, 0], [0, -99]], B, C, D },
    { A: [[-88, 0], [0, -88]], B, C, D },
    { A: [[-77, 0], [0, -77]], B, C, D },
    { A: [[-66, 0], [0, -66]], B, C, D },
  ];

  // Only Nm = 2 measured vertices and K = 2 perturbation vertices
  const measuredVerticesA = [
    { Am: [[-1.0, 1.0], [-2.0, -3.0]], Cm: [[1.0, 0.0]], Bm: B },
    { Am: [[-1.5, 1.0], [-2.5, -3.5]], Cm: [[1.0, 0.0]], Bm: B },
  ];
  const deltaVertices = [
    { dA: [[0.0, 0.2], [0.0, 0.0]], dC: [[0.0, 0.0]] },
    { dA: [[0.0, -0.2], [0.0, 0.0]], dC: [[0.0, 0.0]] },
  ];

  const compiledA = compileLmiDsl(dsl, {
    A: plantVertices[0].A,
    B,
    C,
    D,
    vertices: plantVertices,
    measuredVertices: measuredVerticesA,
    deltaVertices,
  });

  // Verify only N[1] and N[2] are allocated (NOT N[3] or N[4])
  const hasN1 = compiledA.variableNames.some((nm) => nm.startsWith("N[1]"));
  const hasN2 = compiledA.variableNames.some((nm) => nm.startsWith("N[2]"));
  const hasN3 = compiledA.variableNames.some((nm) => nm.startsWith("N[3]"));
  const hasN4 = compiledA.variableNames.some((nm) => nm.startsWith("N[4]"));
  assert.equal(hasN1, true, "N[1] must be allocated");
  assert.equal(hasN2, true, "N[2] must be allocated");
  assert.equal(hasN3, false, "N[3] must NOT be allocated when Nm=2");
  assert.equal(hasN4, false, "N[4] must NOT be allocated when Nm=2");

  // 1 block for P > 0 + Nm*K = 2*2 = 4 blocks for the observer inequalities = 5 blocks
  assert.equal(compiledA.blockCount, 5, "Expected 1 (P>0) + 2*2 (Nm*K) = 5 LMI blocks");

  // Verify Am[i] (and not plant vertices A[i]) drives the compiled LMI matrices:
  // 1) Mutating plantVertices[0].A while keeping measuredVertices identical yields identical blocks
  const plantVerticesMutated = structuredClone(plantVertices);
  plantVerticesMutated[0].A = [[-1234, 567], [-890, -432]];
  const compiledSameAm = compileLmiDsl(dsl, {
    A: plantVerticesMutated[0].A,
    B,
    C,
    D,
    vertices: plantVerticesMutated,
    measuredVertices: measuredVerticesA,
    deltaVertices,
  });
  assert.deepEqual(
    compiledSameAm.problem.blocks,
    compiledA.problem.blocks,
    "Changing plant A[i] must NOT alter blocks compiled from Am[i]",
  );

  // 2) Mutating measuredVertices[0].Am MUST change the compiled LMI blocks
  const measuredVerticesB = structuredClone(measuredVerticesA);
  measuredVerticesB[0].Am = [[-4.25, 0.5], [-1.25, -5.0]];
  const compiledDifferentAm = compileLmiDsl(dsl, {
    A: plantVertices[0].A,
    B,
    C,
    D,
    vertices: plantVertices,
    measuredVertices: measuredVerticesB,
    deltaVertices,
  });
  assert.notEqual(
    JSON.stringify(compiledDifferentAm.problem.blocks),
    JSON.stringify(compiledA.problem.blocks),
    "Changing Am[1] MUST alter the compiled LMI blocks",
  );
});

test("4a — Tab 7 PDC synthesis (K[1], K[2]) registers PDCController via #btn-lmi-register-controller and #btn-lmi-register-recovered and lists it in Workspace Dock", async () => {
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
      controller_validity: "valid",
      objective: 0,
      variables: {
        Q: { shape: [2, 2], dtype: "float64", order: "C", data: [2.0, 0.0, 0.0, 2.0] },
        "Y[1]": { shape: [1, 2], dtype: "float64", order: "C", data: [1.0, 0.5] },
        "Y[2]": { shape: [1, 2], dtype: "float64", order: "C", data: [1.5, 0.75] },
      },
      conditioning: { status: "well_conditioned", condition_number: 2.0 },
      residuals: { primal_block_min_eigs: [0.5, 0.4, 0.3] },
      iteration_log: [{ iter: 1, gap: 1e-8, primal_res: 1e-9, dual_res: 1e-9, min_eig: 0.3, elapsed_ms: 2.0 }],
    },
    assumptions: {},
    diagnostics: {},
    provenance: { algorithm: "test.pdc_solve", lib_versions: { control_lab: "1.0.0" } },
    warnings: [],
    error: null,
  }));

  const { root, app } = createHarness(spy);
  try {
    await flushAsync();
    const typed = app.shell.getTypedWorkspace();
    const regTs = await typed.registerTypedObject(makeTsMeasuredDto("ts-pdc-2r"), {
      source: "manual",
    });

    app.shell.switchTab("optimization_lmi");
    await flushAsync();

    const sysSelect = root.querySelector("#lmi-workspace-system-select")!;
    sysSelect.value = regTs.key;
    sysSelect.dispatchEvent("change");
    await flushAsync(40);

    const editor = root.querySelector("#lmi-code-editor")!;
    editor.value = [
      "system ts (measured)",
      "index i in 1..N",
      "var Q sym(n)",
      "var Y[i] rect(m, n)",
      "Q > 0",
      "forall i:",
      "  He(A[i] * Q - B[i] * Y[i]) < 0",
      "recover K[i] = Y[i] * inv(Q)",
    ].join("\n");
    editor.dispatchEvent("input");
    await flushAsync(40);

    const solveBtn = root.querySelector("#btn-lmi-solve")!;
    solveBtn.click();
    await flushAsync(80);

    const regBtn = root.querySelector("#btn-lmi-register-controller")!;
    const regRecoveredBtn = root.querySelector("#btn-lmi-register-recovered");
    assert.equal(regBtn.disabled, false, "#btn-lmi-register-controller must be enabled after PDC solve");
    assert.match(regBtn.textContent, /Registrar Controlador no Workspace/i);
    assert.ok(regRecoveredBtn, "#btn-lmi-register-recovered must be rendered in recovered gains section");

    // Register via #btn-lmi-register-recovered
    regRecoveredBtn.click();
    await flushAsync(80);

    const pdcs = typed.listRegisteredObjects(["PDCController"]);
    assert.equal(pdcs.length, 1, "PDCController must be registered in TypedObjectWorkspace");
    assert.equal(pdcs[0].id, "pdc-ts-pdc-2r");
    assert.equal(Array.isArray(pdcs[0].value.K_i) ? pdcs[0].value.K_i.length : 0, 2);

    const dockHtml = root.querySelector("#workspace-dock-content")?.innerHTML ?? "";
    assert.match(dockHtml, /pdc-ts-pdc-2r/);
    assert.match(dockHtml, /PDC \(K\[i\]\)/);

    // Also verify #btn-lmi-register-controller works (bumps revision to 2)
    regBtn.click();
    await flushAsync(80);
    const pdcsAfter = typed.listRegisteredObjects(["PDCController"]);
    assert.ok(pdcsAfter.some((p) => p.id === "pdc-ts-pdc-2r" && p.revision === 2));
  } finally {
    app.destroy();
  }
});

test("4b — Tab 7 LMI Editor TS Observer synthesis (L[1], L[2]) labels numerical observer as experimental and registers DynamicController in Workspace Dock", async () => {
  const spy = new SpyMockAdapter();
  spy.customHandlers.set("fuzzy.derive_ts_unmeasured_observer_spec", (req) => ({
    api_version: RPC_API_VERSION,
    request_id: req.request_id,
    project_id: req.project_id,
    project_revision: req.project_revision,
    status: "success",
    result: {
      method: req.payload.method ?? "dmvt_nonlinearity",
      ts_model_ref: { id: "fixture", revision: 1, perturbation_coverage: "numerical_experimental", decomposition_target: "symbolic_original" },
      measured_A_vertices: [
        [[-1.0, 1.2], [-2.0, -3.0]],
        [[-1.5, 1.2], [-2.5, -3.5]],
      ],
      measured_C_vertices: [
        [[1.0, 0.0]],
        [[1.0, 0.0]],
      ],
      delta_A_vertices: [
        [[0.0, -0.2], [0.0, 0.0]],
        [[0.0, 0.2], [0.0, 0.0]],
      ],
      delta_C_vertices: [
        [[0.0, 0.0]],
        [[0.0, 0.0]],
      ],
      measured_premises: ["z1"],
      unmeasured_premises: ["z2"],
      n_plant_rules: 4,
      n_measured_rules: 2,
      n_perturbations: 2,
    },
    assumptions: {},
    diagnostics: {},
    provenance: { algorithm: "test.derive_ts_obs_spec", lib_versions: { control_lab: "1.0.0" } },
    warnings: [],
    error: null,
  }));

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
      controller_validity: "valid",
      objective: 0,
      variables: {
        P: { shape: [2, 2], dtype: "float64", order: "C", data: [2.0, 0.0, 0.0, 2.0] },
        "N[1]": { shape: [2, 1], dtype: "float64", order: "C", data: [4.0, 2.0] },
        "N[2]": { shape: [2, 1], dtype: "float64", order: "C", data: [5.0, 3.0] },
      },
      conditioning: { status: "well_conditioned", condition_number: 1.5 },
      residuals: { primal_block_min_eigs: [0.5, 0.4, 0.3, 0.3, 0.2] },
      iteration_log: [{ iter: 1, gap: 1e-8, primal_res: 1e-9, dual_res: 1e-9, min_eig: 0.2, elapsed_ms: 2.0 }],
    },
    assumptions: {},
    diagnostics: {},
    provenance: { algorithm: "test.obs_solve", lib_versions: { control_lab: "1.0.0" } },
    warnings: [],
    error: null,
  }));

  const { root, app } = createHarness(spy);
  try {
    await flushAsync();
    const typed = app.shell.getTypedWorkspace();
    const regTs = await typed.registerTypedObject(makeTsPartiallyObservedDto("ts-obs-dsl-4r"), {
      source: "manual",
    });

    app.shell.switchTab("optimization_lmi");
    await flushAsync();

    const sysSelect = root.querySelector("#lmi-workspace-system-select")!;
    sysSelect.value = regTs.key;
    sysSelect.dispatchEvent("change");
    await flushAsync(60);

    // Generate TS observer DSL and solve
    root.querySelector("#btn-lmi-generate-ts-observer")!.click();
    await flushAsync(60);

    root.querySelector("#btn-lmi-solve")!.click();
    await flushAsync(80);

    const regBtn = root.querySelector("#btn-lmi-register-controller")!;
    const regRecoveredBtn = root.querySelector("#btn-lmi-register-recovered");
    assert.equal(regBtn.disabled, false, "#btn-lmi-register-controller must be enabled after TS observer solve");
    assert.equal(
      regBtn.textContent.trim(),
      "Salvar observador experimental no Workspace",
      "Numerical decomposition must not be presented as certified",
    );
    assert.ok(regRecoveredBtn, "#btn-lmi-register-recovered must exist");
    assert.equal(regRecoveredBtn.textContent.trim(), "Salvar observador experimental no Workspace");

    // Click to register observer in Workspace
    regBtn.click();
    await flushAsync(80);

    const dynCtrls = typed.listRegisteredObjects(["DynamicController"]);
    const obsObj = dynCtrls.find((o) => o.id === "obs-ts-ts-obs-dsl-4r");
    assert.ok(obsObj, "TS Observer DynamicController must be registered in TypedObjectWorkspace");
    assert.equal(obsObj.value.interconnection_scheme, "observer_based");
    const prov = obsObj.value.provenance as Record<string, unknown>;
    assert.ok(prov && typeof prov === "object" && prov.ts_observer, "provenance.ts_observer must be present");

    const dockHtml = root.querySelector("#workspace-dock-content")?.innerHTML ?? "";
    assert.match(dockHtml, /obs-ts-ts-obs-dsl-4r/);
    assert.match(dockHtml, /Observador TS \(L\[i\]\)/);
  } finally {
    app.destroy();
  }
});

test("4c — Tab 7 #lmi-ts-unmeasured-observer-panel: #btn-ts-obs-solve followed by #btn-ts-obs-register registers observer in TypedObjectWorkspace and Workspace Dock", async () => {
  const spy = new SpyMockAdapter();
  const { root, app } = createHarness(spy);
  try {
    await flushAsync();
    app.shell.switchTab("optimization_lmi");
    await flushAsync();

    const solveBtn = root.querySelector("#btn-ts-obs-solve")!;
    const regBtn = root.querySelector("#btn-ts-obs-register")!;
    assert.equal(regBtn.disabled, true, "#btn-ts-obs-register starts disabled before solve");

    solveBtn.click();
    await flushAsync(80);
    assert.equal(regBtn.disabled, false, "#btn-ts-obs-register is enabled after #btn-ts-obs-solve");

    regBtn.click();
    await flushAsync(80);

    const typed = app.shell.getTypedWorkspace();
    const dynCtrls = typed.listRegisteredObjects(["DynamicController"]);
    const obsObj = dynCtrls.find(
      (o) =>
        o.value.interconnection_scheme === "observer_based" &&
        o.value.provenance &&
        typeof o.value.provenance === "object" &&
        "ts_observer" in (o.value.provenance as Record<string, unknown>),
    );
    assert.ok(obsObj, "Observer from #lmi-ts-unmeasured-observer-panel must be registered in TypedObjectWorkspace");

    const dockHtml = root.querySelector("#workspace-dock-content")?.innerHTML ?? "";
    assert.ok(dockHtml.includes(obsObj.id), "Registered observer ID must appear in Workspace Dock");
    assert.match(dockHtml, /Observador TS \(L\[i\]\)/);
  } finally {
    app.destroy();
  }
});
