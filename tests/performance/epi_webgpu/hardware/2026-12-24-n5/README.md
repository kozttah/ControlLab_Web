# Medições Físicas — `WP-EPI-22` / N5 (`ControlLab-suite/5`, 24/12/2026)

Campanha em hardware físico do coletor autocontido [`ControlLab_EPI_N5_Hardware_Suite.html`](../../ControlLab_EPI_N5_Hardware_Suite.html) (`ControlLab-suite/5`, `schema: epi-mono-archive/1`, `kernelVersion: epi16-bellman-envelope-v1`, `referenceSha: 7448848`, `scriptHash: c9d93a050eca87b98ef2d3864184ea99f870a9ac14a4bf68ff1aac8268b4f476`, `seed: 12345`, `selectionPoints: 128`, `testPoints: 128`).

## Status da coleta

| Dispositivo | GPU / Adaptador | Fallback | Tempo total | Erros | Arquivo bruto |
|---|---|---|---:|---:|---|
| **Celular Android** | `arm` · `valhall` | `false` | **31,63 s** | `0` | [`arm-valhall.json`](arm-valhall.json) |
| **Tablet Android** | Qualcomm Adreno 7xx | — | *pendente* | — | — |
| **Notebook Windows** | Intel Gen 9 | — | *pendente* | — | — |

## Resultados — ARM Valhall (`arm-valhall.json`, `2026-12-24T20:01:43Z`)

Todos os 6 casos concluíram com **`0` violações** (`violF64 = 0/0`, `violScr = 0/0`, `violF32 = 0/0`):

| Caso | Treino GPU FP32 | Arquivo | Atores | `champ` $J$ (cheg.) | `memory` $J$ (melh / **pior**) | `switch` $J$ (melh / **pior**) | `switch_screen` $J$ (melh / **pior**, speedup vs `switch`) | `switch_critic` $J$ (pioras) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **`coupled_6x2_elm`** | 1.479 ms | 348 ms | 4 (`C, S2, S8, S4`) | 0,542673 (128/128) | **0,530030** (84 / **0**) | **0,520561** (108 / **0**) | 0,533584 (58 / **0**, **4,03×**) | 0,541196 (37) |
| **`coupled_6x2_ts`** | 912 ms | 217 ms | 5 (`C, S4, S12, S8, S2`) | 0,545276 (128/128) | **0,535694** (93 / **0**) | **0,526686** (112 / **0**) | 0,537570 (37 / **0**, **6,56×**) | 0,545421 (27) |
| **`coupled_12x4_elm`** | 838 ms | 1.178 ms | 3 (`C, S6, S4`) | 0,625286 (128/128) | **0,609850** (77 / **0**) | **0,606683** (94 / **0**) | 0,617069 (36 / **0**, **3,94×**) | 0,623978 (43) |
| **`coupled_20x4_elm`** | 1.146 ms | 1.392 ms | 5 (`C, S7, S2, S8, S3`) | 0,919335 (128/128) | **0,913815** (60 / **0**) | **0,902995** (103 / **0**) | 0,913158 (49 / **0**, **4,85×**) | 0,939305 (67) |
| **`undamped_6x3_sc1.0`** | 964 ms | 522 ms | 1 (`C`) | 0,508118 (125/128) | 0,508118 (0 / **0**) | 0,508118 (0 / **0**) | 0,508118 (0 / **0**, 1,0×) | 0,508118 (0) |
| **`undamped_6x3_sc0.5`** | 1.060 ms | 422 ms | 1 (`C`) | 0,587495 (124/128) | 0,587495 (0 / **0**) | 0,587495 (0 / **0**) | 0,587495 (0 / **0**, 1,0×) | 0,587495 (0) |

### Observações técnicas (ARM Valhall)
- **Treino WebGPU FP32 móvel:** `0,84 s` a `1,48 s` por caso (incluindo `20D ELM` em `1,15 s`).
- **Confirmação indispensável em hardware real:** `switch_critic` (aproximado) piorou frente a `C` em `27–67` origens (e elevou o $J$ médio em `20D` de `0,9193` para `0,9393`), enquanto `switch_screen` manteve **`0` violações** com speedup de **3,94× a 6,56×** frente a `switch`.
- **Segurança em `undamped_6x3`:** o filtro de seleção rejeitou especialistas com saída do domínio e preservou `C` com `0` violações nas duas escalas (`1.0` e `0.5`).
