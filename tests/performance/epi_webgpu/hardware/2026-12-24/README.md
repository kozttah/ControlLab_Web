# EPI-16 WebGPU em três GPUs físicas · 24/12/2026

Referência `a1371b33863a2efc4701ed8d6c126888ff1742f6` (coletor empacotado sobre `1f9df42a97c7033fcddc19d4245a6a142c88de19`, `ControlLab_EPI16_Hardware_Suite.html`, SHA-256 `378fc86d9cdaef56f4679e4ba78c8cbcdbe4ce675c8c5192c12fbdb46332840e`). Modo `epi_adv` (10 casos), preferência automática (`default`), operador `bellman_envelope` (`epi16-bellman-envelope-v1`), semente `12345`. Os três arquivos `ControlLab-suite/4` compartilham o mesmo `scriptHash` (`0568143807a851a73c4cc5fb1521382bf2e20087a58a4802ac396e53a473edd7`), sem emulação (`software: false`), sem fallback (`fallback: false`), sem passagem para segundo plano (`backgrounded: false`) e com `0` erros.

## Dados originais

- [Celular · ARM Valhall · Chrome Android](ControlLab-EPI16-bellman_envelope-default-complete-1798110812874.json)
- [Tablet · Qualcomm Adreno 7xx · Chrome Android](ControlLab-EPI16-bellman_envelope-default-complete-1798132253872.json)
- [Notebook · Intel Gen 9 · Edge 159 Windows](ControlLab-EPI16-bellman_envelope-default-complete-1798132612578.json)

## Tempos em milissegundos e custo físico (`J`)

| Caso | Celular (Valhall) | Tablet (Adreno 7xx) | Notebook (Intel Gen 9) | Custo `J` (Gen 9) | `J` 22/12 (`legacy`) | `max − min` (3 GPUs) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `static_flow` adaptativa (308 nós) | 1257,8 | 997,5 | **872,2** | **0,467188** | 0,489063 | `0,00e+0` |
| `double_integrator` adaptativa (320 nós) | 1772,9 | 1434,4 | **1347,3** | **1,443750** | 1,493750 | `0,00e+0` |
| `coupled_6x2` ELM (6D) | 1269,1 | 1019,0 | **831,5** | 0,541186 | **0,540456** | `6,79e−8` |
| `coupled_6x2` TS (6D) | **803,1** | 900,0 | 902,3 | 0,548780 | **0,542261** | `0,00e+0` |
| `coupled_12x4` ELM (12D) | 982,1 | **896,2** | 1027,2 | 0,612726 | **0,609985** | `2,02e−8` |
| `coupled_20x4` ELM (20D) | 1313,6 | **1250,8** | 1426,0 | 0,809679 | **0,808022** | `2,70e−5` |
| `undamped_6x3` ELM (`sc=0,5`) | 798,1 | **545,7** | 584,6 | **0,587341** | — | `7,43e−6` |
| `flow2d_obstacle_time` (2D, 289 nós) | 477,4 | **284,7** | 301,8 | **1,004170** | — | `0,00e+0` |
| `flow2d_obstacle_energy` (2D, 289 nós) | 541,5 | 357,3 | **337,4** | **0,967600** | — | `2,93e−3` |
| `coupled3d_flow_energy` (3D, 729 nós) | 515,2 | 372,4 | **249,0** | **0,408380** | — | `0,00e+0` |
| **Sessão completa (10 casos)** | **10954** | **8705** | **8130** | — | — | — |

Cada caso reporta `totalMs`. A sessão corresponde a `ended − started` (incluindo preparação). Uma rodada por aparelho, sem estimativa de variância ou comparação com CPU.

## Concordância entre GPUs e limites

- **Taxa de sucesso global:** `1.776 / 1.776` trajetórias em malha fechada chegaram ao alvo nos 3 aparelhos (`0` timeouts, `0` saídas de domínio, `0` colisões com obstáculo), com `64/64` permanências nas malhas adaptativas e `48/48` permanências nos 3 casos do artigo em todas as GPUs.
- **Concordância entre fabricantes (ARM / Qualcomm / Intel):** diferença exatamente `0,00e+0` em **5 dos 10 casos** (`static_flow`, `double_integrator`, `6D TS`, `flow2d_obstacle_time`, `coupled3d_flow_energy`) e `≤ 2,70 × 10⁻⁵` nos outros 4 casos sem malha. A maior diferença cruzada ocorreu em `flow2d_obstacle_energy` (`0,96760` no Intel Gen 9 vs. `0,97053` em Valhall e Adreno; amplitude `2,93 × 10⁻³`, atribuível a desempate FP32 em nó de quase-empate, mantendo `48/48` chegadas/permanências e `9` aceites nos 3 aparelhos). Em `double_integrator` adaptativa, o Gen 9 aceitou `28` gerações contra `29` em Valhall/Adreno, mas convergiu ao mesmo custo (`1,443750`).
- **Comparação com 22/12 (`legacy_argmin`):** o operador corrigido reduziu o custo nas duas malhas adaptativas (`−4,5%` em `static_flow`, `−3,3%` em `double_integrator`) com baixo impacto no tempo (`+0,1%` a `+20,9%`), executou os 3 casos do artigo (2D com obstáculo e 3D acoplado) em `249–542 ms`, e apresentou pequena diferença (`+0,0007` a `+0,0065`) nos 4 casos sem malha originais de 64 estados (com o Adreno e o Gen 9 sendo inclusive mais rápidos em `6D ELM` / `12D ELM` / `20D ELM` em 24/12).
- **Governança:** `production_enabled: false` mantido; integração à bancada permanece condicionada ao plano `INT-01..INT-03` e coordenação com as demais frentes.
