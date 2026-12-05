# Handoff e Auditoria F9 — WP-PH15-05C-F1-TS-OBS-SPEC-RPC

**WorkPackage:** `WP-PH15-05C-F1-TS-OBS-SPEC-RPC`  
**Frente produtora:** F1 (`f1-core-io`)  
**Fase:** `Phase15-Engine-To-UI-Feature-Parity`  
**Normas aplicáveis:** `CL-DIR-001` (Seções 13.1, 13.2, 13.11, `R-01`, `R-05`, `R-20`, `R-21` e Apêndice E), `ADR-013`, `docs/architecture/Phase15-Engine-To-UI-Feature-Parity.md` (`T-PH15-01`, `T-PH15-05`)  
**Commit base (HEAD):** `31771bd33ab223d3ac5f8c471210d1ab8ed65267` (+ incremento local F1 em `control_lab/core/rpc.py` e `tests/unit/f1/`)  
**Data (UTC):** `2026-12-05`

## 1. Escopo da entrega auditada

A entrega da frente F1 expõe via protocolo RPC canônico (`control_lab/core/rpc.py`) a decomposição automática em base medida e vértices de perturbação para observadores Takagi–Sugeno com premissas não medidas (`WP-PH15-05B-F5-TS-OBS-AUTO-DECOMP`) e unifica a síntese LMI, o registro de controlador dinâmico canônico no `store` e a simulação temporal fiel:

1. **Nova operação `fuzzy.derive_ts_unmeasured_observer_spec` (`SUPPORTED_OPERATIONS` e `_DISPATCH_TABLE`):**
   - Resolve modelos `TSStateSpace` inline (`ts_model`/`plant`/`model`) ou via referência no `store` (`ts_model_ref`/`plant_ref`/`model_ref`), rejeitando modelos não suportados (`StateSpace` LTI, `TSStateSpace(kind="polytopic_uncertain")` ou discretos `dt is not None`) com `UNSUPPORTED_MODEL` e entradas ausentes/inválidas com `VALIDATION_ERROR`.
   - Suporta os 3 modos formais (`dmvt_nonlinearity`, `gradient_factorization`, `user_defined`), retornando `Am_vertices`/`measured_A_vertices`, `Cm_vertices`/`measured_C_vertices`, `measured_B_vertices`, `delta_A_vertices`, `delta_C_vertices`, `n_plant_rules`, `n_measured_rules`, `n_perturbations`, `measured_indices`, `unmeasured_indices`, `measured_premises`, `unmeasured_premises`, `references`, `ts_model_ref` e `code_executed: False`.
2. **Integração em `optimization.ts_unmeasured_observer_lmi` e DTO `DynamicController` canônico (`observer_based`):**
   - Quando acionada sobre `TSStateSpace` (sem limites jacobianos manuais legados), delega a `derive_ts_unmeasured_observer_spec` para sintetizar $L_i$ ($i = 1, \dots, r_m$) sobre a base medida $(\bar{A}_i, \bar{C}_i)$ e os vértices $(\Delta A_k, \Delta C_k)$ sem dupla contagem das premissas não medidas, inferindo `user_defined` quando `delta_A_vertices` explícitos são fornecidos.
   - Constrói, valida via round-trip `DynamicController.from_dict` e registra no `store` o objeto canônico `observer_controller` (`interconnection_scheme="observer_based"`, portas tipadas `y`/`u_ff` $\to$ `x_hat` e metadados completos em `provenance["ts_observer"]`) pronto para persistência e listagem no Workspace Dock.
3. **Integração fiel em `fuzzy.simulate_ts_unmeasured_observer` e suíte unitária F1 (`tests/unit/f1/`):**
   - Evolui a planta TS completa contra o observador agendado estritamente pelas premissas medidas (`ts_model` + `spec`), preservando compatibilidade integral com payloads explícitos legados (`A_vertices`/`C_vertices`, `jacobian_min`/`jacobian_max`, `premise_weights`) e cobrindo os 3 modos, resoluções via `store` e convergência fim a fim em `tests/unit/f1/test_phase15_ts_obs_spec_rpc.py` e `tests/unit/f1/test_phase15_missing_engine_rpcs.py`.

## 2. Verificações técnicas, consistência matemática, segurança (R-21 / ADR-013) e ownership

- **Isolamento estrito de ownership (`git status --short`):** modificados apenas `control_lab/core/rpc.py` e `tests/unit/f1/test_phase15_missing_engine_rpcs.py`, e adicionado `tests/unit/f1/test_phase15_ts_obs_spec_rpc.py`. Zero arquivos tocados fora de `allowed_paths` da F1.
- **Higiene estática e segurança (`R-21`, `ADR-013`):** varredura direta nos arquivos tocados confirmou zero ocorrências de `# noqa`, `# type: ignore`, `eval(`, `exec(` ou `linalg.inv` (a única ocorrência de `compile(` em `rpc.py` é a expressão regular estática `_OPERATION_RE = re.compile(...)` pré-existente).
- **Auditoria matemática independente (F9):**
  - **Planta TS de 3 estados parcialmente observada independente dos testes F1:** F9 construiu via RPC um sistema simbólico distinto com $x \in \mathbb{R}^3$, $z_1 = x_1 \in [-1.2, 1.2]$ medida ($y_1 = x_1$) e $z_2 = \cos(x_3)$ não medida ($x_3 \in [-\pi/3, \pi/3]$), contendo acoplamento direcional não medido $\phi_2(x) = -3\phi_1(x)$ com $\phi_1(x) = 0.3\,x_3\cos(x_3)$ ($2^2 = 4$ regras na planta $\to r_m = 2$ regras na base medida).
  - **Exatidão de $(\bar{A}_i, \bar{C}_i)$ e cobertura convexa sem dupla contagem:** verificado analiticamente que `Am_vertices` coincidem à precisão de máquina (`atol=1e-12`) com $\bar{A}_0(z_1=1.2)$ e $\bar{A}_1(z_1=-1.2)$ com coluna 3 identicamente nula (zero dupla contagem de $z_2$). Em `dmvt_nonlinearity`, os $2^2 = 4$ cantos cobrem $[\,0.3(0.5 - \pi\sqrt{3}/6),\, 0.3\,]$ e $[\,-0.9,\,-0.9(0.5 - \pi\sqrt{3}/6)\,]$; em `gradient_factorization`, a SVD direcional reduz exatamente para $2^1 = 2$ vértices acoplados ($\Delta A_{1,2} = -3\,\Delta A_{0,2}$) contendo 300 inclinações secantes aleatórias fora da diagonal.
  - **Certificação espectral independente das LMIs, DTO `DynamicController` e convergência RK4:** nos 3 modos (`dmvt_nonlinearity`, `gradient_factorization`, `user_defined`) com $\alpha = 0.5$, `scipy.linalg.eigvalsh` independente confirmou $P = P^\top \succ 0$ ($\lambda_{\min}(P) \in [0.4127, 0.4221]$) e $\lambda_{\max}(\text{He}(P(\bar{A}_i + \Delta A_k) - N_i(\bar{C}_i + \Delta C_k)) + 2\alpha P) \le -1.688 < 0$ em todos os pares $(i, k)$, round-trip válido de `DynamicController.from_dict(observer_controller)` no `store` e convergência $\|x(t_f) - \hat{x}(t_f)\|_2 \le 1.04 \times 10^{-5}$ em `fuzzy.simulate_ts_unmeasured_observer`.

## 3. Evidências de execução independente (F9)

| Verificação | Comando | Resultado |
| --- | --- | --- |
| Lint (`ruff`) | `ruff check control_lab tests` | `All checks passed!` (exit 0) |
| Tipagem estática (`mypy`) | `mypy $(find control_lab -mindepth 1 -maxdepth 1 -not -name io -not -name __pycache__ \| sort) && mypy control_lab/io` | `Success: no issues found in 70 source files` + `Success: no issues found in 7 source files` (exit 0) |
| Unitários F1 + regressões F5/F6 | `pytest tests/unit/f1/ -q` + `pytest tests/unit/f5/test_phase15_ts_observer_auto_decomp.py tests/unit/f6/test_ts_unmeasured_observer_lmi.py -q` | `227 passed in 23.39s` (F1) + `10 passed in 15.90s` (F5/F6) (exit 0) |
| Oráculo matemático F9 + fixtures ouro | Ensaio independente F9 (planta TS 3 estados, 4 regras $\to r_m=2$, 3 modos, `eigvalsh` LMI + RK4) + `python3 scripts/verify_fixtures.py` | `F9_INDEPENDENT_ORACLE_ALL_PASSED` + 11 schemas e 7 fixtures ouro íntegros (exit 0) |
| Higiene de diff | `git diff --check` | Limpo (exit 0) |

## 4. Checklist de Handoff — Apêndice E

| Item | Questão | Resposta | Evidência | Auditoria F9 |
| --- | --- | --- | --- | --- |
| 1 | Contrato, dimensões, domínio e consumidores | SIM | `fuzzy.derive_ts_unmeasured_observer_spec`, `optimization.ts_unmeasured_observer_lmi` e `fuzzy.simulate_ts_unmeasured_observer` validam dimensões, finitude JSON estrita (`strict_json_dumps`), referências no `store` e DTO `DynamicController` (`observer_based`). | CONFORME |
| 2 | Status, diagnósticos e proveniência | SIM | Envelope RPC completo com `status`, `diagnostics` (`n_plant_rules`, `n_measured_rules`, `n_perturbations`, `P_min_eigenvalue`, métricas de erro), `assumptions` (`code_executed: False`), erros tipados (`VALIDATION_ERROR`, `UNSUPPORTED_MODEL`, `RESOURCE_LIMIT_EXCEEDED`) e `provenance["ts_observer"]`. | CONFORME |
| 3 | Caso analítico antes da otimização | SIM | Base medida analítica $(\bar{A}_0, \bar{A}_1)$ sem dupla contagem e limites jacobianos/acoplamento direcional verificados antes da síntese SDP tanto em modelos simbólicos quanto puramente por vértices ($4 \to r_m = 2$ e $2 \to r_m = 1$). | CONFORME |
| 4 | Oráculo independente | SIM | Ensaio independente F9 em planta TS de 3 estados validou `Am_vertices`, cobertura convexa de 300 pares secantes, factibilidade estrita `scipy.linalg.eigvalsh` de todas as LMIs $(i, k)$ nos 3 modos e convergência RK4 (`final_err <= 1.04e-5`); suíte de paridade final da Fase 15 rastreada em `WP-PH15-07-F9-PHASE15-PARITY-AUDIT-AND-E2E`. | CONFORME |
| 5 | Ownership e ouro | SIM | Alterações restritas exclusivamente a `control_lab/core/rpc.py` e `tests/unit/f1/`; `scripts/verify_fixtures.py` confirmou integridade SHA-256 e schema das 7 fixtures ouro e 11 schemas JSON. | CONFORME |
| 6 | CPython e Pyodide no domínio anunciado | SIM/ESCOPO | Validado integralmente em CPython (`227 passed` F1 + `10 passed` F5/F6) com serialização JSON finita pura compatível com o worker Pyodide; contratos TypeScript/bridge e UI/E2E pertencem a `WP-PH15-05D`, `WP-PH15-05E` e `WP-PH15-07`. | CONFORME |
| 7 | Versionamento, schema e revisão | SIM | `RPC_API_VERSION` preservada com extensão aditiva em `SUPPORTED_OPERATIONS`, retrocompatibilidade com payloads explícitos `A_vertices`/`C_vertices` e conformidade estrita de `observer_controller` com `DynamicController.from_dict`. | CONFORME |
| 8 | Logs, matrizes e benchmark | SIM/ESCOPO | Comandos e métricas objetivas (`min_eig(P)`, `max_lmi_eig`, `final_err`, contagens de testes) registrados nas Seções 2 e 3; teto `max_steps=50000` imposto na simulação RPC. | CONFORME |
| 9 | Experimental e maturidade | SIM | Política `R-21`/`ADR-013` respeitada (`code_executed: False`, sem `eval`/`exec`), teto `max_sector_vertices=1024` mantido e zero alterações em módulos experimentais. | CONFORME |
| 10 | Limitações e acompanhamento | SIM | Contratos TypeScript/bridge (`WP-PH15-05D-F7-TS-OBS-BRIDGE`), integração UI da Aba 7 + registro no Workspace Dock (`WP-PH15-05E-F8-TS-OBS-UI-AND-WORKSPACE-REG`), atualização do Manual (`WP-PH15-06`) e auditoria E2E final (`WP-PH15-07`) seguem rastreados em `PROJECT_STATE.json`. | CONFORME |

## 5. Assinatura da auditoria

- Revisor independente: `f9-integration-qa` (Frente Independente F9)
- Commit SHA auditado: `31771bd33ab223d3ac5f8c471210d1ab8ed65267`
- Data (UTC): `2026-12-05`
- Veredito F9: accepted
- Escopo de aceite: `WP-PH15-05C-F1-TS-OBS-SPEC-RPC` (`T-PH15-01`, `T-PH15-05`, `R-01`, `R-05`, `R-20`, `R-21`) aprovado em CPython quanto a ownership estrito F1 (`control_lab/core/rpc.py`, `tests/unit/f1/`), exposição de `fuzzy.derive_ts_unmeasured_observer_spec` nos 3 modos (`dmvt_nonlinearity`, `gradient_factorization`, `user_defined`), integração sem dupla contagem em `optimization.ts_unmeasured_observer_lmi` com geração e registro de `DynamicController` canônico (`interconnection_scheme="observer_based"`) e simulação fiel convergente em `fuzzy.simulate_ts_unmeasured_observer`, sem regressões em F1/F5/F6 ou fixtures ouro.
