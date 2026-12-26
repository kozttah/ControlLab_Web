# Medições Físicas `WP-EPI-24` (`ControlLab-suite/6`) — 26/12/2026

Coleta em hardware físico usando o coletor autocontido [`ControlLab_EPI24_Hardware_Suite.html`](../../ControlLab_EPI24_Hardware_Suite.html) (`ControlLab-suite/6`, `batteryMode: "full"`, `scriptHash: 3f7ab449ec8e676ea87a0f5270ef8400359ab10ae2314d6f6331398755840bd5`, `referenceSha: a5f0afe`, `operatorVersion: bellman_envelope`, `production_enabled: false`).

## Dispositivos coletados

| Dispositivo / GPU | Arquivo | Adaptador | `fallback` | `isSoftware` | Modo | Tempo total | Status / Erros |
| --- | --- | --- | :---: | :---: | :---: | ---: | :---: |
| **Celular Android · ARM Valhall** | [arm-valhall.json](arm-valhall.json) | `arm / valhall` | `false` | `false` | `full` | **30,82 s** | `complete` · **0 erros** |
| Tablet Android · Qualcomm Adreno 7xx | *(pendente)* | — | — | — | — | — | — |
| Notebook Windows · Intel Gen 9 | *(pendente)* | — | — | — | — | — | — |

- **Pacote ZIP original recebido (ARM Valhall):** `825.608 B` (SHA-256 `5d94020e8e7e65a6e9fb750d91dab58c598427a2c784af995bcdee90066290ca`), `zipfile.ZipFile.testzip() == None`, contendo `device_results.json`, `7` contêineres `.ctrlab` v1.0.0 (todos validados em Python com `testzip() == None` e SHA-256 1-para-1) e `7` exportações científicas `epi-mono-scientific-export/1` (todas validadas em Python puro com `maxUDiff <= 9,77e−15` e `maxCDiff <= 1,57e−6`).

## 1. Paridade AST → WGSL na GPU física ARM Valhall (`meshlessThermalExample`, 223 nós)

| Métrica | ARM Valhall (`fallback=false`) | Referência Chromium/SwiftShader |
| --- | ---: | ---: |
| `maxRhsDiff` | **`4,51e−7`** | `3,53e−7` |
| `maxCostDiff` | **`4,89e−8`** | `7,41e−8` |
| `nonFiniteCount` | **0** | 0 |
| `leakedBuffers` | **0** (`6` criados) | 0 (`6` criados) |

## 2. Resultados dos 7 casos (ARM Valhall · Bateria Completa)

| Caso | Origem dinâmica | Treino GPU | Total sessão | Gens aceitas | Atores | `champ` (cheg.) | `memory` | `switch` | `switch_screen` | `.ctrlab` diff | Violações (`mem`/`sw`/`scr`) | `sciEq` |
| --- | --- | ---: | ---: | :---: | :---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: |
| `coupled_6x2_elm` | `builtin_chain` | 1.350 ms | 2.329 ms | 2/8 | 4 | 0,5350 (64/64) | 0,5189 | 0,5100 | 0,5247 | `0` | `0 / 0 / 0` | `true` |
| **`workbench_thermal_6x2_elm`** | **`user_ast_wgsl`** | **1.137 ms** | 2.363 ms | **8/8** | **4** | **0,4348** (48/48) | **0,4126** | **0,4034** | **0,4121** | **`0`** | **`0 / 0 / 0`** | **`true`** |
| **`asymmetric_off_origin_4x2_elm`** | **`user_ast_wgsl`** | **1.242 ms** | 5.286 ms | **5/8** | **6** | **3,7638** (48/48) | **3,6996** | **3,6854** | **3,7047** | **`0`** | **`0 / 0 / 0`** | **`true`** |
| `coupled_6x2_ts` | `builtin_chain` | 825 ms | 1.762 ms | 1/8 | 5 | 0,5407 (64/64) | 0,5302 | 0,5205 | 0,5315 | `0` | `0 / 0 / 0` | `true` |
| `coupled_12x4_elm` | `builtin_chain` | 979 ms | 4.302 ms | 1/8 | 3 | 0,5691 (64/64) | 0,5607 | 0,5587 | 0,5647 | `0` | `0 / 0 / 0` | `true` |
| `coupled_20x4_elm` | `builtin_chain` | 1.360 ms | 10.878 ms | 1/8 | 5 | 0,8608 (64/64) | 0,8420 | 0,8253 | 0,8475 | `0` | `0 / 0 / 0` | `true` |
| `undamped_6x3_elm` | `builtin_chain` | 1.312 ms | 1.927 ms | 0/8 | 1 | 0,5085 (63/64) | 0,5085 | 0,5085 | 0,5085 | `0` | `0 / 0 / 0` | `true` |

## 3. Destaques técnicos da medição em GPU móvel real

1. **Treinamento AST → WGSL personalizado em GPU móvel (~1,14–1,24 s):** tanto o problema térmico não linear da bancada (`workbench_thermal_6x2_elm`, `8/8` gerações aceitas) quanto o sistema assimétrico fora da origem (`asymmetric_off_origin_4x2_elm`, `5/8` gerações aceitas) treinaram diretamente em WebGPU FP32 na ARM Valhall em cerca de **1,1–1,2 s**, atingindo `48/48` chegadas, `0` violações e concordância de 4 casas decimais com a referência em Chromium/SwiftShader.
2. **Integridade ponta a ponta dos artefatos gerados no celular:** todos os 7 arquivos `.ctrlab` (`10–47 KB`) e todas as 7 exportações científicas (`51–158 KB`, `campaignKind: "physical_hardware_suite6"`) passaram verificação independente em Python puro (CRC-32, SHA-256 1-para-1 e decodificação IEEE-754 hex com erro de ação `<= 9,77e−15`).
3. **Aceleração em GPU física vs SwiftShader:** o treino WebGPU FP32 ficou entre **0,83 s e 1,36 s** nos 7 casos (ex.: `coupled_20x4_elm` treinou em `1,36 s` na ARM Valhall vs `7,25 s` em SwiftShader, ~`5,3×` mais rápido).
