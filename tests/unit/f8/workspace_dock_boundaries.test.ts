import assert from "node:assert/strict";
import { test } from "node:test";
import { createDoubleIntegratorPlant } from "../../../web/features/lqr_workspace.ts";
import type { RegisteredTypedObject, TypedObjectWorkspace } from "../../../web/features/typed_workspace.ts";
import type { ControlLabShell } from "../../../web/app/shell.ts";
import { runWorkspaceDockAction } from "../../../web/app/workspace_dock_actions.ts";
import { collectDockModelsAndPlants, findDockObjectByKey, listDockInterconnectCandidates } from "../../../web/app/workspace_dock_selection.ts";
import { formatDockObjectSummary, renderWorkspaceDockCards } from "../../../web/app/workspace_dock_presentation.ts";

function object(id: string, revision: number, kind: RegisteredTypedObject["kind"], value: Record<string, unknown> = {}): RegisteredTypedObject {
  return { id, revision, key: `${id}#${revision}`, kind, value, summary: "", persisted: false, source: "manual", registered_at: "" };
}

test("Dock selection deduplicates the revision key, prefers registered lookup, and excludes non-actuating observers", () => {
  const plant1 = object("plant", 1, "StateSpace");
  const plant2 = object("plant", 2, "StateSpace");
  const registered = { ...plant1, persisted: true };
  const ts = object("model", 2, "ts_measured");
  const pdc = object("pdc", 3, "PDCController");
  const observation = object("obs", 2, "DynamicController", {
    interconnection_scheme: "observer_based",
    provenance: { ts_observer: {} },
    ports: { outputs: [{ role: "u" }] },
  });
  const feedback = object("closed", 3, "DynamicController", { ports: { outputs: [{ role: "u" }] } });
  const items = [registered, observation, pdc, feedback];
  const typed: Pick<TypedObjectWorkspace, "listRegisteredObjects" | "listSelectableObjectsForRole"> = {
    listRegisteredObjects: (kinds) => items.filter((item) => !kinds || kinds.includes(item.kind)),
    listSelectableObjectsForRole: (role) => role === "statespacePlant" ? [plant1, plant2]
      : role === "tsModel" ? [ts] : [plant1, plant2],
  };
  assert.deepEqual(collectDockModelsAndPlants(typed), [plant1, plant2, ts]);
  assert.equal(findDockObjectByKey(typed, plant1.key), registered);
  assert.equal(findDockObjectByKey(typed, plant2.key), plant2);
  assert.deepEqual(listDockInterconnectCandidates(typed, false), [plant1, plant2]);
  assert.deepEqual(listDockInterconnectCandidates(typed, true), [plant1, plant2, pdc, feedback]);
});

test("Dock route dispatch passes the exact historical TS revision", async () => {
  const model = object("plant", 2, "ts_measured");
  const calls: unknown[][] = [];
  const shell = {
    getTypedWorkspace: () => ({
      listRegisteredObjects: () => [model],
      selectRef: (...opts: unknown[]) => calls.push(opts),
    }),
    getLqrWorkspace: () => ({}),
    getIdentificationWorkspace: () => ({}),
    switchTab: (...opts: unknown[]) => calls.push(opts),
    presentError: (err: unknown) => { throw err; },
  } as unknown as ControlLabShell;
  await runWorkspaceDockAction({
    shell,
    onRouteToLmi: (key) => calls.push([key]),
    openEditSystemModal: () => undefined,
  }, "dock-route-lmi", model.key);
  assert.deepEqual(calls, [
    ["tsModel", { id: "plant", revision: 2 }, { allowHistoricalDowngrade: true }],
    ["plant#2"], ["optimization_lmi"],
  ]);
});

test("Dock card preparation retains escaped labels and localized summary separately from insertion", () => {
  const model = object("Planta <exemplo> &", 2, "TransferFunction", {
    variable: "z", dt: 0.5, num: [[{ data: [0.125] }]], den: [[{ data: [1, -0.25] }]],
  });
  assert.equal(formatDockObjectSummary(model, 3), "G(z) = 0,125 / (z - 0,250) • dt=0.5 s");
  const { modelsHtml } = renderWorkspaceDockCards({
    typed: { getRegisteredObject: () => model }, decimals: 3, datasets: [], models: [model],
    dynamicCtrls: [], pendingId: null, showPendingId: false, selDataset: null, selValDataset: null,
    selFreq: { id: model.id, revision: model.revision }, selTs: null,
    activeLqrPlant: createDoubleIntegratorPlant(), committedLqr: null, lqrInvalidated: false,
    sisoMargins: null, sisoGain: 1,
  });
  assert.ok(modelsHtml.includes("Planta &lt;exemplo&gt; &amp;#r2"));
  assert.ok(!modelsHtml.includes("Planta <exemplo>"));
  assert.ok(modelsHtml.includes("Ativo SISO"));
  assert.ok(modelsHtml.includes('data-dock-action="route-siso"'));
});
