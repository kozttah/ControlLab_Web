/** Independent Workspace acceptance checks for WP-PH15-05I. */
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
  public customHandlers = new Map<string, (req: RpcRequest) => RpcResponse | Promise<RpcResponse> | null>();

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

const operation = "core.compose_pdc_observer";
const tensor = (shape: number[], data: number[]) => ({ shape, data, dtype: "float64", order: "C" });
const mat = (v: number) => tensor([1, 1], [v]);
const pdc = {
  schema_version: "1.0.0", kind: "PDCController", id: "demo-pdc", revision: 3,
  dt: null, feedback_sign: "negative", K_i: [mat(6)],
  provenance: { source: "acceptance_fixture" },
  membership_ref: { model_id: "demo", model_revision: 7, membership_version: "1.0.0" },
  measurement_requirements: { required_premise_variables: ["w"], requires_full_state: true,
    allowed_ts_kinds: ["ts_partially_observed", "ts_measured"] },
};
const observer = {
  schema_version: "1.0.0", kind: "DynamicController", id: "demo-observer", revision: 4,
  dt: null, feedback_sign: "negative", interconnection_scheme: "observer_based",
  Ac: mat(-22), Bc: tensor([1, 2], [5, 3]), Cc: mat(1), Dc: tensor([1, 2], [0, 0]),
  initial_state: tensor([1], [0]),
  ports: {
    inputs: [{ name: "y", role: "y", size: 1 }, { name: "u", role: "u_ff", size: 1 }],
    outputs: [{ name: "x_hat", role: "aux", size: 1 }],
  },
  provenance: {
    ts_observer: {
      observer_kind: "TSUnmeasuredObserver", plant_ref: { id: "demo", revision: 7 },
      L_i: [[[5]]], measured_A_vertices: [[[-2]]], measured_C_vertices: [[[4]]],
      measured_premises: [], unmeasured_premises: ["w"],
    },
  },
};
const composed = {
  schema_version: "1.0.0", kind: "DynamicController", id: "demo-composed", revision: 0,
  dt: null, feedback_sign: "negative", interconnection_scheme: "observer_based",
  Ac: mat(-40), Bc: mat(5), Cc: mat(6), Dc: mat(0), initial_state: tensor([1], [0]),
  ports: {
    inputs: [{ name: "y", role: "y", size: 1 }],
    outputs: [{ name: "u", role: "u", size: 1 }],
  },
  provenance: {
    ts_observer_pdc_composite: { nominal_only: true, closed_loop_verified: false },
  },
};
const warning = "Princípio da separação: estabilidade da realização TS não certificada. <img src=x onerror=alert(1)>";

function reply(req: RpcRequest, result: Record<string, unknown> | null): RpcResponse {
  return {
    api_version: RPC_API_VERSION, request_id: req.request_id,
    project_id: req.project_id, project_revision: req.project_revision,
    status: "warning", result, assumptions: {}, diagnostics: {},
    provenance: { algorithm: operation, lib_versions: {} }, warnings: [], error: null,
  };
}

function openComposition(root: FakeElement) {
  root.querySelector("#btn-workspace-interconnect")!.click();
  const s = root.querySelector("#interconnect-scheme")!;
  s.value = "pdc_observer";
  s.dispatchEvent("change");
  return {
    pdcField: root.querySelector("#interconnect-model-a")!,
    obsField: root.querySelector("#interconnect-model-b")!,
    result: root.querySelector("#interconnect-result")!,
    run: root.querySelector("#btn-interconnect-run")!,
    warning: root.querySelector("#interconnect-ts-warning")!,
  };
}

test("05I: pure registered sources, exact RPC references, and explicit nominal result persist in Workspace", async () => {
  const client = new SpyMockAdapter({ latencyMs: 0 });
  client.customHandlers.set(operation, req => reply(req, { controller: composed, separation_warning: warning }));
  const { app, root } = createHarness(client);
  try {
    await flushAsync();
    const typed = app.shell.getTypedWorkspace();
    const regPdc = await typed.registerTypedObject(pdc, { source: "manual" });
    const regObs = await typed.registerTypedObject(observer, { source: "manual" });
    await typed.registerTypedObject({ ...composed, id: "existing-composite" }, { source: "manual" });
    const gui = openComposition(root);
    assert.equal(gui.warning.hasAttribute("hidden"), false);
    assert.match(gui.warning.textContent, /separação/i);
    assert.match(gui.pdcField.textContent, /demo-pdc/);
    assert.match(gui.obsField.textContent, /demo-observer/);
    assert.doesNotMatch(gui.obsField.textContent, /existing-composite/);
    gui.pdcField.value = regPdc.key;
    gui.obsField.value = regObs.key;
    gui.run.click();
    await flushAsync(70);

    const calls = client.requests.filter(r => r.operation === operation);
    assert.equal(calls.length, 1);
    assert.deepEqual(calls[0].payload, {
      pdc_ref: { id: regPdc.id, revision: regPdc.revision },
      observer_ref: { id: regObs.id, revision: regObs.revision },
    });
    const reg = typed.listRegisteredObjects(["DynamicController"]).find(x => x.id === composed.id);
    assert.ok(reg, "Engine-produced controller is registered");
    assert.equal(reg.value.kind, "DynamicController");
    assert.deepEqual(reg.value.Ac, mat(-40));
    assert.equal((await client.getObject(calls[0].project_id, reg.id, reg.revision))?.kind, "DynamicController");
    assert.match(gui.result.innerHTML, /Controlador nominal registrado/);
    assert.ok(gui.result.innerHTML.includes("&lt;img src=x onerror=alert(1)&gt;"));
    assert.doesNotMatch(gui.result.innerHTML, /<img/);
    assert.match(root.querySelector("#workspace-dock-aside")!.textContent, /PDC \+ Observador TS/);
  } finally {
    app.destroy();
  }
});

test("05I: incompatible revision, period and dimensions never dispatch or register", async () => {
  const client = new SpyMockAdapter({ latencyMs: 0 });
  const { app, root } = createHarness(client);
  try {
    await flushAsync();
    const typed = app.shell.getTypedWorkspace();
    const reg = await typed.registerTypedObject(pdc, { source: "manual" });
    const bad = [
      {
        expected: /mesma revisão/i,
        dto: { ...observer, id: "wrong-ref", provenance: {
          ts_observer: { ...observer.provenance.ts_observer, plant_ref: { id: "demo", revision: 6 } },
        } },
      },
      { expected: /período/i, dto: { ...observer, id: "wrong-dt", dt: 0.1 } },
      {
        expected: /dimensões/i,
        dto: { ...observer, id: "wrong-size", Ac: tensor([2, 2], [-1, 0, 0, -1]),
          Bc: tensor([2, 2], [5, 3, 0, 0]), Cc: tensor([2, 2], [1, 0, 0, 1]),
          Dc: tensor([2, 2], [0, 0, 0, 0]), initial_state: tensor([2], [0, 0]),
          ports: { ...observer.ports, outputs: [{ name: "x_hat", role: "aux", size: 2 }] } },
      },
    ];
    const candidates = await Promise.all(bad.map(async row => ({
      ...row, key: (await typed.registerTypedObject(row.dto, { source: "manual" })).key,
    })));
    const gui = openComposition(root);
    gui.pdcField.value = reg.key;
    for (const row of candidates) {
      gui.obsField.value = row.key;
      gui.run.click();
      await flushAsync();
      assert.match(gui.result.textContent, row.expected);
    }
    assert.equal(client.requests.filter(r => r.operation === operation).length, 0);
    assert.equal(typed.listRegisteredObjects(["DynamicController"]).find(x => x.id === composed.id), undefined);
  } finally {
    app.destroy();
  }
});

test("05I: an incomplete engine result cannot fabricate a controller or successful registration", async () => {
  const client = new SpyMockAdapter({ latencyMs: 0 });
  client.customHandlers.set(operation, req => reply(req, { controller: composed }));
  const { app, root } = createHarness(client);
  try {
    await flushAsync();
    const typed = app.shell.getTypedWorkspace();
    const a = await typed.registerTypedObject(pdc, { source: "manual" });
    const b = await typed.registerTypedObject(observer, { source: "manual" });
    const gui = openComposition(root);
    gui.pdcField.value = a.key;
    gui.obsField.value = b.key;
    gui.run.click();
    await flushAsync(70);

    assert.equal(client.requests.filter(r => r.operation === operation).length, 1);
    assert.match(gui.result.textContent, /INTERNAL_ERROR/);
    assert.doesNotMatch(gui.result.innerHTML, /Controlador nominal registrado/);
    assert.equal(typed.listRegisteredObjects(["DynamicController"]).find(x => x.id === composed.id), undefined);
  } finally {
    app.destroy();
  }
});

test("05I: a stale RPC cannot register after closing and reopening identical fields (ABA)", async () => {
  const client = new SpyMockAdapter({ latencyMs: 0 });
  let finish: (() => void) | undefined;
  const { app, root } = createHarness(client);
  try {
    await flushAsync();
    const typed = app.shell.getTypedWorkspace();
    const a = await typed.registerTypedObject(pdc, { source: "manual" });
    const b = await typed.registerTypedObject(observer, { source: "manual" });
    const gui = openComposition(root);
    gui.pdcField.value = a.key;
    gui.obsField.value = b.key;
    client.customHandlers.set(operation, req => new Promise(resolve => {
      finish = () => resolve(reply(req, { controller: composed, separation_warning: warning }));
    }));
    gui.run.click();
    assert.ok(finish, "RPC has started before UI context is closed");
    assert.equal(gui.run.disabled, true);
    root.querySelector("#workspace-interconnect-modal-close")!.click();
    root.querySelector("#btn-workspace-interconnect")!.click();
    assert.equal(root.querySelector("#workspace-interconnect-modal")!.hasAttribute("hidden"), false);
    assert.equal(root.querySelector("#interconnect-scheme")!.value, "pdc_observer");
    assert.equal(gui.pdcField.value, a.key);
    assert.equal(gui.obsField.value, b.key);
    assert.equal(root.querySelector("#interconnect-output-id")!.value, "");
    finish();
    await flushAsync();

    assert.equal(client.requests.filter(r => r.operation === operation).length, 1);
    assert.equal(typed.listRegisteredObjects(["DynamicController"]).find(x => x.id === composed.id), undefined);
    assert.doesNotMatch(gui.result.innerHTML, /nominal registrado/);
    assert.equal(gui.run.disabled, false);
  } finally {
    app.destroy();
  }
});
