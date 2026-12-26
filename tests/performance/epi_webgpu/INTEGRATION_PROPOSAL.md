# Proposta de Integração (Revisão Pós-N6 · `WP-EPI-23`) — EPI Mono-Objetivo em WebGPU (`EXT-EPI-WEBGPU`)

**Documento:** Proposta técnica revisada e pacote de coordenação para integração em prévia à Bancada de Controle Ótimo (ControlLab Web 2.0)  
**Escopo:** `EPI-01` a `WP-EPI-23` (incluindo correção `WP-EPI-16` e trilha `neon_epi_mono` **N0–N6**)  
**Base de referência:** `9ff3492` (`main`) · Referência científica `kozttah/pesquisa@71a1c614` (`neon_epi_mono`)  
**Estado de produção:** `production_enabled: false` (isolamento total preservado; nenhuma alteração em `web/worker/`, `web/features/`, `contracts/schemas/`, `PROJECT_STATE.json`, CI, Rust/Python ou `stable`)  
**Referências científicas:** Campos, V. C. da S.; Neto, A. A.; Macharet, D. G. *A Semi-Lagrangian Approach for Time and Energy Path Planning Optimization in Static Flow Fields*, arXiv:2403.16859 (p. 15, versão mono-objetivo); Grüne, L. *An adaptive grid scheme for the discrete Hamilton-Jacobi-Bellman equation*, Numerische Mathematik (1997).

---

## 1. Síntese Completa das Evidências (`EPI-01` a `WP-EPI-23`)

- **`EPI-01` a `EPI-15` (`ACCEPTED_BY_F9`):** núcleos WebGPU FP32 (malha uniforme B32, malha adaptativa de Grüne, casos 2D/3D acoplados do artigo com obstáculo, sem malha ELM/TS 6D–20D, guardas pré-alocação, critério dual `both` e coletor `ControlLab-suite/3`).
- **`WP-EPI-16` (`ACCEPTED_BY_F9` · `a1371b3` + 3 GPUs físicas `e3bd188`):** correção fiel dos operadores de **Policy Switching** e **Value Switching** sobre a envoltória de Bellman $W$ (elite e cruzamento de 2–3 pais); validado em 13 cenários pareados e em 3 GPUs reais (`ControlLab-suite/4`: ARM Valhall `10,95 s`, Adreno 7xx `8,71 s`, Intel Gen 9 `8,13 s`, `1.776/1.776` chegadas, `0` erros).
- **`WP-EPI-17` a `WP-EPI-19` (`N0–N2`, `ACCEPTED_BY_F9` · `92ba122`, `a4d84bb`, `9412a49`):**
  - Oráculo escalar determinístico (`1.024` origens PASS), avaliador estrito `f64`/`f32` com guardas contra `NaN`, dimensão errada e horizonte restante decrescente (`coupled_6x2` `(0.5,…,0.5)` com `u=0`: `16`/`50` passos `timeout` vs `80` passos `arrived` em 51 passos).
  - Arquivo reduzido e congelado `epi-mono-archive/1` capturado de forma 100% optativa (`captureArchiveSnapshot = false` por padrão em `meshfree.mjs`, `maxThetaDiff = 0`).
  - Seletor em malha fechada com memória (`7` modos) em `coupled_6x2` ELM e TS (`512` origens): **0 violações** de `memory <= champ` e `switch <= fixed` em `f64/512`, `f32/128` e `substeps=8`; ganhos sem regressões pontuais (`ELM`: `0,5796 → 0,5609` em `memory` e `0,5534` em `switch`; `TS`: `0,5822 → 0,5667` e `0,5618`).
- **`WP-EPI-20` (`N3`, `ACCEPTED_BY_F9` · `b172c73`):** críticos FP32 recalculados sobre os atores arquivados. Críticos puros (`approximate: true`) têm `37,6%–47,0%` de inversões e `69–162` regressões; **triagem por crítico FP32 + confirmação por simulação (`*_screen`)** mantém **0 violações** vs `C` (`f64/512` e `f32/128`), reduz consultas em `75%–87%` e acelera `3,1×–5,2×`.
- **`WP-EPI-21` (`N4`, `ACCEPTED_BY_F9` · `7448848`):** evolução regional experimental em 3 papéis (`R8`/`Top`/`Perm8`, `T0=0.005` vs `T=0`, `eta=0.01` vs `0`) preservando `EPI-16` como braço controle. Em 6D ELM (`seed=12345`), `eta <= 0,01` teve 0 promoções da campeã, mas produziu arquivos complementares de 5–8 atores que superaram `epi16_control` em `memory` e `switch` (`0,5461–0,5489` vs `0,5534`, `0` violações). O papel da geometria (`R8` vs `Top`/`Perm8`) permanece aberto para campanha multi-semente.
- **`WP-EPI-22` (`N5`, `ACCEPTED_BY_F9` · `d192ce0` + ARM Valhall `81c2473`):** escala para `12D` (`0,6437 → 0,6246`, 3 atores), `20D` (`0,9422 → 0,9256`, 5 atores) e `undamped_6x3` (`sc1.0`/`sc0.5`, filtro de segurança preservou `C` com `0` violações), com coletor `ControlLab-suite/5` validado em GPU móvel real **ARM Valhall** (`31,63 s`, `fallback: false`, `0` erros, `0` violações nos 6 casos; treino FP32 `0,84–1,48 s`; `switch_screen` `3,94×–6,56×` mais rápido que `switch`).
- **`WP-EPI-23` (`N6`, Piloto Isolado de Prévia da Bancada):**
  - **Compilador seguro AST → WGSL + oráculo `f64` (`ast_wgsl_compiler.mjs`):** compatível com a gramática `OPCODE_TO_ID` de `control_lab/core/optimal_rust_contract.py` (sem `eval`/`Function`, rejeita 7 classes de injeção/adversários, `cl_cos1m_div_u` sem cancelamento catastrófico em FP32 via `2·sin²(v/2)/v` + Taylor de 3 termos, potências inteiras em `[-6, 6]` seguras para base negativa). Validado em **WebGPU funcional (Chromium/SwiftShader; validação em GPU física pendente)** sobre `meshlessThermalExample` (`223` nós AST, `maxRhsDiff = 3,53e−7`, `maxCostDiff = 7,41e−8`, `0` não-finitos, `0` vazamentos medidos pós-`finally`) e sobre `sinc_rad`/`cos1m_div_u` próximos à origem (`0`, `±2e−4`, `±1e−3`, `0,5`).
  - **Sessão cancelável com fallback tipado (`workbench_preview_session.mjs`):** sonda alinhada a `optimal_webgpu_capability.ts` (identifica SwiftShader/software e adaptador não identificado, rejeitando ambos sob `requirePhysicalGpu: true` com `software_adapter_rejected` / `adapter_unidentified`), cancelamento cooperativo via `AbortSignal` entre estágios (`cancelled_at_after_train`, `deviceDestroyed: true`) e liberação garantida em `finally`.
  - **Persistência `.ctrlab` v1.0.0 (`ctrlab_archive_io.mjs`):** contêiner ZIP STORE (`Object.create(null)`) com `manifest.json` validado contra `contracts/schemas/ctrlab_manifest.schema.json` em `verify_n6_node.mjs` e interoperabilidade confirmada via `zipfile.ZipFile.testzip()` + SHA-256 em Python, cobertura SHA-256 **1-para-1 obrigatória** de todos os membros (rejeita bypass `hashes: {}`, membros extras/ausentes, adulteração de 1 byte e path traversal incluindo `\` e `:`), bloqueio imutável de `production_enabled: false`, e replay pós-reabertura bit-exato (`maxRoundtripDiff = 0`, `0` violações).

---

## 2. Mapa de Superfícies Compartilhadas (Coordenação Necessária Antes de Alterar)

Nenhum dos arquivos abaixo foi modificado neste ciclo. A tabela registra o ponto exato de encaixe e o responsável de cada frente para a reunião de coordenação pré-integração em prévia (`main`):

| Arquivo compartilhado | Frente proprietária atual | Proposta aditiva mínima (somente após coordenação) | Impacto em rotas existentes |
|---|---|---|---|
| `contracts/schemas/meshless_record.schema.json` | F1 / F9 | Permitir campo optativo `epi_archive_ref` (`schema: "epi-mono-archive/1"`) e `selector_mode` (`"champ" \| "memory" \| "memory_screen" \| "switch" \| "switch_screen"`) sob `additionalProperties` versionado. | **Zero** em registros `1.0` legados (Rust/Python). |
| `web/worker/meshless_wasm.ts` & `pyodide_worker.ts` | F7 (Fuzzy — Rust MAX / WebGPU MP) | Expor rota assíncrona opt-in isolada (`optimal_control.epi_mono_preview`) reutilizando `probeOptimalWebGpu` + `workbench_preview_session.mjs`, com `AbortSignal` e fallback tipado para o motor de referência sem tocar `meshless_extra_wasm.ts` ou ABI Rust. | **Zero** em `meshless_train` / `meshless_diagnose` / Automático. |
| `web/features/optimal_control/meshless.ts` & `view.ts` | F8 | Adicionar opção explicitamente marcada **Experimental (Prévia · EPI WebGPU)**, desligada por padrão (`production_enabled: false`), exibindo adaptador, modo de seletor, limitações e botão salvar/reabrir `.ctrlab`. | **Zero** na seleção padrão ou `stable`. |
| `control_lab/io/` (leitor `.ctrlab` Python) | F1 | Reconhecer `optimal_control/epi_mono_archive.json` e `optimal_control/epi_mono_critics.json` como membros opcionais no manifesto v1.0.0 (`capabilities.optional_features` / `required_features`). | **Zero** em projetos `.ctrlab` sem arquivo EPI. |

---

## 3. O que Ainda Falta Antes de Habilitar Prévia Pública ou Produção

1. **Coleta física restante de `ControlLab-suite/5`:** arquivar os JSONs do **tablet Qualcomm Adreno 7xx** e do **notebook Intel Gen 9** ao lado do `arm-valhall.json` já publicado (`hardware/2026-12-24-n5/`).
2. **Campanha multi-semente N4 (opcional, pesquisa):** repetir `R8` vs `Top` vs `Perm8` em ≥ 32 sementes para responder estatisticamente se a geometria regional supera a diversidade pura em ELM/TS de alta dimensão.
3. **Integração de treino AST → WGSL e cancelamento intrageração (F7):** o compilador seguro AST → WGSL já está validado em WebGPU funcional (`verifyCompiledSystemOnGPU`), restando: (i) injetar `user_rhs`/`user_cost_rate` dentro de `MESHFREE_COMMON`, (ii) documentar/restringir expoentes não inteiros ou `|n| > 6` sobre base negativa (indefinidos em WGSL `pow`), e (iii) propagar `AbortSignal` por geração dentro de `solveMeshfreeEPI` (hoje o cancelamento opera entre estágios).
4. **Decisão independente de plataforma e F9:** coordenar janelas de merge com as frentes **Rust MAX** e **WebGPU MP** (`FASE_13_WEBGPU_INTEGRACAO.md`), manter `production_enabled: false` e nunca promover automaticamente ao roteamento **Automático** ou à branch `stable`.
