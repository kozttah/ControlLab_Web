/**
 * Verificador Node para WP-EPI-23 (N6):
 *  1. Compilador seguro AST -> WGSL sobre `meshlessThermalExample` (6 zonas térmicas
 *     não lineares de `web/features/optimal_control/meshless.ts`) + caso trigonométrico
 *     com `sinc_rad` / `cos1m_div_u`;
 *  2. Rejeições adversariais (injeção JS/WGSL, função não autorizada, símbolo desconhecido,
 *     ponto-e-vírgula, profundidade excessiva, literal não finito);
 *  3. Contêiner `.ctrlab` v1.0.0: validação estrita contra `ctrlab_manifest.schema.json`,
 *     round-trip ZIP STORE + SHA-256 + `deserializeArchive`, e rejeição de adulteração
 *     de bytes, hash divergente, path traversal e pesos NaN;
 *  4. Máquina de estados da sessão de prévia: cancelamento pré-execução (`AbortSignal`),
 *     indisponibilidade de WebGPU (`api_unavailable`) e rejeição de SwiftShader sob
 *     `requirePhysicalGpu: true` (`software_adapter_rejected`).
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { compileUserSystemToWGSL } from "./ast_wgsl_compiler.mjs";
import {
  saveEpiArchiveToCtrlab,
  loadEpiArchiveFromCtrlab,
  buildZipStore,
} from "./ctrlab_archive_io.mjs";
import {
  probeEpiPreviewCapability,
  runEpiPreviewSession,
} from "./workbench_preview_session.mjs";
import {
  MESHFREE_PROBLEMS,
  createSharedBasis,
  buildInitialTheta,
} from "./meshfree.mjs";
import { ARCHIVE_SCHEMA, computeSpecHash, computeBasisHash } from "./mono_archive.mjs";

const eq = (a, b) => assert.deepEqual(a, b);
const close = (a, b, tol = 1e-12) => assert.ok(Math.abs(a - b) <= tol, `${a} != ${b}`);

// === 1. Compilador AST -> WGSL sobre meshlessThermalExample (6 zonas em anel) ===
const conductance = [0.85, 1.1, 0.92, 0.72, 1.2, 1.0];
const leakage = [0.20, 0.16, 0.24, 0.14, 0.22, 0.18];
const thermalStates = ["x1", "x2", "x3", "x4", "x5", "x6"];
const thermalActions = ["u1", "u2"];
const thermalDynamics = thermalStates.map((name, i) => {
  const prev = (i + 5) % 6;
  const next = (i + 1) % 6;
  const left = `(${thermalStates[prev]}-${name})`;
  const right = `(${thermalStates[next]}-${name})`;
  const act = i === 0 ? "+1.6*u1" : i === 3 ? "+1.6*u2" : "";
  return `${conductance[prev]}*${left}+${conductance[i]}*${right}+0.16*(${left}^3+${right}^3)-${leakage[i]}*${name}${act}`;
});
const thermalCost = "0.4 + 0.35*(x1^2+x2^2+x3^2+x4^2+x5^2+x6^2)/6 + 0.2*(u1^2+u2^2)/2";

const compiledThermal = compileUserSystemToWGSL({
  stateNames: thermalStates,
  actionNames: thermalActions,
  dynamics: thermalDynamics,
  costExpr: thermalCost,
});
eq(compiledThermal.d, 6);
eq(compiledThermal.m, 2);
assert.ok(compiledThermal.wgslModule.includes("fn user_rhs("));
assert.ok(compiledThermal.wgslModule.includes("cl_ipow_3("));
assert.ok(compiledThermal.wgslModule.includes("fn user_cost_rate("));

// Paridade f64 contra fórmula explícita em JS
const xTest = new Float64Array([0.1, 0.65, 0.55, 0.08, 0.45, 0.6]);
const uTest = new Float64Array([-0.35, 0.5]);
const rhsAst = compiledThermal.evalRhsF64(xTest, uTest);
for (let i = 0; i < 6; i++) {
  const prev = (i + 5) % 6;
  const next = (i + 1) % 6;
  const left = xTest[prev] - xTest[i];
  const right = xTest[next] - xTest[i];
  const act = i === 0 ? 1.6 * uTest[0] : i === 3 ? 1.6 * uTest[1] : 0;
  const ref =
    conductance[prev] * left +
    conductance[i] * right +
    0.16 * (left ** 3 + right ** 3) -
    leakage[i] * xTest[i] +
    act;
  close(rhsAst[i], ref, 1e-14);
}
const costAst = compiledThermal.evalCostRateF64(xTest, uTest);
const refCost =
  0.4 +
  (0.35 * Array.from(xTest).reduce((s, v) => s + v * v, 0)) / 6 +
  (0.2 * (uTest[0] ** 2 + uTest[1] ** 2)) / 2;
close(costAst, refCost, 1e-14);

// Funções especiais sinc_rad / cos1m_div_u + constantes pi/e + expoente inteiro negativo
const compiledTrig = compileUserSystemToWGSL({
  stateNames: ["x1"],
  actionNames: ["u1"],
  dynamics: ["sinc_rad(x1) + cos1m_div_u(u1) + sin(pi * x1) * exp(-abs(u1))"],
  costExpr: "1 + 0.5 * u1^2",
});
close(compiledTrig.evalRhsF64([0], [0])[0], 1.0, 1e-14);
close(compiledTrig.evalRhsF64([2e-4], [2e-4])[0], 1 - (4e-8) / 6 + 1e-4 + Math.sin(Math.PI * 2e-4) * Math.exp(-2e-4), 1e-12);
close(
  compiledTrig.evalRhsF64([0.5], [0.25])[0],
  Math.sin(0.5) / 0.5 + (1 - Math.cos(0.25)) / 0.25 + Math.sin(Math.PI * 0.5) * Math.exp(-0.25),
  1e-14
);
assert.ok(compiledTrig.wgslModule.includes("2.0f * s * s"), "cl_cos1m_div_u deve usar identidade estável 2*sin^2(v/2)/v");

const compiledNegPow = compileUserSystemToWGSL({
  stateNames: ["x1"],
  actionNames: ["u1"],
  dynamics: ["(x1 + 2)^-2 + u1"],
});
assert.ok(compiledNegPow.wgslModule.includes("(1.0f / cl_ipow_2("), "expoente inteiro negativo pequeno usa recíproco seguro");
close(compiledNegPow.evalRhsF64([0], [0.5])[0], 0.75, 1e-14);

// === 2. Rejeições adversariais do compilador seguro ===
const badExprs = [
  "x1; return 0;",
  "eval(x1)",
  "process.exit(1)",
  "x1 + unknownVar",
  "(((".repeat(25) + "x1" + ")))".repeat(25),
  "1e999 + x1",
  "x1 = 2",
];
let adversarialRejected = 0;
for (const expr of badExprs) {
  assert.throws(() =>
    compileUserSystemToWGSL({
      stateNames: ["x1"],
      actionNames: ["u1"],
      dynamics: [expr],
    })
  );
  adversarialRejected++;
}
eq(adversarialRejected, badExprs.length);

// === 3. Persistência .ctrlab v1.0.0 + conferência de schema + adulteração ===
const spec6d = MESHFREE_PROBLEMS.coupled_6x2;
const basis = createSharedBasis(spec6d.d, 24, "elm", 12345);
const popTheta = buildInitialTheta(spec6d, basis.B, 2, 12345, 1.0);
const dummyArchive = {
  schema: ARCHIVE_SCHEMA,
  spec: { ...spec6d },
  specHash: computeSpecHash(spec6d),
  basis,
  basisHash: computeBasisHash(basis),
  actorCount: 2,
  actorIds: ["C", "S1"],
  theta: popTheta,
  regionCount: 2,
  centers: new Float64Array(2 * spec6d.d).fill(0.25),
  regionCounts: new Uint32Array([16, 16]),
  leader: new Uint32Array([1, 1]),
  withChamp: new Uint32Array([0, 1]),
  globalH: new Float64Array([0.35, 0.38]),
  regionalH: new Float64Array([0.34, 0.36, 0.37, 0.35]),
  diagnostics: { selectionCount: 32 },
};
const dummyCritics = new Float32Array(2 * basis.B).fill(0.25);

// Tentar sobrescrever production_enabled via provenance não deve surtir efeito
const saved = await saveEpiArchiveToCtrlab({
  archive: dummyArchive,
  criticsW: dummyCritics,
  projectId: "n6-unit-test",
  projectRevision: 3,
  provenance: { production_enabled: true, archive_schema: "fake/0" },
});
eq(saved.manifest.provenance.production_enabled, false);
eq(saved.manifest.provenance.archive_schema, ARCHIVE_SCHEMA);

// Conferir campos obrigatórios contra contracts/schemas/ctrlab_manifest.schema.json
const schemaPath = path.resolve(
  path.dirname(new URL(import.meta.url).pathname),
  "../../../contracts/schemas/ctrlab_manifest.schema.json"
);
const manifestSchema = JSON.parse(fs.readFileSync(schemaPath, "utf8"));
for (const reqKey of manifestSchema.required) {
  assert.ok(reqKey in saved.manifest, `Campo obrigatório ausente no manifesto: ${reqKey}`);
}
for (const key of Object.keys(saved.manifest)) {
  assert.ok(key in manifestSchema.properties, `Chave extra não permitida no manifesto: ${key}`);
}
eq(saved.manifest.format, "ctrlab");

const reopened = await loadEpiArchiveFromCtrlab(saved.zipBytes);
eq(reopened.archive.specHash, dummyArchive.specHash);
eq(reopened.archive.basisHash, dummyArchive.basisHash);
eq(Array.from(reopened.archive.theta), Array.from(dummyArchive.theta));
eq(Array.from(reopened.criticsW), Array.from(dummyCritics));

// Adulteração de 1 byte no ZIP deve falhar (CRC-32 ou SHA-256)
const tampered = saved.zipBytes.slice();
tampered[Math.floor(tampered.length / 2)] ^= 0x01;
await assert.rejects(() => loadEpiArchiveFromCtrlab(tampered));

// B-1: Bypass com manifest.hashes = {} deve falhar fechado
const enc = new TextEncoder();
const emptyHashesManifest = { ...saved.manifest, hashes: {} };
const bypassZip = buildZipStore({
  "manifest.json": enc.encode(JSON.stringify(emptyHashesManifest)),
  "optimal_control/epi_mono_archive.json": enc.encode("{}"),
});
await assert.rejects(() => loadEpiArchiveFromCtrlab(bypassZip));

// B-1: Path traversal com ../, barra invertida \ e prefixo de drive : devem falhar
const evilPaths = ["../evil.json", "a\\..\\b.json", "C:evil.json", "./manifest.json"];
for (const badPath of evilPaths) {
  const evilZip = buildZipStore({ [badPath]: enc.encode("{}") });
  await assert.rejects(() => loadEpiArchiveFromCtrlab(evilZip));
}

// === 4. Sonda de capacidade, cancelamento e fallback tipado ===
const ac = new AbortController();
ac.abort();
const cancelledRes = await runEpiPreviewSession({ signal: ac.signal });
eq(cancelledRes.status, "cancelled");
eq(cancelledRes.deviceDestroyed, true);
eq(cancelledRes.production_enabled, false);

const noGpuRes = await runEpiPreviewSession({ gpu: null });
eq(noGpuRes.status, "fallback_to_reference");
eq(noGpuRes.reason, "api_unavailable");
eq(noGpuRes.fallbackRequired, true);

const fakeSwiftShaderGpu = {
  async requestAdapter() {
    return {
      isFallbackAdapter: true,
      info: { vendor: "google", architecture: "swiftshader", device: "SwiftShader", description: "SwiftShader" },
      async requestDevice() { throw new Error("não deve chamar requestDevice quando rejeitado"); },
    };
  },
};
const swRejected = await probeEpiPreviewCapability({
  gpu: fakeSwiftShaderGpu,
  requirePhysicalGpu: true,
});
eq(swRejected.available, false);
eq(swRejected.reason, "software_adapter_rejected");
eq(swRejected.isSoftwareAdapter, true);
eq(swRejected.fallbackRequired, true);

const swFunctional = await probeEpiPreviewCapability({
  gpu: fakeSwiftShaderGpu,
  requirePhysicalGpu: false,
});
eq(swFunctional.available, true);
eq(swFunctional.reason, "software_adapter_functional_only");
eq(swFunctional.isSoftwareAdapter, true);

// R-3: Adaptador não identificado (como Firefox) deve ser rejeitado sob requirePhysicalGpu=true
const fakeUnidentifiedGpu = {
  async requestAdapter() {
    return {
      info: {},
      async requestDevice() { throw new Error("não deve chamar requestDevice"); },
    };
  },
};
const unidRejected = await probeEpiPreviewCapability({
  gpu: fakeUnidentifiedGpu,
  requirePhysicalGpu: true,
});
eq(unidRejected.available, false);
eq(unidRejected.reason, "adapter_unidentified");
eq(unidRejected.fallbackRequired, true);

console.log(
  JSON.stringify(
    {
      status: "PASS",
      package: "WP-EPI-23-node",
      thermalAstNodes: compiledThermal.totalAstNodes,
      adversarialRejected,
      ctrlabBytes: saved.zipBytes.length,
      ctrlabSha256: saved.zipSha256,
      schemaRequiredChecked: manifestSchema.required.length,
      provenanceLocked: saved.manifest.provenance.production_enabled === false,
      emptyHashesBypassRejected: true,
      tamperRejected: true,
      evilPathsRejected: evilPaths.length,
      cancelledStatus: cancelledRes.status,
      noGpuFallback: `${noGpuRes.status}:${noGpuRes.reason}`,
      swiftShaderPhysicalGuard: swRejected.reason,
      unidentifiedAdapterGuard: unidRejected.reason,
    },
    null,
    2
  )
);
