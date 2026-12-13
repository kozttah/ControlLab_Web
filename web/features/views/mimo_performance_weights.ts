import { parseDecimalInput } from "../../app/decimal_input.ts";

export type PerformanceWeight = number | {
  dc_gain: number;
  hf_gain: number;
  corner: number;
};
export type ChannelWeights = { channels: PerformanceWeight[] };

function row(label: string, channel: number, defaultValue: string): string {
  return `<fieldset data-mimo-weight-channel="${channel}" class="mimo-hinf-weights-grid" hidden>
    <legend>${label} · canal ${channel}</legend>
    <label>Tipo<select data-weight-field="mode" class="touch-control">
      <option value="constant">Ganho constante</option>
      <option value="filter">Filtro de primeira ordem</option>
      <option value="zero">Não penalizar</option>
    </select></label>
    <label data-weight-param="dc">Ganho constante / DC<input data-weight-field="dc" inputmode="decimal" data-decimal class="touch-control" value="${defaultValue}"></label>
    <label data-weight-param="hf" hidden>Ganho em alta frequência<input data-weight-field="hf" inputmode="decimal" data-decimal class="touch-control" value="${defaultValue}"></label>
    <label data-weight-param="corner" hidden>Canto (rad/s)<input data-weight-field="corner" inputmode="decimal" data-decimal class="touch-control" value="1"></label>
  </fieldset>`;
}

/** Advanced diagonal channel weights; the unchecked mode keeps the basic panel defaults. */
export function renderChannelWeights(prefix: string, label: string, defaultValue: string): string {
  return `<div id="${prefix}" class="mimo-channel-weights">
    <label><input type="checkbox" data-weight-custom> Personalizar ${label} por canal</label>
    <div data-weight-custom-body hidden>
      ${Array.from({length: 4}, (_, i) => row(label, i + 1, defaultValue)).join("")}
    </div>
  </div>`;
}

export class MimoChannelWeights {
  private dimension = 0;
  private readonly root: HTMLElement | null;

  constructor(parent: HTMLElement, prefix: string) {
    this.root = parent.querySelector<HTMLElement>(`#${prefix}`);
    this.root?.addEventListener("change", () => this.update());
    this.update();
  }

  public setDimension(dimension: number): void {
    this.dimension = Number.isInteger(dimension) && dimension > 0 && dimension <= 4 ? dimension : 0;
    this.update();
  }

  private rows(): HTMLElement[] {
    return Array.from(this.root?.querySelectorAll<HTMLElement>("[data-mimo-weight-channel]") ?? []);
  }

  private checkbox(): HTMLInputElement | null {
    return this.root?.querySelector<HTMLInputElement>("[data-weight-custom]") ?? null;
  }

  private field(r: HTMLElement, k: string): HTMLInputElement | HTMLSelectElement | null {
    return r.querySelector<HTMLInputElement | HTMLSelectElement>(`[data-weight-field="${k}"]`);
  }

  private update(): void {
    const custom = this.checkbox();
    if (custom) custom.disabled = this.dimension === 0;
    const body = this.root?.querySelector<HTMLElement>("[data-weight-custom-body]");
    if (body) body.hidden = !custom?.checked || this.dimension === 0;
    this.rows().forEach((r, i) => {
      r.hidden = i >= this.dimension;
      const mode = this.field(r, "mode")?.value;
      for (const label of Array.from(r.querySelectorAll<HTMLElement>("[data-weight-param]"))) {
        label.hidden = mode === "zero" || (mode === "constant" && label.getAttribute("data-weight-param") !== "dc");
      }
    });
  }

  public value(): ChannelWeights | undefined {
    if (!this.checkbox()?.checked || !this.dimension) return undefined;
    const positive = (r: HTMLElement, k: string, allowZero: boolean): number => {
      const raw = this.field(r, k)?.value ?? "";
      const n = parseDecimalInput(raw);
      if (!raw.trim() || !Number.isFinite(n) || n < 0 || (!allowZero && n === 0)) {
        throw new Error("Use ganhos não negativos e frequência de canto positiva.");
      }
      return n;
    };
    return {
      channels: this.rows().slice(0, this.dimension).map(r => {
        const mode = this.field(r, "mode")?.value;
        if (mode === "zero") return 0;
        const dc = positive(r, "dc", true);
        if (mode !== "filter") return dc;
        return {dc_gain: dc, hf_gain: positive(r, "hf", true), corner: positive(r, "corner", false)};
      }),
    };
  }

  public restore(raw: unknown): void {
    const cb = this.checkbox();
    if (!cb) return;
    const channels = typeof raw === "object" && raw !== null && "channels" in raw && Array.isArray(raw.channels)
      ? raw.channels as unknown[] : null;
    cb.checked = Boolean(channels && channels.length > 0 && channels.length <= 4);
    this.rows().forEach((r, i) => {
      const weight = channels?.[i];
      if (weight === undefined) return;
      const mode = this.field(r, "mode");
      if (!mode) return;
      const show = (name: string, n: unknown): void => {
        const input = this.field(r, name);
        if (input && typeof n === "number" && Number.isFinite(n)) input.value = String(n).replace(".", ",");
      };
      if (typeof weight === "number") {
        mode.value = weight === 0 ? "zero" : "constant";
        show("dc", weight);
      } else if (weight && typeof weight === "object" && "dc_gain" in weight && "hf_gain" in weight && "corner" in weight) {
        mode.value = "filter";
        show("dc", weight.dc_gain);
        show("hf", weight.hf_gain);
        show("corner", weight.corner);
      }
    });
    this.update();
  }
}

export function renderIntegralOutputs(prefix: string): string {
  return `<fieldset id="${prefix}" hidden>
    <legend>Erro DC zero nas saídas selecionadas</legend>
    <p>Acrescenta ação integral sobre estes erros; não altera os pesos. Requer autoridade em DC e estabilidade da malha aumentada.</p>
    <div class="mimo-hinf-weights-grid">
      ${Array.from({length: 4}, (_, i) => `<label data-mimo-integral-output="${i}">
        <input type="checkbox" data-mimo-integral-channel="${i}"> Saída ${i + 1}
      </label>`).join("")}
    </div>
  </fieldset>`;
}

export class MimoIntegralOutputs {
  private readonly root: HTMLElement | null;
  private dimension = 0;

  constructor(parent: HTMLElement, prefix: string) {
    this.root = parent.querySelector<HTMLElement>(`#${prefix}`);
  }

  public setDimension(dim: number): void {
    this.dimension = Number.isInteger(dim) && dim > 0 && dim <= 4 ? dim : 0;
    if (this.root) this.root.hidden = this.dimension === 0;
    const labels = this.root?.querySelectorAll<HTMLElement>("[data-mimo-integral-output]");
    Array.from(labels ?? []).forEach((label, i) => { label.hidden = i >= this.dimension; });
  }

  private fields(): HTMLInputElement[] {
    return Array.from(this.root?.querySelectorAll<HTMLInputElement>("[data-mimo-integral-channel]") ?? []);
  }

  public value(): number[] {
    return this.fields().slice(0, this.dimension).flatMap((input, i) => input.checked ? [i] : []);
  }

  public restore(raw: unknown): void {
    this.fields().forEach((input, i) => { input.checked = Array.isArray(raw) && raw.includes(i); });
  }
}
