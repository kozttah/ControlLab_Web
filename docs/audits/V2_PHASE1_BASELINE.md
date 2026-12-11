# Baseline da Fase 1 (ControlLab Web 2.0) — `WP-V2-P01-01-F9-BASELINE`

**Data (UTC):** 2026-12-10 · **Frente:** `f9-integration-qa` · **Artefato estruturado:** [v2_phase1_baseline.json](./v2_phase1_baseline.json)

Este documento fixa a referência de regressão, a matriz de jornadas, as medições de tempo/memória e o inventário de dívida técnica por frente antes das refatorações da **Fase 1 da 2.0**. Nenhuma decisão de extração ou remoção usa tamanho de arquivo como critério isolado.

---

## 1. Referências Git e estado de incorporação da linha 1.x

| Referência | SHA / Alvo | Observação |
| --- | --- | --- |
| `main` (`HEAD` baseline) | `2731fd784bb95ceb46671b8a8b72b0021ffd5277` | Canal de prévia da 2.0 |
| `origin/stable` | `42a0811792c3f160f73b42e14dbf6de52f88e591` | Canal estável 1.x em produção |
| `origin/release/1.0` | `fba745deae548768d05dcab983c4a96818652e5c` | Registro histórico do release 1.0 |
| Tag `v1.0.1` | `4d64c30` | Já ancestral direto de `main` |
| Tag `v1.0.0` | `c3ada14` | Já ancestral direto de `main` |

**Correções 1.x a incorporar:** **nenhuma pendência de produto**. Os únicos dois commits presentes em `origin/stable` fora de `main` são específicos do canal estável (`c3e97f2` — CI/publicação da `stable` e `42a0811` — diretiva de dois canais) e **não** devem ser mesclados na 2.0; os três commits exclusivos de `origin/release/1.0` (`55459f1`, `c5098ed`, `fba745d`) são registros documentais de auditoria da 1.0.

---

## 2. Referência de desempenho e memória (CPython local)

**Escopo de hardware:** container Linux (`Linux-6.18.65-x86_64`, Python `3.12.16`, Node `v22.23.5`, `7.8 GiB` RAM); não constitui aprovação em notebook de referência. Solvers SDP externos opcionais (`clarabel`/`cvxpy-base`) não estão instalados neste ambiente, portanto a medição foca o núcleo `NumPy`/`SciPy` nativo e as suítes de contrato/integração.

### Workloads científicos medidos (`tracemalloc` + RSS)

| Workload | Repetições | Mediana (ms) | p95 (ms) | Pico `tracemalloc` (KiB) | Max RSS processo (MiB) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `B-CARE-12x3` (`design_lqr` contínuo) | 10 | 74.491 | 77.809 | 122.0 | 114.9 |
| `B-DARE-12x3` (`design_lqr` discreto) | 10 | 74.116 | 83.397 | 119.0 | 115.0 |
| `B-ARX-PRBS` (`fit_arx`) | 5 | 292.959 | 307.581 | 296.5 | 116.2 |

### Suítes representativas medidas

| Suíte / Comando | Resultado | Tempo |
| --- | --- | ---: |
| `python scripts/project_governance.py` | Pass (`187` aceitos / `215` WPs) | < 1 s |
| `python -m pytest -q tests/integration/` | `25 passed` | 4.63 s |
| `node --test tests/integration/test_run_web_tests_fail_closed.test.mjs` | `8 passed` | 3.57 s |
| `python -m pytest -q tests/oracles/test_golden_fixtures.py` | `12 passed` | 1.05 s |
| `tests/unit/f1/test_io_ctrlab_and_pvm.py` + `tests/unit/f6/test_native_sdp_and_exports.py` (nativo) | `65 passed` (`n=24` envelope `0.45s`, round-trip `.ctrlab` `0.38s`, TS/PDC nativo `0.17s`, `B-CARE-12x3` `.pvm` `0.15s`) | 5.10 s |

---

## 3. Matriz de jornadas e proteção de contratos

Todas as 8 jornadas centrais (`J-01` a `J-08`) estão mapeadas em [v2_phase1_baseline.json](./v2_phase1_baseline.json) para suas suítes protetoras em `tests/unit/`, `tests/oracles/`, `tests/wasm/`, `tests/e2e/`, `tests/security/` e `tests/performance/`.

- **Superfície RPC (`control_lab/core/rpc.py`):** **82** operações registradas; **79** referenciadas literalmente em `web/` e **3** operações de sonda/capacidades (`rpc.ping`, `rpc.capabilities`, `optimization.capabilities`).
- **Contratos protegidos:** 13 JSON Schemas em `contracts/schemas/`, 8 fixtures ouro com checksums SHA-256 (`contracts/fixtures/checksums.sha256` e `contracts/fixtures/phase16/checksums.sha256`), 6 exemplos normativos em `contracts/examples/` e 2 especificações de operação em `contracts/operations/`.

---

## 4. Inventário de dívida e chamadores por frente (`F1`–`F9`)

Medição estática da base atual: `control_lab/` tem **85 arquivos Python (63.585 linhas, 32 blocos `except Exception` amplos, 0 módulos órfãos)**; `web/` tem **54 arquivos TS/JS/CSS (71.544 linhas, 220 pontos de HTML dinâmico em 13 arquivos)**.

| Frente | Alvos prioritários (extração / consolidação / auditoria) | Sinal estrutural e chamadores | Pacote na Fase 1 |
| --- | --- | --- | --- |
| **F1** | `control_lab/core/rpc.py`, `control_lab/core/models.py`, `control_lab/io/pvm.py` | `models.py` tem **53** chamadores diretos (exige preservação de re-exports); `rpc.py` (**19** chamadores, 82 ops, 2 `except` amplos); `pvm.py` (**9** chamadores). | `WP-MNT17-04-F1-RPC-MODELS`, `WP-MNT17-05-F1-PVM`, `WP-V2-P01-02-F1-CLEAN` |
| **F2** | `control_lab/statespace/design.py` | 1.336L, coeso, 0 `except` amplos; sem divisão artificial. | — |
| **F3** | `control_lab/frequency/mimo/synthesis.py` | 1.962L, 2 `except` amplos a auditar. | `WP-MNT17-03-F9-ERRORS` |
| **F4** | `control_lab/identification/` (`validation.py`, `preprocessing.py`, `arx.py`, `subspace.py`, `oe.py`) | **12** `except` amplos (5 em `validation.py`, 3 em `preprocessing.py`, 2 em `arx.py`, 1 em `subspace.py`, 1 em `oe.py`). | `WP-MNT17-03-F9-ERRORS` |
| **F5** | `control_lab/fuzzy/ts_observer.py` | 2.554L, 65 funções; separar decomposição, síntese e simulação preservando oráculos. | `WP-MNT17-06-F5-OBSERVER` |
| **F6** | `control_lab/optimization/backends/native_core.py` + backends SDP | `native_core.py` (6.206L, 11 chamadores); **15** `except` amplos nos backends (`clarabel_cvxpy.py`=6, `native_core.py`=2, `clarabel_direct.py`=2, demais=5). Modularizar o solver por último, sem alterar o método numérico. | `WP-MNT17-03-F9-ERRORS`, `WP-MNT17-11-F6-SDP` |
| **F7** | `web/bridge/protocol.ts`, `web/bridge/mock_adapter.ts` | `protocol.ts` tem o maior fan-in do frontend (**78** chamadores); `mock_adapter.ts` (**26** chamadores). Preservar barrel exports. | `WP-MNT17-07-F7-PROTOCOL` |
| **F8** | `lmi_view.ts`, `ts_modeling_view.ts`, `statespace_view.ts`, `workspace_dock.ts`, `scientific_chart.ts`, `styles.css` + HTML dinâmico | **220** pontos de `innerHTML`/`insertAdjacentHTML` em 13 arquivos (topo: `lmi_view.ts`=34, `siso_view.ts`=31, `ts_modeling_view.ts`=29, `mimo_view.ts`=25); `scientific_chart.ts` tem **20** chamadores. | `WP-MNT17-02-F8-DOM`, `WP-MNT17-08` a `10`, `WP-V2-P01-03-F8-CLEAN` |
| **F9** | Governança, `PROJECT_STATE.json` (9.131L / ~422 KB) e consolidação de suítes | Compactar histórico de WPs encerrados com SHA-256 em `WP-MNT17-12-F9-GOV`; auditar redundância nominal sem perder cobertura científica/E2E/segurança. | `WP-MNT17-01`, `03`, `12`, `13`, `WP-V2-P01-04`, `05` |

---

## 5. Regra de uso deste baseline na Fase 1

1. Nenhum WorkPackage da Fase 1 pode relaxar tolerâncias em `tests/oracles/`, alterar `contracts/fixtures/` ou quebrar a paridade das 82 operações RPC sem pacote corretivo próprio.
2. Remoções exigem prova de ausência de chamadores (inclusive importações relativas, registros dinâmicos, exemplos e testes de contrato).
3. As contagens de linhas e arquivos aqui registradas são **fotografia diagnóstica**, não invariantes congelados (`AUD-016`).
