# Handoff e Parecer F9 — `WP-PH14-03-F7-BRIDGE-EXAMPLES-AND-PDC-CONTRACTS`

- **WorkPackage**: `WP-PH14-03-F7-BRIDGE-EXAMPLES-AND-PDC-CONTRACTS`
- **Frente Produtora**: `F7 (f7-worker-bridge)`
- **Frente Revisora / Auditoria Independente**: `F9 (f9-integration-qa)`
- **Base HEAD SHA**: `6ef8bbe8163121ee9c00170a8484d97cdb6e21e1`
- **Critérios de Aceite Cobertos**: `T-PH14-01` (contratos RPC/client/mock para exportação `.pvm` TS/PDC expandida), `T-PH14-03` (contratos tipados de diagnósticos de identificação) e `T-PH14-04` (catálogo e carregador estritamente passivo de exemplos `.ctrlab` sob ADR-013)
- **Referências Normativas**: `AGENTS.md` (Seção 13.11 e Apêndice E), `docs/architecture/ADR-013-pvm-nonlinear-boundary-and-pathsim-export.md`, `docs/architecture/Phase14-PDC-Expansion-Id-And-Didactic-UX.md`

---

## 1. Escopo Auditado e Isolamento de Propriedade (`allowed_paths`)

Todos os arquivos modificados ou adicionados pertencem estritamente aos caminhos da Frente `F7` (`web/bridge/`, `web/worker/`, `web/storage/`, `tests/unit/f7/`), sem alterações em `contracts/`, `web/features/`, `tests/oracles/`, `tests/security/`, `PROJECT_STATE.json` ou outras frentes:

| Arquivo F7 Auditado | SHA-256 | Resumo da Auditoria |
|---|---|---|
| `web/bridge/protocol.ts` | `10e28cb5e0631a5069d52eaef1e64cf8a3b38a3e47c377b021edb13f3f60e298` | Adiciona tipos `erasableSyntaxOnly` para exportação `.pvm` TS/PDC (`PvmRuntimeProfile`, `TsPdcTrackingMode`, `PvmTimeDomain`, `TsPdcRepresentationKind`, `TsPdcExportScenario`, `ExportTsPdcPvmPayload`, `ExportPvmPayload`, `ExportPvmDiagnostics`, `ExportPvmRpcResponse`), importação `.ctrlab` (`ImportCtrlabPayload`) e diagnósticos da Fase 14 de Identificação (`InformationCriteriaDiagnostics`, `PersistenceOfExcitationDiagnostics`, `ResidualConfidenceDiagnostics`, `IdentificationFitMetrics`, `IdentificationPartitionMetrics`, `IdentificationDiagnosticsSummary`). |
| `web/bridge/client.ts` | `3d0a5ff5e26ee47c9f5e2bd68063f225f6c6b778860f9ea23c0e09abd9439cb1` | Expõe métodos opcionais retrocompatíveis `exportPvm?` e `importCtrlab?` em `ControlLabEngineClient` e implementações tipadas em `BaseEngineClient` (sempre com `passive_import: true` em `importCtrlab` e `commitOnSuccess: false` por padrão), reexportando os novos contratos tipados. |
| `web/bridge/mock_adapter.ts` | `8ace80efa6309e1d38da3df594dba548b539ad31ccafe1388c654a21bc90ea00` | Registra `io.export_pvm`, `io.import_ctrlab` e `identification.*` (`fit_arx`, `fit_oe`, `fit_subspace`, `validate_model`) nas capacidades do mock com maturidade alinhada à Fase 14 e respostas determinísticas com `code_executed: false`, `external_pathview_verified: false` e diagnósticos completos. |
| `web/storage/example_gallery.ts` | `f3254e0e0e5dcd88b653047a639491ea0f73b1588fbc02773e3b9f1d5460066c` | Novo módulo de catálogo fechado (`EXAMPLE_PROJECT_CATALOG`, 4 IDs canônicos) e carregador estritamente passivo `loadGalleryExampleProject` com proteção contra URL externa/traversal, limite de bytes (16 MiB padrão), verificação de cabeçalho mágico ZIP (`PK\x03\x04`), verificação SHA-256 opcional e delegação exclusiva a `io.import_ctrlab`. |
| `tests/unit/f7/phase14_bridge_and_gallery.test.ts` | `cb64635beecc33b56587ec767b42244a8bd130967abda741aec658964809ef51` | Nova suíte unitária e de round-trip CPython (`F7-PH14-01` a `F7-PH14-05`) cobrindo `MockWorkerAdapter`, round-trip real CPython (`deriveTsTpmt`, `deriveTsFemt`, `deriveTsSector` discreto -> `exportPvm`, e `identification.fit_arx`), e validações fail-closed de segurança/passividade da galeria `.ctrlab`. |

---

## 2. Revisão Técnica: Segurança ADR-013, Passividade e Retrocompatibilidade

1. **Segurança ADR-013 e Passividade (`web/storage/example_gallery.ts`)**:
   - **Whitelist estrita de IDs**: somente os 4 IDs canônicos congelados em `EXAMPLE_PROJECT_CATALOG` (`pendulo-ts-pdc`, `mimo-hinf-2x2`, `anfis-multi-saida`, `identificacao-arx-subespacos`) são aceitos; qualquer outro ID falha fechado com `ControlLabBridgeError("VALIDATION_ERROR")`.
   - **Bloqueio de URLs externas e path traversal**: `resolveGalleryExampleUrl` exige caminhos internos `examples/*.ctrlab` sem `..`, `\` ou esquema URI, e rejeita qualquer `baseUrl` com esquema (`http:`, `https:`, `javascript:`, etc.), protocolo relativo (`//`), `..` ou `\`. O `fetch` usa `credentials: "same-origin"`.
   - **Limites de tamanho e integridade binária**: impõe limite de bytes (`DEFAULT_MAX_GALLERY_CTRLAB_BYTES = 16 MiB`, validado tanto pelo cabeçalho `Content-Length` quanto pelo corpo `ArrayBuffer`, rejeitando HTTP 413 e excessos com `RESOURCE_LIMIT` e arquivos vazios com `VALIDATION_ERROR`), valida cabeçalho mágico ZIP (`PK\x03\x04`, rejeitando payloads não-ZIP com `reason: "invalid_zip_magic"`) e verifica integridade SHA-256 opcional (64 hex) via `sha256Hex`.
   - **Delegação estritamente passiva**: nenhuma execução dinâmica de código (`eval`, `Function`, scripts); delega exclusivamente para `importCtrlab` ou `client.importCtrlab` / `client.execute("io.import_ctrlab", ...)` com `passive_import: true`, `code_executed: false` e `commitOnSuccess: false`.
2. **Conformidade TypeScript `erasableSyntaxOnly` e Retrocompatibilidade**:
   - Todos os novos tipos e módulos seguem `strict: true`, `erasableSyntaxOnly: true` e `verbatimModuleSyntax: true` (`web/tsconfig.json`), sem `enum`, namespaces ou parameter properties, e sem dependências de Node.js em `web/`.
   - `exportPvm?` e `importCtrlab?` são opcionais na interface `ControlLabEngineClient` e concretos em `BaseEngineClient`, preservando total compatibilidade com consumidores `F8` existentes e com o fluxo linear/oficial da Fase 12 (`ExportPvmPayload = ExportTsPdcPvmPayload | ExportPvmBasePayload`).
3. **Paridade Mock vs CPython**:
   - O teste `F7-PH14-03` executa o bridge real sobre o worker CPython (`PyodideEngineClient` + `createMessageChannelWorkerTransport`) validando derivação e exportação `.pvm` TPMT (`feedforward`), FEMT (`integral`) e setorial discreta (`regulation`, `dt=0.05`), além de `identification.fit_arx` com `diagnostics_summary` (`information_criteria`, `persistence_of_excitation`, `readiness`).

---

## 3. Evidências de Execução Independente (F9)

Comandos executados com `PATH="/home/antigravity/.venv/bin:$PATH"` sobre a árvore auditada (`HEAD 6ef8bbe8163121ee9c00170a8484d97cdb6e21e1`):

1. `npm --prefix web run typecheck` -> `tsc -p web/tsconfig.json` sem erros em `web/` e `tests/unit/f7` + `tests/unit/f8` (exit `0`).
2. `node scripts/run_web_tests.mjs --scope f7` -> typecheck de 26 arquivos TS + execução de 11 arquivos de teste: **`89 passed, 0 failed`** (`# tests 89`, `# pass 89`, `# fail 0`), incluindo `F7-PH14-01`..`F7-PH14-05` (exit `0`).
3. `npm --prefix web run build` -> build completo da aplicação web + empacotamento `control_lab-1.0.0-py3-none-any.whl` + `Verified integrity and inventory of 42 local assets` (exit `0`).
4. `git diff --check` -> sem erros de espaçamento/whitespace (exit `0`).

---

## 4. Checklist do Apêndice E (10 Itens Obrigatórios)

| # | Item do Apêndice E | Evidência Auditada | Status |
|---|---|---|---|
| 1 | API foi testada com contrato F1/F9 aprovado e fornecido a consumidores F7/F8? | Contratos `ExportPvmPayload`, `ExportTsPdcPvmPayload`, `ExportPvmDiagnostics`, `ImportCtrlabPayload`, diagnósticos de identificação e `loadGalleryExampleProject` exportados por `web/bridge/protocol.ts`, `web/bridge/client.ts` e `web/storage/example_gallery.ts`, validados em typecheck completo incluindo `web/features/` e `tests/unit/f8/` e em round-trip real com RPC F1/F4 (`F7-PH14-03`). | CONFORME |
| 2 | Saída contém status, diagnósticos e proveniência, inclusive casos de falha? | `exportPvm` e `importCtrlab` retornam `RpcResponse` completo (`status`, `diagnostics`, `assumptions`, `provenance`, `warnings`, `error`); `loadGalleryExampleProject` retorna metadados de passividade (`passive_import: true`, `code_executed: false`, `sha256`, `size_bytes`) e lança `ControlLabBridgeError` tipado (`VALIDATION_ERROR`, `RESOURCE_LIMIT`, `INTERNAL_ERROR`) com parâmetros diagnósticos em todas as falhas. | CONFORME |
| 3 | Testes analíticos foram escritos antes da otimização prematura? | Suíte `tests/unit/f7/phase14_bridge_and_gallery.test.ts` verifica explicitamente todos os modos `.pvm` da Fase 14, estrutura de diagnósticos de identificação e cada fronteira fail-closed da galeria (ID desconhecido, URL externa/traversal, payload não-ZIP, arquivo vazio, limite via `Content-Length` e corpo real, divergência SHA-256, HTTP 404 e 413). | CONFORME |
| 4 | Existe confronto independente da implementação, em vez de autorreferência? | Além dos testes unitários do `MockWorkerAdapter`, `F7-PH14-03` confronta o bridge TypeScript diretamente com o motor real CPython (`control_lab.io.pvm` e `control_lab.identification.arx`), validando `code_preview` (`PDC_NBAR`, `PDC_KI`, `PDC_DT`), `representation_kind`, `time_domain`, `tracking_mode` e `diagnostics_summary`. | CONFORME |
| 5 | O PR respeita ownership e não modificou mocks/expected values para esconder defeito? | `git status --short` confirma alterações estritamente em `web/bridge/{protocol,client,mock_adapter}.ts`, `web/storage/example_gallery.ts` e `tests/unit/f7/phase14_bridge_and_gallery.test.ts`; nenhum arquivo fora de F7 ou fixture ouro foi modificado. | CONFORME |
| 6 | O mesmo teste funciona em CPython e Pyodide no domínio anunciado? | `web/storage/example_gallery.ts` e `web/bridge/*` têm zero dependências de Node.js (compatíveis com navegador, Web Worker/Pyodide e `erasableSyntaxOnly`), e `F7-PH14-03` valida o fluxo real sobre o worker bridge CPython; o empacotamento web/wheel em `npm --prefix web run build` passou sem erros. | CONFORME |
| 7 | Alterações de schema tiveram migração/versão e revisão F9? | Nenhuma alteração em `contracts/schemas/`; os novos tipos TypeScript são estritamente aditivos e retrocompatíveis com `RPC_API_VERSION` e com os contratos F1/F4 já auditados (`WP-PH14-01`, `WP-PH14-02`). | CONFORME |
| 8 | Logs, matrizes de fixture e resultados de benchmark foram anexados? | Hashes SHA-256 dos 5 arquivos F7 auditados e resultados completos de `typecheck`, `run_web_tests.mjs --scope f7` (`89/89`), `npm --prefix web run build` (42 assets verificados) e `git diff --check` registrados nas Seções 1 e 3. | CONFORME |
| 9 | Um método experimental permanece visualmente classificado como tal? | `ExportPvmDiagnostics` e `MockWorkerAdapter` preservam `external_pathview_verified: false`, `code_executed: false`, `requires_explicit_user_execution: true` e o aviso `EXTERNAL_PATHVIEW_NOT_VERIFIED` para o perfil `ts_pdc`. | CONFORME |
| 10 | Qualquer limitação conhecida tem issue e mensagens de falha adequadas? | Os arquivos físicos `.ctrlab` da galeria e a integração de UI na Aba 7 / Aba 1 / Workspace Dock estão explicitamente escopados aos WorkPackages subsequentes `WP-PH14-04` e `WP-PH14-05`; todas as falhas de rede, tamanho, integridade e whitelist em `example_gallery.ts` emitem mensagens claras em português com `next_step` e `parameters`. | CONFORME |

---

## 5. Assinatura da auditoria

- **Veredito F9**: `accepted`
- **Revisor independente**: `F9 (f9-integration-qa)`
- **Commit SHA auditado**: `6ef8bbe8163121ee9c00170a8484d97cdb6e21e1`
- **Data (UTC)**: `2026-12-03`
