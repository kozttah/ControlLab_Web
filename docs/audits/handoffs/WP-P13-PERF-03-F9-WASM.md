# Parecer independente F9 · WP-P13-PERF-03-F7-WASM

Base publicada `46301855897e8b00017b28c164305c3a0ab6ff03`, árvore do candidato `9caa38a8fff5a09b1d44da29e8a65d6b25e93555`. A F9 conferiu o patch e o diff, executou a cadeia exata: typecheck global; despacho 3/3; suíte F7 135/135; kernels reais de lote Wasm 1/1; sem falhas ou skips.

## Contraprova independente no navegador

Build limpo pelo script do produto, servindo sob o prefixo `/preview/`, Chromium 158.0.8127.0 real. A F9 recalculou hashes dos 48 arquivos do manifesto; SHA256 do manifesto `d0d2e4781de91515704d104b8db7388df6d26dde0a5de4678642b31bad59b81f` e do módulo `8e728b09c6e6db7e127ad6f3409b69b1d6365e54b5066737db60619d3743e635`. A configuração 6D de fumaça usa a miniatura da suíte E2E, 128 pontos com separação de validação e 160 atualizações efetivas do crítico, a mesma seleção de perda D2 e uma época em cada estágio do ator. Nenhuma resposta do Worker foi substituída. A F9 observou mensagens e códigos HTTP.

- Com Python escolhido, o servidor estava configurado para negar o módulo: o crítico e o ator terminaram normalmente, sem chamadas do módulo e com proveniência Python.
- Com Rust/Wasm escolhido, houve HTTP 200 do módulo, crítico concluído, e depois ajuste do ator com o snapshot congelado. O Worker informou caminho híbrido e contagens positivas para a VI do crítico (963 lotes VI e 963 VJP), para a rotulagem no refit (6 lotes VI e 6 VJP) e para o ator (4 lotes VJP). Os pesos do crítico foram exatamente iguais aos do controle Python.
- Em contexto e servidor novos, com service worker desativado e o caminho real do módulo respondendo HTTP 404, enviar o cálculo pela mesma interface com Rust forçado retornou `UNSUPPORTED_MODEL` / `wasm_unavailable`. Não devolveu pesos, não habilitou o ator e não substituiu por sucesso Python.

Os tempos pontuais do ensaio não são benchmark. Uma tentativa suplementar de Firefox não produziu um ensaio utilizável no ambiente local; nenhum resultado Firefox é atribuído a este parecer. Sem alegação de qualificação automática, paridade geral, avanço na malha ou velocidade em equipamento físico.

## Checklist do Apêndice E

| Item | Área | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API | Contrato | Worker entrega o adaptador interno ao RPC aprovado, sem inserir funções no JSON. | CONFORME |
| 2 | Diagnósticos | Proveniência | Estágios híbridos e contadores positivos com arquivo; erro de produção explícito sem ele. | CONFORME |
| 3 | Oráculo | Kernels | Teste com Wasm real verifica VI/VJP, tamanhos, cancelamento e liberação. | CONFORME |
| 4 | Independência | F9 | Browser percorre interface real; servidor independente nega só o arquivo, sem inventar resposta RPC. | CONFORME |
| 5 | Ownership | F7 | Worker, adaptador, testes e handoff em escopo; sem alterações no ouro. | CONFORME |
| 6 | Ambiente | Navegador | Execução real em Chromium com manifesto conferido; curso de CI e matriz final não foram inferidos. | CONFORME |
| 7 | Schema | Compatibilidade | Nenhuma mudança de schema ou ABI; a requisição Python permanece funcional sem Wasm. | CONFORME |
| 8 | Testes | Evidência | Cadeia exata 3+135+1 e três percursos reais; hashes e limites registrados. | CONFORME |
| 9 | Produto | Maturidade | O seletor não mudou e não houve promoção de perfis ou mudança de motor padrão. | CONFORME |
| 10 | Limites | Próximos gates | Benchmarks com 6/12/20D e sem/com GN, pares repetidos e rollout são escopo de WP07. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9, sem autoria do patch.
- Commit SHA auditado: `1ccb0fbf26c5ff6201c515045c4885717e425cc0` (árvore `9caa38a8fff5a09b1d44da29e8a65d6b25e93555`).
- Data (UTC): 2026-12-20.
- Veredito F9: accepted no escopo WP-P13-PERF-03-F7-WASM.
