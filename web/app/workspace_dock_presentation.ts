/** Escaped, side-effect-free Workspace dock cards. The controller owns markup insertion. */
import { isPlainObject } from "../bridge/protocol.ts";
import { isTsModelKind, type CanonicalObjectRef, type PendingIdentifiedModelState, type RegisteredTypedObject, type TypedObjectWorkspace } from "../features/typed_workspace.ts";
import type { CanonicalStateSpaceModel, CommittedLqrSnapshot } from "../features/lqr_workspace.ts";
import type { SisoStabilityMarginsView } from "../features/siso_workspace.ts";
import { escapeHtml, formatMatrixDisplay, formatNumericDisplay } from "./accessibility.ts";
import { isCandidateController } from "./experiment_comparison.ts";
import { isLoopController } from "./phase17_loop.ts";
import { isCompositeTsController } from "./workspace_dock_selection.ts";
import { renderDockCardTitleHtml } from "./workspace_dock_templates.ts";

export interface GeneralizedChannelsSpec {
  enable_w: boolean;
  enable_z: boolean;
  Bw?: number[][];
  Dyw?: number[][];
  Cz?: number[][];
  Dzu?: number[][];
  Dzw?: number[][];
}

function formatPolySummary(
  coeffs: readonly number[],
  variable: string,
  polyOrder: string,
  decimals: number,
): string {
  const ordered =
    polyOrder === "ascending" ? [...coeffs].reverse() : [...coeffs];
  const deg = ordered.length - 1;
  const terms: string[] = [];
  for (let i = 0; i < ordered.length; i += 1) {
    const c = ordered[i];
    if (Math.abs(c) < 1e-12) continue;
    const p = deg - i;
    const absC = Math.abs(c);
    const numStr =
      Number.isInteger(absC) && absC < 1e9
        ? String(absC)
        : formatNumericDisplay(absC, Math.min(decimals, 3));
    const sign = c < 0 ? (terms.length === 0 ? "-" : " - ") : (terms.length === 0 ? "" : " + ");
    if (p === 0) {
      terms.push(`${sign}${numStr}`);
    } else {
      const coeffPrefix = Math.abs(absC - 1) < 1e-9 ? "" : `${numStr}·`;
      const varPart = p === 1 ? variable : `${variable}^${p}`;
      terms.push(`${sign}${coeffPrefix}${varPart}`);
    }
  }
  return terms.length > 0 ? terms.join("") : "0";
}

export function extractGeneralizedChannels(
  provenance: unknown,
): GeneralizedChannelsSpec | null {
  if (!isPlainObject(provenance) || !isPlainObject(provenance.generalized_channels)) {
    return null;
  }
  const raw = provenance.generalized_channels as Record<string, unknown>;
  const enable_w = Boolean(raw.enable_w);
  const enable_z = Boolean(raw.enable_z);
  const asMat = (val: unknown): number[][] | undefined => {
    if (
      Array.isArray(val) &&
      val.length > 0 &&
      val.every(
        (r) =>
          Array.isArray(r) &&
          r.length === (val[0] as unknown[]).length &&
          r.length > 0 &&
          r.every((v) => typeof v === "number" && Number.isFinite(v)),
      )
    ) {
      return (val as number[][]).map((r) => [...r]);
    }
    return undefined;
  };
  return {
    enable_w,
    enable_z,
    ...(asMat(raw.Bw) ? { Bw: asMat(raw.Bw) } : {}),
    ...(asMat(raw.Dyw) ? { Dyw: asMat(raw.Dyw) } : {}),
    ...(asMat(raw.Cz) ? { Cz: asMat(raw.Cz) } : {}),
    ...(asMat(raw.Dzu) ? { Dzu: asMat(raw.Dzu) } : {}),
    ...(asMat(raw.Dzw) ? { Dzw: asMat(raw.Dzw) } : {}),
  };
}

export function formatDockObjectSummary(
  obj: RegisteredTypedObject,
  decimals = 3,
): string {
  const val = obj.value;
  const dtRaw = typeof val.dt === "number" ? val.dt : null;
  const domainStr = dtRaw !== null ? `dt=${dtRaw} s` : "contínuo";

  if (obj.kind === "TransferFunction") {
    const variable = typeof val.variable === "string" ? val.variable : "s";
    const polyOrder =
      typeof val.poly_order === "string" ? val.poly_order : "descending";
    const num = val.num as Array<Array<{ data?: number[] }>> | undefined;
    const den = val.den as Array<Array<{ data?: number[] }>> | undefined;
    const p = Array.isArray(num) ? num.length : 1;
    const m = Array.isArray(num?.[0]) ? num[0].length : 1;
    if (p === 1 && m === 1 && num?.[0]?.[0]?.data && den?.[0]?.[0]?.data) {
      const numStr = formatPolySummary(num[0][0].data, variable, polyOrder, decimals);
      const denStr = formatPolySummary(den[0][0].data, variable, polyOrder, decimals);
      const needsNumParens = num[0][0].data.filter((v) => Math.abs(v) > 1e-12).length > 1;
      const needsDenParens = den[0][0].data.filter((v) => Math.abs(v) > 1e-12).length > 1;
      const nFmt = needsNumParens ? `(${numStr})` : numStr;
      const dFmt = needsDenParens ? `(${denStr})` : denStr;
      return `G(${variable}) = ${nFmt} / ${dFmt} • ${domainStr}`;
    }
    return `TF ${p}×${m} • ${domainStr}`;
  }

  if (obj.kind === "StateSpace") {
    const matrices = val.matrices as Record<string, { shape?: number[] }> | undefined;
    const n = matrices?.A?.shape?.[0] ?? 0;
    const m = matrices?.B?.shape?.[1] ?? 0;
    const p = matrices?.C?.shape?.[0] ?? 0;
    const gen = extractGeneralizedChannels(val.provenance);
    const channels: string[] = [];
    if (gen?.enable_w) channels.push("w");
    if (gen?.enable_z) channels.push("z");
    const genTag = channels.length > 0 ? ` • Generalizada (${channels.join("/")})` : "";
    return `${n}×${m} SS (p=${p})${genTag} • ${domainStr}`;
  }

  if (obj.kind === "polytopic_uncertain") {
    const verts = Array.isArray(val.vertices) ? val.vertices : [];
    const v0 = verts[0] as Record<string, { shape?: number[] }> | undefined;
    const n = v0?.A?.shape?.[0] ?? 0;
    const m = v0?.B?.shape?.[1] ?? 0;
    const p = v0?.C?.shape?.[0] ?? 0;
    return `Politópico ${verts.length} vértices (${n}×${m}, p=${p}) • ${domainStr}`;
  }

  if (obj.kind === "ts_measured" || obj.kind === "ts_partially_observed") {
    const verts = Array.isArray(val.vertices) ? val.vertices : [];
    const v0 = verts[0] as Record<string, { shape?: number[] }> | undefined;
    const n = v0?.A?.shape?.[0] ?? 0;
    const m = v0?.B?.shape?.[1] ?? 0;
    const p = v0?.C?.shape?.[0] ?? 0;
    const premTag =
      obj.kind === "ts_partially_observed" ? "Premissa não medida" : "Premissas medidas";
    return `TS ${verts.length} regras (${n}×${m}, p=${p}) • ${premTag} • ${domainStr}`;
  }

  if (obj.kind === "Dataset") {
    const t = val.t as { shape?: number[] } | undefined;
    const u = val.u as { shape?: number[] } | undefined;
    const y = val.y as { shape?: number[] } | undefined;
    const nSamples = t?.shape?.[0] ?? 0;
    const m = u?.shape?.[1] ?? 1;
    const p = y?.shape?.[1] ?? 1;
    return `N=${nSamples} • ${m}×${p} • ${domainStr}`;
  }

  if (obj.kind === "IdentifiedModel") {
    const alg = typeof val.algorithm === "string" ? val.algorithm : "ID";
    const inner = val.model as Record<string, unknown> | undefined;
    const innerKind = typeof inner?.kind === "string" ? inner.kind : "Modelo";
    const innerDt = typeof inner?.dt === "number" ? inner.dt : dtRaw;
    const idDomain = innerDt !== null ? `dt=${innerDt} s` : "contínuo";
    return `${alg} → ${innerKind === "TransferFunction" ? "TF" : innerKind === "StateSpace" ? "SS" : innerKind} • ${idDomain}`;
  }

  return obj.summary;
}

interface DockCardInputs {
  typed: Pick<TypedObjectWorkspace, "getRegisteredObject">;
  decimals: number;
  datasets: readonly RegisteredTypedObject[];
  models: readonly RegisteredTypedObject[];
  dynamicCtrls: readonly RegisteredTypedObject[];
  pendingId: PendingIdentifiedModelState | null;
  showPendingId: boolean;
  selDataset: CanonicalObjectRef | null;
  selValDataset: CanonicalObjectRef | null;
  selFreq: CanonicalObjectRef | null;
  selTs: CanonicalObjectRef | null;
  activeLqrPlant: CanonicalStateSpaceModel;
  committedLqr: CommittedLqrSnapshot | null;
  lqrInvalidated: boolean;
  sisoMargins: SisoStabilityMarginsView | null;
  sisoGain: number;
}

export function renderWorkspaceDockCards({
  typed, decimals, datasets, models, dynamicCtrls, pendingId, showPendingId,
  selDataset, selValDataset, selFreq, selTs, activeLqrPlant, committedLqr,
  lqrInvalidated, sisoMargins, sisoGain,
}: DockCardInputs): { datasetsHtml: string; modelsHtml: string; controllersHtml: string } {
  const datasetsHtml =
    datasets.length === 0
      ? `<p class="dock-empty">Nenhuma série temporal carregada.</p>`
      : datasets
          .map((ds) => {
            const isTrain =
              selDataset?.id === ds.id && selDataset?.revision === ds.revision;
            const isVal =
              selValDataset?.id === ds.id && selValDataset?.revision === ds.revision;
            const badges = [
              isTrain ? `<span class="badge badge-exact">Treino</span>` : "",
              isVal ? `<span class="badge badge-sufficient">Holdout</span>` : "",
            ]
              .filter(Boolean)
              .join(" ");
            return [
              `<div class="dock-item" data-dock-item-key="${escapeHtml(ds.key)}">`,
              `<div class="dock-item-head">`,
              `<button type="button" class="dock-item-link" data-dock-action="inspect-object" data-object-key="${escapeHtml(ds.key)}" title="${escapeHtml(ds.id)}#r${ds.revision}">${renderDockCardTitleHtml(ds.id, ds.revision)}</button>`,
              badges,
              `<button type="button" class="touch-control btn-secondary btn-small dock-remove-btn" data-action="dock-remove-item" data-obj-id="${escapeHtml(ds.id)}" data-obj-rev="${ds.revision}" aria-label="Remover ${escapeHtml(ds.id)} revisão ${ds.revision}" title="Remover item">×</button>`,
              `</div>`,
              `<div class="dock-item-summary">${escapeHtml(formatDockObjectSummary(ds, decimals))}</div>`,
              `<div class="dock-item-actions">`,
              `<button type="button" class="touch-control btn-secondary btn-small" data-dock-action="route-identification" data-object-key="${escapeHtml(ds.key)}">→ Identificação</button>`,
              `</div>`,
              `</div>`,
            ].join("");
          })
          .join("");

  const pendingModelHtml = showPendingId && pendingId
    ? [
        `<div class="dock-item dock-item-pending" data-dock-item-key="pending-id">`,
        `<div class="dock-item-head">`,
        `<button type="button" class="dock-item-link" data-dock-action="inspect-pending-identified" data-object-key="pending-id" title="${escapeHtml(pendingId.model_ref.id)}#r${pendingId.model_ref.revision}">${renderDockCardTitleHtml(pendingId.model_ref.id, pendingId.model_ref.revision)}</button>`,
        `<span class="badge badge-approximate">Não validado em holdout</span>`,
        `</div>`,
        `<div class="dock-item-summary">${escapeHtml(pendingId.algorithm)} • aguardando validação</div>`,
        `<div class="dock-item-actions">`,
        `<button type="button" class="touch-control btn-secondary btn-small" data-dock-action="route-pending-siso" data-object-key="pending-id">→ SISO</button>`,
        `<button type="button" class="touch-control btn-secondary btn-small" data-dock-action="route-pending-lqr" data-object-key="pending-id">→ SS/LQR</button>`,
        `</div>`,
        `</div>`,
      ].join("")
    : "";

  const modelsHtml =
    models.length === 0 && !showPendingId
      ? `<p class="dock-empty">Nenhuma planta ou modelo na sessão.</p>`
      : pendingModelHtml +
        models
          .map((m) => {
            const isLqr =
              m.id === activeLqrPlant.id && m.revision === activeLqrPlant.revision;
            const isSiso =
              selFreq?.id === m.id && selFreq?.revision === m.revision;
            const isTsActive =
              selTs?.id === m.id && selTs?.revision === m.revision;
            const isTsKind = isTsModelKind(m.kind);
            const badges = [
              isLqr ? `<span class="badge badge-exact">Ativo LQR</span>` : "",
              isSiso ? `<span class="badge badge-sufficient">Ativo SISO</span>` : "",
              isTsActive ? `<span class="badge badge-stable">Ativo LMI/TS</span>` : "",
              m.kind === "IdentifiedModel"
                ? `<span class="badge badge-stable">Pronto para projeto</span>`
                : "",
            ]
              .filter(Boolean)
              .join(" ");

            const actionBtns: string[] = [];
            if (
              m.kind === "StateSpace" ||
              m.kind === "TransferFunction" ||
              m.kind === "IdentifiedModel"
            ) {
              actionBtns.push(
                `<button type="button" class="touch-control btn-secondary btn-small" data-dock-action="route-siso" data-object-key="${escapeHtml(m.key)}">→ SISO</button>`,
                `<button type="button" class="touch-control btn-secondary btn-small" data-dock-action="route-lqr" data-object-key="${escapeHtml(m.key)}">→ SS/LQR</button>`,
              );
            }
            if (m.kind === "StateSpace" || isTsKind) {
              actionBtns.push(
                `<button type="button" class="touch-control btn-secondary btn-small" data-action="dock-route-lmi" data-dock-action="dock-route-lmi" data-object-key="${escapeHtml(m.key)}">→ LMIs</button>`,
              );
            }
            if (
              isTsKind &&
              isPlainObject(m.value) &&
              isPlainObject(m.value.provenance) &&
              isPlainObject(m.value.provenance.ts_derivation)
            ) {
              actionBtns.push(
                `<button type="button" class="touch-control btn-secondary btn-small" data-action="dock-route-ts-modeling" data-dock-action="dock-route-ts-modeling" data-object-key="${escapeHtml(m.key)}">→ Receita TS</button>`,
              );
            }
            if (
              m.kind === "TransferFunction" ||
              m.kind === "StateSpace" ||
              isTsKind
            ) {
              actionBtns.push(
                `<button type="button" class="touch-control btn-secondary btn-small" data-action="dock-edit-plant" data-dock-action="dock-edit-plant" data-object-key="${escapeHtml(m.key)}">Editar</button>`,
              );
            }
            const actionsHtml = actionBtns.join("");

            const isRegistered = typed.getRegisteredObject({ id: m.id, revision: m.revision }) !== null;
            const removeBtnHtml = isRegistered
              ? `<button type="button" class="touch-control btn-secondary btn-small dock-remove-btn" data-action="dock-remove-item" data-obj-id="${escapeHtml(m.id)}" data-obj-rev="${m.revision}" aria-label="Remover ${escapeHtml(m.id)} revisão ${m.revision}" title="Remover item">×</button>`
              : "";
            return [
              `<div class="dock-item" data-dock-item-key="${escapeHtml(m.key)}">`,
              `<div class="dock-item-head">`,
              `<button type="button" class="dock-item-link" data-dock-action="inspect-object" data-object-key="${escapeHtml(m.key)}" title="${escapeHtml(m.id)}#r${m.revision}">${renderDockCardTitleHtml(m.id, m.revision)}</button>`,
              badges,
              removeBtnHtml,
              `</div>`,
              `<div class="dock-item-summary">${escapeHtml(formatDockObjectSummary(m, decimals))}</div>`,
              actionsHtml ? `<div class="dock-item-actions">${actionsHtml}</div>` : "",
              `</div>`,
            ].join("");
          })
          .join("");

  const ctrlCards: string[] = [];
  if (committedLqr?.K) {
    const kFmt = formatMatrixDisplay(
      committedLqr.K.data,
      committedLqr.K.shape[0] ?? 1,
      committedLqr.K.shape[1] ?? committedLqr.K.data.length,
      decimals,
    )
      .map((row) => `[${row.join(", ")}]`)
      .join("; ");
    const statusBadge = lqrInvalidated
      ? `<span class="badge badge-approximate">Desatualizado</span>`
      : `<span class="badge badge-exact">Confirmado</span>`;
    const ctrlId = committedLqr.controller_ref?.id ?? `K_lqr_r${committedLqr.project_revision}`;
    const signLabel = committedLqr.feedback_sign === "negative" ? "u = -Kx" : "u = +Kx";
    ctrlCards.push(
      [
        `<div class="dock-item" data-dock-item-key="ctrl-lqr">`,
        `<div class="dock-item-head"><strong class="dock-item-title-block" title="${escapeHtml(ctrlId)}">${renderDockCardTitleHtml(ctrlId, null)}</strong> ${statusBadge}</div>`,
        `<div class="dock-item-summary">K = ${escapeHtml(kFmt)} • ${escapeHtml(signLabel)}</div>`,
        `<div class="dock-item-actions">`,
        `<button type="button" class="touch-control btn-secondary btn-small" data-dock-action="focus-lqr-controller">→ SS/LQR</button>`,
        `</div>`,
        `</div>`,
      ].join(""),
    );
  }
  if (sisoMargins !== null || sisoGain !== 1.0) {
    const stabBadge =
      sisoMargins?.closed_loop_stable === true
        ? `<span class="badge badge-exact">MF Estável</span>`
        : sisoMargins?.closed_loop_stable === false
          ? `<span class="badge badge-experimental">MF Instável</span>`
          : `<span class="badge badge-sufficient">SISO</span>`;
    ctrlCards.push(
      [
        `<div class="dock-item" data-dock-item-key="ctrl-siso">`,
        `<div class="dock-item-head"><strong>Compensador C(s)</strong> ${stabBadge}</div>`,
        `<div class="dock-item-summary">Ganho K = ${escapeHtml(formatNumericDisplay(sisoGain, decimals))}</div>`,
        `<div class="dock-item-actions">`,
        `<button type="button" class="touch-control btn-secondary btn-small" data-dock-action="focus-siso-controller">→ SISO</button>`,
        `</div>`,
        `</div>`,
      ].join(""),
    );
  }
  for (const dynCtrl of dynamicCtrls) {
    const isTsObserver =
      dynCtrl.kind === "DynamicController" &&
      isPlainObject(dynCtrl.value.provenance) &&
      isPlainObject(dynCtrl.value.provenance.ts_observer);
    const tsObserverMeta = isPlainObject(dynCtrl.value.provenance) &&
      isPlainObject(dynCtrl.value.provenance.ts_observer) ? dynCtrl.value.provenance.ts_observer : null;
    const observerExperimental = isTsObserver && tsObserverMeta?.perturbation_coverage !== "analytic_interval";
    const isNonlinear = dynCtrl.kind === "NonlinearDynamicController";
    const isTsComposite = isNonlinear || (dynCtrl.kind === "DynamicController" && isCompositeTsController(dynCtrl.value));
    const isLtiObserver =
      !isTsObserver && !isTsComposite &&
      dynCtrl.kind === "DynamicController" &&
      dynCtrl.value.interconnection_scheme === "observer_based";
    const ctrlBadge =
      isNonlinear ? "PDC + Observador TS · não linear" : isTsComposite ? "PDC + Observador TS"
      : dynCtrl.kind === "PDCController"
        ? "PDC (K[i])"
        : isTsObserver
          ? (observerExperimental ? "Observador TS (L[i]) · cobertura não certificada" : "Observador TS (L[i])")
          : isLtiObserver
            ? "Observador (L)"
            : dynCtrl.kind === "StateFeedbackController"
              ? "Realim. Estados (K)"
              : "LQG / Dinâmico";
    const ctrlAction =
      isTsComposite ? "inspect-object"
      : dynCtrl.kind === "PDCController" || isTsObserver || isLtiObserver
        ? "focus-lmi-controller"
        : "focus-lqr-controller";
    const ctrlActionLabel =
      isTsComposite ? "Inspecionar composição"
      : dynCtrl.kind === "PDCController"
        ? "→ LMI/PDC"
        : isTsObserver
          ? "→ LMI/Obs. TS"
          : isLtiObserver
            ? "→ LMI/SS"
            : "→ SS/LQR";
    ctrlCards.push(
      [
        `<div class="dock-item" data-dock-item-key="${escapeHtml(dynCtrl.key)}">`,
        `<div class="dock-item-head">`,
        `<button type="button" class="dock-item-link" data-dock-action="inspect-object" data-object-key="${escapeHtml(dynCtrl.key)}" title="${escapeHtml(dynCtrl.id)}#r${dynCtrl.revision}">${renderDockCardTitleHtml(dynCtrl.id, dynCtrl.revision)}</button>`,
        `<span class="badge ${isTsComposite || observerExperimental ? "badge-experimental" : "badge-exact"}">${escapeHtml(ctrlBadge)}</span>`,
        `<button type="button" class="touch-control btn-secondary btn-small dock-remove-btn" data-action="dock-remove-item" data-obj-id="${escapeHtml(dynCtrl.id)}" data-obj-rev="${dynCtrl.revision}" aria-label="Remover ${escapeHtml(dynCtrl.id)} revisão ${dynCtrl.revision}" title="Remover item">×</button>`,
        `</div>`,
        `<div class="dock-item-summary">${escapeHtml(dynCtrl.summary)}</div>`,
        `<div class="dock-item-actions">`,
        `<button type="button" class="touch-control btn-secondary btn-small" data-dock-action="${escapeHtml(ctrlAction)}">${escapeHtml(ctrlActionLabel)}</button>`,
        isCandidateController(dynCtrl)
          ? `<button type="button" class="touch-control btn-secondary btn-small" data-experiment-controller-key="${escapeHtml(dynCtrl.key)}">Comparar em ensaio</button>`
          : "",
        isLoopController(dynCtrl)
          ? `<button type="button" class="touch-control btn-secondary btn-small" data-loop-controller-key="${escapeHtml(dynCtrl.key)}">Ver malha fechada</button>`
          : "",

        `</div>`,
        `</div>`,
      ].join(""),
    );
  }
  const controllersHtml =
    ctrlCards.length > 0
      ? ctrlCards.join("")
      : `<p class="dock-empty">Nenhum controlador confirmado ainda.</p>`;

  return { datasetsHtml, modelsHtml, controllersHtml };
}
