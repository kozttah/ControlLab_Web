# Proposta de Integração — EPI Mono-Objetivo em WebGPU (`EXT-EPI-WEBGPU`)

**Documento:** Proposta técnica de integração à Bancada de Controle Ótimo (ControlLab Web 2.0)  
**Escopo:** `EPI-10` · Frente experimental independente `EXT-EPI-WEBGPU`  
**Base de referência:** `d526aa76c4d3201e2c041ed8c202a4dc099d8066` (`main`)  
**Estado de produção:** `production_enabled: false` (integração exige coordenação explícita com as frentes **Rust MAX** e **EXT-WEBGPU-OPTIMAL** e aprovação final da **F9**)  
**Referência científica:** Campos, V. C. da S.; Neto, A. A.; Macharet, D. G. *A Semi-Lagrangian Approach for Time and Energy Path Planning Optimization in Static Flow Fields*, arXiv:2403.16859 (J. Franklin Institute, 2025); Grüne, L. *An adaptive grid scheme for the discrete Hamilton-Jacobi-Bellman equation*, Numerische Mathematik (1997).

---

## 1. Síntese das Evidências Experimentais (`EPI-01` a `EPI-09`)

| Pacote | Escopo entregue | Evidência principal (`ACCEPTED_BY_F9`) |
| --- | --- | --- |
| **EPI-01** | Especificação EPI escalar + seletor WGSL | `PASS 9/9` índices exatos FP32 (`1,0,2,0,1,-1,0,0,2`), tratamento de empates e sentinela `-1`. |
| **EPI-02** | População residente FP32 + PRNG por contador | `PASS EPI-02`, 1.365 escalares, 5.500 B residentes, 10 rejeições contratuais, reprodução exata por semente. |
| **EPI-03** | Avaliação semi-lagrangiana Jacobi em malha 2D | `PASS EPI-03`, transformação harmônica, regra conservadora de inviabilidade, erro `≤ 2e−6` vs oráculo. |
| **EPI-04** | Composição da elite + reavaliação + auditoria GPU | `PASS EPI-04`, 8 cenários determinísticos, preservação integral da titular em falha/regressão. |
| **EPI-05** | Evolução multigeração na GPU (torneio, 2 cruzamentos, Box-Muller) | `PASS EPI-05`, 3 gerações, sementes 52/53, proteção da coluna 0, 4 rejeições. |
| **EPI-06** | Validação analítica 2D e 3D + oráculo Gauss-Seidel `f64` | `PASS EPI-06`, 630/630 chegadas, 0 violações, erro FP32 vs `f64` `< 9,29e−8`. |
| **EPI-07 / 07B / 07C** | Hardware físico (Valhall, Adreno 7xx, Intel Gen9, Firefox) + Jacobi agrupado (`B1/B8/B16/B32`) | `B32` venceu 13/15 cenários em primeiro plano (ganhos até **8,62×** vs `B1`, redução de sincronizações de 174→12 leituras), paridade bit a bit entre blocos no mesmo adaptador. Diagnóstico FP32/f64 de fronteira documentado. |
| **EPI-08** | Malha adaptativa tensorial de Grüne + dinâmicas não lineares (`static_flow`, `static_flow_energy`, `double_integrator`) | `PASS EPI-08` (`console_warns=0`), prolongamento GPU `maxErr = 3,46e−8`, paridade `B32/B1` `maxDiff = 0` (54 vs 1.496 leituras), `maskMismatches = 0` e erro FP32 vs `f64` `≤ 5,99e−5`. Adaptativa (306–320 nós, 168–176 KB) superou a uniforme fina (361 nós, 198 KB) em custo realizado fora dos nós nos 4 cenários. |
| **EPI-09** | EPI sem malha 6D–20D com bases compartilhadas (**ELM** e **TS-RBF**) em lote na GPU | `PASS EPI-09` (`console_warns=0`, `reproMaxDiff = 0`), 161–362 KB em 6D/12D/20D, `64/64` chegadas em teste inédito `RK4 f64`, medição explícita de `actionProjRMSE` e `meanOutOfSampleProjLoss` fora do treino, e recuo amortecido ($\alpha = 0{,}35$) com proteção estrita da titular. |

---

## 2. Matriz de Cobertura Funcional vs. Bancada de Controle Ótimo (`CL-OC-2.0`)

Legenda: **Coberto** (validado nos pilotos `EPI-01..09`) · **Parcial** (validado em subconjunto, requer extensão antes da produção) · **Lacuna** (não implementado na fase experimental).

| Requisito da Bancada | Estado | Evidência atual (`tests/performance/epi_webgpu/`) | Lacuna / Ação necessária para produção |
| --- | --- | --- | --- |
| **Sistemas definidos pelo usuário** | **Lacuna** | Dinâmicas embutidas em WGSL (`integrator`, `double_integrator`, `static_flow`, `coupled_chains`). | Compilador seguro AST validada (gramática de `control_lab/core/optimal_control.py`) → expressão WGSL sem `eval`/execução arbitrária. |
| **Dinâmicas não lineares** | **Coberto** | `static_flow` ($\sin/\cos$), `double_integrator`, `coupled_6x2/12x4/20x4`, `undamped_6x3`. | Integrar opção de passo trapezoidal implícito (Newton local) além de RK2/Heun quando exigido pela bancada. |
| **Dimensões de estado e controle** | **Parcial** | Malha: 2D completo + 3D com `z` autônomo; Sem malha: `6..20` estados, `1..8` entradas. | Generalizar malha tensorial adaptativa GPU para 1D e 3D acoplado (e 4D/5D uniforme dentro de orçamento); validar explicitamente `m <= 8`, `H <= 96` (TS-RBF) e `d % m === 0` (ou remover restrição de cadeia). |
| **Custos configuráveis** | **Coberto** | Tempo mínimo ($\ell = 1$) e quadrático ($c_0 + x^T Q x + u^T R u$) separados da dinâmica. | Suportar expressão livre $\ell(x,u) > 0$ via mesmo compilador seguro AST → WGSL, preservando verificação de positividade. |
| **Alvos pontuais e regionais** | **Parcial** | Alvo pontual (origem `EPI-06`), borda absorvente (`EPI-03..05`), caixa fechada (`EPI-08`, `EPI-09`). | Suportar elipsoide LQR $e^T P e \le \rho$ e valor terminal $W/(1+W)$ da Fase 8 quando o modo de estabilização local estiver ativo. |
| **Restrições de estado e controle** | **Coberto** | Domínio fechado (verificado em estágios intermediário e final), caixa de atuação recortada, inviabilidade conservadora (`-1`). | Incluir zonas proibidas / obstáculos geométricos (como no artigo Campos et al.) via máscara de domínio no shader. |
| **Malha uniforme** | **Coberto** | `evaluation.mjs`, `elite.mjs`, `evolution.mjs`, `blocks.mjs` (`B1/B8/B16/B32`). | Unificar contrato de malha uniforme como caso `adaptive: false` do motor tensorial físico. |
| **Malha adaptativa (Grüne)** | **Coberto** | `adaptive.mjs` (tensorial conforme, indicador 5-pontos + salto de política, Dörfler 60%, prolongamento GPU, parada por tolerância ou `budgetBytes`). | Substituir acumulador `u32` em `counts[5]` por redução `f32`/`f64` em árvores para suportar `> 429k` nós; eliminar pico transitório de `finalPop` antes do `finally`. |
| **Métodos sem malha (6–20D)** | **Coberto** | `meshfree.mjs` (ELM e TS-RBF em lote na GPU, projeção Ridge pré-fatorada `f64`, recuo amortecido $\alpha=0{,}35$, proteção da titular). | Passar `d` em `BreedMFCfg` (corrigir `b <= cfg.d`); alinhar contabilidade exata de VRAM em `estimateMeshfreeBytes`; zerar estados em `in_target` na métrica `meanOutOfSampleProjLoss`; avaliar inicialização genérica (ex. LQR/heurística) + baseline da titular inicial no teste inédito. |
| **Simulação em malha fechada** | **Coberto** | Oráculos independentes `RK4 f64` (4 subpassos) em `adaptive.mjs` e `meshfree.mjs`, com chegadas, violações, custo realizado, gap valor-vs-real e permanência. | Alinhar permanência pós-contato ao integrador `RK4 f64` completo da Seção 6.6 (hoje Euler auxiliar em `adaptive.mjs`) e persistir resultados no `.ctrlab`. |
| **Visualização e diagnósticos** | **Parcial** | Tabelas e JSON estruturado nos harnesses e em `ControlLab-suite/3`. | Conectar à UI da bancada (`web/features/optimal_control/`) via DTOs versionados: curvas por geração, defeito de Grüne, perda de projeção, mapa 2D de $\bar{V}$ e trajetórias. |
| **Cancelamento e gestão de memória** | **Coberto** | `budgetBytes` explícito antes da alocação, `destroy()` determinístico, cancelamento e `device.lost` testados em `suite.mjs`. | Integrar `AbortSignal` / token de cancelamento cooperativo do Web Worker e aplicar perfis de orçamento móvel (`≤ 256 MB` VRAM lógica) vs desktop (`≤ 512 MB`). |
| **Extensibilidade para MEPI (multiobjetivo)** | **Coberto (arquitetura)** | `step_dynamics` (transição) estritamente desacoplado de `stage_cost` (objetivo escalar) em `adaptive.mjs` e `meshfree.mjs`. | Na futura fase MEPI: replicar buffers `values[K]`, `Y[K]` e substituir torneio escalar por ordenação não dominada + *crowding distance*, reutilizando 100% da avaliação da dinâmica. |

---

## 3. Arquitetura e Interfaces Propostas para Integração

### 3.1. Princípio de Isolamento e Fallback
1. **Motor opt-in e nunca obrigatório:** a EPI em WebGPU é oferecida como método adicional na bancada (`method: "epi_webgpu"`), coexistindo com VI/GPI em Python/Pyodide e com o motor **Rust MAX / WASM** sem alterar o padrão atual nem as rotas de produção existentes.
2. **Detecção segura de capacidade:** habilitar `epi_webgpu` apenas quando `navigator.gpu` retornar adaptador **não-software** (`isFallbackAdapter === false` e ausência de `swiftshader`/`llvmpipe`, salvo flag explícita de depuração). Em caso de ausência de WebGPU, `device.lost` ou erro de alocação/validação, preservar o fallback explícito para os motores CPU/WASM com aviso ao usuário (sem troca silenciosa de método matemático).
3. **Execução em Worker dedicado ou DedicatedWorker com WebGPU:** evitar bloquear a thread principal de UI. O contrato de mensagens segue o protocolo RPC versionado em `web/bridge/protocol/optimal_control.ts` (após coordenação com F7/F8/F9).

### 3.2. Contrato Proposto de Entrada/Saída (`EpiWebGpuRequest` / `EpiWebGpuResult`)
```ts
export interface EpiWebGpuRequest {
  schemaVersion: "epi-webgpu/1";
  mode: "uniform" | "adaptive" | "meshfree";
  problem: {
    stateDim: number;          // 1..5 (malha) ou 6..20 (sem malha)
    controlDim: number;        // 1..8
    domain: [number, number][];
    controlBounds: [number, number][];
    target: { kind: "box"; halfWidths: number[]; center?: number[] }
          | { kind: "ellipsoid"; P: number[][]; rho: number; center: number[] };
    dt: number;
    dynamicsIr: SafeExprIr[];  // AST validada pela gramática segura da bancada
    costIr: SafeExprIr;        // Taxa l(x, u) > 0 validada
  };
  solver: {
    policies: number;          // >= 4 (coluna 0 = titular, últimas = constantes)
    generations: number;
    seed: number;              // uint32
    mutationRate: number;      // [0, 1]
    mutationSigma: number;     // [0, 1]
    jacobiBlock?: 1 | 8 | 16 | 32; // padrão recomendado: 32 (testar 16/8 em Adreno)
    budgetBytes: number;
    adaptive?: { initialShape: number[]; defectTolerance: number; maxNodes?: number };
    meshfree?: { basis: "elm" | "ts"; hiddenUnits: number; collocationPoints: number; validationPoints: number; ridge: number };
  };
}
```

### 3.3. Coordenação com Frentes Paralelas
- **Com Rust MAX (Fuzzy):** nenhuma alteração no binário WASM, ABI, SIMD ou roteamento. O motor EPI usa os mesmos perfis de validação (`6×2`, `12×4`, `20×4`) e a mesma bateria obrigatória em malha fechada (`RK4 f64`, Seção 6.6) para comparações justas de qualidade e custo.
- **Com EXT-WEBGPU-OPTIMAL (busca WebGPU):** o coletor `ControlLab-suite/3` preserva integralmente os ensaios `WG-search/1` lendo `tests/performance/webgpu/{rk4.mjs, search.mjs, critics.json}` apenas em tempo de empacotamento, sem modificar nenhum arquivo da outra frente. Compartilhamento futuro de compilador AST → WGSL deverá ser acordado em ADR dedicada antes da implementação.

---

## 4. Plano Faseado de Promoção (Pós-`EPI-10`, mediante acordo separado)

1. **INT-01 (Compilador AST → WGSL + Guardas F9):** implementar tradutor seguro da gramática da bancada para WGSL (com testes de paridade contra avaliador Python/f64) e fechar os 5 ajustes menores listados pela F9 no `EPI-08` e `EPI-09`.
2. **INT-02 (Worker + Cancelamento + Coleta Física `ControlLab-suite/3`):** coletar JSONs de `ControlLab-suite/3` em dispositivos físicos (ARM Valhall, Adreno 7xx, desktop Intel/NVIDIA) validando `EPI-08` (adaptativa) e `EPI-09` (sem malha 6D–20D) em GPU real, e integrar ao Worker com `AbortSignal`.
3. **INT-03 (UI Opt-in + Bateria Obrigatória + Aceite F9):** expor opção experimental na bancada (`main` preview apenas, nunca `stable` sem gate completo), conectada à bateria fechada `RK4 f64` da Seção 6.6 e à persistência `.ctrlab`.
4. **MEPI-01 (Futuro):** estender para multiobjetivo (tempo × energia) reaproveitando `step_dynamics` e adicionando frente de Pareto / NSGA-II na GPU.
