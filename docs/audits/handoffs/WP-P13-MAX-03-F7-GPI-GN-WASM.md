# WP-P13-MAX-03-F7-GPI-GN-WASM — handoff F7

O Worker carrega um **intento privado** `conventional_gn_batches_attempted:true`.
Ele só o envia em treino GPI convencional (inclusive método legado omitido), GN
booleano ligado, fase omitida e Rust/WASM explícito. A seleção científica e a
validação normalizada são da F1 no MAX-04. Não há campo novo no RPC público,
promoção do Auto, mudança de orçamento, ou outro tratamento para VI/direta.

## Fronteira e evidência

- Não há símbolo novo. A ponte usa `vi_fn` para caixa, e `domain_vi_fn` com fita
  e terminal elipsoidal separado para ponto. Requisições de sondas e candidatos
  são rotuladas pelo chamador F6, não inferidas da ABI ou do tempo total.
- `gn_batched_rk4_rows/batches` são **subconjuntos** de `rust_rk4_rows/batches`.
  Os contadores lógicos `gn_stencil_requests` e `gn_trial_requests` e
  rechecagens escalares não contam duplicadamente trabalho nativo. Jacobiano,
  logits, damping, solve, trust-region, aceite e diagnóstico são host nesta
  fatia. Não se trata de Gauss–Newton integralmente em Rust.
- Unidade real Wasm: 258 linhas de sondas/tentativas em blocos de 256+2, fita e
  estado conferidos, contabilidade de bytes, `memory.grow` depois do kernel,
  views readquiridas, cancelamento sem novas chamadas, retirada só do símbolo
  de domínio preservando a rota de caixa. Não há preempção dentro do kernel.
- O Worker privado usa o wheel/binário do release para comparar a mesma
  configuração com/sem flag científica, em caixa e ponto, e GN desligado como
  controle negativo. Cada planta usa uma sessão independente; a ponte mantém
  **um grafo por tarefa**. São verificadas a contagem lógica, os pesos, ações,
  estados, tempos e a decisão do diagnóstico, sem creditar simulação Rust.
- Expor o marcador confiável não qualifica a rota pública, nem prova ganho de
  tempo. Benchmark relativo ao baseline travado, cobertura e promoção de perfil
  são decididos no MAX-05 em execução serial, após o contrato MAX-04.

## Reproduzir

```sh
npm --prefix web run typecheck
npm --prefix web run build
npm --prefix web run test:unit:f7
node --test --test-reporter=tap --test-name-pattern=03-f7-gpi-gn-wasm tests/unit/f7/rust_cov_bridge.test.ts
web/node_modules/.bin/esbuild tests/unit/f7/rust_cov_bridge_smoke.ts --bundle --format=esm --platform=browser --outfile=web/dist/cov12-private-worker.js
PYTHONPATH=. python -m pytest -q tests/unit/f7/rust_max03_gpi_bridge_browser.py
```

O bundle de smoke só deve existir na origem local descartável e não faz parte
do manifesto nem do release. O fixture usa `CONTROLLAB_CHROMIUM` se informado.
Em Node 24, o reporter TAP explícito estabiliza o rodapé `# pass` do gate.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1 | Propagação privada pela ponte existente, sem ABI pública nova. |
| 2 | Contabilidade exclui operações host e mantém subconjuntos separados. |
| 3 | Caso real Chromium para caixa e ponto, com pesos e diagnóstico comparados. |
| 4 | Controle negativo GN desligado, ausência de domínio e cancelamento. |
| 5 | Apenas Worker, testes F7 e este handoff. |
| 6 | Build, typecheck, suite F7, binário TAP e smoke privado. |
| 7 | Sem campo novo no RPC nem nova promoção no Automático. |
| 8 | Agrupamento bounded, buffers pós-grow e escopo por tarefa. |
| 9 | Sem promessa de ganho ou Gauss–Newton integral nativo. |
| 10 | Revisão independente F9 e contrato MAX-04 antes de publicação da rota. |

## 5. Revisão independente

- Revisor independente: F9, distinto da autoria F7.
- Commit SHA auditado: ff14d21c779a66a803a1fcf8ba538601790e05bb
- Data (UTC): 2026-12-21.
- Veredito F9: accepted para a ponte privada, na árvore `868bda8434d5743773c0b6000d46bfa19d1d15dd` equivalente ao candidato `f413454a53d867e2d43dfb84db19f9e19f8c23d5`.

A F9 reaplicou o patch exato e validou build fresco (48 ativos), TypeScript, formatação, Ruff/DOM, governança e TAP real. Node comprovou 258 linhas em blocos 256+2, crescimento de memória, bytes, cancelamento e ausência parcial de exportação. O autor rodou 146 testes F7 e o gate literal. O Chromium independente passou três jornadas (caixa e ponto em tarefas separadas e regressão da ponte COV12). Contagem lógica e resultados preservados: caixa 1.440 avaliações em 76 lotes; ponto 860 em 35, com 60 reavaliações host (subtotais). GN desligado não ganha crédito. Não há medição de velocidade, ativação pública, mudança no Automático ou migração de Jacobiano, solve, decisões e Adam neste pacote.
