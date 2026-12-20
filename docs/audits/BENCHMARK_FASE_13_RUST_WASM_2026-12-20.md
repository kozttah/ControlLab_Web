# Benchmark Ponta a Ponta · Fase 13 (Rust/WASM) — WP-AUDIT3-FIX-P13-19-F9-BENCH

- **Data (UTC):** 2026-12-20
- **Artefato WASM medido:** `web/dist/wasm/optimal_control_rust.wasm`
- **Tamanho:** `94235` bytes
- **SHA-256:** `ddd108d4d7ae6876d12f7cf6b9d502f8a6be9fd4627271dcf017fa9d95fac047`
- **Ambiente de medição:** Linux x86_64 (VM CI/devbox), Python 3.12.16, Rust 1.100.0 (`wasm32-unknown-unknown`), Chromium 159 (Playwright).

## 1. Distinção obrigatória de escopo

1. **Medição nativa (CPython + `ctypes` cdylib):** mede o encadeamento completo `build_transport -> solve_policy`, `solve_adaptive` e `train_harmonic_vi` em CPython Linux.
2. **WASM isolado no navegador (Chromium HTTP local):** `tests/wasm/test_rust_worker_execution.py` executa `cl_transport_uniform -> cl_howard_solve` diretamente no binário `optimal_control_rust.wasm` servido por HTTP local (`./wasm/optimal_control_rust.wasm`) com verificação de paridade contra Python (`atol=1e-12`) e prova de falha fechada (`HTTP 404 -> WASM_FORCED_EXECUTION_FAILED`) quando o `.wasm` é removido em modo forçado.
3. **Jornada de interface / manifesto (`web/dist/`):** `tests/e2e/test_rust_engine_selection.py` valida integridade SHA-256 em `release-manifest.json`, seletor `#optimal-engine-select` (`Python`, `Rust/WASM`, `Automático` conservador), HTTP 200 de `./wasm/optimal_control_rust.wasm` e ausência de transbordo em viewport móvel `390x844`.
4. **Limitação explícita:** não houve medição pareada em hardware físico externo (PC de 2017 e celular real em Chromium e Firefox) dentro desta execução em VM.

## 2. Dados brutos pareados (5 pares quentes alternados — nativo CPython vs Rust)

| Caso | Motor | Amostras (ms) | Mediana (ms) | IQR (ms) | Razão (Py/Rs) | Paridade verificada |
| --- | --- | --- | ---: | ---: | ---: | --- |
| Malha uniforme 2D (`13x13`, 5 ações, oscilador) | Python | `28.646, 29.155, 29.639, 30.607, 37.470` | `29.639` | `5.138` | — | Referência |
| Malha uniforme 2D (`13x13`, 5 ações, oscilador) | Rust (transporte + Howard) | `3.146, 2.048, 2.219, 2.101, 2.624` | `2.219` | `0.810` | **13,36x** | `atol <= 1e-9`, política exata |
| Malha adaptativa 2D (`7x7 -> refinado`) | Python | `46.504, 47.415, 47.503, 47.303, 47.577` | `47.415` | `0.637` | — | Referência |
| Malha adaptativa 2D (`7x7 -> refinado`) | Rust (transporte + Howard em cada nível) | `19.263, 19.419, 19.257, 19.062, 19.166` | `19.257` | `0.227` | **2,46x** | `atol <= 1e-8`, política exata |
| Sem malha 6D (`64 pts`, 1 época, sementes `0,1,2`) | Python vetorizado (`1cdf914`) | `59.359, 44.388, 52.031` | `52.031` | — | — | Referência |
| Sem malha 6D (`64 pts`, 1 época, sementes `0,1,2`) | Híbrido (Rust RK4/VJP via ctypes + Python MLP/Adam) | `438.905, 358.652, 549.238` | `438.905` | — | **0,12x** (overhead ctypes em micro-lotes) | `atol <= 1e-10` nos pesos |

## 3. Comandos de reprodução

```bash
python3 scripts/build_release.py && npm --prefix web run build && python3 scripts/build_release.py --manifest && python3 scripts/build_release.py --verify
python -m pytest -q tests/wasm/test_rust_worker_execution.py tests/performance/test_rust_full_pipeline.py tests/e2e/test_rust_engine_selection.py
```

## 4. Decisão fundamentada por perfil

- **Desktop (Chromium/Firefox):** manter **`Python` como padrão** e **`Automático` conservador em Python** (`profileQualifiedForAuto = false`). Embora a cadeia de malha apresente ganho expressivo em nativo (`2,46x`–`13,36x`), o treino sem malha em lotes pequenos mostrou overhead de fronteira sobre a vetorização NumPy (`1cdf914`) e faltam medições pareadas completas em Pyodide no hardware alvo (PC 2017). A seleção manual `Rust/WASM` fica disponível para avaliação explícita.
- **Mobile (390px, Chromium/Firefox):** manter **`Python` como padrão** e **`Automático` conservador em Python** até coleta de pares quentes alternados em celular real com a mesma arquitetura de rede e orçamento.
