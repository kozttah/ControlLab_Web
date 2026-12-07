/** Invariants shared by IndexedDB and Worker cache for replayable archives. */
import { computeCanonicalSha256, ControlLabBridgeError } from "../bridge/protocol.ts";

export function isReplayArchiveKind(kind: unknown): boolean {
  return kind === "ExperimentDefinition" || kind === "ExperimentResult";
}

export function assertReplayArchiveRevision(
  id: string,
  revision: number,
  kind: string | undefined,
  value: Record<string, unknown>,
  existing?: { kind: string; value: Record<string, unknown> } | null,
): void {
  if (!isReplayArchiveKind(kind) && !isReplayArchiveKind(value.kind) &&
      !isReplayArchiveKind(existing?.kind) && !isReplayArchiveKind(existing?.value.kind)) return;
  if (!isReplayArchiveKind(value.kind) || (kind !== undefined && kind !== value.kind) ||
      value.id !== id || value.revision !== revision || !Number.isSafeInteger(revision) || revision < 0) {
    throw new ControlLabBridgeError("VALIDATION_ERROR", "Identidade ou revisão do arquivo de ensaio divergente.");
  }
  if (existing && (existing.kind !== value.kind || computeCanonicalSha256(existing.value) !== computeCanonicalSha256(value))) {
    throw new ControlLabBridgeError("VALIDATION_ERROR", "A revisão arquivada do ensaio é imutável; gere outra revisão.");
  }
}

interface SourceRecord {
  kind: string;
  value: Record<string, unknown>;
}

const isExperimentPlant = (kind: unknown): boolean => kind === "StateSpace" || kind === "TransferFunction";

export function isReplaySourceChange(kind: string, value: Record<string, unknown>, existing?: SourceRecord | null): existing is SourceRecord {
  return !!existing && (isExperimentPlant(existing.kind) || existing.kind === "DynamicController") &&
    (kind !== existing.kind || computeCanonicalSha256(existing.value) !== computeCanonicalSha256(value));
}

/** Only replay inputs, not provenance or unrelated registered revisions, are pinned. */
export function experimentPinsSource(
  definition: SourceRecord, id: string, revision: number, kind: string,
): boolean {
  if (definition.kind !== "ExperimentDefinition") return false;
  const matches = (ref: unknown): boolean => {
    if (typeof ref !== "object" || ref === null || Array.isArray(ref)) return false;
    const candidate = ref as Record<string, unknown>;
    return candidate.id === id && candidate.revision === revision && candidate.kind === kind;
  };
  const { plant_ref, scenarios, controller_refs } = definition.value;
  return (isExperimentPlant(kind) && (matches(plant_ref) || (Array.isArray(scenarios) && scenarios.some(
    scenario => typeof scenario === "object" && scenario !== null && matches(scenario.plant_ref),
  )))) || (kind === "DynamicController" && Array.isArray(controller_refs) && controller_refs.some(matches));
}

export function assertReplaySourceRevision(
  id: string, revision: number, kind: string, definitions: Iterable<SourceRecord>,
): void {
  for (const definition of definitions) {
    if (!experimentPinsSource(definition, id, revision, kind)) continue;
    throw new ControlLabBridgeError("VALIDATION_ERROR", "A revisão usada por um ensaio arquivado é imutável; gere outra revisão.");
  }
}

/** An inline snapshot is valid for a standalone run, but cannot replace an archive's inputs. */
export function assertArchivedExperimentPayload(
  payload: Record<string, unknown>, archived: SourceRecord, sources: Iterable<SourceRecord>,
): void {
  if (archived.kind !== "ExperimentDefinition") return;
  if (computeCanonicalSha256(archived.value) !== computeCanonicalSha256(payload.experiment)) {
    throw new ControlLabBridgeError("VALIDATION_ERROR", "A definição do ensaio arquivado é imutável.");
  }
  const records = Array.from(sources);
  for (const key of ["plants", "controllers"]) {
    const values = payload[key];
    if (!Array.isArray(values)) continue;
    for (const value of values) {
      if (typeof value !== "object" || value === null || typeof value.id !== "string" ||
          typeof value.revision !== "number" || typeof value.kind !== "string" ||
          (key === "plants" ? !isExperimentPlant(value.kind) : value.kind !== "DynamicController") ||
          !experimentPinsSource(archived, value.id, value.revision, value.kind)) continue;
      const kind = value.kind;
      const source = records.find(record => record.kind === kind && record.value.id === value.id &&
        record.value.revision === value.revision);
      if (!source || isReplaySourceChange(kind, value, source)) {
        throw new ControlLabBridgeError("VALIDATION_ERROR", "O objeto inline não coincide com a revisão usada pelo ensaio arquivado.");
      }
    }
  }
}
