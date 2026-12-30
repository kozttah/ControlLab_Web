/**
 * Painel de configuração e pós-treino do método EPI WebGPU na bancada de Controle Ótimo (F8 — WP-EPI-26).
 *
 * - Organizado em Configuração Básica e Configuração Avançada recolhível;
 * - Valores padrão fundamentados nas campanhas WP-EPI-24 e WP-EPI-25;
 * - Seletor econômico padrão: `fixed` (Melhor política na condição inicial);
 * - Nunca expõe seletores de críticos puros (`*_critic`) como opção recomendada;
 * - Zero DOM sinks (`createElement` / `textContent` / `replaceChildren`).
 */

import { element, show } from "../../app/optimal_control_ui_util.ts";
import { numberFrom, numberText } from "./form.ts";
import type {
  EpiAcceptanceMetric,
  EpiBasisType,
  EpiPermanenceMode,
  EpiStayCostInclusion,
  EpiStayLevel,
  EpiWorkbenchSelectorMode,
} from "../../worker/epi/index.mjs";
import {
  DEFAULT_EPI_TRAINING_CONFIG,
  type EpiDeviceDiagnostic,
  type EpiTrainingConfig,
} from "../../worker/epi_protocol.ts";
import {
  describeEpiSelector,
  EPI_SELECTOR_OPTIONS,
} from "./epi_record.ts";

export interface EpiPanelCallbacks {
  readonly onSelectorResimulate: (mode: EpiWorkbenchSelectorMode, customStartText: string) => void;
  readonly onCompareSelectors: () => void;
  readonly onExportScientific: (format: "v1_json" | "v2_zip") => void;
  readonly onProbeRefresh: () => void;
}

export class EpiConfigPanel {
  public readonly root: HTMLElement;
  private readonly doc: Document;

  // Diagnóstico de dispositivo WebGPU
  private readonly deviceBanner: HTMLElement;
  private readonly deviceText: HTMLElement;
  private readonly probeBtn: HTMLButtonElement;

  // Configuração básica
  private readonly evaluationMode: HTMLSelectElement;
  private readonly basisType: HTMLSelectElement;
  private readonly policies: HTMLInputElement;
  private readonly generations: HTMLInputElement;
  private readonly basisUnits: HTMLInputElement;
  private readonly collocationPoints: HTMLInputElement;
  private readonly seed: HTMLInputElement;
  private readonly selectorMode: HTMLSelectElement;
  private readonly selectorHelp: HTMLElement;

  // Configuração avançada (recolhível)
  private readonly evalSweeps: HTMLInputElement;
  private readonly ridge: HTMLInputElement;
  private readonly mutationRate: HTMLInputElement;
  private readonly mutationSigma: HTMLInputElement;
  private readonly switchParents: HTMLSelectElement;
  private readonly acceptanceMetric: HTMLSelectElement;
  private readonly maxSpecialists: HTMLInputElement;
  private readonly maxRegions: HTMLInputElement;
  private readonly tieTol: HTMLInputElement;
  private readonly maxMemoryMiB: HTMLInputElement;
  private readonly permanenceMode: HTMLSelectElement;
  private readonly staySteps: HTMLInputElement;
  private readonly stayLevel: HTMLSelectElement;
  private readonly stayCostInclusion: HTMLSelectElement;
  private readonly criticConfirmTopK: HTMLInputElement;
  private readonly substeps: HTMLInputElement;

  // Ações pós-treino (sem retreinamento)
  public readonly postTrainBar: HTMLElement;
  private readonly staleNotice: HTMLElement;
  private readonly activeSelectorSelect: HTMLSelectElement;
  private readonly activeSelectorDesc: HTMLElement;
  private readonly customStartInput: HTMLInputElement;
  private readonly resimulateBtn: HTMLButtonElement;
  private readonly compareBtn: HTMLButtonElement;
  private readonly exportV1Btn: HTMLButtonElement;
  private readonly exportV2Btn: HTMLButtonElement;

  constructor(doc: Document, callbacks: EpiPanelCallbacks) {
    this.doc = doc;
    this.root = element(doc, "div", undefined, "epi-config-panel");
    this.root.id = "optimal-epi-panel";
    this.root.hidden = true;

    // Cabeçalho didático e aviso explícito de escopo experimental
    const intro = element(doc, "div", undefined, "epi-intro");
    const badgeRow = element(doc, "div", undefined, "epi-badge-row");
    badgeRow.append(
      element(doc, "strong", "EPI — Iteração Evolucionária de Políticas"),
      element(doc, "span", "Experimental · WebGPU · prévia", "badge"),
    );
    intro.append(
      badgeRow,
      element(
        doc,
        "p",
        "Método sem malha executado diretamente em WebGPU (ELM ou TS-RBF com arquivo de especialistas). Opera sobre a dinâmica, alvo e custo definidos acima e não substitui nem altera o roteamento dos demais métodos. As modalidades EPI com malha uniforme/adaptativa permanecem restritas aos benchmarks internos até suporte completo a AST personalizada.",
      ),
    );
    this.root.append(intro);

    // Banner de diagnóstico do dispositivo WebGPU
    this.deviceBanner = element(doc, "div", undefined, "epi-device-banner");
    this.deviceBanner.id = "optimal-epi-device-banner";
    this.deviceBanner.setAttribute("role", "status");
    this.deviceBanner.setAttribute("aria-live", "polite");
    this.deviceText = element(doc, "p", "Verificando disponibilidade de WebGPU neste navegador…");
    this.probeBtn = element(doc, "button", "Reverificar WebGPU", "touch-control btn-secondary");
    this.probeBtn.id = "optimal-epi-probe";
    this.probeBtn.type = "button";
    this.probeBtn.addEventListener("click", () => callbacks.onProbeRefresh());
    this.deviceBanner.append(this.deviceText, this.probeBtn);
    this.root.append(this.deviceBanner);

    // Configuração Básica
    const basicBox = element(doc, "div", undefined, "epi-basic-group");
    basicBox.append(element(doc, "h4", "Configuração básica do EPI"));
    const basicFields = element(doc, "div", undefined, "optimal-fields");
    basicBox.append(basicFields);

    this.evaluationMode = this.select(basicFields, "epi-evaluation-mode", "Avaliação das políticas (EPI)", [
      ["epi16_rollout_audit", "EPI-16 original (auditoria por rollout — referência)"],
      ["fitted_bellman", "Bellman projetado — FPE 1 passo (WP-EPI-27, 0 rollouts no treino)"],
    ]);
    this.evaluationMode.value = DEFAULT_EPI_TRAINING_CONFIG.evaluationMode ?? "epi16_rollout_audit";
    this.basisType = this.select(basicFields, "epi-basis-type", "Representação (sem malha)", [
      ["elm", "ELM — Extreme Learning Machine"],
      ["ts", "TS-RBF — Takagi–Sugeno RBF"],
    ]);
    this.policies = this.field(basicFields, "epi-policies", "Número de políticas (P)", numberText(DEFAULT_EPI_TRAINING_CONFIG.policies));
    this.generations = this.field(basicFields, "epi-generations", "Número de gerações (G)", numberText(DEFAULT_EPI_TRAINING_CONFIG.generations));
    this.basisUnits = this.field(basicFields, "epi-basis-units", "Funções de base (H)", numberText(DEFAULT_EPI_TRAINING_CONFIG.basisUnits));
    this.collocationPoints = this.field(basicFields, "epi-collocation-points", "Orçamento de pontos (N)", numberText(DEFAULT_EPI_TRAINING_CONFIG.collocationPoints));
    this.seed = this.field(basicFields, "epi-seed", "Semente", numberText(DEFAULT_EPI_TRAINING_CONFIG.seed));
    this.selectorMode = this.select(
      basicFields,
      "epi-selector-mode",
      "Estratégia de execução final",
      EPI_SELECTOR_OPTIONS.map((opt) => [opt.value, opt.label]),
    );
    this.selectorMode.value = DEFAULT_EPI_TRAINING_CONFIG.selectorMode;

    this.selectorHelp = element(
      doc,
      "p",
      describeEpiSelector(DEFAULT_EPI_TRAINING_CONFIG.selectorMode).description,
      "epi-selector-help",
    );
    this.selectorMode.addEventListener("change", () => {
      const meta = describeEpiSelector(this.selectorMode.value as EpiWorkbenchSelectorMode);
      this.selectorHelp.textContent = meta.description;
    });
    basicBox.append(this.selectorHelp);
    this.root.append(basicBox);

    // Configuração Avançada (recolhível)
    const adv = element(doc, "details", undefined, "epi-advanced-details");
    adv.id = "optimal-epi-advanced";
    adv.append(element(doc, "summary", "Configuração avançada do EPI (varreduras, permanência, arquivo e memória)"));
    const advFields = element(doc, "div", undefined, "optimal-fields");
    adv.append(advFields);

    this.evalSweeps = this.field(advFields, "epi-eval-sweeps", "Varreduras de avaliação (K)", numberText(DEFAULT_EPI_TRAINING_CONFIG.evalSweeps));
    this.ridge = this.field(advFields, "epi-ridge", "Regularização (ridge)", numberText(DEFAULT_EPI_TRAINING_CONFIG.ridge));
    this.mutationRate = this.field(advFields, "epi-mut-rate", "Taxa de mutação", numberText(DEFAULT_EPI_TRAINING_CONFIG.mutationRate));
    this.mutationSigma = this.field(advFields, "epi-mut-sigma", "Desvio da mutação (σ)", numberText(DEFAULT_EPI_TRAINING_CONFIG.mutationSigma));
    this.switchParents = this.select(advFields, "epi-switch-parents", "Pais no cruzamento", [
      ["2", "2 pais (padrão)"],
      ["3", "3 pais"],
    ]);
    this.acceptanceMetric = this.select(advFields, "epi-acceptance", "Critério de aceitação", [
      ["both", "Físico e harmônico (conservador)"],
      ["physical", "Custo físico"],
      ["harmonic", "Valor harmônico"],
    ]);
    this.maxSpecialists = this.field(advFields, "epi-max-specialists", "Máximo de especialistas", numberText(DEFAULT_EPI_TRAINING_CONFIG.maxSpecialists));
    this.maxRegions = this.field(advFields, "epi-max-regions", "Máximo de regiões", numberText(DEFAULT_EPI_TRAINING_CONFIG.maxRegions));
    this.tieTol = this.field(advFields, "epi-tie-tol", "Tolerância de empate", String(DEFAULT_EPI_TRAINING_CONFIG.tieTol));
    this.maxMemoryMiB = this.field(advFields, "epi-max-memory", "Orçamento de memória (MiB)", numberText(DEFAULT_EPI_TRAINING_CONFIG.maxMemoryMiB));
    this.permanenceMode = this.select(advFields, "epi-permanence-mode", "Modalidade de chegada/permanência", [
      ["arrival_only", "A · Chegada ao alvo"],
      ["arrival_with_stay", "B · Chegada com permanência na região-alvo"],
    ]);
    this.staySteps = this.field(advFields, "epi-stay-steps", "Períodos adicionais de permanência", numberText(DEFAULT_EPI_TRAINING_CONFIG.staySteps));
    this.stayLevel = this.select(advFields, "epi-stay-level", "Critério de permanência", [
      ["strict", "Permanência estrita (na caixa-alvo)"],
      ["tolerated", "Permanência tolerada (margem estendida)"],
    ]);
    this.stayCostInclusion = this.select(advFields, "epi-stay-cost", "Custo nos períodos de permanência", [
      ["admissibility_only", "Apenas condição de admissibilidade"],
      ["include_in_objective", "Integrar ao custo objetivo"],
    ]);
    this.criticConfirmTopK = this.field(advFields, "epi-critic-topk", "Candidatos confirmados (top-K)", numberText(DEFAULT_EPI_TRAINING_CONFIG.criticConfirmTopK));
    this.substeps = this.field(advFields, "epi-substeps", "Subpassos RK4 na simulação", numberText(DEFAULT_EPI_TRAINING_CONFIG.substeps));
    adv.append(
      element(
        doc,
        "p",
        "Nota científica: a verificação de permanência em horizonte finito não constitui garantia de invariância assintótica. Seletores baseados exclusivamente em críticos aproximados permanecem fora das opções recomendadas.",
      ),
    );
    this.root.append(adv);

    // Painel pós-treino (trocar seletor, simular nova partida, comparar e exportar sem retreinar)
    this.postTrainBar = element(doc, "section", undefined, "epi-post-train");
    this.postTrainBar.id = "optimal-epi-post-train";
    this.postTrainBar.hidden = true;
    this.postTrainBar.append(element(doc, "h4", "Execução e análise do controlador EPI treinado (sem retreinar)"));

    this.staleNotice = element(doc, "p", "", "epi-stale-notice");
    this.staleNotice.id = "optimal-epi-stale-notice";
    this.staleNotice.setAttribute("role", "alert");
    this.staleNotice.hidden = true;
    this.postTrainBar.append(this.staleNotice);

    const postFields = element(doc, "div", undefined, "optimal-fields");
    this.activeSelectorSelect = this.select(
      postFields,
      "epi-active-selector",
      "Seletor ativo (troca sem retreinamento)",
      EPI_SELECTOR_OPTIONS.map((opt) => [opt.value, opt.label]),
    );
    this.activeSelectorSelect.value = DEFAULT_EPI_TRAINING_CONFIG.selectorMode;
    this.customStartInput = this.field(
      postFields,
      "epi-custom-start",
      "Condição inicial extra (opcional, ex.: 0,7; -0,5; …)",
      "",
      false,
    );
    this.customStartInput.placeholder = "Em branco: usa as partidas da bateria";
    this.postTrainBar.append(postFields);

    this.activeSelectorDesc = element(
      doc,
      "p",
      describeEpiSelector(DEFAULT_EPI_TRAINING_CONFIG.selectorMode).description,
      "epi-selector-help",
    );
    this.activeSelectorSelect.addEventListener("change", () => {
      const meta = describeEpiSelector(this.activeSelectorSelect.value as EpiWorkbenchSelectorMode);
      this.activeSelectorDesc.textContent = meta.description;
    });
    this.postTrainBar.append(this.activeSelectorDesc);

    const postActions = element(doc, "div", undefined, "panel-actions");
    this.resimulateBtn = element(doc, "button", "Simular sem retreinar", "touch-control btn-primary");
    this.resimulateBtn.id = "optimal-epi-resimulate";
    this.resimulateBtn.type = "button";
    this.resimulateBtn.addEventListener("click", () =>
      callbacks.onSelectorResimulate(
        this.activeSelectorSelect.value as EpiWorkbenchSelectorMode,
        this.customStartInput.value,
      ),
    );

    this.compareBtn = element(doc, "button", "Comparar seletores sem retreinar", "touch-control btn-secondary");
    this.compareBtn.id = "optimal-epi-compare";
    this.compareBtn.type = "button";
    this.compareBtn.addEventListener("click", () => callbacks.onCompareSelectors());

    this.exportV1Btn = element(doc, "button", "Exportar científico (JSON v1)", "touch-control btn-secondary");
    this.exportV1Btn.id = "optimal-epi-export-v1";
    this.exportV1Btn.type = "button";
    this.exportV1Btn.addEventListener("click", () => callbacks.onExportScientific("v1_json"));

    this.exportV2Btn = element(doc, "button", "Exportar pacote de pesquisa (ZIP v2)", "touch-control btn-secondary");
    this.exportV2Btn.id = "optimal-epi-export-v2";
    this.exportV2Btn.type = "button";
    this.exportV2Btn.addEventListener("click", () => callbacks.onExportScientific("v2_zip"));

    postActions.append(this.resimulateBtn, this.compareBtn, this.exportV1Btn, this.exportV2Btn);
    this.postTrainBar.append(postActions);
    this.root.append(this.postTrainBar);
  }

  private field(
    parent: HTMLElement,
    id: string,
    labelText: string,
    value: string,
    numeric = true,
  ): HTMLInputElement {
    const wrap = element(this.doc, "div", undefined, "tool-field");
    const label = element(this.doc, "label", labelText);
    const input = element(this.doc, "input", undefined, "touch-control");
    input.id = `optimal-${id}`;
    label.htmlFor = input.id;
    input.type = "text";
    input.value = value;
    input.autocomplete = "off";
    if (numeric) {
      input.inputMode = "decimal";
      input.dataset.decimal = "";
    }
    wrap.append(label, input);
    parent.append(wrap);
    return input;
  }

  private select(
    parent: HTMLElement,
    id: string,
    labelText: string,
    choices: readonly (readonly [string, string])[],
  ): HTMLSelectElement {
    const wrap = element(this.doc, "div", undefined, "tool-field");
    const label = element(this.doc, "label", labelText);
    const select = element(this.doc, "select", undefined, "touch-control");
    select.id = `optimal-${id}`;
    label.htmlFor = select.id;
    for (const [val, text] of choices) {
      const opt = element(this.doc, "option", text);
      opt.value = val;
      select.append(opt);
    }
    wrap.append(label, select);
    parent.append(wrap);
    return select;
  }

  public readConfig(): EpiTrainingConfig {
    const swParents = Number(this.switchParents.value) === 3 ? 3 : 2;
    return {
      evaluationMode: this.evaluationMode.value === "fitted_bellman" ? "fitted_bellman" : "epi16_rollout_audit",
      basisType: this.basisType.value === "ts" ? "ts" : "elm",
      policies: Math.round(numberFrom(this.policies)),
      generations: Math.round(numberFrom(this.generations)),
      basisUnits: Math.round(numberFrom(this.basisUnits)),
      collocationPoints: Math.round(numberFrom(this.collocationPoints)),
      seed: Math.round(numberFrom(this.seed)),
      selectorMode: this.selectorMode.value as EpiWorkbenchSelectorMode,
      evalSweeps: Math.round(numberFrom(this.evalSweeps)),
      ridge: numberFrom(this.ridge),
      mutationRate: numberFrom(this.mutationRate),
      mutationSigma: numberFrom(this.mutationSigma),
      switchParents: swParents,
      acceptanceMetric: this.acceptanceMetric.value as EpiAcceptanceMetric,
      maxSpecialists: Math.round(numberFrom(this.maxSpecialists)),
      maxRegions: Math.round(numberFrom(this.maxRegions)),
      tieTol: numberFrom(this.tieTol),
      maxMemoryMiB: numberFrom(this.maxMemoryMiB),
      permanenceMode: this.permanenceMode.value as EpiPermanenceMode,
      staySteps: Math.round(numberFrom(this.staySteps)),
      stayLevel: this.stayLevel.value as EpiStayLevel,
      stayCostInclusion: this.stayCostInclusion.value as EpiStayCostInclusion,
      criticConfirmTopK: Math.max(1, Math.round(numberFrom(this.criticConfirmTopK))),
      substeps: Math.max(1, Math.round(numberFrom(this.substeps))),
    };
  }

  public restoreConfig(config: EpiTrainingConfig, activeSelector?: EpiWorkbenchSelectorMode): void {
    this.evaluationMode.value = config.evaluationMode === "fitted_bellman" ? "fitted_bellman" : "epi16_rollout_audit";
    this.basisType.value = config.basisType as EpiBasisType;
    this.policies.value = numberText(config.policies);
    this.generations.value = numberText(config.generations);
    this.basisUnits.value = numberText(config.basisUnits);
    this.collocationPoints.value = numberText(config.collocationPoints);
    this.seed.value = numberText(config.seed);
    this.selectorMode.value = config.selectorMode;
    this.selectorHelp.textContent = describeEpiSelector(config.selectorMode).description;
    this.evalSweeps.value = numberText(config.evalSweeps);
    this.ridge.value = numberText(config.ridge);
    this.mutationRate.value = numberText(config.mutationRate);
    this.mutationSigma.value = numberText(config.mutationSigma);
    this.switchParents.value = String(config.switchParents);
    this.acceptanceMetric.value = config.acceptanceMetric;
    this.maxSpecialists.value = numberText(config.maxSpecialists);
    this.maxRegions.value = numberText(config.maxRegions);
    this.tieTol.value = String(config.tieTol);
    this.maxMemoryMiB.value = numberText(config.maxMemoryMiB);
    this.permanenceMode.value = config.permanenceMode;
    this.staySteps.value = numberText(config.staySteps);
    this.stayLevel.value = config.stayLevel;
    this.stayCostInclusion.value = config.stayCostInclusion;
    this.criticConfirmTopK.value = numberText(config.criticConfirmTopK);
    this.substeps.value = numberText(config.substeps);

    const sel = activeSelector ?? config.selectorMode;
    this.activeSelectorSelect.value = sel;
    this.activeSelectorDesc.textContent = describeEpiSelector(sel).description;
  }

  public setDeviceDiagnostic(diag: EpiDeviceDiagnostic | null): void {
    if (!diag) {
      this.deviceBanner.dataset.state = "pending";
      this.deviceText.textContent = "Verificando disponibilidade de WebGPU neste navegador…";
      return;
    }
    this.deviceBanner.dataset.state = diag.classification;
    const prefix =
      diag.classification === "physical"
        ? "GPU física WebGPU: "
        : diag.classification === "software_emulated"
          ? "WebGPU emulado (software): "
          : diag.classification === "unidentified"
            ? "WebGPU (adaptador não identificado): "
            : "WebGPU indisponível: ";
    this.deviceText.textContent = `${prefix}${diag.message}`;
  }

  public setTrainedState(params: {
    readonly hasController: boolean;
    readonly activeSelector: EpiWorkbenchSelectorMode;
    readonly stale: boolean;
    readonly staleReason: string | null;
    readonly busy: boolean;
  }): void {
    this.postTrainBar.hidden = !params.hasController;
    if (params.hasController) {
      this.activeSelectorSelect.value = params.activeSelector;
      this.activeSelectorDesc.textContent = describeEpiSelector(params.activeSelector).description;
    }
    this.staleNotice.hidden = !params.stale;
    this.staleNotice.textContent = params.staleReason ?? "";
    const blockReuse = params.busy || !params.hasController || params.stale;
    this.resimulateBtn.disabled = blockReuse;
    this.compareBtn.disabled = blockReuse;
    this.activeSelectorSelect.disabled = blockReuse;
    this.customStartInput.disabled = blockReuse;
    this.exportV1Btn.disabled = params.busy || !params.hasController;
    this.exportV2Btn.disabled = params.busy || !params.hasController;
    this.probeBtn.disabled = params.busy;
  }

  public getActiveSelector(): EpiWorkbenchSelectorMode {
    return this.activeSelectorSelect.value as EpiWorkbenchSelectorMode;
  }

  public formatMemoryHint(bytes: number, maxBytes: number): string {
    return `${show(bytes / 1048576)} MiB estimados (limite ${show(maxBytes / 1048576)} MiB)`;
  }
}
