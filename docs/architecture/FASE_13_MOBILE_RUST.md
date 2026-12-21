# Fase 13 — Extensão Mobile: Worker Leve (JS+WASM) e Precisão Opcional `f32`

Extensão da fila da Fase 13 na linha 2.0 (`main`), encadeada **após** `WP-P13-MAX-20-F9-CLOSE` para não interferir na execução corrente de `WP-P13-MAX-*`.

## Motivação
1. **Redução de RAM no celular (Worker leve sem Pyodide):** o piloto de memória ([`FASE_13_COV15_PSS_PILOT.md`](../audits/FASE_13_COV15_PSS_PILOT.md)) mostrou que carregar o Worker com Pyodide + NumPy/SciPy adiciona ~367 MiB de PSS antes mesmo de iniciar o solve (~156 MiB → ~523 MiB), enquanto o cálculo em Rust/WASM adicionou ~56 MiB. Para fluxos de Controle Ótimo já portados integralmente para Rust/WASM, um Worker leve (JS + WASM, com carregamento sob demanda do Pyodide apenas quando alguma operação precisar de Python) reduz drasticamente a pressão de memória e o tempo de abertura em smartphones.
2. **Precisão simples opcional (`f32`) para redes neurais sem malha:** em celulares com memória/cache restritos, pesos e ativações em `f32` no *forward/backward* das redes do ator/crítico cortam pela metade o uso de RAM e tráfego de cache e dobram a largura vetorial SIMD (`f32x4` vs `f64x2`). O modo `f64` permanece o padrão inalterado, e toda política treinada em `f32` deve passar por validação final de trajetórias/métricas em `f64`.

## WorkPackages da fila

| ID | Frente | Dependências | Escopo |
|---|---|---|---|
| `WP-P13-MOB-01-F7-LIGHT-WORKER` | `f7-worker-bridge` | `WP-P13-MAX-20-F9-CLOSE` | Criar modo de Worker leve (JS + WASM) para fluxos 100% Rust de Controle Ótimo, adiando o boot do Pyodide até que uma operação Python seja solicitada. Cancelamento, restart, invalidação de sessão e fallback explícito para Pyodide preservados. |
| `WP-P13-MOB-02-F6-F32-NET` | `f6-optimization-lmi` | `WP-P13-MAX-20-F9-CLOSE` | Implementar perfil opcional `f32` no *forward/backward* das redes neurais sem malha (ator/crítico) em Rust/WASM, com acumulação numérica segura e validação/rollout final em `f64`, mantendo `f64` como padrão e comprovando estabilidade em testes independentes. |
| `WP-P13-MOB-03-F1-MOB-CONTRACT` | `f1-core-io` | `WP-P13-MOB-01-F7-LIGHT-WORKER`, `WP-P13-MOB-02-F6-F32-NET` | Estender contrato e proveniência com seleção explícita de precisão (`f64` padrão, `f32_mobile` opcional) e modo efetivo de Worker (`light_wasm` vs `pyodide`), garantindo retrocompatibilidade de arquivos `.ctrlab` antigos. |
| `WP-P13-MOB-04-F8-MOB-UI` | `f8-ui-charts` | `WP-P13-MOB-03-F1-MOB-CONTRACT` | Expor controle opcional e diagnóstico honesto (Worker leve vs Pyodide; `f64` padrão vs `f32` mobile) na bancada de Controle Ótimo, verificado em 390px e 1180px sem alterar o padrão `f64`. |
| `WP-P13-MOB-05-F9-MOB-GATE` | `f9-integration-qa` | `WP-P13-MOB-04-F8-MOB-UI` | Medição pareada de PSS (RAM real) e latência no Chromium real comparando Worker leve vs Pyodide e `f32` vs `f64` (com validação final em `f64`), revisão documental (Regra 5) e fechamento auditado. |

## Regras de governança
- `f64` continua sendo o padrão em todos os perfis; `f32` é estritamente opcional e nunca ativado silenciosamente.
- Nenhuma promoção automática sem medição pareada de PSS e validação científica independente pela F9.
- Trabalho restrito à branch `main`; `stable` e `release/1.0` permanecem intocadas.
