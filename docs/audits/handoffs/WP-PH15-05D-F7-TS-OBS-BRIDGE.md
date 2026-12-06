# Handoff e Auditoria F9 — WP-PH15-05D-F7-TS-OBS-BRIDGE

**WorkPackage:** `WP-PH15-05D-F7-TS-OBS-BRIDGE`  
**Frente produtora:** F7 (`f7-worker-bridge`)  
**Fase:** `Phase15-Engine-To-UI-Feature-Parity`  
**Normas aplicáveis:** `CL-DIR-001` (Seções 8.1–8.4, 13.1, 13.2, 13.11, `R-20`, `R-21`, `R-23` e Apêndice E), `ADR-013`, `docs/architecture/Phase15-Engine-To-UI-Feature-Parity.md` (`T-PH15-02`, `T-PH15-05`)  
**Commit base (HEAD):** `b12500e67ca63974ab1a5358427d49a21fb94240` (+ incremento local F7 em `web/bridge/`, `web/worker/` e `tests/unit/f7/`)  
**Data (UTC):** `2026-12-06`

## 1. Escopo da entrega auditada

A entrega da frente F7 atualiza os contratos RPC TypeScript, o cliente de transporte, a materialização de referências de modelos no worker e o adaptador determinístico `MockWorkerAdapter` para expor integralmente a decomposição automática em base medida e vértices de perturbação do Observador Takagi–Sugeno com premissas não medidas (`WP-PH15-05C-F1-TS-OBS-SPEC-RPC`):

1. **Contratos tipados em `web/bridge/protocol.ts` e cliente em `web/bridge/client.ts`:**
   - Define `TsUnmeasuredObserverMethod` (`"dmvt_nonlinearity" | "gradient_factorization" | "user_defined"`), `DeriveTsUnmeasuredObserverSpecPayload` e `DeriveTsUnmeasuredObserverSpecResult` em paridade campo a campo com `_handle_fuzzy_derive_ts_unmeasured_observer_spec` em `control_lab/core/rpc.py` (`measured_A_vertices`/`Am_vertices`, `measured_C_vertices`/`Cm_vertices`, `measured_B_vertices`, `delta_A_vertices`, `delta_C_vertices`, `n_plant_rules`, `n_measured_rules`, `n_perturbations`, `measured_indices`, `unmeasured_indices`, `measured_premises`, `unmeasured_premises`, `references`, `ts_model_ref`, `code_executed`).
   - Estende `TsUnmeasuredObserverLmiPayload`, `TsUnmeasuredObserverLmiResult` e `SimulateTsUnmeasuredObserverPayload` com `method`, `measured_indices`, `observer_id`, `max_sector_vertices`, `n_sample_points`, `n_measured_rules`, `observer_controller`, `observer_controller_ref`, `measured_A_vertices`, `measured_C_vertices`, `delta_A_vertices`, `delta_C_vertices`, `measured_premises` e `unmeasured_premises`.
   - Expõe `deriveTsUnmeasuredObserverSpec?` opcional em `ControlLabEngineClient` (preservando retrocompatibilidade com doubles de F8/F9) e implementação concreta em `BaseEngineClient` despachando `"fuzzy.derive_ts_unmeasured_observer_spec"`.
2. **Resolução de referências em `web/worker/payload_references.ts`:**
   - Inclui `"fuzzy.derive_ts_unmeasured_observer_spec"` junto a `"optimization.ts_unmeasured_observer_lmi"` e `"fuzzy.simulate_ts_unmeasured_observer"`, materializando `ts_model` a partir de `ts_model_ref`/`plant_ref`/`model_ref` (`kinds: TS_MODELS`) e rejeitando conflitos com fontes explícitas concorrentes (`A_vertices`, `C_vertices`) via `VALIDATION_ERROR`.
3. **Paridade de `MockWorkerAdapter` (`web/bridge/mock_adapter.ts`) e suíte F7 (`tests/unit/f7/phase15_bridge_contracts.test.ts`):**
   - Registra `"fuzzy.derive_ts_unmeasured_observer_spec"` com maturidade conservadora `"beta"`, valida os 3 modos (`dmvt_nonlinearity`, `gradient_factorization`, `user_defined`), rejeita `user_defined` sem `delta_A_vertices` (`VALIDATION_ERROR`), rejeita métodos desconhecidos (`VALIDATION_ERROR`) e rejeita `polytopic_uncertain` ou `dt !== null` (`UNSUPPORTED_MODEL`), além de persistir `observer_controller` (`DynamicController`, `interconnection_scheme: "observer_based"`) no `workerStore` em `optimization.ts_unmeasured_observer_lmi`.
   - Cobre `MockWorkerAdapter`, `resolvePayloadReferences` e round-trip CPython completo sobre planta TS parcialmente observada de 4 regras ($r_m = 2$) nos testes `F7-PH15-01`, `F7-PH15-02`, `F7-PH15-05` e `F7-PH15-06`.

## 2. Verificações técnicas, paridade de contrato, segurança (R-21 / ADR-013) e ownership

- **Isolamento estrito de ownership (`git status --short`):** modificados exclusivamente 5 arquivos dentro de `allowed_paths` da F7:
  - `web/bridge/protocol.ts` (`sha256: 4703a96f6db73efee6f34146fca5e4c2db7761d9aebc4ab60b1130f8cb81ef95`)
  - `web/bridge/client.ts` (`sha256: 539eb9a526d9a6b2dac505e7bad61f6cfbbbc8e503bd228df1afe46a6578dc57`)
  - `web/bridge/mock_adapter.ts` (`sha256: f3e9c528544981a20d65c192c95d71922ff16a13e2ed90d44725d3008eab5e9f`)
  - `web/worker/payload_references.ts` (`sha256: 82b64d58e4f8db9c6630346dcf01aaa52fb9f60d0588d7366b8ef74da6caea05`)
  - `tests/unit/f7/phase15_bridge_contracts.test.ts` (`sha256: d00513b4a0b6dd4e798a5da38a9f7275e02433748150467e2469c1e1538533e6`)
- **Higiene estática e segurança (`R-21`, `ADR-013`, `R-23`):** varredura direta nos 5 arquivos modificados confirmou zero ocorrências de `eval(`, `new Function`, `Function(`, `@ts-ignore`, `@ts-expect-error` ou `eslint-disable`; `code_executed: false` preservado em `result`, `assumptions` e `diagnostics`; maturidade `"beta"` verificada tanto em `MockWorkerAdapter.getCapabilities()` quanto em `PyodideWorkerRuntime.getCapabilities()`.
- **Oráculo independente F9 na ponte TypeScript $\leftrightarrow$ CPython (`PyodideEngineClient` + `PyodideWorkerRuntime` + `MockWorkerAdapter`):**
  - F9 instanciou em memória uma planta TS parcialmente observada de **3 estados e 4 regras** distinta da suíte F7, com $z_1 = x_1$ medida, $z_2 = x_3$ não medida e coluna acoplada $[0,\, 0.2 z_2,\, -0.6 z_2]^\top$, resolvendo-a indistintamente via `plant_ref`, `model_ref` e `ts_model_ref`.
  - `deriveTsUnmeasuredObserverSpec` reduziu corretamente $4 \to r_m = 2$ regras na base medida, gerando `n_perturbations = 4` em `dmvt_nonlinearity` ($2^2$) e `n_perturbations = 2` em `gradient_factorization` ($2^1$ via fatoração direcional acoplada), com `code_executed === false`.
  - `solveTsUnmeasuredObserverLmi` (`gradient_factorization`, $\alpha = 0.3$) retornou `P_min_eigenvalue = 0.3176 > 0` e DTO `observer_controller` (`DynamicController`, `interconnection_scheme === "observer_based"`), e `simulateTsUnmeasuredObserver` convergiu para `max_final_error = 1.403e-6 < 1e-4`; adicionalmente, `MockWorkerAdapter` rejeitou modelo TS discreto (`dt = 0.1`) com `UNSUPPORTED_MODEL`.

## 3. Evidências de execução independente (F9)

| Verificação | Comando | Resultado |
| --- | --- | --- |
| Tipagem estática TypeScript | `npm --prefix web run typecheck` | `PASS` — 0 erros sob `strict`, `erasableSyntaxOnly`, `verbatimModuleSyntax` (exit 0) |
| Suíte unitária e bridge CPython F7 | `PATH="/home/antigravity/.venv/bin:$PATH" node scripts/run_web_tests.mjs --scope f7` | `95 passed, 0 failed, 0 skipped` em 12 arquivos (`88718 ms`, exit 0) |
| Oráculo independente UI/catálogo F9 | `node --test tests/oracles/ui_remediation_independent.test.mjs` | `11 passed, 0 failed, 0 skipped` (`683 ms`, exit 0) |
| Oráculo F9 3 estados TS acoplado + fixtures ouro | Ensaio independente F9 (`PyodideEngineClient` + `MockWorkerAdapter`) + `python3 scripts/verify_fixtures.py` | `F9_BRIDGE_ORACLE_3STATE_COUPLED_PASSED` + 11 schemas e 7 fixtures ouro SHA-256 OK (exit 0) |
| Higiene de diff | `git diff --check` | Limpo (exit 0) |

## 4. Checklist de Handoff — Apêndice E

| Item | Questão | Resposta | Evidência | Auditoria F9 |
| --- | --- | --- | --- | --- |
| 1 | Contrato, dimensões, domínio e consumidores | SIM | `DeriveTsUnmeasuredObserverSpecPayload`/`Result`, `TsUnmeasuredObserverLmiPayload`/`Result` e `SimulateTsUnmeasuredObserverPayload` espelham fielmente `control_lab/core/rpc.py`; `deriveTsUnmeasuredObserverSpec?` opcional preserva clientes parciais de F8/F9 (`11/11` em `ui_remediation_independent.test.mjs`). | CONFORME |
| 2 | Status, diagnósticos e proveniência | SIM | Envelopes validados por `validateRpcResponse` com `code_executed: false` em `result`/`assumptions`/`diagnostics`, erros tipados (`VALIDATION_ERROR`, `UNSUPPORTED_MODEL`) e `provenance.ts_observer` no `DynamicController` (`observer_based`). | CONFORME |
| 3 | Caso analítico antes da otimização | SIM | F7 não duplica matemática científica em TypeScript; `PyodideEngineClient` delega integralmente ao motor Python `control_lab` e valida a decomposição analítica $4 \to r_m = 2$ antes da síntese LMI e simulação RK4 (`F7-PH15-06` e oráculo F9 3 estados). | CONFORME |
| 4 | Oráculo independente | SIM | Ensaio independente F9 em planta TS de 3 estados acoplada validou redução direcional (`dmvt_nonlinearity: 4` vs `gradient_factorization: 2`), `P_min_eigenvalue = 0.3176`, convergência `max_final_error = 1.403e-6` e `ui_remediation_independent.test.mjs` (`11/11`). | CONFORME |
| 5 | Ownership e ouro | SIM | Alterações restritas aos 5 arquivos em `web/bridge/`, `web/worker/` e `tests/unit/f7/`; `scripts/verify_fixtures.py` confirmou integridade SHA-256 das 7 fixtures ouro e 11 schemas JSON. | CONFORME |
| 6 | CPython e Pyodide no domínio anunciado | SIM/ESCOPO | Validado via `MockWorkerAdapter`, `WorkerModelStore`, `PyodideWorkerRuntime` e round-trips reais CPython (`95/95` em F7); provas E2E em navegador real da Fase 15 pertencem a `WP-PH15-07-F9-PHASE15-PARITY-AUDIT-AND-E2E`. | CONFORME |
| 7 | Versionamento, schema e revisão | SIM | `RPC_API_VERSION` preservada, tipos compatíveis com `erasableSyntaxOnly`/`verbatimModuleSyntax`, resolução exata por `(project_id, id, revision)` em `payload_references.ts` (`ts_model_ref`/`plant_ref`/`model_ref`) e registro de `observer_controller_ref`. | CONFORME |
| 8 | Logs, matrizes e benchmark | SIM/ESCOPO | Comandos, contagens (`95/95` F7, `11/11` oráculo UI), métricas numéricas do oráculo F9 (`dmvt=4`, `grad=2`, `p_min_eig=0.3176`, `final_err=1.403e-6`) e hashes SHA-256 dos 5 arquivos registrados nas Seções 2 e 3. | CONFORME |
| 9 | Experimental e maturidade | SIM | `"fuzzy.derive_ts_unmeasured_observer_spec"` anunciada com maturidade conservadora `"beta"` em `MockWorkerAdapter` e `PyodideWorkerRuntime`, zero `eval`/`new Function` e respeito integral a `R-21`, `R-23` e `ADR-013`. | CONFORME |
| 10 | Limitações e acompanhamento | SIM | `MockWorkerAdapter` atua exclusivamente como double determinístico de contrato; integração visual na Aba 7 + Workspace Dock (`WP-PH15-05E-F8-TS-OBS-UI-AND-WORKSPACE-REG`), Manual (`WP-PH15-06`) e auditoria E2E final (`WP-PH15-07`) seguem rastreados em `PROJECT_STATE.json`. | CONFORME |

## 5. Assinatura da auditoria

- Revisor independente: `f9-integration-qa` (Frente Independente F9)
- Commit SHA auditado: `b12500e67ca63974ab1a5358427d49a21fb94240`
- Data (UTC): `2026-12-06`
- Veredito F9: accepted
- Escopo de aceite: `WP-PH15-05D-F7-TS-OBS-BRIDGE` (`T-PH15-02`, `T-PH15-05`, `R-20`, `R-21`, `R-23`) aprovado quanto a ownership estrito F7 (`web/bridge/`, `web/worker/`, `tests/unit/f7/`), contratos TypeScript e cliente `deriveTsUnmeasuredObserverSpec` nos 3 modos (`dmvt_nonlinearity`, `gradient_factorization`, `user_defined`), resolução de `ts_model_ref`/`plant_ref`/`model_ref` em `payload_references.ts`, paridade conservadora `"beta"` e DTO `DynamicController` (`observer_based`) em `MockWorkerAdapter` e round-trips CPython sem regressões.
