/** Workspace role selections and compatible interconnection candidates. */
import { isPlainObject } from "../bridge/protocol.ts";
import { isTsModelKind, type RegisteredTypedObject, type TypedObjectWorkspace } from "../features/typed_workspace.ts";

export function isCompositeTsController(raw: Record<string, unknown>): boolean {
  return isPlainObject(raw.provenance) && isPlainObject(raw.provenance.ts_observer_pdc_composite);
}

export function isRegisteredTsObserver(obj: RegisteredTypedObject): boolean {
  const raw = obj.value;
  return obj.kind === "DynamicController" && raw.interconnection_scheme === "observer_based" &&
    isPlainObject(raw.provenance) && isPlainObject(raw.provenance.ts_observer) && !isCompositeTsController(raw);
}

export function collectDockModelsAndPlants(typed: Pick<TypedObjectWorkspace, "listSelectableObjectsForRole">): RegisteredTypedObject[] {
  const byKey = new Map<string, RegisteredTypedObject>();
  for (const role of ["statespacePlant", "frequencyPlant", "tsModel", "reuseSource"] as const) {
    for (const item of typed.listSelectableObjectsForRole(role)) {
      if (!byKey.has(item.key)) {
        byKey.set(item.key, item);
      }
    }
  }
  return Array.from(byKey.values());
}

export function findDockObjectByKey(typed: Pick<TypedObjectWorkspace, "listRegisteredObjects" | "listSelectableObjectsForRole">, key: string): RegisteredTypedObject | null {
  for (const item of typed.listRegisteredObjects()) {
    if (item.key === key) return item;
  }
  for (const item of collectDockModelsAndPlants(typed)) {
    if (item.key === key) return item;
  }
  return null;
}

export function listDockInterconnectCandidates(typed: Pick<TypedObjectWorkspace, "listRegisteredObjects" | "listSelectableObjectsForRole">, includeControllers: boolean): RegisteredTypedObject[] {
  const models = collectDockModelsAndPlants(typed).filter(
    (m) => m.kind === "StateSpace" || m.kind === "TransferFunction",
  );
  if (!includeControllers) return models;
  const hasTsPlants = collectDockModelsAndPlants(typed).some((m) => isTsModelKind(m.kind));
  const ctrls = typed
    .listRegisteredObjects([
      "DynamicController",
      "StateFeedbackController",
      ...(hasTsPlants ? (["PDCController"] as const) : []),
    ])
    .filter((ctrl) => {
      if (ctrl.kind !== "DynamicController") return true;
      if (isCompositeTsController(ctrl.value) ||
          (isPlainObject(ctrl.value.provenance) && isPlainObject(ctrl.value.provenance.ts_observer))) {
        return false;
      }
      const ports = isPlainObject(ctrl.value.ports) ? ctrl.value.ports : null;
      const outputs = ports && Array.isArray(ports.outputs) ? ports.outputs : null;
      if (outputs && outputs.length > 0) {
        return outputs.some(
          (p) => isPlainObject(p) && (p.role === "u" || p.name === "u"),
        );
      }
      return ctrl.value.interconnection_scheme !== "observer_based";
    });
  const byKey = new Map<string, RegisteredTypedObject>();
  for (const item of [...models, ...ctrls]) {
    if (!byKey.has(item.key)) byKey.set(item.key, item);
  }
  return Array.from(byKey.values());
}
