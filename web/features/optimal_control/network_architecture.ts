import { element } from "../../app/optimal_control_ui_util.ts";
import { MESHLESS_ARCHITECTURE_LIMITS, type MeshlessNetworkArchitectureDto } from "../../bridge/protocol/optimal_control.ts";

const { defaultHiddenLayers, maxHiddenLayers, maxHiddenWidth } = MESHLESS_ARCHITECTURE_LIMITS;
const isWidth = (raw: string): boolean => /^\d+$/u.test(raw.trim()) && Number(raw) >= 1 && Number(raw) <= maxHiddenWidth;
const layerKeys = ["actor_hidden_layers", "critic_hidden_layers"] as const;
type LayerKey = typeof layerKeys[number];

export function readHiddenLayers(rawWidths: readonly string[]): number[] {
  if (rawWidths.length < 1 || rawWidths.length > maxHiddenLayers) {
    throw new Error(`Informe de 1 a ${maxHiddenLayers} camadas ocultas.`);
  }
  return rawWidths.map((raw, i) => {
    const width = Number(raw);
    if (!isWidth(raw)) {
      throw new Error(`Camada ${i + 1}: informe um número inteiro de neurônios de 1 a ${maxHiddenWidth}.`);
    }
    return width;
  });
}

export function countTrainableParameters(inputs: number, hidden: readonly number[], outputs: number): number {
  const sizes = [inputs, ...hidden, outputs];
  return sizes.slice(1).reduce((total, width, i) => total + (sizes[i] + 1) * width, 0);
}

interface NetworkEditor {
  panel: HTMLFieldSetElement;
  count: HTMLSelectElement;
  widths: HTMLInputElement[];
  items: HTMLElement[];
  diagram: HTMLOListElement;
  parameters: HTMLOutputElement;
}

export class NetworkArchitecture {
  readonly panel: HTMLDetailsElement;
  private readonly editors: Record<LayerKey, NetworkEditor>;

  private readonly doc: Document;

  constructor(doc: Document, register: (key: string, node: HTMLElement) => void) {
    this.doc = doc;
    const el = <K extends keyof HTMLElementTagNameMap>(tag: K, text?: string, css?: string) => element(doc, tag, text, css);
    this.panel = el("details", undefined, "optimal-network-architecture");
    this.panel.id = "optimal-network-architecture";
    this.panel.append(
      el("summary", "Arquitetura das redes"),
      el("p", `Configure ator e crítico separadamente: de 1 a ${maxHiddenLayers} camadas ocultas com até ${maxHiddenWidth} neurônios em cada. Os pesos e vieses são treinados; as funções de ativação e as escalas são fixas.`),
    );
    const columns = el("div", undefined, "optimal-fields");
    this.panel.append(columns);
    const build = (key: LayerKey, title: string): NetworkEditor => {
      const prefix = `optimal-${title === "Ator" ? "actor" : "critic"}`;
      const panel = el("fieldset");
      const legend = el("legend", title);
      const count = el("select", undefined, "touch-control");
      count.id = `${prefix}-hidden-count`;
      const label = el("label", `Camadas ocultas do ${title.toLowerCase()}`);
      label.htmlFor = count.id;
      for (let i = 1; i <= maxHiddenLayers; i++) {
        const option = el("option", String(i));
        option.value = String(i);
        count.append(option);
      }
      register(key, count);
      panel.append(legend, label, count);
      const widths: HTMLInputElement[] = [];
      const items = Array.from({ length: maxHiddenLayers }, (_, i) => {
        const wrap = el("div", undefined, "tool-field");
        const input = el("input", undefined, "touch-control");
        input.id = `${prefix}-hidden-${i + 1}`;
        input.type = "text";
        input.inputMode = "numeric";
        input.autocomplete = "off";
        input.maxLength = 3;
        const widthLabel = el("label", `Neurônios na camada ${i + 1} do ${title.toLowerCase()}`);
        widthLabel.htmlFor = input.id;
        wrap.append(widthLabel, input);
        widths.push(input);
        register(`${key}[${i}]`, input);
        panel.append(wrap);
        return wrap;
      });
      const diagram = el("ol", undefined, "optimal-network-flow");
      diagram.setAttribute("role", "list");
      diagram.setAttribute("aria-label", `Diagrama em sequência: ${title.toLowerCase()}`);
      const parameters = el("output", undefined, "optimal-network-count");
      parameters.setAttribute("aria-label", `Parâmetros treináveis do ${title.toLowerCase()}`);
      panel.append(diagram, parameters);
      columns.append(panel);
      return { panel, count, widths, items, diagram, parameters };
    };
    this.editors = {
      actor_hidden_layers: build("actor_hidden_layers", "Ator"),
      critic_hidden_layers: build("critic_hidden_layers", "Crítico"),
    };
    this.restore();
  }

  setActorVisible(visible: boolean): void {
    this.editors.actor_hidden_layers.panel.hidden = !visible;
  }

  restore(architecture?: MeshlessNetworkArchitectureDto): void {
    for (const key of layerKeys) {
      const editor = this.editors[key];
      const sizes = architecture?.[key] ?? defaultHiddenLayers;
      editor.count.value = String(sizes.length);
      editor.count.removeAttribute("aria-invalid");
      editor.widths.forEach((input, i) => {
        input.value = String(sizes[i] ?? defaultHiddenLayers[0]);
        input.removeAttribute("aria-invalid");
      });
    }
  }

  private widths(editor: NetworkEditor): HTMLInputElement[] {
    return editor.widths.slice(0, Number(editor.count.value));
  }

  read(points: number, states: number, actions: number, architecture?: MeshlessNetworkArchitectureDto, criticOnly = false): MeshlessNetworkArchitectureDto {
    const result: MeshlessNetworkArchitectureDto = {};
    for (const key of layerKeys) {
      const editor = this.editors[key];
      const actor = key === "actor_hidden_layers";
      // Critic identity excludes actor topology; don't validate hidden actor fields.
      if (actor && criticOnly) {
        result[key] = [1];
        continue;
      }
      let widths: number[];
      try {
        widths = readHiddenLayers(this.widths(editor).map(field => field.value));
      } catch (error) {
        const name = actor ? "Ator" : "Crítico";
        const index = this.widths(editor).findIndex(field => !isWidth(field.value));
        const field = `${key}${index < 0 ? "" : `[${index}]`}`;
        throw Object.assign(new Error(`${name}: ${(error as Error).message}`), { parameters: { field } });
      }
      const count = countTrainableParameters(states, widths, actor ? actions : 1);
      if (Number.isInteger(points) && points <= count) {
        throw Object.assign(new Error(`${actor ? "Ator" : "Crítico"}: ${count} parâmetros treináveis. Use mais pontos de treino do que parâmetros ou reduza a rede.`),
          { parameters: { field: "training.points" } });
      }
      // Missing default fields in old archives must continue to hash as before.
      if (architecture?.[key] || widths.length !== defaultHiddenLayers.length ||
          widths.some((width, i) => width !== defaultHiddenLayers[i])) result[key] = widths;
    }
    return result;
  }

  render(states: number, actions: number, points: number): void {
    for (const key of layerKeys) {
      const actor = key === "actor_hidden_layers";
      const editor = this.editors[key];
      const fields = this.widths(editor);
      editor.items.forEach((item, i) => { item.hidden = i >= fields.length; });
      const block = (title: string, notes: string, trained = false) => {
        const li = element(this.doc, "li", undefined, trained ? "optimal-network-trained" : "optimal-network-fixed");
        li.append(element(this.doc, "strong", title), element(this.doc, "span", notes));
        return li;
      };
      editor.diagram.replaceChildren(
        block(`${states} entradas de estado`, "Fixo · normalização pelos limites dos estados"),
        ...fields.map((input, i) => block(
          `Oculta ${i + 1} · ${input.value || "?"} neurônios`,
          "Pesos e vieses treináveis · ReLU fixa",
          true,
        )),
        block(actor ? `Saída densa · ${actions} comandos` : "Saída densa · 1 valor",
          actor ? "Pesos e vieses treináveis · tanh fixa" : "Pesos e vieses treináveis · sigmoide fixa", true),
        actor
          ? block("Ação aplicada", "Fixo · escala de −1 a 1 para os limites de cada atuador")
          : block("Valor harmônico estimado", "Fixo · interpretação da saída da sigmoide; não é uma camada V/(1 + V)"),
      );
      try {
        const count = countTrainableParameters(states, readHiddenLayers(fields.map(field => field.value)), actor ? actions : 1);
        const insufficient = Number.isInteger(points) && points <= count;
        editor.parameters.textContent = `${count.toLocaleString("pt-BR")} parâmetros treináveis.${insufficient ? " Aumente os pontos de treino ou reduza a rede." : ""}`;
      } catch {
        editor.parameters.textContent = `Informe de 1 a ${maxHiddenWidth} neurônios por camada.`;
      }
    }
  }
}
