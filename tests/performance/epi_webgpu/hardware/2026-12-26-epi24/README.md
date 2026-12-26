# Medições Físicas `WP-EPI-24` (`ControlLab-suite/6`) — 26/12/2026 (3 GPUs Físicas Concluídas)

Coleta completa em **3 GPUs físicas** usando o coletor autocontido [`ControlLab_EPI24_Hardware_Suite.html`](../../ControlLab_EPI24_Hardware_Suite.html) (`ControlLab-suite/6`, `batteryMode: "full"`, `scriptHash: 3f7ab449ec8e676ea87a0f5270ef8400359ab10ae2314d6f6331398755840bd5`, `referenceSha: a5f0afe`, `operatorVersion: bellman_envelope`, `production_enabled: false`).

## Dispositivos coletados (3/3 concluídos)

| Dispositivo / GPU | Arquivo | Adaptador | `fallback` | `isSoftware` | Modo | Tempo total | Status / Erros |
| --- | --- | --- | :---: | :---: | :---: | ---: | :---: |
| **Celular Android · ARM Valhall** | [arm-valhall.json](arm-valhall.json) | `arm / valhall` | `false` | `false` | `full` | **30,82 s** | `complete` · **0 erros** |
| **Tablet Android · Qualcomm Adreno 7xx** | [adreno-7xx.json](adreno-7xx.json) | `qualcomm / adreno-7xx` | `false` | `false` | `full` | **23,76 s** | `complete` · **0 erros** |
| **Notebook Windows · Intel Gen 9** | [intel-gen9.json](intel-gen9.json) | `intel / gen-9` | `false` | `false` | `full` | **36,97 s** | `complete` · **0 erros** |

- **Pacote ZIP ARM Valhall:** `825.608 B` (SHA-256 `5d94020e8e7e65a6e9fb750d91dab58c598427a2c784af995bcdee90066290ca`), `zipfile.ZipFile.testzip() == None`, 7 `.ctrlab` (SHA-256 1-para-1 OK) + 7 exportações científicas (`maxUDiff <= 9,77e−15`, `maxCDiff <= 1,57e−6`).
- **Pacote ZIP Qualcomm Adreno 7xx:** `825.727 B` (SHA-256 `a704d3c202ae7bb06adda83f4497d804c52a2a023d9721ac6e9723bfb65439d3`), `zipfile.ZipFile.testzip() == None`, 7 `.ctrlab` (SHA-256 1-para-1 OK) + 7 exportações científicas (`maxUDiff <= 9,77e−15`, `maxCDiff <= 2,01e−6`).
- **Pacote ZIP Intel Gen 9:** `825.668 B` (SHA-256 `87b482e73556eac855b9da8e24414bab954411ff0c1be0ce923e5f433c1b43df`), `zipfile.ZipFile.testzip() == None`, 7 `.ctrlab` (SHA-256 1-para-1 OK) + 7 exportações científicas (`maxUDiff <= 7,11e−15`, `maxCDiff <= 1,52e−6`).

## 1. Paridade AST → WGSL nas 3 GPUs físicas (`meshlessThermalExample`, 223 nós)

| Métrica | ARM Valhall | Qualcomm Adreno 7xx | Intel Gen 9 | Referência Chromium/SwiftShader |
| --- | ---: | ---: | ---: | ---: |
| `maxRhsDiff` | **`4,51e−7`** | **`3,53e−7`** | **`4,51e−7`** | `3,53e−7` |
| `maxCostDiff` | **`4,89e−8`** | **`5,51e−8`** | **`5,51e−8`** | `7,41e−8` |
| `nonFiniteCount` | **0** | **0** | **0** | 0 |
| `leakedBuffers` | **0** (`6` criados) | **0** (`6` criados) | **0** (`6` criados) | 0 (`6` criados) |

## 2. Comparativo dos 7 casos nas 3 GPUs físicas (Bateria Completa)

| Caso | Origem | Treino Val / Adr / Intel | Atores | `champ` (Val / Adr / Intel) | `switch` (Val / Adr / Intel) | `switch_screen` (Val / Adr / Intel) | Amplitude `ΔC` (3 GPUs) | Violações |
| --- | --- | :---: | :---: | :---: | :---: | :---: | ---: | :---: |
| `coupled_6x2_elm` | `builtin_chain` | 1.350 / 1.324 / **1.130** ms | 4 | 0,5350 / 0,5350 / 0,5350 | 0,5100 / 0,5100 / 0,5100 | 0,5247 / 0,5247 / 0,5247 | `1,28e−7` | `0 / 0 / 0` |
| **`workbench_thermal_6x2_elm`** | **`user_ast_wgsl`** | 1.137 / 961 / **767** ms | **4** | **0,4348 / 0,4307 / 0,4307** | **0,4034 / 0,4013 / 0,4013** | **0,4121 / 0,4100 / 0,4100** | `4,12e−3` | `0 / 0 / 0` |
| **`asymmetric_off_origin_4x2_elm`** | **`user_ast_wgsl`** | 1.242 / 1.021 / **971** ms | **6** | **3,7638 / 3,7638 / 3,7638** | **3,6854 / 3,6854 / 3,6854** | **3,7047 / 3,7047 / 3,7047** | `1,63e−6` | `0 / 0 / 0` |
| `coupled_6x2_ts` | `builtin_chain` | **825** / 1.095 / 1.189 ms | 5 | 0,5407 / 0,5407 / 0,5407 | 0,5205 / 0,5205 / 0,5205 | 0,5315 / 0,5315 / 0,5315 | **`0,00e+0`** | `0 / 0 / 0` |
| `coupled_12x4_elm` | `builtin_chain` | **979** / 1.312 / 1.463 ms | 3 | 0,5691 / 0,5691 / 0,5691 | 0,5587 / 0,5587 / 0,5587 | 0,5647 / 0,5647 / 0,5647 | **`0,00e+0`** | `0 / 0 / 0` |
| `coupled_20x4_elm` | `builtin_chain` | **1.360** / 1.712 / 1.847 ms | 5 | 0,8608 / 0,8608 / 0,8608 | 0,8253 / 0,8253 / 0,8253 | 0,8475 / 0,8475 / 0,8475 | **`0,00e+0`** | `0 / 0 / 0` |
| `undamped_6x3_elm` | `builtin_chain` | **1.312** / 1.513 / 1.620 ms | 1 | 0,5085 / 0,5085 / 0,5085 | 0,5085 / 0,5085 / 0,5085 | 0,5085 / 0,5085 / 0,5085 | **`0,00e+0`** | `0 / 0 / 0` |

Todos os **21/21 casos** (7 em cada uma das 3 GPUs físicas) tiveram `.ctrlab maxRoundtripDiff = 0`, `sciEq = true`, `0/0/0` violações (`memory <= champ`, `switch <= fixed`, `switch_screen <= champ`), `64/64` chegadas nos casos `coupled_*`, `48/48` chegadas nos 2 casos personalizados `user_ast_wgsl` e `63/64` em `undamped_6x3_elm`.

## 3. Destaques técnicos da campanha completa em 3 GPUs físicas

1. **Treinamento AST → WGSL personalizado sub-segundo na Intel Gen 9 (`767 ms` / `971 ms`):** nos dois sistemas personalizados (`workbench_thermal_6x2_elm` com `8/8` gerações aceitas e `asymmetric_off_origin_4x2_elm` com `5/8` gerações aceitas), o treino GPU FP32 ficou entre **0,77 s e 1,24 s** nas 3 GPUs, sendo a Intel Gen 9 a mais rápida no treino dos casos AST (`767 ms` e `971 ms`), enquanto a Adreno 7xx obteve o menor tempo total ponta a ponta (`23,76 s`, pois a fase de replay/críticos em CPU JS é mais rápida no tablet).
2. **Reprodutibilidade cross-GPU entre 3 arquiteturas distintas (ARM, Qualcomm e Intel):**
   - Amplitude **`0,00e+0`** em 4 dos 7 casos (`coupled_6x2_ts`, `coupled_12x4_elm`, `coupled_20x4_elm`, `undamped_6x3_elm`);
   - `1,28e−7` em `coupled_6x2_elm` e `1,63e−6` em `asymmetric_off_origin_4x2_elm`;
   - `4,12e−3` em `workbench_thermal_6x2_elm`, com **Adreno 7xx e Intel Gen 9 idênticas** (`0,4307` / `0,4013`) e ARM Valhall em `0,4348` / `0,4034` (diferença esperada de arredondamento FMA FP32 acumulado em 8 gerações sobre dinâmica cúbica não linear; todas com `48/48` chegadas e `0` violações).
3. **Integridade ponta a ponta dos artefatos:** **21/21 arquivos `.ctrlab`** (`testzip() == None` + SHA-256 1-para-1) e **21/21 exportações científicas `epi-mono-scientific-export/1`** validados em Python puro sem nenhum erro (`maxUDiff <= 9,77e−15`).
