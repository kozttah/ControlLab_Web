/**
 * Testes unitários de WP-PH15-03-F8-TAB1-ID-AND-TAB2-SISO-PARITY (F8: f8-ui-charts)
 *
 * Cobrem:
 * 1. Aba 1 (Identificação):
 *    - `identification.select_model_order`: tabela comparativa AIC/AICc/BIC/FPE + `#btn-id-apply-best-order`.
 *    - SVD de Hankel / Indicação de Ordem (Subespaços): `computeSubspaceSvdOrderSuggestion`,
 *      renderização de `#id-subspace-svd-card` (SVG log-scale + tabela) e `#btn-id-apply-svd-order`.
 *    - `identification.preprocess_dataset`, `identification.split_train_validation`,
 *      `identification.check_persistence_of_excitation`, `identification.generate_prbs` e `io.dataset_to_csv`.
 * 2. Aba 2 (SISO Analítico):
 *    - `frequency.design_pid`, `frequency.design_lead`, `frequency.design_lag`, `frequency.design_lead_lag`.
 *    - Renderização de margens antes vs depois (GM, PM, ω_gc, ω_pc) e registro 1-clique no Workspace.
 * 3. Segurança XSS:
 *    - Escapamento HTML estrito em labels, parâmetros, nomes de arquivos e IDs dinâmicos.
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
import { computeSubspaceSvdOrderSuggestion } from "../../../web/features/views/identification_view.ts";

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

class Phase15TestAdapter extends MockWorkerAdapter {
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

function createMountedApp(adapter?: Phase15TestAdapter) {
  const doc = new FakeDocument();
  const root = doc.createElement("div");
  root.id = "app-root";
  doc.body.appendChild(root);
  const client = adapter ?? new Phase15TestAdapter({ latencyMs: 0 });
  const app = mountControlLabApp(root as unknown as HTMLElement, { client });
  return { doc, root, client, app };
}

test("SVD Hankel order suggestion helper finds spectral gap order accurately", () => {
  const s2 = computeSubspaceSvdOrderSuggestion([12.4, 3.8, 0.04, 0.015, 0.01]);
  assert.ok(s2 !== null);
  assert.equal(s2.suggestedOrder, 2);
  assert.ok((s2.maxGapRatio ?? 0) > 90);
  assert.equal(s2.rows.length, 5);
  assert.equal(s2.rows[0].normalized, 1);

  const s3 = computeSubspaceSvdOrderSuggestion([10, 5, 2, 1e-16, 0]);
  assert.ok(s3 !== null);
  assert.equal(s3.suggestedOrder, 3);

  assert.equal(computeSubspaceSvdOrderSuggestion([]), null);
});

test("Tab 1 Phase 15: select_model_order table, apply best order, and Subspace SVD card + apply", async () => {
  const adapter = new Phase15TestAdapter({ latencyMs: 0 });
  const { root, app } = createMountedApp(adapter);
  try {
    await adapter.init();
    app.shell.switchTab("identification");
    await flushMicrotasks();

    // Load benchmark PRBS dataset so an active Dataset is selected
    const loadBtn = root.querySelector("#btn-id-load-prbs");
    assert.ok(loadBtn, "#btn-id-load-prbs must exist");
    loadBtn.click();
    await flushMicrotasks(20);

    // 1. Run automatic order selection (ARX, BIC)
    const familySel = root.querySelector("#id-order-family");
    const critSel = root.querySelector("#id-order-criterion");
    const minEl = root.querySelector("#id-order-min");
    const maxEl = root.querySelector("#id-order-max");
    assert.ok(familySel && critSel && minEl && maxEl);
    familySel.value = "arx";
    critSel.value = "bic";
    minEl.value = "1";
    maxEl.value = "3";

    const selectOrderBtn = root.querySelector("#btn-id-select-order");
    assert.ok(selectOrderBtn, "#btn-id-select-order must exist");
    selectOrderBtn.click();
    await flushMicrotasks(20);

    const orderReq = adapter.recordedRequests.find((r) => r.operation === "identification.select_model_order");
    assert.ok(orderReq, "identification.select_model_order RPC must be called");
    assert.equal(orderReq.payload.family, "arx");
    assert.equal(orderReq.payload.criterion, "bic");

    const resultsEl = root.querySelector("#id-order-selection-results");
    assert.ok(resultsEl);
    assert.equal(app.shell.getPresentedLastError(), null);
    assert.match(resultsEl.innerHTML, /ARX\(na=2, nb=2, nk=1\)/);
    assert.match(resultsEl.innerHTML, /Recomendado/);

    // Change na/nb first, then click #btn-id-apply-best-order
    const naEl = root.querySelector("#id-arx-na");
    const nbEl = root.querySelector("#id-arx-nb");
    assert.ok(naEl && nbEl);
    naEl.value = "5";
    nbEl.value = "5";

    const applyBestBtn = root.querySelector("#btn-id-apply-best-order");
    assert.ok(applyBestBtn, "#btn-id-apply-best-order must exist");
    applyBestBtn.click();
    await flushMicrotasks();
    assert.equal(naEl.value, "2");
    assert.equal(nbEl.value, "2");

    // 2. Subspace fit with Hankel singular values -> #id-subspace-svd-card + #btn-id-apply-svd-order
    adapter.customHandlers.set("identification.fit_subspace", (req) => ({
      api_version: RPC_API_VERSION,
      request_id: req.request_id,
      project_id: req.project_id,
      project_revision: req.project_revision,
      status: "success",
      result: {
        identified_model: {
          schema_version: "1.0.0",
          kind: "IdentifiedModel",
          id: "id-sub-svd",
          revision: 1,
          dt: 0.05,
          algorithm: "moesp",
          structure: "subspace",
          model: {
            schema_version: "1.0.0",
            kind: "StateSpace",
            id: "ss-sub-svd",
            revision: 1,
            dt: 0.05,
            matrices: {
              A: { shape: [3, 3], dtype: "float64", order: "C", data: [0.5, 0, 0, 0, 0.4, 0, 0, 0, 0.3] },
              B: { shape: [3, 1], dtype: "float64", order: "C", data: [1, 0, 0] },
              C: { shape: [1, 3], dtype: "float64", order: "C", data: [1, 0, 0] },
              D: { shape: [1, 1], dtype: "float64", order: "C", data: [0] },
            },
            state_names: ["x1", "x2", "x3"],
            input_names: ["u1"],
            output_names: ["y1"],
            units: { time: "s", states: ["x1", "x2", "x3"], inputs: ["u1"], outputs: ["y1"] },
            provenance: { algorithm: "identification.moesp", library: "control_lab" },
          },
          provenance: { algorithm: "identification.moesp", library: "control_lab" },
        },
        parameters: { order: 2, horizon: 8, method: "moesp" },
        hankel_singular_values: {
          shape: [6],
          dtype: "float64",
          order: "C",
          data: [15.2, 6.4, 2.8, 0.02, 0.012, 0.008],
        },
      },
      assumptions: { method: "moesp" },
      diagnostics: {
        hankel_singular_values: [15.2, 6.4, 2.8, 0.02, 0.012, 0.008],
        spectral_radius: 0.5,
        is_stable: true,
      },
      provenance: { algorithm: "identification.moesp", lib_versions: { control_lab: "1.0.0" } },
      warnings: [],
      error: null,
    }));

    const svdProbeBtn = root.querySelector("#btn-id-svd-probe");
    assert.ok(svdProbeBtn, "#btn-id-svd-probe must exist");
    svdProbeBtn.click();
    await flushMicrotasks(25);

    const svdCard = root.querySelector("#id-subspace-svd-card");
    assert.ok(svdCard, "#id-subspace-svd-card must exist");
    assert.equal(app.shell.getPresentedLastError(), null);
    assert.equal(svdCard.hasAttribute("hidden"), false, "SVD card must be visible after subspace fit");
    assert.match(svdCard.innerHTML, /SVD de Hankel/);
    assert.match(svdCard.innerHTML, /n = 3/);
    assert.match(svdCard.innerHTML, /<svg/);

    const subOrderEl = root.querySelector("#id-sub-order");
    assert.ok(subOrderEl);
    subOrderEl.value = "1";
    const applySvdBtn = root.querySelector("#btn-id-apply-svd-order");
    assert.ok(applySvdBtn, "#btn-id-apply-svd-order must exist");
    applySvdBtn.click();
    await flushMicrotasks();
    assert.equal(subOrderEl.value, "3", "#btn-id-apply-svd-order must set #id-sub-order to 3");
  } finally {
    app.destroy();
  }
});

test("Tab 1 Phase 15: preprocess, split, PE check, PRBS generator, and CSV export", async () => {
  const adapter = new Phase15TestAdapter({ latencyMs: 0 });
  const { root, app } = createMountedApp(adapter);
  try {
    await adapter.init();
    app.shell.switchTab("identification");
    await flushMicrotasks();

    // Load benchmark dataset first
    root.querySelector("#btn-id-load-prbs")?.click();
    await flushMicrotasks(20);

    // 1. Preprocess dataset
    const detrendEl = root.querySelector("#id-preprocess-detrend");
    const normEl = root.querySelector("#id-preprocess-normalize");
    assert.ok(detrendEl && normEl);
    detrendEl.value = "linear";
    normEl.checked = true;
    root.querySelector("#btn-id-preprocess-dataset")?.click();
    await flushMicrotasks(20);

    const preReq = adapter.recordedRequests.find((r) => r.operation === "identification.preprocess_dataset");
    assert.ok(preReq, "identification.preprocess_dataset RPC must be called");
    assert.equal(preReq.payload.detrend_mode, "linear");
    assert.equal(preReq.payload.normalize, true);
    assert.match(root.querySelector("#id-preprocess-result")?.innerHTML ?? "", /Pré-processado/);

    // 2. Split train/validation
    const fracEl = root.querySelector("#id-train-fraction");
    assert.ok(fracEl);
    fracEl.value = "0.75";
    root.querySelector("#btn-id-split-dataset")?.click();
    await flushMicrotasks(20);

    const splitReq = adapter.recordedRequests.find((r) => r.operation === "identification.split_train_validation");
    assert.ok(splitReq, "identification.split_train_validation RPC must be called");
    assert.equal(splitReq.payload.train_ratio, 0.75);
    const splitResHtml = root.querySelector("#id-split-dataset-result")?.innerHTML ?? "";
    assert.match(splitResHtml, /n_train/);
    assert.match(splitResHtml, /n_val/);

    // 3. Check PE
    const peOrderEl = root.querySelector("#id-pe-order");
    assert.ok(peOrderEl);
    peOrderEl.value = "6";
    root.querySelector("#btn-id-check-pe")?.click();
    await flushMicrotasks(20);

    const peReq = adapter.recordedRequests.find((r) => r.operation === "identification.check_persistence_of_excitation");
    assert.ok(peReq, "identification.check_persistence_of_excitation RPC must be called");
    assert.equal(peReq.payload.order, 6);
    const peHtml = root.querySelector("#id-pe-precheck-result")?.innerHTML ?? "";
    assert.match(peHtml, /PE Satisfeita/);
    assert.match(peHtml, /Posto numérico/);

    // 4. Generate PRBS
    const prbsN = root.querySelector("#id-prbs-n-samples");
    const prbsDt = root.querySelector("#id-prbs-dt");
    const prbsAmp = root.querySelector("#id-prbs-amplitude");
    const prbsReg = root.querySelector("#id-prbs-register-length");
    const prbsSeed = root.querySelector("#id-prbs-seed");
    assert.ok(prbsN && prbsDt && prbsAmp && prbsReg && prbsSeed);
    prbsN.value = "96";
    prbsDt.value = "0.05";
    prbsAmp.value = "2";
    prbsReg.value = "8";
    prbsSeed.value = "7";
    root.querySelector("#btn-id-generate-prbs")?.click();
    await flushMicrotasks(20);

    const prbsReq = adapter.recordedRequests.find((r) => r.operation === "identification.generate_prbs");
    assert.ok(prbsReq, "identification.generate_prbs RPC must be called");
    assert.equal(prbsReq.payload.n_samples, 96);
    assert.equal(prbsReq.payload.dt, 0.05);
    assert.equal(prbsReq.payload.amplitude, 2);
    assert.equal(prbsReq.payload.register_length, 8);
    assert.equal(prbsReq.payload.seed, 7);
    assert.match(root.querySelector("#id-prbs-result")?.innerHTML ?? "", /PRBS Gerado/);

    // 5. Export CSV
    root.querySelector("#btn-id-export-csv")?.click();
    await flushMicrotasks(20);

    const csvReq = adapter.recordedRequests.find((r) => r.operation === "io.dataset_to_csv");
    assert.ok(csvReq, "io.dataset_to_csv RPC must be called");
    assert.match(root.querySelector("#id-export-csv-result")?.innerHTML ?? "", /CSV Exportado/);
  } finally {
    app.destroy();
  }
});

test("Tab 2 Phase 15: analytical PID / Lead / Lag / Lead-Lag synthesis, before/after margins & Workspace registration", async () => {
  const adapter = new Phase15TestAdapter({ latencyMs: 0 });
  adapter.customHandlers.set("frequency.design_lead", (req) => ({
    api_version: RPC_API_VERSION,
    request_id: req.request_id,
    project_id: req.project_id,
    project_revision: req.project_revision,
    status: "success",
    result: {
      controller: {
        schema_version: "1.0.0",
        kind: "TransferFunction",
        id: "ctrl-lead-1",
        revision: 1,
        dt: null,
        variable: "s",
        poly_order: "descending",
        num: [[[3.2, 6.4]]],
        den: [[[1.0, 12.0]]],
      },
      parameters: { Kc: 3.2, T: 0.5, alpha: 0.167, zero: -2.0, pole: -12.0 },
      margins_before: {
        critical_gain_margin_db: 18.0,
        critical_phase_margin_deg: 28.5,
        critical_omega_gc: 1.4,
        critical_omega_pc: 5.0,
        closed_loop_stable: true,
      },
      margins_after: {
        critical_gain_margin_db: 14.2,
        critical_phase_margin_deg: 56.3,
        critical_omega_gc: 3.1,
        critical_omega_pc: 9.8,
        closed_loop_stable: true,
      },
    },
    assumptions: { compensator_type: "lead" },
    diagnostics: {},
    provenance: { algorithm: "frequency.siso.design_lead", lib_versions: { control_lab: "1.0.0" } },
    warnings: [],
    error: null,
  }));

  const { root, app } = createMountedApp(adapter);
  try {
    await adapter.init();
    app.shell.switchTab("siso_frequency");
    await flushMicrotasks();

    // Register a SISO plant for frequencyPlant
    await app.shell.getTypedWorkspace().registerTypedObject(
      {
        schema_version: "1.0.0",
        kind: "TransferFunction",
        id: "siso-plant-p15",
        revision: 1,
        dt: null,
        variable: "s",
        poly_order: "descending",
        num: [[{ dtype: "float64", order: "C", shape: [1], data: [10] }]],
        den: [[{ dtype: "float64", order: "C", shape: [3], data: [1, 2, 0] }]],
        input_names: ["u"],
        output_names: ["y"],
        units: { time: "s", inputs: ["u"], outputs: ["y"] },
        provenance: { algorithm: "test.plant", library: "control_lab" },
      },
      { selectRole: "frequencyPlant" },
    );
    await flushMicrotasks();

    const typeSel = root.querySelector("#siso-design-type");
    const pmEl = root.querySelector("#siso-design-pm-deg");
    const wcEl = root.querySelector("#siso-design-wc");
    const dcBoostEl = root.querySelector("#siso-design-dc-boost");
    const designBtn = root.querySelector("#btn-siso-analytical-design");
    assert.ok(typeSel && pmEl && wcEl && dcBoostEl && designBtn);

    // 1. PID
    typeSel.value = "pid";
    typeSel.dispatchEvent("change");
    pmEl.value = "60";
    designBtn.click();
    await flushMicrotasks(20);
    assert.ok(adapter.recordedRequests.some((r) => r.operation === "frequency.design_pid"));

    // 2. Lag
    typeSel.value = "lag";
    typeSel.dispatchEvent("change");
    dcBoostEl.value = "8";
    designBtn.click();
    await flushMicrotasks(20);
    const lagReq = adapter.recordedRequests.find((r) => r.operation === "frequency.design_lag");
    assert.ok(lagReq);
    assert.equal(lagReq.payload.dc_gain_boost, 8);

    // 3. Lead-Lag
    typeSel.value = "lead_lag";
    typeSel.dispatchEvent("change");
    dcBoostEl.value = "4";
    wcEl.value = "3.5";
    designBtn.click();
    await flushMicrotasks(20);
    const llReq = adapter.recordedRequests.find((r) => r.operation === "frequency.design_lead_lag");
    assert.ok(llReq);
    assert.equal(llReq.payload.dc_gain_boost, 4);
    assert.equal(llReq.payload.target_omega_gc, 3.5);

    // 4. Lead (with rich before/after margins) + Register into Workspace
    typeSel.value = "lead";
    typeSel.dispatchEvent("change");
    pmEl.value = "55";
    designBtn.click();
    await flushMicrotasks(20);

    const resEl = root.querySelector("#siso-analytical-design-result");
    assert.ok(resEl);
    assert.match(resEl.innerHTML, /28,5/);
    assert.match(resEl.innerHTML, /56,3/);
    assert.match(resEl.innerHTML, /Antes \(Planta\)/);
    assert.match(resEl.innerHTML, /Depois \(Com Compensador\)/);

    const regBtn = root.querySelector("#btn-siso-register-designed-controller");
    assert.ok(regBtn, "#btn-siso-register-designed-controller must exist");
    regBtn.click();
    await flushMicrotasks(20);

    const registered = app.shell.getTypedWorkspace().listRegisteredObjects().find((o) => o.id === "ctrl-lead-1");
    assert.ok(registered, "Synthesized controller must be registered in TypedObjectWorkspace");
    assert.equal(app.shell.getSisoWorkspace().isDynamicCompensator(), true);
  } finally {
    app.destroy();
  }
});

test("XSS escaping on Phase 15 Tab 1 and Tab 2 rendered dynamic values", async () => {
  const xssPayload = `<img src=x onerror="alert('xss')">`;
  const adapter = new Phase15TestAdapter({ latencyMs: 0 });
  adapter.customHandlers.set("io.dataset_to_csv", (req) => ({
    api_version: RPC_API_VERSION,
    request_id: req.request_id,
    project_id: req.project_id,
    project_revision: req.project_revision,
    status: "success",
    result: {
      csv_text: "t,u,y\n0,1,0\n",
      filename: `${xssPayload}.csv`,
      media_type: "text/csv",
      n_samples: 1,
      columns: ["t", "u", "y"],
      delimiter: ",",
      include_metadata_comments: false,
    },
    assumptions: {},
    diagnostics: {},
    provenance: { algorithm: "test", lib_versions: { control_lab: "1.0.0" } },
    warnings: [],
    error: null,
  }));
  adapter.customHandlers.set("frequency.design_pid", (req) => ({
    api_version: RPC_API_VERSION,
    request_id: req.request_id,
    project_id: req.project_id,
    project_revision: req.project_revision,
    status: "success",
    result: {
      controller: {
        schema_version: "1.0.0",
        kind: "TransferFunction",
        id: xssPayload,
        revision: 1,
        num: [1, 2],
        den: [1, 5],
        dt: null,
      },
      parameters: { label: xssPayload },
      achieved_phase_margin_deg: 55,
    },
    assumptions: {},
    diagnostics: {},
    provenance: { algorithm: "test", lib_versions: { control_lab: "1.0.0" } },
    warnings: [],
    error: null,
  }));

  const { root, app } = createMountedApp(adapter);
  try {
    await adapter.init();
    app.shell.switchTab("identification");
    await flushMicrotasks();

    root.querySelector("#btn-id-load-prbs")?.click();
    await flushMicrotasks(20);
    root.querySelector("#btn-id-export-csv")?.click();
    await flushMicrotasks(20);

    const csvHtml = root.querySelector("#id-export-csv-result")?.innerHTML ?? "";
    assert.ok(!csvHtml.includes("<img"), "CSV result must escape HTML tags");
    assert.ok(csvHtml.includes("&lt;img"), "CSV result must contain escaped entity");

    app.shell.switchTab("siso_frequency");
    await app.shell.getTypedWorkspace().registerTypedObject(
      {
        schema_version: "1.0.0",
        kind: "TransferFunction",
        id: "siso-xss-plant",
        revision: 1,
        dt: null,
        variable: "s",
        poly_order: "descending",
        num: [[{ dtype: "float64", order: "C", shape: [1], data: [1] }]],
        den: [[{ dtype: "float64", order: "C", shape: [2], data: [1, 1] }]],
        input_names: ["u"],
        output_names: ["y"],
        units: { time: "s", inputs: ["u"], outputs: ["y"] },
        provenance: { algorithm: "test.plant", library: "control_lab" },
      },
      { selectRole: "frequencyPlant" },
    );
    await flushMicrotasks();

    root.querySelector("#btn-siso-analytical-design")?.click();
    await flushMicrotasks(20);

    const sisoHtml = root.querySelector("#siso-analytical-design-result")?.innerHTML ?? "";
    assert.ok(!sisoHtml.includes("<img"), "SISO analytical result must escape HTML tags");
    assert.ok(sisoHtml.includes("&lt;img"), "SISO analytical result must contain escaped entity");
  } finally {
    app.destroy();
  }
});
