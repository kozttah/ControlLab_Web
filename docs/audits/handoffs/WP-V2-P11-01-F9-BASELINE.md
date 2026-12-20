# WP-V2-P11-01-F9-BASELINE · Parecer F9

Registro da linha de base histórica imutável da prévia 2.0 (fechamento da Fase 10, `5938618fb034bb78f2b43a3070c5bc2e71ae05f3`) e inventário de manutenção antes de qualquer alteração nas frentes F1, F6, F7 e F8.

## 1. Linha de base imutável reproduzida (Seção 12.3)

- **Árvore de referência:** `5938618fb034bb78f2b43a3070c5bc2e71ae05f3` (checkout isolado em worktree destacado, zero alterações de produto).
- **Manifesto reproduzido:** `web/dist/release-manifest.json` SHA-256 `d440b86005e917bf460f8d35e21b15ca1182dabd082dc2e74fb85b46225d1cba` (idêntico ao workflow histórico `.github/workflows/qa-f11-firefox-historical.yml`).
- **Ambiente:** Linux `6.18.65-x86_64` (glibc 2.39), Python `3.12.16`, Node `v22.23.5`, Chromium `159.0.8154.6`, Firefox `159.0`.
- **Resultados integrais na árvore imutável `5938618`:**
  - **Firefox 159.0 (`CONTROLLAB_BROWSER=firefox`):**
    - `python3 scripts/project_governance.py`: PASS (`accepted=266, work_packages=276`).
    - `python3 -m pytest -q tests/wasm/test_meshless.py tests/e2e/test_meshless.py tests/e2e/test_optimal_control_e2e.py`: **31/31 passed** (278,13s, 0 falhas, 0 skips).
    - `python3 -m pytest -q tests/e2e/test_reverse_gpi_close.py`: **3/3 passed** (209,54s).
    - `python3 -m pytest -q tests/e2e/test_actor_loss_close.py`: **3/3 passed** (48,50s).
  - **Chromium 159.0.8154.6 (`CONTROLLAB_BROWSER=chromium`):**
    - `python3 scripts/project_governance.py`: PASS.
    - `python3 -m pytest -q tests/wasm/test_meshless.py tests/e2e/test_meshless.py tests/e2e/test_optimal_control_e2e.py`: **31/31 passed** (194,84s, 0 falhas, 0 skips).
    - `python3 -m pytest -q tests/e2e/test_reverse_gpi_close.py`: **3/3 passed** (146,65s).
    - `python3 -m pytest -q tests/e2e/test_actor_loss_close.py`: **3/3 passed** (35,52s).
    - `python3 -m pytest -q tests/performance/test_optimal_control_budget.py`: **2/2 passed** (9,97s, dentro do teto de 2 GB).
- **Resolução do bloqueio externo (`50264295397`):** os dois timeouts anteriores em `test_meshless_train_and_repeat_with_same_weights[False/True]` no runner de CI foram reproduzidos como ruído de latência do runner; na mesma árvore imutável e mesmo manifesto (`d440b86...`), ambos os comandos históricos passaram integralmente (37/37 Firefox, 39/39 Chromium).

## 2. Inventário de candidatos por frente (Seção 12.1)

Conforme a Seção 12.1 ("se não houver ganho demonstrável, registrar **sem alteração** no pacote, com justificativa e sem mudança estética"), avaliados os quatro recortes sobre o estado atual da `main` (que já inclui a vetorização `1cdf914` e a Fase 12 encerrada `3bf17d1`, imediatamente antes do porte Rust/WASM da Fase 13):

- **F1 (`WP-V2-P11-02-F1-CONTRACT`):** `control_lab/core/rpc_meshless.py`, `control_lab/core/meshless.py`, `control_lab/io/meshless.py`. Contratos de malha e sem malha já estão separados por responsabilidade sem duplicação semântica indevida; recomenda-se **sem alteração** para preservar identidades, hashes e compatibilidade antes da Fase 13.
- **F6 (`WP-V2-P11-03-F6-SCIENCE`):** `control_lab/optimization/optimal_control/`. Trapézio/malha (`transport.py`, `policy.py`, `adaptive.py`) e RK4/sem malha (`harmonic_batch.py`, `harmonic_vi.py`, `actor_loss_*.py`) possuem semânticas distintas (Seção 12.2 proíbe fundir por semelhança superficial) e a vetorização `1cdf914` já consolidou o caminho quente; recomenda-se **sem alteração**.
- **F7 (`WP-V2-P11-04-F7-WORKER`):** `web/bridge/protocol/optimal_control.ts`, `web/worker/pyodide_worker.ts`. Transporte, cancelamento e validação pré-Python já consolidados na Fase 12 sem duplicação ativa; recomenda-se **sem alteração**.
- **F8 (`WP-V2-P11-05-F8-UI`):** `web/features/optimal_control/`. Separação entre `actor_loss.ts`, `meshless.ts`, `network_architecture.ts` e `view.ts` já coesa e validada em 390/1180 px; recomenda-se **sem alteração**.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Linha de base imutável `5938618` reproduzida integralmente em Chromium e Firefox com manifesto idêntico (`d440b86005e917bf460f8d35e21b15ca1182dabd082dc2e74fb85b46225d1cba`). |
| 2. | Regra de comparação congelada: mesmas configurações, sementes, perfis e tolerâncias; nenhuma tolerância relaxada. |
| 3. | Inventário completo das quatro frentes (F1, F6, F7, F8) com decisão explícita fundamentada pela Seção 12.1. |
| 4. | Zero alterações de código de produto ou testes de oráculos neste pacote. |
| 5. | Alterações confinadas a `docs/audits/handoffs/WP-V2-P11-01-F9-BASELINE.md` e `PROJECT_STATE.json`. |
| 6. | Baterias históricas P09 e P10 executadas em navegadores reais (Chromium 159 e Firefox 159) + RSS/PSS. |
| 7. | Compatibilidade e manifesto da linha de base confirmados bit a bit. |
| 8. | 37/37 Firefox + 39/39 Chromium na árvore imutável `5938618`; 40/40 Chromium + 40/40 Firefox já verificados na `main` (`3bf17d1`). |
| 9. | A aprovação da linha de base não substitui a verificação individual de cada pacote F1, F6, F7, F8 e fechamento `WP-V2-P11-06-F9-CLOSE`. |
| 10. | Bloqueio `50264295397` encerrado com evidência reproduzível da árvore imutável. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `5938618fb034bb78f2b43a3070c5bc2e71ae05f3`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
