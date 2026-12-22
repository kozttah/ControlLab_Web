# Proposta de Integração (Revisão Pós-EPI-15) — EPI Mono-Objetivo em WebGPU (`EXT-EPI-WEBGPU`)

**Documento:** Proposta técnica revisada para integração à Bancada de Controle Ótimo (ControlLab Web 2.0)  
**Escopo:** `EPI-15` · Fechamento do ciclo científico de reabertura (`EPI-11` a `EPI-15`)  
**Base de referência:** `742ea97f174c9e0e3b7b7aaa34e5eda8f1a5b423` (`main`)  
**Estado de produção:** `production_enabled: false` (integração efetiva condicionada a coordenação entre frentes **Rust MAX** e **EXT-WEBGPU-OPTIMAL** e execução de `INT-01..INT-03` com aceite F9)  
**Referências científicas:** Campos, V. C. da S.; Neto, A. A.; Macharet, D. G. *A Semi-Lagrangian Approach for Time and Energy Path Planning Optimization in Static Flow Fields*, arXiv:2403.16859 (J. Franklin Institute, 2025, Algoritmo 2); Grüne, L. *An adaptive grid scheme for the discrete Hamilton-Jacobi-Bellman equation*, Numerische Mathematik (1997).

---

## 1. Síntese Completa das Evidências (`EPI-01` a `EPI-15`)

- **`EPI-01` a `EPI-07C` (`ACCEPTED_BY_F9`):** núcleo escalar, população residente FP32 + PRNG por contador, avaliação Jacobi agrupada (`B32` venceu 13/15 cenários em GPU física Valhall/Adreno 7xx/Intel Gen9 com ganhos até 8,62× vs `B1`), composição/auditoria da elite, evolução multigeração, diagnóstico FP32/f64.
- **`EPI-08` a `EPI-10` (`ACCEPTED_BY_F9`):** protótipo inicial de malha adaptativa tensorial de Grüne, versão sem malha 6D–20D com bases compartilhadas (ELM e TS-RBF) e coletor portátil `ControlLab-suite/3`.
- **`EPI-11` (`ACCEPTED_BY_F9` · `epi11_guards.html`):** endurecimento pré-alocação (`MAX_ADAPTIVE_NODES = 400.000`, `MESHFREE_LIMITS.maxValidationPoints = 40.000`, `m ∈ [1,8]`, `H ≤ 96` TS-RBF, `d % m === 0`, `device.limits`), orçamento real de pico VRAM, propagação explícita de truncamento (`stopReason = "evaluation_truncated"`, `converged = false`, `acceptedGens = 0` em `maxSweeps = 1`), separação máscara/valor vs oráculo `f64`, e prova de `leakedBuffers = 0` em falhas induzidas pós-alocação.
- **`EPI-12` (`ACCEPTED_BY_F9` · `epi12_fair_mesh.html`):** comparação pareada sob **gerações totais equivalentes** e **trabalho computacional equivalente** nos 4 cenários originais. Reproduziu os controles da auditoria (`static_flow` 19×19 24g = `0,48281`, `double_integrator` 19×19 30g = `1,82656`). Em trabalho equivalente (`1,04×–1,11×` conservador a favor da uniforme), a malha adaptativa venceu **4/4** cenários; em gerações iguais (`1,54×–3,20×` mais trabalho na uniforme), a uniforme fina venceu `static_flow` 12345 (`0,48281` vs `0,48906`) e a adaptativa venceu os outros 3.
- **`EPI-13` (`ACCEPTED_BY_F9` · `epi13_projection_audit.html`):** preservação da transformação harmônica na avaliação semi-lagrangiana + demonstração determinística (`[2,2]` vs `[0,6]`: médias físicas `2 < 3`, harmônicas `2/3 > 3/7`) e empírica da **inversão de Jensen**; critério dual `acceptanceMetric = "both"` bloqueia regressões de custo físico $J$; rejeição 4/4 e preservação bit a bit (`incumbentMaxWeightDiff = 0`) sob candidato desestabilizador proposital; escala de mutação corrigida para `b <= cfg.d`; zeramento de `in_target` na perda de projeção fora do treino.
- **`EPI-14` (`ACCEPTED_BY_F9` · `epi14_meshfree_gain.html`):** repetição da amostra de 2.048 estados da auditoria (`seed 456789`, RK4 `f64` 4 subpassos + permanência) revertendo o quadro anterior de 4/6 regressões para **`5/6` ganhos simultâneos em $J$ e $H(J)$ e `0/6` regressões** (`undamped_6x3` `sc=1,0` em `no_gain` preservando a titular). Em 1.024 estados inéditos (`seed 987654`, 14 ensaios multi-semente + inicialização alternativa `sc = 0,5`): **`11/14` ganhos** (em `undamped_6x3` com `sc = 0,5`, chegadas `990 → 1020/1024`, saídas `34 → 4` e `ΔJ = −0,2558` / `−0,3375`), `2/14` `no_gain` e `1/14` regressão leve (`coupled_6x2` TS `seed 54321`, `ΔJ = +0,00528` por variância amostral com `Nval = 96`).
- **`EPI-15` (`ACCEPTED_BY_F9` · `epi15_paper_cases.html` · `paper_cases.mjs`):** reprodução representativa da especialização mono-objetivo do Algoritmo 2 de Campos et al. em 2D com **campo de fluxo não linear + obstáculo geométrico interior** (`flow2d_obstacle_time` e `flow2d_obstacle_energy`, `48/48` chegadas, `0` colisões, `48/48` permanência, `maskMismatches = 0`, `fp32/f64 ≤ 4,53e−5`) e em **3D com dinâmica verdadeiramente acoplada** (fluxo helicoidal 3D, interpolação trilinear de 8 vértices, `729` nós, `48/48` chegadas, `48/48` permanência, `fp32/f64 = 1,46e−5`). Frente à referência independente VI discreta `f64`, a VI de 9 ações venceu em tempo mínimo puro (`flow2d_obstacle_time`: EPI `J = 1,2375` / `H = 0,5270` vs VI `J = 1,0542` / `H = 0,4936`, ambos `48/48`, coerente com ótimo *bang-bang* nos vértices `{-1,0,+1}^2`), enquanto o EPI venceu em custo misto tempo+energia 2D (`flow2d_obstacle_energy`: EPI `J = 1,0421`, `48/48` vs VI `J = 1,0573`, `44/48`) e com folga no 3D acoplado (`coupled3d_flow_energy`: EPI `J = 0,4205`, `48/48` vs VI 27 ações `J = 0,7727`, `23/48`). Adaptações/lacunas explícitas frente ao Algoritmo 2 original: formulação escalar mono-objetivo (sem fronteira de Pareto/NSGA-II), malha cartesiana `17×17` / `9³` com RK2/Heun e interpolação multilinear, e ausência de obstáculo interior no caso 3D.

---

## 2. Matriz de Evidências por Requisito da Bancada (`CL-OC-2.0`)

| Requisito da Bancada | Estado | Evidência verificada (`tests/performance/epi_webgpu/`) | Lacuna / Ação pendente antes de produção |
| --- | --- | --- | --- |
| **Sistemas definidos pelo usuário** | **Lacuna** | Modelos compilados em WGSL nos pilotos. | **`INT-01` (bloqueante):** compilador seguro AST (gramática da bancada) → WGSL sem execução arbitrária, com paridade contra avaliador Python `f64`. |
| **Dinâmicas não lineares 2D e 3D acopladas** | **Coberto** | `static_flow`, `double_integrator`, `flow2d_obstacle_*`, `coupled3d_flow_energy` (3D trilinear acoplado), `coupled_6x2/12x4/20x4`, `undamped_6x3`. | Adicionar opção de passo trapezoidal implícito (Newton local no shader) quando exigido pela bancada. |
| **Restrições geométricas / obstáculos** | **Coberto** | Obstáculo circular interior em `paper_cases.mjs` (`0` colisões em todos os subpassos RK4 `f64`). | Suportar lista declarativa de obstáculos/zonas proibidas no contrato `EpiWebGpuRequest`. |
| **Custos configuráveis (tempo e quadrático)** | **Coberto** | Tempo mínimo e energia/quadrático desacoplados da dinâmica (`step_dynamics` vs `stage_cost`). | Suportar expressão livre $\ell(x,u) > 0$ via compilador AST → WGSL com verificação de positividade. |
| **Alvos pontuais e regionais** | **Parcial** | Ponto (origem), borda absorvente, caixa fechada 2D/3D/6D–20D (atenção a fronteiras diádicas/não-diádicas FP32/f64). | Integrar elipsoide LQR $e^T P e \le \rho$ e valor terminal $W/(1+W)$ da Fase 8. |
| **Malha uniforme e adaptativa (Grüne)** | **Coberto** | `adaptive.mjs`, `epi11_guards.html`, `epi12_fair_mesh.html` (`B32/B1`, truncamento explícito, trabalho equivalente). | Generalizar malha adaptativa tensorial para 1D e 3D acoplado (hoje 2D adaptativo + 3D uniforme acoplado). |
| **Sem malha (6D–20D) com ganho comprovado** | **Coberto com ressalvas** | `meshfree.mjs`, `epi13_projection_audit.html`, `epi14_meshfree_gain.html` (`5/6` ganhos em 2048 estados, `11/14` em 1024 inéditos, `0` regressões em 2048). | Aumentar `Nval` padrão para `≥ 256` (reduzir variância que causou 1 regressão leve `+0,00528` em TS-RBF com `Nval = 96`); ganho em 20D sobre titular linear ainda é modesto (`−0,0008` a `−0,0023`). |
| **Simulação em malha fechada e permanência** | **Coberto** | RK4 `f64` (4 subpassos) + permanência RK4 em `epi14_meshfree_gain.html` e `paper_cases.mjs`. | Unificar checagem de permanência em `adaptive.mjs` de Euler auxiliar para RK4 `f64` completo da Seção 6.6. |
| **Orçamento, guardas e liberação de VRAM** | **Coberto** | `epi11_guards.html`: 10 rejeições, limites positivos `m=8`/`H=96`, `leakedBuffers = 0` em falhas induzidas. | Integrar `AbortSignal` cooperativo do Worker e perfis de memória móvel (`≤ 256 MB`) vs desktop (`≤ 512 MB`). |
| **Extensibilidade para MEPI (multiobjetivo)** | **Coberto (arquitetura)** | Dinâmica e custos separados em `adaptive.mjs`, `meshfree.mjs` e `paper_cases.mjs`. | Replicar tabelas de valor por objetivo e adicionar ordenação não dominada na fase futura `MEPI-01`. |

---

## 3. Avaliação Honesta de Prontidão para Integração

- **Pronto para iniciar `INT-01` (integração experimental coordenada em `main` preview)?** **SIM**, para malhas 2D/3D (uniforme e adaptativa) e modo sem malha 6D–12D (com `acceptanceMetric: "both"`, `allowDirectCandidate: true` e `Nval ≥ 256`), **desde que** a lacuna bloqueante do compilador seguro AST → WGSL seja implementada em `INT-01`.
- **Pronto para produção (`production_enabled: true` ou `stable`)?** **NÃO.** Permanecem pendentes:
  1. Compilador seguro AST → WGSL para sistemas e custos definidos pelo usuário (`INT-01`);
  2. Coleta física de `ControlLab-suite/3` em GPUs reais (Valhall, Adreno 7xx, desktop) para `EPI-08`/`EPI-09` e integração ao Web Worker com `AbortSignal` e detecção estrita de adaptador não-software (`INT-02`);
  3. UI opt-in conectada à bateria fechada obrigatória `RK4 f64` (Seção 6.6) e persistência `.ctrlab`, com aceite final F9 (`INT-03`).
- **Limitações científicas que devem permanecer visíveis ao usuário:**
  - Sem garantia global de otimalidade ou estabilidade (diagnóstico em malha fechada é empírico);
  - Em 20D sem malha, o ganho incremental sobre uma boa inicialização linear é modesto e depende da qualidade do conjunto de validação (`Nval ≥ 256`);
  - Na malha adaptativa, fronteiras de incontrolabilidade ou obstáculos mantêm defeito de Grüne elevado na borda, fazendo o refino encerrar por orçamento de memória/nós (`memory_or_node_budget`) em vez de `defect_tolerance`.

---

## 4. Plano Coordenado Atualizado (`INT-01` a `INT-03`, pós-`EPI-15`)

1. **`INT-01` (Compilador AST → WGSL + Unificação 1D/2D/3D):** traduzir a gramática segura existente em `control_lab/core/optimal_control.py` para WGSL (coordenado com **EXT-WEBGPU-OPTIMAL** via ADR), unificar permanência RK4 `f64` em `adaptive.mjs`, elevar `Nval` padrão para `256` em `meshfree.mjs`.
2. **`INT-02` (Worker WebGPU + Coleta Física `ControlLab-suite/3`):** rodar `ControlLab-suite/3` em hardware móvel/desktop, encapsular execução em Worker com `AbortSignal`, fallback automático para Rust/Python quando WebGPU for software ou indisponível (sem alteração na ABI/roteamento do **Rust MAX**).
3. **`INT-03` (UI Opt-in em Preview + Aceite F9):** expor `method: "epi_webgpu"` apenas em prévia (`main`), conectado à bateria obrigatória da Seção 6.6 e exportação `.ctrlab`. Promoção para `stable` requer gate completo e decisão separada do coordenador.
