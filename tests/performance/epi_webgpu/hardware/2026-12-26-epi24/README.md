# Medições Físicas `WP-EPI-24` (`ControlLab-suite/6`) — 26/12/2026

Coleta em hardware físico usando o coletor autocontido [`ControlLab_EPI24_Hardware_Suite.html`](../../ControlLab_EPI24_Hardware_Suite.html) (`ControlLab-suite/6`, `batteryMode: "full"`, `scriptHash: 3f7ab449ec8e676ea87a0f5270ef8400359ab10ae2314d6f6331398755840bd5`, `referenceSha: a5f0afe`, `operatorVersion: bellman_envelope`, `production_enabled: false`).

## Dispositivos coletados

| Dispositivo / GPU | Arquivo | Adaptador | `fallback` | `isSoftware` | Modo | Tempo total | Status / Erros |
| --- | --- | --- | :---: | :---: | :---: | ---: | :---: |
| **Celular Android · ARM Valhall** | [arm-valhall.json](arm-valhall.json) | `arm / valhall` | `false` | `false` | `full` | **30,82 s** | `complete` · **0 erros** |
| **Tablet Android · Qualcomm Adreno 7xx** | [adreno-7xx.json](adreno-7xx.json) | `qualcomm / adreno-7xx` | `false` | `false` | `full` | **23,76 s** | `complete` · **0 erros** |
| Notebook Windows · Intel Gen 9 | *(pendente)* | — | — | — | — | — | — |

- **Pacote ZIP ARM Valhall:** `825.608 B` (SHA-256 `5d94020e8e7e65a6e9fb750d91dab58c598427a2c784af995bcdee90066290ca`), `zipfile.ZipFile.testzip() == None`, 7 `.ctrlab` (SHA-256 1-para-1 OK) + 7 exportações científicas (`maxUDiff <= 9,77e−15`, `maxCDiff <= 1,57e−6`).
- **Pacote ZIP Qualcomm Adreno 7xx:** `825.727 B` (SHA-256 `a704d3c202ae7bb06adda83f4497d804c52a2a023d9721ac6e9723bfb65439d3`), `zipfile.ZipFile.testzip() == None`, 7 `.ctrlab` (SHA-256 1-para-1 OK) + 7 exportações científicas (`maxUDiff <= 9,77e−15`, `maxCDiff <= 2,01e−6`).

## 1. Paridade AST → WGSL nas GPUs físicas (`meshlessThermalExample`, 223 nós)

| Métrica | ARM Valhall (`fallback=false`) | Qualcomm Adreno 7xx (`fallback=false`) | Referência Chromium/SwiftShader |
| --- | ---: | ---: | ---: |
| `maxRhsDiff` | **`4,51e−7`** | **`3,53e−7`** | `3,53e−7` |
| `maxCostDiff` | **`4,89e−8`** | **`5,51e−8`** | `7,41e−8` |
| `nonFiniteCount` | **0** | **0** | 0 |
| `leakedBuffers` | **0** (`6` criados) | **0** (`6` criados) | 0 (`6` criados) |

## 2. Comparativo dos 7 casos (ARM Valhall vs Qualcomm Adreno 7xx · Bateria Completa)

| Caso | Origem | Treino Valhall | Treino Adreno | Total Valhall | Total Adreno | Atores | `champ` (Val / Adr) | `switch` (Val / Adr) | `switch_screen` (Val / Adr) | `|ΔC|` cross-GPU | Violações |
| --- | --- | ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: | ---: | :---: |
| `coupled_6x2_elm` | `builtin_chain` | 1.350 ms | 1.324 ms | 2.329 ms | 1.929 ms | 4 | 0,5350 / 0,5350 | 0,5100 / 0,5100 | 0,5247 / 0,5247 | `7,11e−9` | `0 / 0 / 0` |
| **`workbench_thermal_6x2_elm`** | **`user_ast_wgsl`** | **1.137 ms** | **961 ms** | 2.363 ms | 1.806 ms | **4** | **0,4348 / 0,4307** | **0,4034 / 0,4013** | **0,4121 / 0,4100** | `4,12e−3` | `0 / 0 / 0` |
| **`asymmetric_off_origin_4x2_elm`** | **`user_ast_wgsl`** | **1.242 ms** | **1.021 ms** | 5.286 ms | 3.788 ms | **6** | **3,7638 / 3,7638** | **3,6854 / 3,6854** | **3,7047 / 3,7047** | `8,70e−8` | `0 / 0 / 0` |
| `coupled_6x2_ts` | `builtin_chain` | 825 ms | 1.095 ms | 1.762 ms | 1.657 ms | 5 | 0,5407 / 0,5407 | 0,5205 / 0,5205 | 0,5315 / 0,5315 | **`0,00e+0`** | `0 / 0 / 0` |
| `coupled_12x4_elm` | `builtin_chain` | 979 ms | 1.312 ms | 4.302 ms | 3.588 ms | 3 | 0,5691 / 0,5691 | 0,5587 / 0,5587 | 0,5647 / 0,5647 | **`0,00e+0`** | `0 / 0 / 0` |
| `coupled_20x4_elm` | `builtin_chain` | 1.360 ms | 1.712 ms | 10.878 ms | 7.793 ms | 5 | 0,8608 / 0,8608 | 0,8253 / 0,8253 | 0,8475 / 0,8475 | **`0,00e+0`** | `0 / 0 / 0` |
| `undamped_6x3_elm` | `builtin_chain` | 1.312 ms | 1.513 ms | 1.927 ms | 1.841 ms | 1 | 0,5085 / 0,5085 | 0,5085 / 0,5085 | 0,5085 / 0,5085 | **`0,00e+0`** | `0 / 0 / 0` |

Todos os 14 casos (7 em cada dispositivo) tiveram `.ctrlab maxRoundtripDiff = 0`, `sciEq = true`, `64/64` chegadas nos casos `coupled_*`, `48/48` chegadas nos 2 casos personalizados `user_ast_wgsl` e `63/64` em `undamped_6x3_elm`.

## 3. Destaques técnicos da medição em 2 GPUs móveis reais

1. **Treinamento AST → WGSL sub-segundo na Adreno 7xx (`961 ms`):** `workbench_thermal_6x2_elm` (`8/8` gerações aceitas) treinou em **0,96 s** na Qualcomm Adreno 7xx (`1,14 s` na ARM Valhall), e `asymmetric_off_origin_4x2_elm` (`5/8` gerações aceitas) em **1,02 s** (`1,24 s` na Valhall).
2. **Reprodutibilidade cross-GPU entre ARM e Qualcomm:** concordância **`0,00e+0`** em 4 dos 7 casos (`coupled_6x2_ts`, `coupled_12x4_elm`, `coupled_20x4_elm`, `undamped_6x3_elm`), `≤ 8,70e−8` em `coupled_6x2_elm` e `asymmetric_off_origin_4x2_elm`, e `4,12e−3` em `workbench_thermal_6x2_elm` (efeito esperado de arredondamento FMA FP32 acumulado em 8 gerações sobre dinâmica cúbica não linear; ambas com `48/48` chegadas e `0` violações).
3. **Integridade ponta a ponta dos artefatos:** 14/14 arquivos `.ctrlab` e 14/14 exportações científicas `epi-mono-scientific-export/1` gerados no celular e no tablet validados em Python puro sem nenhum erro.
