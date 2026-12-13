import type { MimoRobustProgressStage } from "../../bridge/mimo_robustness.ts";
import { formatNumericDisplay } from "../../app/accessibility.ts";
import { parseDecimalInput } from "../../app/decimal_input.ts";
import { isPlainObject, type RpcResponse } from "../../bridge/protocol.ts";

export const ROBUST_TOPOLOGIES = {
  additive: ["Aditiva", "G = G₀ + WΔ", "Δ recebe o comando u. Wd é somado depois da planta nominal.", 185, 455],
  input_multiplicative: ["Multiplicativa na entrada", "G = G₀(I + WΔ)", "Δ recebe o comando u. Wd é somado antes da planta nominal.", 185, 219],
  output_multiplicative: ["Multiplicativa na saída", "G = (I + WΔ)G₀", "Δ recebe a saída nominal y₀. Wd é somado depois da planta nominal.", 399, 455],
} as const;

function diagram(key: keyof typeof ROBUST_TOPOLOGIES): string {
  const [, family, description, tap, sum] = ROBUST_TOPOLOGIES[key];
  const input = sum === 219;
  return `<figure data-robust-diagram="${key}"${key === "additive" ? "" : " hidden"}>
    <div class="mimo-robust-diagram"><svg viewBox="0 0 560 208" width="560" height="208" role="img" aria-label="${description}">
      <defs><marker id="rob-arrow-${key}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0 L10 5 L0 10Z" fill="currentColor"/></marker></defs>
      <g fill="none" stroke="currentColor" stroke-width="1.8" marker-end="url(#rob-arrow-${key})">
        <path d="M25 111 H48"/><path d="M72 111 H95"/><path d="M163 111 H${input ? 207 : 265}"/>
        ${input ? '<path d="M231 111 H265"/><path d="M359 111 H521"/>' : '<path d="M359 111 H443"/><path d="M467 111 H521"/>'}
        <path d="${tap === 399 ? 'M399 111 V73 H225 V38 H268' : 'M185 111 V38 H268'}"/><path d="M321 38 H350"/>
        <path d="${input ? 'M405 38 H466 V75 H219 V99' : 'M405 38 H455 V99'}"/><path d="M505 111 V181 H60 V123"/>
      </g>
      <g fill="none" stroke="currentColor" stroke-width="1.5">
        <circle cx="60" cy="111" r="12"/><circle cx="${sum}" cy="111" r="12"/>
        <rect x="95" y="92" width="68" height="38" rx="5"/><rect x="265" y="92" width="94" height="38" rx="5"/>
        <rect x="268" y="20" width="53" height="36" rx="5"/><rect x="350" y="20" width="55" height="36" rx="5"/>
      </g>
      <g fill="currentColor" font-family="system-ui, sans-serif" font-size="15" text-anchor="middle">
        <text x="15" y="116">w</text><text x="60" y="116">+</text><text x="75" y="143">−</text>
        <text x="129" y="117">K</text><text x="311" y="117">G₀</text><text x="${sum}" y="117">+</text>
        <text x="294" y="44" data-robust-delta>Δ</text><text x="377" y="44">W</text><text x="335" y="30">d</text>
        <text x="${tap === 399 ? 330 : 224}" y="${tap === 399 ? 67 : 29}">${tap === 185 ? "q = u" : "q = y₀"}</text>
        <text x="185" y="103">u</text>${input ? "" : '<text x="397" y="103">y₀</text>'}<text x="539" y="116">y</text>
        <text x="278" y="159">e = w − y; z = [Wₑ e; Wᵤ u]</text>
      </g>
    </svg></div>
    <figcaption><strong>${family}</strong>. ${description} Na síntese, w é a referência.</figcaption>
  </figure>`;
}

export function renderMimoRobustnessHtml(): string {
  return `<section id="mimo-robust-card" class="subcard mimo-robust-card" aria-labelledby="mimo-robust-title">
    <h4 id="mimo-robust-title">Robustez a incerteza de modelo</h4>
    <p>Δ é dinâmica complexa, estável, normalizada por ‖Δ‖∞ ≤ 1. O peso W dá o tamanho da incerteza. Use planta LTI contínua em espaço de estados; o teste não converte funções de transferência automaticamente. Os sinais w e z são de desempenho.</p>
    <div class="mimo-hinf-weights-grid">
      <label>Topologia<select id="mimo-robust-topology" class="touch-control">
        ${Object.entries(ROBUST_TOPOLOGIES).map(([key, t]) => `<option value="${key}">${t[0]}</option>`).join("")}
      </select></label>
      <label>Estrutura de Δ<select id="mimo-robust-structure" class="touch-control">
        <option value="full">Bloco cheio (permite acoplamento)</option>
        <option value="diagonal">Blocos escalares independentes (diagonal)</option>
      </select></label>
      <label>Peso W<select id="mimo-robust-weight-mode" class="touch-control">
        <option value="static">Constante</option><option value="dynamic">Dinâmico de primeira ordem</option>
      </select></label>
      <label>Ganho DC / constante<input id="mimo-robust-dc" class="touch-control" inputmode="decimal" data-decimal value="0,30"></label>
      <label data-robust-dynamic hidden>Ganho em alta frequência<input id="mimo-robust-hf" class="touch-control" inputmode="decimal" data-decimal value="0,50"></label>
      <label data-robust-dynamic hidden>Canto (rad/s)<input id="mimo-robust-corner" class="touch-control" inputmode="decimal" data-decimal value="1,0"></label>
    </div>
    ${Object.keys(ROBUST_TOPOLOGIES).map(key => diagram(key as keyof typeof ROBUST_TOPOLOGIES)).join("")}
    <p id="mimo-robust-structure-note"></p>
    <div class="panel-actions">
      <button type="button" id="mimo-robust-analyze" class="touch-control">Analisar controlador selecionado no topo</button>
      <button type="button" id="mimo-robust-identity" class="touch-control">Analisar exemplo K = I</button>
    </div>
    <details>
      <summary>Sintetizar com incerteza e meta de desempenho</summary>
      <p>A síntese inclui Δ no projeto. Para blocos diagonais, D–K constante é um método de busca experimental, sem garantia de ótimo. O registro só é habilitado se a verificação em toda a faixa passar.</p>
      <div class="mimo-hinf-weights-grid">
        <label>Peso de erro Wₑ<input id="mimo-robust-error" class="touch-control" inputmode="decimal" data-decimal value="1,0"></label>
        <label>Peso de esforço Wᵤ<input id="mimo-robust-effort" class="touch-control" inputmode="decimal" data-decimal value="0,10"></label>
        <label>γ alvo para w → z<input id="mimo-robust-gamma" class="touch-control" inputmode="decimal" data-decimal value="1,2"></label>
      </div>
      <button type="button" id="mimo-robust-synthesize" class="touch-control btn-primary">Sintetizar com incerteza</button>
      <button type="button" id="mimo-robust-register" class="touch-control" disabled>Registrar controlador</button>
    </details>
    <button type="button" id="mimo-robust-restore" class="touch-control">Usar configuração salva no controlador selecionado</button>
    <button type="button" id="mimo-robust-cancel" class="touch-control" hidden>Cancelar cálculo</button>
    <div id="mimo-robust-result" class="diagnostics-panel" aria-live="polite">Nenhum certificado calculado.</div>
  </section>`;
}

type Mode = "analyze" | "identity" | "synthesize";

export class MimoRobustnessPanel {
  private generation = 0;
  private candidate: Record<string, unknown> | null = null;
  private context = "";
  private readonly root: HTMLElement;
  private readonly run: (mode: Mode, params: Record<string, unknown>, progress: (stage: MimoRobustProgressStage) => void) => Promise<RpcResponse>;
  private readonly register: (controller: Record<string, unknown>) => Promise<void>;
  private readonly cancel: () => void;

  constructor(
    root: HTMLElement,
    run: (mode: Mode, params: Record<string, unknown>, progress: (stage: MimoRobustProgressStage) => void) => Promise<RpcResponse>,
    register: (controller: Record<string, unknown>) => Promise<void>,
    cancel: () => void,
    source: () => unknown,
  ) {
    this.root = root;
    this.run = run;
    this.register = register;
    this.cancel = cancel;
    root.querySelectorAll("#mimo-robust-card input,#mimo-robust-card select")
      .forEach(el => {
        el.addEventListener("change", () => this.invalidate());
        if (el.tagName === "INPUT") el.addEventListener("input", () => this.invalidate());
      });
    for (const mode of ["analyze", "identity", "synthesize"] as const)
      this.button(mode)?.addEventListener("click", () => { void this.calculate(mode); });
    this.button("cancel")?.addEventListener("click", () => this.invalidate("Cálculo cancelado."));
    this.button("restore")?.addEventListener("click", () => this.restore(source()));
    this.button("register")?.addEventListener("click", async () => {
      if (!this.candidate) return;
      const btn = this.button("register");
      if (btn) btn.disabled = true;
      try {
        await this.register(this.candidate);
        this.invalidate("Controlador registrado. Selecione-o no topo para analisar novamente.");
      } catch (err: unknown) {
        this.write(err instanceof Error ? err.message : "Falha ao registrar o controlador.");
        if (btn && this.candidate) btn.disabled = false;
      }
    });
    this.updateDiagram();
  }

  public updateContext(next: string): void {
    if (this.context === next) return;
    this.context = next;
    this.invalidate();
  }

  private restore(raw: unknown): void {
    const p = isPlainObject(raw) ? raw.provenance : null;
    const cfg = isPlainObject(p) ? p.parameters : null;
    if (!isPlainObject(p) || p.algorithm !== "mimo.synthesize_uncertainty" ||
        !isPlainObject(cfg) || cfg.profile_version !== 1 || typeof cfg.topology !== "string" || !Object.hasOwn(ROBUST_TOPOLOGIES, cfg.topology) ||
        (cfg.structure !== "full" && cfg.structure !== "diagonal")) {
      this.write("O controlador selecionado não contém uma configuração de robustez reconhecida.");
      return;
    }
    const f = isPlainObject(cfg.weight_filter) ? cfg.weight_filter : null;
    const values: Record<string, unknown> = {
      topology: cfg.topology, structure: cfg.structure, "weight-mode": f ? "dynamic" : "static",
      dc: f ? f.dc_gain : cfg.weight_gain, hf: f?.hf_gain, corner: f?.corner,
      error: cfg.error_weight ?? 1, effort: cfg.effort_weight ?? .1, gamma: cfg.gamma_target ?? 1.2,
    };
    if (typeof values.dc !== "number" || values.dc <= 0 ||
        Object.values(values).some(value => typeof value === "number" && (!Number.isFinite(value) || value <= 0))) {
      this.write("A configuração salva contém parâmetros inválidos.");
      return;
    }
    for (const [key, value] of Object.entries(values)) {
      const field = this.root.querySelector<HTMLInputElement | HTMLSelectElement>(`#mimo-robust-${key}`);
      if (field && (typeof value === "string" || typeof value === "number"))
        field.value = typeof value === "number" ? String(value).replace(".", ",") : value;
    }
    this.invalidate("Configuração restaurada. Recalcule para obter um certificado para a planta ativa.");
  }

  private field(name: string): string {
    return this.root.querySelector<HTMLInputElement | HTMLSelectElement>(`#mimo-robust-${name}`)?.value ?? "";
  }

  private button(name: string): HTMLButtonElement | null {
    return this.root.querySelector<HTMLButtonElement>(`#mimo-robust-${name}`);
  }

  private write(text: string): void {
    const out = this.root.querySelector<HTMLElement>("#mimo-robust-result");
    if (out) out.textContent = text;
  }

  private updateDiagram(): void {
    for (const fig of Array.from(this.root.querySelectorAll<HTMLElement>("[data-robust-diagram]")))
      fig.hidden = fig.getAttribute("data-robust-diagram") !== this.field("topology");
    const dynamic = this.field("weight-mode") === "dynamic";
    for (const field of Array.from(this.root.querySelectorAll<HTMLElement>("[data-robust-dynamic]"))) field.hidden = !dynamic;
    const isDiagonal = this.field("structure") === "diagonal";
    for (const label of Array.from(this.root.querySelectorAll("[data-robust-delta]"))) {
      label.textContent = isDiagonal ? "Δ diag" : "Δ";
    }
    const note = this.root.querySelector<HTMLElement>("#mimo-robust-structure-note");
    if (note) note.textContent = isDiagonal
      ? "Δ = diag(δ₁, δ₂, …). Sem mistura entre canais. A cota de μ usa escalonamento D constante; não é μ exato."
      : "Δ é um bloco cheio e pode misturar canais. O teste de estabilidade usa ganho pequeno.";
  }

  private setBusy(busy: boolean): void {
    for (const mode of ["analyze", "identity", "synthesize", "register"]) {
      const btn = this.button(mode);
      if (btn) btn.disabled = busy || (mode === "register" && !this.candidate);
    }
    const cancel = this.button("cancel");
    if (cancel) cancel.hidden = !busy;
  }

  private invalidate(message = "Nenhum certificado para a configuração atual."): void {
    this.generation++;
    this.candidate = null;
    this.cancel();
    this.updateDiagram();
    this.setBusy(false);
    this.write(message);
  }

  private number(name: string): number {
    const result = parseDecimalInput(this.field(name));
    if (!Number.isFinite(result) || result <= 0) throw new Error("Use valores positivos e finitos nos campos de peso e meta.");
    return result;
  }

  private async calculate(mode: Mode): Promise<void> {
    const generation = ++this.generation;
    this.candidate = null;
    this.setBusy(true);
    this.write("Calculando no motor Python…");
    try {
      const payload: Record<string, unknown> = { profile_version: 1, topology: this.field("topology"), structure: this.field("structure") };
      const gain = this.number("dc");
      if (this.field("weight-mode") === "dynamic") {
        payload.weight_filter = { dc_gain: gain, hf_gain: this.number("hf"), corner: this.number("corner") };
      } else payload.weight_gain = gain;
      if (mode === "synthesize") {
        payload.error_weight = this.number("error");
        payload.effort_weight = this.number("effort");
        payload.gamma_target = this.number("gamma");
      }
      const resp = await this.run(mode, payload, stage => {
        if (generation !== this.generation) return;
        const text = {
          validating: "Validando modelo e configuração…",
          computing: "Calculando e verificando as cotas…",
          completed: "Recebendo o resultado do motor…",
        }[stage];
        this.write(text);
      });
      if (generation !== this.generation) return;
      if (resp.status === "failure" || !isPlainObject(resp.result))
        throw new Error(resp.error?.message ?? "O cálculo não retornou resultado.");
      this.showResult(resp.result, mode === "synthesize");
    } catch (err: unknown) {
      if (generation === this.generation) this.write(err instanceof Error ? err.message : "Falha no cálculo.");
    } finally {
      if (generation === this.generation) this.setBusy(false);
    }
  }

  private showResult(result: Record<string, unknown>, synthesis: boolean): void {
    const out = this.root.querySelector<HTMLElement>("#mimo-robust-result");
    if (!out) return;
    const labels: Record<string, string> = {
      certified: synthesis ? "Meta de desempenho robusto certificada." : "Estabilidade robusta certificada.",
      not_certified: "Não certificado para a meta declarada.",
      inconclusive: "Teste numérico inconclusivo.",
      nominal_not_certified: "Estabilidade interna nominal não certificada.",
    };
    const status = String(result.status);
    out.textContent = labels[status] ?? "Resultado sem certificado.";
    const fmt = (value: unknown) => typeof value === "number" ? formatNumericDisplay(value, 6) : "não disponível";
    const stability = isPlainObject(result.stability) ? result.stability : result;
    const rows: [string, string][] = [];
    if (stability.upper_bound !== undefined)
      rows.push([result.structure === "diagonal" ? "Cota superior de μ em toda a faixa" : "Cota do ganho de retorno em toda a faixa",
        fmt(stability.upper_bound)], ["Raio: limite inferior do fator de W",
        stability.return_is_static_zero ? "sem limite no modelo" : fmt(stability.radius_lower_bound)]);
    if (synthesis) rows.push(
      ["Cota de γ nominal, w → z (Δ = 0)", fmt(result.nominal_performance_upper_bound)],
      ["Cota de desempenho robusto, w → z", fmt(result.robust_performance_bound)],
      ["Cota do teste conjunto (meta < 1)", fmt(result.joint_upper_bound)]);
    if (typeof result.reason === "string") rows.push(["Motivo", result.reason]);
    if (synthesis && Array.isArray(result.iteration_bounds) && result.structure === "diagonal")
      rows.push(["D–K com D constante, cotas por iteração", result.iteration_bounds.map(fmt).join(" · ") || "sem candidato"]);
    if (rows.length) {
      const list = out.ownerDocument.createElement("ul");
      for (const [label, value] of rows) {
        const row = out.ownerDocument.createElement("li");
        row.textContent = `${label}: ${value}`;
        list.appendChild(row);
      }
      out.appendChild(list);
    }
    this.candidate = status === "certified" && isPlainObject(result.controller) ? result.controller : null;
  }
}
