# Handoff F9 — WP-PH15-07-F9-PHASE15-PARITY-AUDIT-AND-E2E

## 1. Escopo
Parecer de fechamento da paridade motor–UI da Fase 15. Acrescenta oráculos algébricos independentes e teste Playwright do fluxo nominal no Workspace, sem alterar motor, contratos ou workflow nesse pacote. O candidato integrado mantém o controlador não linear beta do PR #3; não certifica estabilidade conjunta, não valida perfis fora da receita setorial suportada e não encerra as Fases 16/17.

## 2. Evidências e comandos
- Candidato original `f7a1faf03ae418132257ea52ea983a7ddbb51d84`: [jobs A–G e logs](https://github.com/kozttah/ControlLab_Web/actions/runs/47814817759), ambos os perfis B aprovados. `ruff check control_lab tests` (Ruff 0.11.13) aprovado; `pytest tests/oracles/ tests/security/ -q`: 389 passaram. O fluxo nominal móvel Playwright passou em Chromium 158.0.8127.0 e Firefox da revisão 1572: matrizes Ac, Bc, rejeição de períodos distintos, badge e aviso de nominalidade. O teste aciona o Worker real; não usa simulacro do resultado.
- Candidato integrado `c2e0147ae3ed31bebfa9d7cf830558fd2fe3fa69`: mesmos dois arquivos de teste, byte a byte, sobre o merge do [PR #3](https://github.com/kozttah/ControlLab_Web/pull/3). [Logs e versões completas](https://github.com/kozttah/ControlLab_Web/actions/runs/47821063327): A–G aprovados, oito jobs incluindo os dois perfis B; publicação Pages não aplicável ao ramo de auditoria. Jobs A–G usam runners Ubuntu, Python 3.12.14, Node 24.22.1 e dependências versionadas em `scripts/requirements-ci.lock` e `scripts/requirements-browser.lock`. Jobs E/G executam os E2E reais e D utiliza Pyodide. Os artefatos de log estão nas respectivas execuções.
- T-PH15-05F no candidato combinado: `CL_REQUIRE_PHASE15_05F=1 TS_OBS_05F_DSL=docs/audits/evidence/phase15-05f/observador.lmi node --test tests/oracles/phase15_ts_observer_cross.test.mjs`: 3 testes passaram, zero falhas e zero skips. Os arquivos da validação MATLAB/YALMIP e o documento ilustrado foram conferidos byte a byte entre os candidatos.
- Execuções externas 05F: [handoff normativo](WP-PH15-05F-F8-LMI-DSL-3INDEX-FORALL-AND-NONLINEAR-OUTPUT-OBS.md). CVXPY 1.9.4 e MATLAB Online R2026b Update 2, YALMIP R20250626_fix2: sete blocos, folgas na origem de −0,0001 e erro máximo zero nos vetores de referência. Validação estrutural e coeficientes, sem chamada de solver; MATLAB não passou a integrar o CI.
- `git diff --check` e `python3 scripts/project_governance.py`: ambos aprovados no dossiê final (171 pacotes aceitos).

## Checklist do Apêndice E

| Item | Resposta e evidência F9 |
| --- | --- |
| 1. Contrato | Conforme: entradas/saídas do RPC existentes, chamadas nas suítes independentes e no Workspace real; nenhum contrato ajustado para passar. |
| 2. Diagnósticos | Conforme: teste rejeita período incompatível e exige diagnóstico, além de verificar a proveniência nominal no caso aceito. |
| 3. Caso analítico | Conforme: PRBS, BIC de ARX, PID/Lead/Lag, PBH, Gramianos, LQI/Kalman, equações matriciais e estrutura da interconexão têm referências explícitas. |
| 4. Independência | Conforme: referências por álgebra e menores quadrados, não por outro caminho que invoque os mesmos RPCs; coeficientes TS cruzados também confrontados com entradas externas. |
| 5. Ownership | Conforme: suíte em `tests/oracles/` e `tests/e2e/`; nenhum golden ou baseline modificado para esconder defeitos. |
| 6. Runtimes | Conforme: CPython nos oráculos e navegador/Worker Pyodide no E2E; MATLAB externo explicitamente separado. |
| 7. Versões | Conforme: nenhuma migração de schema ou versão de API pelo 07. |
| 8. Evidências | Conforme: logs A–G e referências aos comandos acima; sem redução de cobertura nem novo benchmark normativo neste pacote. |
| 9. Maturidade | Conforme: o Workspace mantém prévia nominal distinta; o tipo não linear do PR #3 permanece beta e sem garantia de estabilidade. |
| 10. Limitações | Conforme: `dt` incompatível é rejeitado; passividade .pvm e limites dos runtimes são mantidos. Limitações do novo tipo constam no [ADR-016](../../architecture/ADR-016-nonlinear-dynamic-controller.md). |

## 5. Registro de aceite

- Revisor independente: F9.
- Commit SHA auditado: `c2e0147ae3ed31bebfa9d7cf830558fd2fe3fa69`.
- Data (UTC): 2026-12-07.
- Veredito F9: accepted.
- Escopo: T-PH15-01 a T-PH15-06, incluindo T-PH15-05F. Fecha a Fase 15 sem promover funcionalidades experimentais ou pendências de fases posteriores.
