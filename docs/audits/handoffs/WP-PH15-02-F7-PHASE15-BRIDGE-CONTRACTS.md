# Handoff F9 — WP-PH15-02-F7-PHASE15-BRIDGE-CONTRACTS

## 1. Identidade da entrega e escopo auditado

- **WorkPackage:** `WP-PH15-02-F7-PHASE15-BRIDGE-CONTRACTS`
- **Frente produtora:** `F7 (f7-worker-bridge)`
- **Normas aplicadas:** `CL-DIR-001 v1.0.0` (Seções 8.1–8.4, 13.1, 13.2, 13.11 e Apêndices C/E), `ADR-013` (importação estritamente passiva de `.pvm`) e `docs/architecture/Phase15-Engine-To-UI-Feature-Parity.md` (critério `T-PH15-02`).
- **Commit base auditado:** `12af1535711ece711ac85cc4d63bb254b8ea7439`
- **Escopo de aceite:** contratos RPC TypeScript, métodos tipados opcionais em `ControlLabEngineClient`, implementação em `BaseEngineClient`, reidratação de referências em `web/worker/payload_references.ts`, paridade conservadora em `MockWorkerAdapter` e testes unitários/round-trip CPython F7 para as 25 operações da Fase 15 (13 novas + 12 legadas sem UI).

### Arquivos auditados (ownership estrito F7)

| Arquivo | Status Git | SHA-256 |
| --- | --- | --- |
| `web/bridge/protocol.ts` | Modificado | `152e9e22289b2c78a9e24dffad42b9bad0701950e2c1bd346c6ba2ff3114f44d` |
| `web/bridge/client.ts` | Modificado | `78e20cd4c684b9f3b3ab1b5319a5e7d9e427629eb47c36577f8d67bad542b12b` |
| `web/bridge/mock_adapter.ts` | Modificado | `7e84707f445de115d23e7fdc21de9c4b9bb855c67ce5253da6b7a2e007feed7c` |
| `web/worker/payload_references.ts` | Modificado | `ead03038f0ad42401735841580639569a799f6648f0ada807723f0ec509bd614` |
| `tests/unit/f7/phase15_bridge_contracts.test.ts` | Novo | `20d2b42a375d6439c36a4218bf90424718a89bbbfbe3d6ab2781e7dabda85814` |

Nenhum arquivo fora de `web/bridge/`, `web/worker/`, `web/storage/` ou `tests/unit/f7/` foi modificado pelo produtor.

## 2. Achados da revisão técnica independente

1. **Alinhamento com o motor Python (`control_lab/core/rpc.py`):** todas as 25 operações da Fase 15 (`identification.select_model_order`, `identification.preprocess_dataset`, `identification.split_train_validation`, `identification.check_persistence_of_excitation`, `identification.generate_prbs`, `frequency.design_pid`, `frequency.design_lead`, `frequency.design_lag`, `frequency.design_lead_lag`, `io.extract_lti_from_pvm`, `io.dataset_to_csv`, `io.import_pvm`, `core.interconnect`, `optimization.ts_unmeasured_observer_lmi`, `fuzzy.simulate_ts_unmeasured_observer`, `statespace.design_pole_placement`, `statespace.design_lqi`, `statespace.design_kalman`, `statespace.discretize_zoh`, `statespace.check_pbh`, `statespace.gramians`, `statespace.solve_care`, `statespace.solve_dare`, `statespace.solve_lyapunov`, `statespace.solve_sylvester`) foram confrontadas contra `SUPPORTED_OPERATIONS` em `control_lab/core/rpc.py` com 0 divergências (`TOTAL: 25, MISSING: []`).
2. **Compatibilidade retroativa e rigor TypeScript:** todos os 25 novos métodos na interface `ControlLabEngineClient` são opcionais (`?`), preservando compatibilidade com doubles e clientes parciais existentes em F8 e nos oráculos F9. Todo o código compila limpo sob `strict: true`, `erasableSyntaxOnly: true` e `verbatimModuleSyntax: true` (`web/tsconfig.json`).
3. **Passividade ADR-013:** `BaseEngineClient.importPvm` e `BaseEngineClient.extractLtiFromPvm` enviam `{ passive_import: true }` nas opções da requisição; `MockWorkerAdapter` retorna `passive_import: true`, `code_executed: false` e `adr_013_compliant: true` sem executar código; o teste round-trip CPython `F7-PH15-04` injeta `codeContext.code = "raise RuntimeError('MUST_NEVER_EXECUTE_ADR_013')"` em um `.pvm` exportado e comprova `status === "warning"`, `code_executed === false` em `result`/`assumptions`/`diagnostics` e extração LTI intacta. *Observação não bloqueante:* em `BaseEngineClient.executeTyped`, `context.options` é mesclado após `extraRequestOptions` (mesmo padrão preexistente de `importCtrlab`); o backend Python e o mock impõem passividade ADR-013 de forma incondicional independentemente de `request.options`.
4. **Maturidade conservadora em `MockWorkerAdapter`:** todas as 25 operações da Fase 15 estão declaradas em `getCapabilities().operations` com maturidade conservadora `"beta"` em `getCapabilities().maturity`, sem promover capacidades mockadas a `"stable"` ou substitutas de evidência Wasm.
5. **Reidratação de referências (`web/worker/payload_references.ts`):** cobre `frequency.design_{pid,lead,lag,lead_lag}`, `io.dataset_to_csv`, `core.interconnect` (`plant_ref` + `controller_ref`), `identification.{preprocess_dataset,split_train_validation,check_persistence_of_excitation,select_model_order}` e `optimization.ts_unmeasured_observer_lmi` / `fuzzy.simulate_ts_unmeasured_observer` (incluindo rejeição `VALIDATION_ERROR` para fontes concorrentes como `ts_model_ref` + `A_vertices`). O alias `resolvePayloadReferences` aponta para `materializePayloadReferences`.

## 3. Evidências de execução independente (F9)

Comandos executados diretamente pelo auditor independente em `2026-12-04` com `PATH="/home/antigravity/.venv/bin:$PATH"`:

- `npm --prefix web run typecheck`: **PASS** (0 erros sob `strict`, `erasableSyntaxOnly`, `verbatimModuleSyntax`).
- `node scripts/run_web_tests.mjs --scope f7`: **93 passed, 0 failed, 0 skipped** (`73487 ms`), incluindo `F7-PH15-01`..`F7-PH15-04` (Mock, `resolvePayloadReferences` e round-trips reais CPython).
- `node --experimental-strip-types --test tests/oracles/ui_remediation_independent.test.mjs tests/unit/f8/ui_mvp_lqr.test.ts`: **32 passed, 0 failed, 0 skipped** (`2729 ms`), confirmando compatibilidade retroativa com F8 e oráculos F9.
- `npm --prefix web run build`: **PASS** (wheel `control_lab-1.0.0-py3-none-any.whl` construída e integridade/inventário de 46 ativos locais verificados).
- `git diff --check`: **PASS** (0 alertas de whitespace ou conflito).

## 4. Checklist do Apêndice E

| Item | Evidência e parecer |
| --- | --- |
| 1. API e consumidores | CONFORME: 25 métodos tipados opcionais em `ControlLabEngineClient` e concretos em `BaseEngineClient`, 100% aderentes a `SUPPORTED_OPERATIONS` de `control_lab/core/rpc.py`; regressões F8 e oráculos F9 (32/32) confirmam compatibilidade retroativa. |
| 2. Status, diagnósticos e proveniência | CONFORME: envelopes RPC v1.0 validados por `validateRpcResponse`; `importPvm`/`extractLtiFromPvm` preservam `passive_import: true` e `code_executed: false` em `result`, `assumptions` e `diagnostics`; conflitos de referência retornam `VALIDATION_ERROR`. |
| 3. Referência analítica | CONFORME: F7 não implementa nem duplica matemática científica em TypeScript; os round-trips `F7-PH15-03` e `F7-PH15-04` delegam integralmente ao motor Python `control_lab` via Worker/RPC. |
| 4. Independência | CONFORME: auditoria F9 executou verificação independente de ownership, aderência a `rpc.py`, typecheck, suíte F7, oráculos F9/F8, build completo e `git diff --check` sem alterar código produtor. |
| 5. Ownership e ouro | CONFORME: somente 5 arquivos dentro dos diretórios F7 (`web/bridge/`, `web/worker/`, `tests/unit/f7/`) foram alterados/criados; fixtures ouro, schemas, oráculos e código científico F1–F6 permaneceram intactos. |
| 6. CPython/Pyodide no domínio anunciado | CONFORME: cobertura F7 validada via `MockWorkerAdapter`, `WorkerModelStore` e bridge real CPython (`F7-PH15-03`/`F7-PH15-04`), além de build do bundle/wheel Web. Provas E2E em navegador real da Fase 15 pertencem ao escopo de `WP-PH15-07-F9-PHASE15-PARITY-AUDIT-AND-E2E`. |
| 7. Schema e versão | CONFORME: `RPC_API_VERSION` e contratos de envelope v1.0 inalterados; novos tipos em `web/bridge/protocol.ts` seguem `erasableSyntaxOnly` e `verbatimModuleSyntax` sem quebrar consumidores existentes. |
| 8. Logs e resultados | CONFORME: resultados objetivos registrados nesta auditoria (typecheck PASS, 93/93 F7, 32/32 oráculos+F8, build Web PASS com 46 ativos verificados, `git diff --check` limpo e hashes SHA-256 dos 5 arquivos). |
| 9. Maturidade experimental | CONFORME: todas as 25 operações da Fase 15 em `MockWorkerAdapter` possuem maturidade conservadora `"beta"`, sem elevação indevida de maturidade ou substituição de prova Wasm. |
| 10. Limitações e falhas | CONFORME: mocks de `MockWorkerAdapter` são estritamente doubles de contrato/transporte; a validação científica end-to-end em navegador/Pyodide e exposição em UI ficam explicitamente endereçadas pelos WPs subsequentes (`WP-PH15-03` a `WP-PH15-07`). |

## 5. Assinatura da auditoria

- **Veredito F9:** accepted
- **Revisor independente:** `f9-integration-qa` (auditoria independente F9, sem edição de código produtor F7)
- **Commit SHA auditado:** `12af1535711ece711ac85cc4d63bb254b8ea7439`
- **Data (UTC):** `2026-12-04`
