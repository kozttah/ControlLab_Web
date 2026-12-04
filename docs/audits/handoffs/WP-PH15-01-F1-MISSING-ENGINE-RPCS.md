# Handoff e Auditoria F9 — WP-PH15-01-F1-MISSING-ENGINE-RPCS

**WorkPackage:** `WP-PH15-01-F1-MISSING-ENGINE-RPCS`  
**Frente produtora:** F1 (`f1-core-io`)  
**Fase:** `Phase15-Engine-To-UI-Feature-Parity`  
**Normas aplicáveis:** `CL-DIR-001` (Seções 13.1, 13.2, 13.11 e Apêndice E), `ADR-013`, `docs/architecture/Phase15-Engine-To-UI-Feature-Parity.md` (`T-PH15-01`)  
**Commit base (HEAD):** `4cb47afc1695d4087a6812756f83273a788e8cd2` (+ incremento local F1 em `control_lab/core/rpc.py` e `tests/unit/f1/test_phase15_missing_engine_rpcs.py`)  
**Data (UTC):** `2026-12-04`

## 1. Escopo da entrega auditada

A entrega da frente F1 expõe 13 operações científicas já existentes no motor Python por meio de handlers tipados registrados em `SUPPORTED_OPERATIONS` e `_DISPATCH_TABLE` em `control_lab/core/rpc.py`, acompanhados pela suíte unitária `tests/unit/f1/test_phase15_missing_engine_rpcs.py`:

1. **Identificação (5 operações):**
   - `identification.select_model_order`
   - `identification.preprocess_dataset`
   - `identification.split_train_validation`
   - `identification.check_persistence_of_excitation`
   - `identification.generate_prbs`
2. **Frequência SISO (4 operações):**
   - `frequency.design_pid`
   - `frequency.design_lead`
   - `frequency.design_lag`
   - `frequency.design_lead_lag`
3. **I/O (2 operações):**
   - `io.extract_lti_from_pvm`
   - `io.dataset_to_csv`
4. **Observador Takagi–Sugeno com premissas não medidas (2 operações):**
   - `optimization.ts_unmeasured_observer_lmi`
   - `fuzzy.simulate_ts_unmeasured_observer`

## 2. Verificações técnicas, segurança (ADR-013) e ownership

- **Isolamento estrito de ownership (`git status --short`):** apenas `control_lab/core/rpc.py` (modificado) e `tests/unit/f1/test_phase15_missing_engine_rpcs.py` (novo). Nenhuma alteração em `contracts/`, `tests/oracles/`, `control_lab/io/` ou arquivos de outras frentes.
- **Higiene estática e ausência de supressões:** varredura direta no diff de `control_lab/core/rpc.py` e em `tests/unit/f1/test_phase15_missing_engine_rpcs.py` confirmou zero ocorrências de `# noqa`, `# type: ignore`, `eval(`, `exec(`, `linalg.inv` ou `inv(`. `git diff --check` retornou código 0.
- **Passividade estrita ADR-013:**
  - `io.extract_lti_from_pvm` carrega o payload via `load_pvm(..., max_bytes=DEFAULT_MAX_PVM_BYTES)` sem jamais executar `codeContext.code`, emite `WarningItem(code="UNTRUSTED_CODE_CONTEXT_IGNORED")` com `status="warning"` quando `codeContext.code` não é vazio, reporta `code_executed: False` em `result`, `assumptions` e `diagnostics`, e rejeita grafos não lineares/incompatíveis com erro tipado `UNSUPPORTED_MODEL`.
  - `fuzzy.simulate_ts_unmeasured_observer` utiliza exclusivamente funções de premissa e entrada passivas (pesos fixos, interpolação linear limitada pelo domínio ou uniforme; ganhos matriciais ou tabela numérica), sem `eval`/`exec`, com `assumptions["code_executed"] = False`.
- **Limites de recursos:**
  - `identification.generate_prbs`: `n_samples > 100_000` levanta `ResourceLimitError`.
  - `fuzzy.simulate_ts_unmeasured_observer`: `n_steps_est > 50_000` levanta `ResourceLimitError`.
  - `io.extract_lti_from_pvm`: `DEFAULT_MAX_PVM_BYTES` aplicado antes e depois da decodificação base64 e sobre bytes/JSON string.
- **Estabilidade numérica na recuperação de ganhos:** `optimization.ts_unmeasured_observer_lmi` verifica `P_min_eigenvalue > 0.0` via `eigvalsh`, delega a `recover_ts_observer_gains(problem, x_vec)` (que resolve `np.linalg.solve(P, vals[f"N_{i}"])`, jamais inversão explícita), valida finitude de cada ganho e rejeita `TSStateSpace(kind="polytopic_uncertain")` ou `dt is not None` com `UnsupportedModelError`.

## 3. Evidências de execução independente (F9)

| Verificação | Comando | Resultado |
| --- | --- | --- |
| Lint (`ruff`) | `ruff check control_lab tests` | `All checks passed!` (exit 0) |
| Tipagem estática (`mypy`) | `mypy $(find control_lab -mindepth 1 -maxdepth 1 -not -name io -not -name __pycache__ \| sort) && mypy control_lab/io` | `Success: no issues found in 70 source files` + `Success: no issues found in 7 source files` (exit 0) |
| Unitários F1 | `pytest tests/unit/f1/ -q` | `223 passed in 27.86s` (exit 0) |
| Oráculos, governança e segurança | `pytest tests/oracles/ tests/integration/test_governance_and_ownership.py tests/security/ --ignore=tests/security/test_real_browser_security.py -q` | `382 passed in 88.63s` (exit 0) |
| Schemas e fixtures ouro | `python3 scripts/verify_fixtures.py` | 11 schemas Draft 2020-12 válidos, 7 fixtures ouro com SHA-256 e schema OK, 4 exemplos válidos (exit 0) |
| Higiene de diff | `git diff --check` | Limpo (exit 0) |

## 4. Checklist de Handoff — Apêndice E

| Item | Questão | Resposta | Evidência | Auditoria F9 |
| --- | --- | --- | --- | --- |
| 1 | Contrato, dimensões, domínio e consumidores | SIM | Todas as 13 operações registradas em `SUPPORTED_OPERATIONS`, `_DISPATCH_TABLE` e anunciadas por `core.capabilities`/`rpc.capabilities`, com validação estrita de payload, tipos, finitude e envelope RPC `api_version=1.0`. | CONFORME |
| 2 | Status, diagnósticos e proveniência | SIM | Todas as respostas retornam envelope tipado (`status`, `result`, `assumptions`, `diagnostics`, `provenance`, `warnings`, `error`), `strict_json_dumps` verificado em todos os cenários e avisos ADR-013 explícitos (`UNTRUSTED_CODE_CONTEXT_IGNORED`). | CONFORME |
| 3 | Caso analítico antes da otimização | SIM | Handlers expõem funções já validadas do motor (ARX/PRBS, PID/Lead/Lag/Lead-Lag, LTI `.pvm`, observador TS); recuperação de ganhos `L_i` via `np.linalg.solve(P, N_i)` após checagem `P_min_eigenvalue > 0`. | CONFORME |
| 4 | Oráculo independente | SIM | Suíte independente de oráculos, governança e segurança (`382 passed`) executada sem alterações nas tolerâncias ou no código produtor; novos oráculos específicos da Fase 15 rastreados em `WP-PH15-07-F9-PHASE15-PARITY-AUDIT-AND-E2E`. | CONFORME |
| 5 | Ownership e ouro | SIM | Alterações estritamente dentro de `allowed_paths` da F1 (`control_lab/core/rpc.py`, `tests/unit/f1/test_phase15_missing_engine_rpcs.py`); `scripts/verify_fixtures.py` confirmou integridade dos 11 schemas e 7 fixtures ouro. | CONFORME |
| 6 | CPython e Pyodide no domínio anunciado | SIM/ESCOPO | Validado em CPython (`223 passed` F1 + `382 passed` oráculos/governança/segurança) sem dependências fora do núcleo científico Pyodide; integração bridge TypeScript e browser/Wasm pertence a `WP-PH15-02`–`WP-PH15-07`. | CONFORME |
| 7 | Versionamento, schema e revisão | SIM | Adição estritamente compatível ao envelope RPC `1.0`, preservando `model_ref`/`dataset_ref` com `id` e `revision` e rejeitando campos extras não suportados nos handlers de I/O. | CONFORME |
| 8 | Logs, matrizes e benchmark | SIM/ESCOPO | Evidências objetivas registradas acima (`ruff`, `mypy`, `pytest`, `verify_fixtures.py`, `git diff --check`); não há reivindicação de benchmark de desempenho neste WP. | CONFORME |
| 9 | Experimental e maturidade | SIM | Nenhuma alteração na classificação de maturidade ou em `control_lab/experimental/sdp_educational/`; limites de recurso (`100_000` PRBS, `50_000` passos TS, `DEFAULT_MAX_PVM_BYTES`) e passividade ADR-013 aplicados. | CONFORME |
| 10 | Limitações e acompanhamento | SIM | Contratos TypeScript/bridge (`WP-PH15-02-F7-PHASE15-BRIDGE-CONTRACTS`), UI das Abas 1/2/3/Workspace/6/7 (`WP-PH15-03` a `WP-PH15-06`) e oráculos/E2E Playwright da Fase 15 (`WP-PH15-07-F9-PHASE15-PARITY-AUDIT-AND-E2E`) permanecem explicitamente rastreados na sequência da Fase 15. | CONFORME |

## 5. Assinatura da auditoria

- Revisor independente: `f9-integration-qa` (Frente Independente F9)
- Commit SHA auditado: `4cb47afc1695d4087a6812756f83273a788e8cd2`
- Data (UTC): `2026-12-04`
- Veredito F9: accepted
- Escopo de aceite: `WP-PH15-01-F1-MISSING-ENGINE-RPCS` (`T-PH15-01`) aprovado em CPython quanto a ownership F1, contratos RPC das 13 operações, passividade ADR-013, limites de recursos, tipagem estrita (`mypy`/`ruff`) e ausência de regressões nos oráculos, governança, segurança e fixtures ouro.
