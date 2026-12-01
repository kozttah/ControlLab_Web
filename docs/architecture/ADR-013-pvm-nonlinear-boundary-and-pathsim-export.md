# ADR-013 — Geração controlada de código, importação passiva e interoperabilidade PathView/PathSim

**Decisão original** — 2026-11-22. **Revisão** — 2026-12-01, abertura da Fase 12.

## Fronteira do requisito R-21

O ControlLab valida e interpreta os dados aceitos do arquivo, preservando seu conteúdo executável como texto. A importação, a reabertura de projetos e a simulação interna no navegador ou no CPython do ControlLab nunca avaliam código, expressões Python ou callbacks que chegaram em um arquivo. A extensão do arquivo, um hash e os metadados do autor não são autorizações de execução.

Na exportação, o ControlLab pode gerar código para execução explícita em outro aplicativo. O exportador serializa matrizes, ganhos, condições iniciais e descritores em formatos tipados. O código executável vem de templates versionados, com operações e bibliotecas definidas pelo gerador. O caminho linear já usa `codeContext.code` para declarações numéricas. A revisão autoriza estender esse princípio ao callback do controlador TS/PDC no PathView. Os indicadores `code_executed=false` e `requires_explicit_user_execution=true` dizem respeito a essa geração e ao acionamento separado da execução pelo usuário.

## Escopo auditado e extensão prevista

O perfil `.pvm` linear/saturação continua sendo o perfil padrão. O script PathSim segue como opção suportada para Fuzzy e TS/PDC com premissas disponíveis. A Fase 12 define um perfil TS/PDC explícito para o PathView 0.21.0 com PathSim 0.31.0. A UI deve apresentar a prévia do código e indicar o runtime externo antes do download.

O perfil TS/PDC usa a dinâmica da malha fechada num bloco ODE oficial e a exibirá em Scope. A aceitação depende do arquivo baixado pela via de produção, da abertura na interface oficial do PathView, da execução iniciada pelo usuário e da equivalência da trajetória com um oráculo independente. O [plano da Fase 12](./Phase12-TS-PDC-PathView.md) delimita as receitas, as hipóteses e os testes.

A ADR-006 continua aplicável. Um politopo incerto sem premissas disponíveis ao controlador não habilita a lei PDC dependente de $h_i(x)$, seja em PathView ou em PathSim. A importação passiva também se aplica aos arquivos gerados pelo novo perfil.

## Evidência do aceite original

A inspeção do registro oficial fixado do PathView `0.21.0` e ensaios reais ponta a ponta em `tests/unit/f1/test_dec_open_07_pathsim.py` estabelecem uma fronteira clara e definitiva:

### 1. Escopo nativo do formato passivo `.pvm` (`controllab.pathview.scalar.v1` / `clocked.v2`)

A exportação `.pvm` (`control_lab.io.make_pvm` / `export_pvm` / RPC `io.export_pvm`) cobre oficialmente todos os blocos lineares e de saturação redutíveis ao registro oficial do PathView `0.21.0`:

- Plantas `StateSpace` (contínuas e discretas de taxa única), em malha aberta ou fechada com saturação opcional;
- `StateFeedbackController` (LQR / realimentação de estados com pré-filtro opcional $N$);
- `DynamicController` contínuo ou discreto, incluindo compensadores SISO, observadores/LQG e **controladores dinâmicos MIMO $H_\infty$** sintetizados via `design_hinf_mixed_sensitivity` (`ADR-012`).

A cadeia completa `make_pvm` → `pathview.converter.generate_python` (PathView `0.21.0` sem modificações) → simulação em PathSim `0.31.0` foi validada para controlador dinâmico MIMO $H_\infty$ contra integração independente `scipy.integrate.solve_ivp` (`DOP853`, `rtol=1e-10`, `atol=1e-12`) com erro máximo `< 1e-4`.

### Script externo PathSim 0.31.0

- **API Python**: `control_lab.io.generate_pathsim_script(plant, controller=None, scenario=None)` (`control_lab/io/pvm.py`) retorna `Result` com `code_executed=False` e `requires_explicit_user_execution=True`, produzindo código Python autossuficiente (zero dependência de `control_lab` no script gerado):
  - Para `TSStateSpace(kind="ts_measured")` (+ `PDCController` opcional): gera `ts_pdc_rhs` e `run_pathsim_simulation` sobre `pathsim.blocks.ODE` + `RKCK54` + `Scope`, validado em PathSim `0.31.0` real contra `scipy.integrate.solve_ivp` (`max_err < 1e-4`).
  - Para `FuzzySystem` (Mamdani e TS): gera avaliador NumPy completo (`eval_fuzzy_point`) e `run_pathsim_simulation` sobre `Source` + `Function` + `Scope`, validado em PathSim `0.31.0` real contra `control_lab.fuzzy.evaluate` (`max_err < 1e-4` em Mamdani/TS e `< 1e-10` em multi-saída).
- **Contrato RPC**: `io.export_pathsim_script` registrado em `control_lab/core/rpc.py` (`SUPPORTED_OPERATIONS` e `core.capabilities`), validado contra `rpc_response.schema.json`, aceitando modelos inline ou por referência no store, sempre emitindo `code_executed=False`, `requires_explicit_user_execution=True` e `media_type="text/x-python"`.
- **Interface Web (Aba 5 — Fuzzy)**: botão `#btn-fuzzy-export-pathsim` (`web/features/views/fuzzy_view.ts`) conectado a `io.export_pathsim_script`, abrindo o modal passivo `#controllab-export-modal` com aviso explícito de execução manual (`ADR-013`) e download do arquivo `.py`.
