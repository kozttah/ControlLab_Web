/** Dock action dispatch, separate from event binding and presentation. */
import type { CanonicalStateSpaceModel } from "../features/lqr_workspace.ts";
import { isTsModelKind, type CanonicalObjectRef } from "../features/typed_workspace.ts";
import type { ControlLabShell } from "./shell.ts";
import { findDockObjectByKey } from "./workspace_dock_selection.ts";

export interface DockInspectTarget {
  key: string;
  label: string;
  value: unknown;
}

interface DockActionContext {
  shell: ControlLabShell;
  onInspectObject?: (target: DockInspectTarget) => void;
  onRouteToLmi?: (refKey: string) => void;
  onRouteToTsModeling?: (refKey: string) => void;
  openEditSystemModal: (refKey: string) => void;
}

export async function runWorkspaceDockAction(
  context: DockActionContext,
  action: string,
  objectKey: string | null,
): Promise<void> {
  const { shell, onInspectObject, onRouteToLmi, onRouteToTsModeling, openEditSystemModal } = context;
  const typed = shell.getTypedWorkspace();
  const lqr = shell.getLqrWorkspace();
  const idWs = shell.getIdentificationWorkspace();

  try {
    if (action === "focus-lqr-controller") {
      shell.switchTab("statespace");
      return;
    }
    if (action === "focus-siso-controller") {
      shell.switchTab("siso_frequency");
      return;
    }
    if (action === "focus-lmi-controller") {
      shell.switchTab("optimization_lmi");
      return;
    }
    if (!objectKey) return;

    if (action === "inspect-pending-identified") {
      const pending = typed.getPendingIdentifiedModel();
      if (pending) {
        onInspectObject?.({
          key: `pending:${pending.model_ref.id}#${pending.model_ref.revision}`,
          label: `${pending.model_ref.id}#r${pending.model_ref.revision} (IdentifiedModel)`,
          value: pending.model,
        });
      }
      return;
    }

    if (action === "route-pending-siso") {
      await idWs.reuseIdentifiedModel({
        targetKind: "native",
        registerIdentifiedIfPending: true,
        registerDerived: true,
        applyToDestination: "siso_frequency",
      });
      return;
    }

    if (action === "route-pending-lqr") {
      await idWs.reuseIdentifiedModel({
        targetKind: "StateSpace",
        registerIdentifiedIfPending: true,
        registerDerived: true,
        applyToDestination: "lqr",
      });
      return;
    }

    const obj = findDockObjectByKey(typed, objectKey);
    if (!obj) return;
    const ref: CanonicalObjectRef = { id: obj.id, revision: obj.revision };

    if (action === "inspect-object") {
      onInspectObject?.({
        key: `obj:${obj.key}`,
        label: `${obj.id}#r${obj.revision} (${obj.kind})`,
        value: obj.value,
      });
      return;
    }

    if (action === "dock-edit-plant") {
      openEditSystemModal(obj.key);
      return;
    }

    if (action === "dock-route-lmi") {
      if (isTsModelKind(obj.kind)) {
        typed.selectRef("tsModel", ref, { allowHistoricalDowngrade: true });
      } else if (obj.kind === "StateSpace") {
        typed.selectRef("statespacePlant", ref, { allowHistoricalDowngrade: true });
      }
      onRouteToLmi?.(obj.key);
      shell.switchTab("optimization_lmi");
      return;
    }

    if (action === "dock-route-ts-modeling" && isTsModelKind(obj.kind)) {
      typed.selectRef("tsModel", ref, { allowHistoricalDowngrade: true });
      shell.switchTab("ts_modeling");
      onRouteToTsModeling?.(obj.key);
      return;
    }

    if (action === "route-identification" && obj.kind === "Dataset") {
      typed.selectRef("dataset", ref, { allowHistoricalDowngrade: true });
      shell.switchTab("identification");
      return;
    }

    if (action === "route-siso") {
      if (obj.kind === "TransferFunction" || obj.kind === "StateSpace") {
        typed.selectRef("frequencyPlant", ref, { allowHistoricalDowngrade: true });
        shell.switchTab("siso_frequency");
      } else if (obj.kind === "IdentifiedModel") {
        await typed.reuseModel({ sourceRef: ref, targetKind: "native" });
        await typed.registerPendingDerivedModel({ selectCompatible: true });
        shell.switchTab("siso_frequency");
      }
      return;
    }

    if (action === "route-lqr") {
      if (obj.kind === "StateSpace") {
        lqr.updatePlant(structuredClone(obj.value) as unknown as CanonicalStateSpaceModel);
        shell.switchTab("statespace");
      } else if (obj.kind === "TransferFunction" || obj.kind === "IdentifiedModel") {
        await typed.reuseModel({ sourceRef: ref, targetKind: "StateSpace" });
        await typed.registerPendingDerivedModel({ selectCompatible: true });
        shell.applySelectedPlantToLqr();
        shell.switchTab("statespace");
      }
    }
  } catch (err: unknown) {
    shell.presentError(err);
  }
}
