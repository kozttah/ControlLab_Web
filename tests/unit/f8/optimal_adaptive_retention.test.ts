import assert from "node:assert/strict";
import test from "node:test";
import { adaptiveStopNotice } from "../../../web/features/optimal_control/adaptive_status.ts";

const stopped = {
  status: "partial", adaptive_status: "numerical_inconclusive", policy_status: "converged",
  adaptive_policy_level: 12, adaptive_failed_level: 13, adaptive_failed_stage: "indicators",
  adaptive_numerical_reason: "A cobertura do indicador não pôde ser confirmada.",
};

test("falha tardia identifica o nível tentado e a política preservada sem declarar convergência adaptativa", () => {
  const notice = adaptiveStopNotice(stopped, true);
  assert.equal(notice?.retained, true);
  assert.match(notice?.heading ?? "", /inconclusivo.*numérica/u);
  assert.match(notice?.detail ?? "", /nível 13, etapa de cálculo dos indicadores adaptativos/u);
  assert.match(notice?.detail ?? "", /último nível completo \(12\).*critério adaptativo geral não foi atendido/u);
  assert.match(notice?.detail ?? "", /simular.*nesta sessão.*nível interrompido não foi usado/u);
});

test("sem token válido, não promete simulação nem recorre a nível incompleto", () => {
  assert.match(adaptiveStopNotice(stopped, false)?.detail ?? "", /Recalcule a política/u);
  assert.doesNotMatch(adaptiveStopNotice(stopped, false)?.detail ?? "", /É possível inspecionar e simular/u);
  for (const patch of [{policy_status:"policy_iteration_limit"},{adaptive_policy_level:13},{adaptive_policy_level:-1}]) {
    const notice = adaptiveStopNotice({...stopped,...patch}, true);
    assert.equal(notice?.retained,false);
    assert.doesNotMatch(notice?.detail ?? "", /foi preservada|É possível inspecionar/u);
  }
});

test("limites existentes e arquivos legados não ganham aviso numérico inventado", () => {
  for (const status of ["refinement_limit","resource_limit","mesh_resolution","policy_partial","cancelled"]) {
    assert.equal(adaptiveStopNotice({status:"partial",adaptive_status:status},false),undefined);
  }
  assert.equal(adaptiveStopNotice({...stopped,status:"converged"},true),undefined);
  const limit=adaptiveStopNotice({...stopped,adaptive_status:"resource_limit"},true);
  assert.match(limit?.heading??"",/limite de recursos/u);
  assert.equal(limit?.retained,true);
  assert.doesNotMatch(limit?.detail??"",/Diagnóstico do motor/u);
});
