/**
 * Testes unitários da Fase 14 (WP-PH14-04-F8-PDC-UI-ID-PROMOTION-AND-DIDACTIC-UX):
 * 1. Aba 7: expansão da UI `.pvm` TS/PDC para TPMT, FEMT, rastreamento (feedforward/integral)
 *    e TS/PDC em tempo discreto (SampleHold), preservando aviso de execução externa e guarda de revisão.
 * 2. Aba 1: promoção dos descritores de Identificação para `maturity: "stable"` e renderização
 *    dos diagnósticos estatísticos (AIC/AICc/BIC/MDL/FPE, PE, Ljung-Box/95%/99%, Treino vs Validação).
 * 3. Workspace Dock: Galeria de Exemplos Prontos (4 itens do EXAMPLE_PROJECT_CATALOG), confirmação
 *    não destrutiva inline, carregamento passivo via `io.import_ctrlab` e Escape com retorno de foco.
 * 4. Relatório Técnico da Sessão: HTML imprimível A4 (`@media print`), inventário completo e
 *    sanitização estrita `escapeHtml` contra payloads XSS.
 */

import { waitForState } from "./wait_for_state.ts";
import test from "node:test";
import assert from "node:assert/strict";

import {
  RPC_API_VERSION,
  sha256Hex,
  type RpcRequest,
  type RpcResponse,
  type TsPdcExportScenario,
} from "../../../web/bridge/protocol.ts";
import { MockWorkerAdapter } from "../../../web/bridge/mock_adapter.ts";
import { mountControlLabApp } from "../../../web/app/main.ts";
import { bytesToBase64 } from "../../../web/app/shell.ts";
import { DEFAULT_TOOL_DESCRIPTORS } from "../../../web/features/tool_catalog.ts";
import {
  buildSessionReportFilename,
  buildSessionReportHtml,
} from "../../../web/features/session_report.ts";
import {
  EXAMPLE_PROJECT_CATALOG,
  ZIP_LOCAL_FILE_HEADER_MAGIC,
} from "../../../web/storage/example_gallery.ts";

class FakeElement {
  public tagName: string;
  public id = "";
  public className = "";
  public value = "";
  public checked = false;
  public disabled = false;
  public children: FakeElement[] = [];
  public parentNode: FakeElement | null = null;
  public ownerDocument: FakeDocument;
  public attributes = new Map<string, string>();
  public listeners = new Map<string, Array<(ev: unknown) => void>>();
  public style: Record<string, string> = {};
  public href = "";
  public download = "";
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
      .replaceAll("&quot;", '"')
      .replaceAll("&#39;", "'");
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
  }

  public appendChild(child: FakeElement): FakeElement {
    child.parentNode = this;
    this.children.push(child);
    return child;
  }

  public remove(): void {
    if (!this.parentNode) return;
    this.parentNode.children = this.parentNode.children.filter((c) => c !== this);
    this.parentNode = null;
  }

  public addEventListener(type: string, fn: (ev: unknown) => void): void {
    const list = this.listeners.get(type) ?? [];
    list.push(fn);
    this.listeners.set(type, list);
  }

  public dispatchEvent(type: string | { type: string; key?: string; target?: unknown }): boolean {
    const evType = typeof type === "string" ? type : type.type;
    const evObj =
      typeof type === "string"
        ? { type: evType, target: this, currentTarget: this, preventDefault() {} }
        : { ...type, target: type.target ?? this, currentTarget: this, preventDefault() {} };
    let cur: FakeElement | null = this;
    while (cur) {
      for (const fn of cur.listeners.get(evType) ?? []) {
        fn({ ...evObj, currentTarget: cur });
      }
      if (evType !== "click" && evType !== "change" && evType !== "keydown") break;
      cur = cur.parentNode;
    }
    return true;
  }

  public click(): void {
    if (this.disabled) return;
    this.dispatchEvent("click");
  }

  public focus(): void {
    this.ownerDocument.activeElement = this;
  }

  public matches(selector: string): boolean {
    return matchesFakeSelector(this, selector);
  }

  public closest(selector: string): FakeElement | null {
    let cur: FakeElement | null = this;
    while (cur) {
      if (matchesFakeSelector(cur, selector)) return cur;
      cur = cur.parentNode;
    }
    return null;
  }

  public querySelector<T = FakeElement>(selector: string): T | null {
    return (this.querySelectorAll<T>(selector)[0] ?? null) as T | null;
  }

  public querySelectorAll<T = FakeElement>(selector: string): T[] {
    const out: FakeElement[] = [];
    const visit = (node: FakeElement): void => {
      for (const ch of node.children) {
        if (matchesFakeSelector(ch, selector)) out.push(ch);
        visit(ch);
      }
    };
    visit(this);
    return out as unknown as T[];
  }
}

class FakeDocument {
  public activeElement: FakeElement | null = null;
  public documentElement: FakeElement;
  public body: FakeElement;

  constructor() {
    this.documentElement = new FakeElement("html", this);
    this.body = new FakeElement("body", this);
    this.documentElement.appendChild(this.body);
  }

  public createElement(tag: string): FakeElement {
    return new FakeElement(tag, this);
  }
}

function matchesFakeSelector(el: FakeElement, selector: string): boolean {
  const s = selector.trim();
  if (s.includes(",")) {
    return s.split(",").some((part) => matchesFakeSelector(el, part));
  }
  if (s.startsWith("#")) return el.id === s.slice(1);
  if (s.startsWith(".")) {
    return el.className.split(/\s+/).includes(s.slice(1));
  }
  const attrMatch = /^([a-z0-9_-]*)\[([a-z0-9_-]+)(?:="([^"]*)")?\]$/i.exec(s);
  if (attrMatch) {
    const [, tag, attr, val] = attrMatch;
    if (tag && el.tagName !== tag.toUpperCase()) return false;
    if (val === undefined) return el.hasAttribute(attr);
    return el.getAttribute(attr) === val;
  }
  return el.tagName === s.toUpperCase();
}

const VOID_TAGS = new Set(["input", "br", "hr", "img", "meta", "link"]);

function parseFakeHtml(html: string, doc: FakeDocument, parent: FakeElement): FakeElement[] {
  const roots: FakeElement[] = [];
  const stack: FakeElement[] = [];
  const tokenRe = /<(\/)?([a-zA-Z][a-zA-Z0-9-]*)([^>]*?)(\/)?>|([^<]+)/g;
  let m: RegExpExecArray | null;
  while ((m = tokenRe.exec(html)) !== null) {
    const [, closing, tagRaw, attrRaw, selfClose, text] = m;
    if (text !== undefined) {
      const top = stack[stack.length - 1];
      if (top) top.appendText(text);
      continue;
    }
    const tag = tagRaw.toLowerCase();
    if (closing) {
      while (stack.length > 0) {
        const popped = stack.pop()!;
        if (popped.tagName === tag.toUpperCase()) break;
      }
      continue;
    }
    const el = new FakeElement(tag, doc);
    const attrRe = /([a-zA-Z0-9_-]+)(?:="([^"]*)"|='([^']*)')?/g;
    let am: RegExpExecArray | null;
    while ((am = attrRe.exec(attrRaw ?? "")) !== null) {
      const aName = am[1];
      const aVal = am[2] ?? am[3] ?? "";
      el.setAttribute(aName, aVal);
      if (aName === "checked") el.checked = true;
    }
    const currentParent = stack[stack.length - 1] ?? parent;
    el.parentNode = currentParent;
    if (stack.length === 0) roots.push(el);
    else stack[stack.length - 1].children.push(el);

    if (!selfClose && !VOID_TAGS.has(tag)) {
      stack.push(el);
    }
  }
  return roots;
}

async function flushAsync(ms = 20): Promise<void> {
  await new Promise((resolve) => setTimeout(resolve, ms));
}

function makeFakeZipBytes(tag: string): Uint8Array {
  const payload = new TextEncoder().encode(tag);
  const bytes = new Uint8Array(ZIP_LOCAL_FILE_HEADER_MAGIC.length + payload.length);
  bytes.set(ZIP_LOCAL_FILE_HEADER_MAGIC, 0);
  bytes.set(payload, ZIP_LOCAL_FILE_HEADER_MAGIC.length);
  return bytes;
}

function makeTsMeasuredPlant(options: {
  id: string;
  representationKind: "tpmt_interpolated" | "femt_simplicial" | "sector_nonlinearity";
  dt: number | null;
}): Record<string, unknown> {
  const baseSpec: Record<string, unknown> = {
    version: "1.0.0",
    representation_kind: options.representationKind,
    premise_variables: ["x1"],
    sum_to_one_domain: true,
    functions: [
      { id: "h1", label: "h_1(x1)", expression: "(1 + x1) / 2" },
      { id: "h2", label: "h_2(x1)", expression: "(1 - x1) / 2" },
    ],
  };
  if (options.representationKind === "tpmt_interpolated") {
    baseSpec.tpmt_axes = [
      { premise: "x1", grid: [-1, 1], weights_table: [[1, 0], [0, 1]] },
    ];
  } else if (options.representationKind === "femt_simplicial") {
    baseSpec.femt_mesh = {
      nodes: [[-1], [1]],
      simplices: [[0, 1]],
      nodal_weights: [[1, 0], [0, 1]],
    };
  }
  return {
    schema_version: "1.0.0",
    id: options.id,
    revision: 1,
    kind: "ts_measured",
    dt: options.dt,
    membership_spec: baseSpec,
    premise_availability: {
      mode: "all_measured",
      measured_premises: ["x1"],
      unmeasured_premises: [],
      estimator_required_for_pdc: false,
    },
    domain: { bounds: { x1: [-1, 1] } },
    vertices: [
      {
        vertex_id: "r1",
        A: { shape: [2, 2], dtype: "float64", order: "C", data: [0, 1, -2, -1] },
        B: { shape: [2, 1], dtype: "float64", order: "C", data: [0, 1] },
        C: { shape: [1, 2], dtype: "float64", order: "C", data: [1, 0] },
        D: { shape: [1, 1], dtype: "float64", order: "C", data: [0] },
      },
      {
        vertex_id: "r2",
        A: { shape: [2, 2], dtype: "float64", order: "C", data: [0, 1, -3, -1.5] },
        B: { shape: [2, 1], dtype: "float64", order: "C", data: [0, 1] },
        C: { shape: [1, 2], dtype: "float64", order: "C", data: [1, 0] },
        D: { shape: [1, 1], dtype: "float64", order: "C", data: [0] },
      },
    ],
    state_names: ["x1", "x2"],
    input_names: ["u1"],
    output_names: ["y1"],
    units: { time: "s", states: ["", ""], inputs: [""], outputs: [""] },
    provenance: { source: "test_phase14" },
  };
}

// ============================================================================
// 1. Tab 7 — Expanded .pvm export UI (TPMT, FEMT, tracking, discrete SampleHold)
// ============================================================================
test("Phase 14 Tab 7: .pvm export UI supports TPMT, FEMT, feedforward/integral tracking, and discrete TS/PDC", async () => {
  const doc = new FakeDocument();
  const root = new FakeElement("div", doc);
  const client = new MockWorkerAdapter();
  const capturedPvmPayloads: Array<Record<string, unknown>> = [];

  const origExecute = client.execute.bind(client);
  client.execute = async (request: RpcRequest, opts) => {
    if (request.operation === "optimization.solve") {
      return {
        api_version: RPC_API_VERSION,
        request_id: request.request_id,
        project_id: request.project_id,
        project_revision: request.project_revision,
        status: "success",
        result: {
          solver_status: "optimal",
          audit_feasibility: "strictly_feasible",
          certificate_status: "validated_dual",
          conditioning_status: "well_conditioned",
          condition_number: 4.2,
          controller_validity: "verified",
          objective: 0.0,
          block_min_eigs: [0.15, 0.22],
          variables: {
            Q: { shape: [2, 2], dtype: "float64", order: "C", data: [2, 0, 0, 2] },
            "Y[1]": { shape: [1, 2], dtype: "float64", order: "C", data: [-2, -3] },
            "Y[2]": { shape: [1, 2], dtype: "float64", order: "C", data: [-4, -5] },
          },
        },
        assumptions: {},
        diagnostics: { committed: false },
        provenance: { algorithm: "test.sdp", lib_versions: {} },
        warnings: [],
        error: null,
      };
    }
    if (request.operation === "core.validate_interconnection") {
      return {
        api_version: RPC_API_VERSION,
        request_id: request.request_id,
        project_id: request.project_id,
        project_revision: request.project_revision,
        status: "success",
        result: { valid: true },
        assumptions: {},
        diagnostics: {},
        provenance: { algorithm: "test.validate", lib_versions: {} },
        warnings: [],
        error: null,
      };
    }
    if (request.operation === "io.export_pvm") {
      capturedPvmPayloads.push(structuredClone(request.payload));
      const scen = (request.payload.scenario ?? {}) as TsPdcExportScenario;
      const pvmJson = JSON.stringify({
        version: "0.21.0",
        codeContext: {
          code: `# PathSim 0.31.0 TS/PDC tracking=${scen.tracking_mode ?? "regulation"}`,
        },
      });
      const bytes = new TextEncoder().encode(pvmJson);
      return {
        api_version: RPC_API_VERSION,
        request_id: request.request_id,
        project_id: request.project_id,
        project_revision: request.project_revision,
        status: "success",
        result: {
          bytes_base64: bytesToBase64(bytes),
          size_bytes: bytes.length,
          sha256: sha256Hex(bytes),
          media_type: "application/vnd.pathview.pvm+json",
        },
        assumptions: {
          code_executed: false,
          requires_explicit_user_execution: true,
        },
        diagnostics: {
          representation_kind:
            (request.payload.plant_ref as { id?: string } | undefined)?.id?.includes("tpmt")
              ? "tpmt_interpolated"
              : "femt_simplicial",
          time_domain:
            (request.payload.plant_ref as { id?: string } | undefined)?.id?.includes("disc")
              ? "discrete"
              : "continuous",
          dt: scen.dt ?? 0.01,
          tracking_mode: scen.tracking_mode ?? "regulation",
          code_executed: false,
        },
        provenance: { algorithm: "io.export_pvm.ts_pdc", lib_versions: {} },
        warnings: [],
        error: null,
      };
    }
    return origExecute(request, opts);
  };

  const app = mountControlLabApp(root as unknown as HTMLElement, {
    client,
    project_id: "proj-ph14-pvm",
  });
  try {
    await flushAsync(40);
    app.shell.switchTab("optimization_lmi");

    // 1A. TPMT continuous with Feedforward Tracking
    const tpmtPlant = makeTsMeasuredPlant({
      id: "ts-tpmt-cont",
      representationKind: "tpmt_interpolated",
      dt: null,
    });
    const regTpmt = await app.shell.getTypedWorkspace().registerTypedObject(tpmtPlant, {
      selectRole: "tsModel",
    });
    const sysSelect = root.querySelector<FakeElement>("#lmi-workspace-system-select")!;
    sysSelect.value = regTpmt.key;
    sysSelect.dispatchEvent("change");

    const tplSelect = root.querySelector<FakeElement>("#lmi-template-select")!;
    tplSelect.value = "ts_pdc_relaxed";
    tplSelect.dispatchEvent("change");

    root.querySelector<FakeElement>("#btn-lmi-solve")!.click();
    await waitForState("TPMT solve enables controller registration", () =>
      !root.querySelector<FakeElement>("#btn-lmi-register-controller")!.disabled);
    root.querySelector<FakeElement>("#btn-lmi-register-controller")!.click();
    await waitForState("registered TPMT controller enables PathView export", () =>
      !root.querySelector<FakeElement>("#btn-lmi-export-pathview")!.disabled);

    const pvBtn = root.querySelector<FakeElement>("#btn-lmi-export-pathview")!;
    assert.equal(pvBtn.disabled, false, "TPMT must enable #btn-lmi-export-pathview");
    assert.match(root.querySelector<FakeElement>("#lmi-pathview-meta")!.textContent, /TPMT/);

    const trackingSelect = root.querySelector<FakeElement>("#lmi-pathview-tracking-mode")!;
    trackingSelect.value = "feedforward";
    trackingSelect.dispatchEvent("change");
    assert.equal(
      root.querySelector<FakeElement>("#lmi-pathview-tracking-fields")!.hasAttribute("hidden"),
      false,
    );
    assert.equal(
      root.querySelector<FakeElement>("#lmi-pathview-nbar-wrap")!.hasAttribute("hidden"),
      false,
    );

    root.querySelector<FakeElement>("#lmi-pathview-x0")!.value = "0.5 -0.2";
    root.querySelector<FakeElement>("#lmi-pathview-duration")!.value = "4";
    root.querySelector<FakeElement>("#lmi-pathview-step")!.value = "0.02";
    root.querySelector<FakeElement>("#lmi-pathview-reference")!.value = "1.5";
    root.querySelector<FakeElement>("#lmi-pathview-step-time")!.value = "0.5";
    root.querySelector<FakeElement>("#lmi-pathview-nbar")!.value = "[[2.0]]";

    pvBtn.click();
    await waitForState("TPMT PathView export opens its modal", () =>
      root.querySelector<FakeElement>("#export-modal-title")!.textContent.includes("Feedforward"));

    assert.equal(capturedPvmPayloads.length, 1);
    const scen1 = capturedPvmPayloads[0].scenario as TsPdcExportScenario;
    assert.equal(scen1.tracking_mode, "feedforward");
    assert.equal(scen1.reference, 1.5);
    assert.equal(scen1.reference_step_time, 0.5);
    assert.deepEqual(scen1.N_bar, [[2.0]]);
    assert.match(
      root.querySelector<FakeElement>("#export-modal-title")!.textContent,
      /TPMT.*Contínuo.*Feedforward/,
    );
    assert.match(
      root.querySelector<FakeElement>("#export-modal-description")!.textContent,
      /execução externa iniciada pelo usuário no PathView/,
    );

    // 1B. Discrete FEMT with Integral Tracking
    const femtDiscPlant = makeTsMeasuredPlant({
      id: "ts-femt-disc",
      representationKind: "femt_simplicial",
      dt: 0.05,
    });
    const regFemt = await app.shell.getTypedWorkspace().registerTypedObject(femtDiscPlant, {
      selectRole: "tsModel",
    });
    sysSelect.value = regFemt.key;
    sysSelect.dispatchEvent("change");
    root.querySelector<FakeElement>("#btn-lmi-solve")!.click();
    await waitForState("FEMT solve enables controller registration", () =>
      !root.querySelector<FakeElement>("#btn-lmi-register-controller")!.disabled);
    root.querySelector<FakeElement>("#btn-lmi-register-controller")!.click();
    await waitForState("registered FEMT controller enables PathView export", () =>
      !root.querySelector<FakeElement>("#btn-lmi-export-pathview")!.disabled);

    const metaText = root.querySelector<FakeElement>("#lmi-pathview-meta")!.textContent;
    assert.match(metaText, /FEMT/);
    assert.match(metaText, /SampleHold/);
    assert.equal(
      root.querySelector<FakeElement>("#lmi-pathview-step")!.value,
      "0,05",
      "Discrete TS plant should default step to plant.dt",
    );

    trackingSelect.value = "integral";
    trackingSelect.dispatchEvent("change");
    assert.equal(
      root.querySelector<FakeElement>("#lmi-pathview-ki-wrap")!.hasAttribute("hidden"),
      false,
    );
    root.querySelector<FakeElement>("#lmi-pathview-x0")!.value = "0.1 0.0";
    root.querySelector<FakeElement>("#lmi-pathview-duration")!.value = "2";
    root.querySelector<FakeElement>("#lmi-pathview-reference")!.value = "1.0";
    root.querySelector<FakeElement>("#lmi-pathview-step-time")!.value = "0.2";
    root.querySelector<FakeElement>("#lmi-pathview-integral-gains")!.value = "[[[0.4]], [[0.6]]]";
    root.querySelector<FakeElement>("#lmi-pathview-integral-x0")!.value = "0.0";

    pvBtn.click();
    await waitForState("FEMT PathView export opens its modal", () =>
      root.querySelector<FakeElement>("#export-modal-title")!.textContent.includes("Integral"));

    assert.equal(capturedPvmPayloads.length, 2);
    const scen2 = capturedPvmPayloads[1].scenario as TsPdcExportScenario;
    assert.equal(scen2.tracking_mode, "integral");
    assert.equal(scen2.dt, 0.05);
    assert.deepEqual(scen2.integral_gains, [[[0.4]], [[0.6]]]);
    assert.deepEqual(scen2.integral_initial_state, [0]);
    assert.match(
      root.querySelector<FakeElement>("#export-modal-title")!.textContent,
      /FEMT.*SampleHold.*Integral/,
    );
  } finally {
    app.destroy();
  }
});

// ============================================================================
// 2. Tab 1 — Identification promotion to stable & hardened statistical diagnostics
// ============================================================================
test("Phase 14 Tab 1: Identification tools promoted to stable & diagnostics cards render AIC/AICc/BIC, PE, Ljung-Box, Train vs Val", async () => {
  const idIds = [
    "identification.fit_arx",
    "identification.fit_oe",
    "identification.fit_subspace",
    "identification.validate_model",
  ];
  for (const id of idIds) {
    const desc = DEFAULT_TOOL_DESCRIPTORS.find((d) => d.id === id);
    assert.ok(desc, `Tool descriptor '${id}' must exist`);
    assert.equal(desc!.maturity, "stable", `Tool '${id}' must be promoted to stable`);
  }
  // Unrelated tools keep their existing maturity
  const lqrDesc = DEFAULT_TOOL_DESCRIPTORS.find((d) => d.id === "statespace.design_lqr");
  assert.equal(lqrDesc?.maturity, "beta");

  const doc = new FakeDocument();
  const root = new FakeElement("div", doc);
  const client = new MockWorkerAdapter();
  const origExecute = client.execute.bind(client);

  client.execute = async (request: RpcRequest, opts) => {
    if (request.operation === "identification.fit_arx") {
      return {
        api_version: RPC_API_VERSION,
        request_id: request.request_id,
        project_id: request.project_id,
        project_revision: request.project_revision,
        status: "success",
        result: {
          identified_model: {
            schema_version: "1.0.0",
            id: "id-arx-ph14",
            revision: 1,
            kind: "IdentifiedModel",
            algorithm: "arx_qr_svd",
            model: {
              schema_version: "1.0.0",
              id: "tf-arx-ph14",
              revision: 1,
              kind: "TransferFunction",
              dt: 0.05,
              variable: "z",
              poly_order: "descending",
              num: [[{ shape: [2], dtype: "float64", order: "C", data: [0.4, 0.2] }]],
              den: [[{ shape: [3], dtype: "float64", order: "C", data: [1, -1.5, 0.7] }]],
              units: { time: "s", inputs: ["u1"], outputs: ["y1"] },
              provenance: { algorithm: "arx_qr_svd", library: "control_lab" },
            },
            provenance: { algorithm: "arx_qr_svd", library: "control_lab" },
            metrics: {
              train: {
                n_samples: 112,
                one_step_prediction: { fit_percent: 96.4, r2: 0.9987, rmse: 0.012, nrmse: 0.036 },
                free_simulation: { fit_percent: 94.1, r2: 0.9965, rmse: 0.019, nrmse: 0.059 },
              },
              validation: {
                n_samples: 48,
                one_step_prediction: { fit_percent: 95.2, r2: 0.9971, rmse: 0.015, nrmse: 0.048 },
                free_simulation: { fit_percent: 92.8, r2: 0.9948, rmse: 0.024, nrmse: 0.072 },
              },
              information_criteria: {
                aic: -412.5,
                aicc: -411.9,
                bic: -401.2,
                mdl: -401.2,
                fpe: 0.00018,
                rss: 0.016,
                n_params: 4,
                n_eff: 110,
              },
            },
            residual_diagnostics: {
              validation: {
                n_effective_samples: 46,
                max_lag: 12,
                conf_95: 0.289,
                conf_99: 0.379,
                lags: [1, 2, 3],
                autocorrelation: [0.05, -0.03, 0.02],
                cross_lags: [-1, 0, 1],
                crosscorrelation_u_e: [0.01, -0.02, 0.04],
                ljung_box_q: 8.42,
                ljung_box_pvalue: 0.751,
                ljung_box_df: 12,
                autocorr_exceeding_95_fraction: 0.0,
                crosscorr_exceeding_95_fraction: 0.04,
                whiteness_passed: true,
                independence_passed: true,
              },
            },
          },
          spectral_radius: 0.836,
          is_stable: true,
          parameters: { na: 2, nb: 2, nk: 1 },
        },
        assumptions: { pe_satisfied: true },
        diagnostics: {
          persistence_of_excitation: {
            is_persistently_exciting: true,
            order: 4,
            numerical_rank: 4,
            max_order_satisfied: 8,
            condition_number: 12.34,
            covariance_eigenvalues: [1.0, 0.9, 0.8, 0.7],
            rank_rtol: 1e-10,
          },
        },
        provenance: { algorithm: "identification.fit_arx", lib_versions: {} },
        warnings: [],
        error: null,
      };
    }
    return origExecute(request, opts);
  };

  const app = mountControlLabApp(root as unknown as HTMLElement, {
    client,
    project_id: "proj-ph14-id",
  });
  try {
    await flushAsync(40);
    app.shell.switchTab("identification");
    await app.shell.getIdentificationWorkspace().loadBenchmarkDataset({ preset: "prbs" });
    await app.shell.getIdentificationWorkspace().fitArx({ na: 2, nb: 2, nk: 1 });
    await flushAsync(30);

    const icCard = root.querySelector<FakeElement>("#id-information-criteria-card")!;
    assert.ok(icCard, "#id-information-criteria-card must be rendered");
    assert.match(icCard.textContent, /-412,5/);
    assert.match(icCard.textContent, /-411,9/);
    assert.match(icCard.textContent, /-401,2/);
    assert.match(icCard.textContent, /110/);

    const peCard = root.querySelector<FakeElement>("#id-pe-diagnostics-card")!;
    assert.ok(peCard, "#id-pe-diagnostics-card must be rendered");
    assert.match(peCard.textContent, /PE Satisfeita/);
    assert.match(peCard.textContent, /12,34/);
    assert.match(peCard.textContent, /8/);

    const residCard = root.querySelector<FakeElement>("#id-residual-diagnostics-card")!;
    assert.ok(residCard, "#id-residual-diagnostics-card must be rendered");
    assert.match(residCard.textContent, /8,42/);
    assert.match(residCard.textContent, /0,751/);
    assert.match(residCard.textContent, /Brancura OK/);
    assert.match(residCard.textContent, /Independência OK/);

    const tvCard = root.querySelector<FakeElement>("#id-train-val-metrics-card")!;
    assert.ok(tvCard, "#id-train-val-metrics-card must be rendered");
    assert.match(tvCard.textContent, /96,4/);
    assert.match(tvCard.textContent, /0,9987/);
    assert.match(tvCard.textContent, /0,072/);
  } finally {
    app.destroy();
  }
});

// ============================================================================
// 3. Workspace Dock — 1-Click Example Gallery with non-destructive confirmation
// ============================================================================
test("Phase 14 Workspace Dock: Example Gallery renders 4 catalog items, confirms non-destructively, loads passively, and restores focus on Escape", async () => {
  const doc = new FakeDocument();
  const root = new FakeElement("div", doc);
  const client = new MockWorkerAdapter();
  const importedGalleryIds: string[] = [];

  const app = mountControlLabApp(root as unknown as HTMLElement, {
    client,
    project_id: "proj-ph14-gallery",
    galleryFetchImpl: async (url) => {
      const zipBytes = makeFakeZipBytes(`fake-ctrlab:${url}`);
      return {
        ok: true,
        status: 200,
        headers: { get: () => String(zipBytes.byteLength) },
        arrayBuffer: async () => zipBytes.buffer.slice(0),
      };
    },
    galleryImportCtrlab: async (passiveInput) => {
      assert.equal(passiveInput.passive_import, true);
      assert.equal(passiveInput.code_executed, false);
      importedGalleryIds.push(passiveInput.descriptor.id);
      return {
        api_version: RPC_API_VERSION,
        request_id: `req-${passiveInput.descriptor.id}`,
        project_id: "proj-ph14-gallery",
        project_revision: 1,
        status: "success",
        result: {
          code_executed: false,
          models: [
            {
              schema_version: "1.0.0",
              id: `model-${passiveInput.descriptor.id}`,
              revision: 1,
              kind: "TransferFunction",
              dt: null,
              variable: "s",
              poly_order: "descending",
              num: [[{ shape: [1], dtype: "float64", order: "C", data: [1] }]],
              den: [[{ shape: [2], dtype: "float64", order: "C", data: [1, 2] }]],
              units: { time: "s", inputs: ["u1"], outputs: ["y1"] },
              provenance: { source: "gallery_test" },
            },
          ],
          controllers: [],
          experiments: [],
        },
        assumptions: { passive_import: true, code_executed: false },
        diagnostics: {},
        provenance: { algorithm: "io.import_ctrlab", lib_versions: {} },
        warnings: [],
        error: null,
      };
    },
  });

  try {
    await flushAsync(40);
    const openBtn = root.querySelector<FakeElement>("#btn-workspace-examples")!;
    const modal = root.querySelector<FakeElement>("#workspace-examples-modal")!;
    assert.ok(openBtn, "#btn-workspace-examples must exist in Workspace Dock");
    assert.equal(modal.hasAttribute("hidden"), true);

    // Verify all 4 catalog cards are rendered
    const cards = root.querySelectorAll<FakeElement>(".example-gallery-card");
    assert.equal(cards.length, EXAMPLE_PROJECT_CATALOG.length);
    assert.equal(cards.length, 4);

    // Open modal & verify Escape closes and returns focus to #btn-workspace-examples
    openBtn.click();
    assert.equal(modal.hasAttribute("hidden"), false);
    modal.dispatchEvent({ type: "keydown", key: "Escape" });
    assert.equal(modal.hasAttribute("hidden"), true);
    assert.equal(doc.activeElement, openBtn, "Escape must restore focus to #btn-workspace-examples");

    // Register a user object so workspace is non-empty -> must trigger inline confirmation
    await app.shell.getTypedWorkspace().registerTypedObject({
      schema_version: "1.0.0",
      id: "user-tf",
      revision: 1,
      kind: "TransferFunction",
      dt: null,
      variable: "s",
      poly_order: "descending",
      num: [[{ shape: [1], dtype: "float64", order: "C", data: [3] }]],
      den: [[{ shape: [2], dtype: "float64", order: "C", data: [1, 4] }]],
      units: { time: "s", inputs: ["u1"], outputs: ["y1"] },
      provenance: { source: "user_test" },
    });

    openBtn.click();
    const loadBtn = root.querySelector<FakeElement>("#btn-load-gallery-mimo-hinf-2x2")!;
    loadBtn.click();
    await flushAsync(20);

    const confirmBar = root.querySelector<FakeElement>("#workspace-examples-confirm-bar")!;
    assert.equal(confirmBar.hasAttribute("hidden"), false, "Non-empty workspace must show non-destructive confirmation bar");
    assert.equal(importedGalleryIds.length, 0, "Must not import before confirmation");

    // Cancel preserves existing workspace
    root.querySelector<FakeElement>("#btn-workspace-examples-confirm-cancel")!.click();
    assert.equal(confirmBar.hasAttribute("hidden"), true);
    assert.equal(app.shell.getTypedWorkspace().listRegisteredObjects().some((o) => o.id === "user-tf"), true);

    // Click again and proceed -> imports passively
    loadBtn.click();
    assert.equal(confirmBar.hasAttribute("hidden"), false);
    root.querySelector<FakeElement>("#btn-workspace-examples-confirm-proceed")!.click();
    await flushAsync(40);

    assert.deepEqual(importedGalleryIds, ["mimo-hinf-2x2"]);
    assert.equal(modal.hasAttribute("hidden"), true);
    assert.equal(
      app.shell.getTypedWorkspace().listRegisteredObjects().some((o) => o.id === "model-mimo-hinf-2x2"),
      true,
    );
    assert.equal(app.shell.getActiveTab(), "mimo_frequency");
  } finally {
    app.destroy();
  }
});

// ============================================================================
// 4. Printable Session Report — A4 print CSS, complete sections, strict XSS escaping
// ============================================================================
test("Phase 14 Session Report: buildSessionReportHtml renders complete A4 print report and escapes all XSS payloads", async () => {
  const xssTitle = `Lab <script>alert("xss")</script> & 'quotes'`;
  const xssImg = `<img src=x onerror=alert(1)>`;
  const xssAttr = `" onclick="steal()`;

  const html = buildSessionReportHtml({
    projectTitle: xssTitle,
    projectId: `proj-${xssImg}`,
    projectRevision: 7,
    generatedAtUtc: "2026-12-03T05:00:00.000Z",
    appVersion: "ControlLab Web 1.0.0",
    activeTab: "optimization_lmi",
    activeTabLabel: "7. LMIs, SDPs e Síntese Robusta",
    systems: [
      {
        id: `sys-${xssImg}`,
        revision: 2,
        kind: "ts_measured",
        domain: "Contínuo",
        dimensions: "N=2 regras",
        summary: `Resumo ${xssAttr}`,
      },
    ],
    controllers: [
      {
        id: `pdc-${xssAttr}`,
        revision: 1,
        kind: "PDCController",
        feedback_sign: "negative",
        gains_summary: `K1=[1, 2] ${xssImg}`,
      },
    ],
    datasets: [
      {
        id: `ds-${xssTitle}`,
        revision: 1,
        samples: 160,
        dt: 0.05,
        summary: `PRBS ${xssImg}`,
      },
    ],
    certificates: [
      {
        section: "Aba 7 · LMIs",
        title: `Certificado ${xssTitle}`,
        status: "validated_dual",
        metrics: [{ label: `Métrica ${xssImg}`, value: `0.001 ${xssAttr}` }],
        parameters: { note: xssTitle },
        notes: `Nota ${xssImg}`,
      },
    ],
  });

  // Complete HTML & A4 print CSS
  assert.ok(html.startsWith("<!DOCTYPE html>"));
  assert.match(html, /@media print/);
  assert.match(html, /size:\s*A4/);
  assert.match(html, /1\. Inventário do Workspace/);
  assert.match(html, /2\. Certificados Numéricos, Análises e Parâmetros/);
  assert.match(html, /validated_dual/);

  // Strict XSS neutralization: ZERO raw <script>, <img, or unescaped quotes/tags
  assert.equal(html.includes("<script>"), false, "Raw <script> tag must never appear in report HTML");
  assert.equal(html.includes("<img "), false, "Raw <img> tag must never appear in report HTML");
  assert.equal(html.includes('" onclick="'), false, "Raw attribute breakout must never appear");
  assert.ok(html.includes("&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;"));
  assert.ok(html.includes("&lt;img src=x onerror=alert(1)&gt;"));

  // Safe filename generation
  assert.equal(
    buildSessionReportFilename("Pêndulo TS/PDC (Aula 04)"),
    "pendulo-ts-pdc-aula-04-relatorio.html",
  );

  // Header button #btn-export-session-report wired in mountControlLabApp
  const doc = new FakeDocument();
  const root = new FakeElement("div", doc);
  const client = new MockWorkerAdapter();
  const app = mountControlLabApp(root as unknown as HTMLElement, {
    client,
    project_id: "proj-ph14-report",
  });
  try {
    await flushAsync(30);
    const reportBtn = root.querySelector<FakeElement>("#btn-export-session-report")!;
    assert.ok(reportBtn, "#btn-export-session-report must exist in header");
    reportBtn.click();
    assert.match(
      app.shell.getAnnouncer().getCurrentText("polite"),
      /Relatório da sessão exportado.*-relatorio\.html/,
    );
  } finally {
    app.destroy();
  }
});
