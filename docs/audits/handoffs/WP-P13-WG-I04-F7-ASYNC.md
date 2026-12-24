# Handoff F9 — WP-P13-WG-I04-F7-ASYNC

**Parecer:** accepted, exclusivamente fronteira assíncrona privada I04 V3. Base 3893f230b0a756d5b7393c2f7ab6849853644cbf, árvore bd61b300afd9b02496a4f299525acb4da4811519; candidato 1aa12b0761cc8593b191d70eae72fa55fa6d3aa3, árvore 94621957136bf07933d78ec08aca0a6ab204e0b0. ADR-WG-P13, item I04, docs/architecture/FASE_13_WEBGPU_INTEGRACAO.md; CL-DIR-001 Apêndice E. F7 autora; F9 independente, testemunho de navegador de autoria F9 e revisão separada do workflow.

## Arquivos exatos aprovados
- web/worker/optimal_webgpu_async.ts, SHA256 9b8c3b9dfc7afe41803256d7282ad1f1b3983a8ab6267290e8577e10028d9ebe, blob 04690f997f078b2ef34486f77616688199bf2f24.
- tests/unit/f7/webgpu_optimal_async.test.ts, SHA256 b4411cf47d29dc108ae60a4a5f8c0e0f20532b139ea326d7f3c8f1b7371e7b7a, blob dcfdeda2da55c67de8e3f659390c73d9fc9fe451.
- tests/wasm/test_webgpu_optimal_async_worker.py, SHA256 624823e7338af9eb887b68c94efef090fa0af28e063116d58db276418d54befa, blob db1e2c9adf2a3d43dfc9c52127a00cf391cf477b.

F9 verificou independentemente os três blobs, árvores, pai exato e somente três arquivos novos via API GitHub; 14/14 Node executados localmente e typecheck na candidata inicial, Node repetido na V3. V1 diagnóstico 51494213218 falhou em format (duas quebras de linha do testemunho F9 formatado fora da configuração do repositório), corrigido sem alterar assertivas. V2 51494809794 falhou no navegador, sem identificação da assertiva pelo recibo sanitizado. F7 identificou defeito certo do shader: nome meta é palavra reservada proibida por WGSL §16.2 (https://www.w3.org/TR/WGSL/#reserved-words); V3 renomeia para row_offset, mantém cálculo e acrescenta regressão de identificador. F9 preservou os 15 casos e observabilidade sanitizada. Não houve reexecução cega da V2.

## Gate real
Run 51495698300/job 159141974496, workflow main 5043fa2084f1fe8f2c2d58dc13f375564dc59f7a, todos os passos success. Aceitação literal: governança, TypeScript typecheck, Node e build, seguidos de roster Node e verificação de distribuição, lint/formatação e teste real Chromium do módulo exato; 14/14 Node, 15/15 navegador, zero skips, failures, errors e testes ausentes. Artifact 17733185276, ZIP 1315 bytes, SHA256 90584b7111c592b16b9cc918458e51a510e2e6afb5518fa9eb070713f6e4c7b9 coincide com digest remoto, CRC íntegro. F9 conferiu conteúdo permitido exatamente browser-summary.json, receipt.json, status.json. SHA256 recibo d6e8a8309b12ec1da098d66a05a42c0822d61d0d5c2e7b6dbb4761df58980a0b; resumo 664bde2675dcd45997f6084c653a6ed46cb2d730abb6b06e5b12d2f8183ba5b5, roster_valid true, os 15 resultados pass/class null. Status complete/success true. Candidato e árvore no recibo conferidos, manifesto dca230ea245da4a05fa0156dc575f7dfb9ea8eda21f3b249b310fd5c4ad89141, 48 ativos únicos, Chromium 151.0.7922.34 com flags de renderização por software, não GPU física.

O testemunho real dedicated Worker executa shader de composição harmônica FP32/seleção ordenada, observa dispatch, submit, map, getMappedRange e descarte; índices previstos [1,-1,0,2] e marcadores de quatro linhas. Valida bytes de upload/download (132/32) e buffers alocados (196), contagem de leituras e tempo submit-map sem comparação. Negativos cobrem indisponibilidade, limite, entrada malformada, cancelamento, timeout, perda de device e corrupção do readback; retomada, fallback, resultado assíncrono/erro e geração obsoleta. Um Worker de teste carrega Pyodide e wheel exatos, prepara quatro grupos sintéticos escalares no Python, passa arrays próprios por await; retomada síncrona Python usa a função I03 certify_group, reproduz vencedor em f64 ou reavalia grupo integral em empate não certificado, obtendo os mesmos índices [1,-1,0,2]. Não é o solver produtivo, dinâmica, crítico real ou integração em lotes.

## Fronteira e condições
GPU devolve somente índice não confiável e marcador, sem creditar aceitação numérica. Host recebe cópia de hints ou null com razão de fallback e deve certificar/reproduzir ou avaliar integralmente. Entradas próprias copiadas antes de await, sem SAB, PyProxy emprestado ou espera síncrona de map; reação a cancelamento, timeout, loss, limite e descarte, com geração monotônica e recusa de retorno atrasado. Resultado da retomada clonado e validado, sem Promise, PyProxy vivo ou memória compartilhada; caller deve verificar isCurrent no commit atômico posterior. Não há commit de pesos/estado nem consumidor no solver neste pacote. Capacidade de memória contabilizada de buffers/transporte não equivale a RSS/pico do treino; tempo submit-map não é tempo de ponta a ponta.

I03 certify_group ainda é síncrono, e dispatch.callKwargs de Pyodide no Worker produtivo também. Antes de liberar seleção I05, exigir pacote F6 de continuação cooperativa prepare/resume com semântica real f64, ordem/validade/classificação/desempate e snapshot exato, prova em lotes ou perfil explicitamente limitado e recusado fora dele; F1 deve autorizar sessão privada/proveniência confiável e F7 ligar a fronteira ao Worker produtivo respeitando fallback, memória e atomicidade. Não creditar disponibilidade, leitura ou execução de shader como solver acelerado. I02 gate fechado, Python/Rust e Automático originais preservados; EPI e MAX não alterados.

## Checklist (Apêndice E)

| Item | Critério | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API | F7/F9 | Interface privada, sem alteração RPC pública ou consumidor produtivo. | CONFORME |
| 2 | Status/diagnóstico/proveniência | F7/F9 | Submissão, leitura, bytes, submit-map e razões; nenhuma aceitação numérica creditada ao shader. | CONFORME |
| 3 | Testes prévios à otimização | F7/F9 | 14 Node, 15 navegador, caso WGSL reservado, fallback/cancelamento/limite/perda/stale. | CONFORME |
| 4 | Confronto independente | F7/F9 | Testemunho F9 GPU e certificado I03 no Pyodide real, f64/replay integral em empate; dados sintéticos escalares. | CONFORME |
| 5 | Ownership | F7/F9 | Somente três arquivos novos, dois F7 e testemunho F9; blobs e árvore registrados; EPI/MAX intocados. | CONFORME |
| 6 | CPython/Pyodide | F7/F9 | Dedicated Worker de teste Chromium 151.0.7922.34, wheel exato e certify_group real; sem solver produtivo. | CONFORME |
| 7 | Schema/migração | F7/F9 | Sem alteração schema público, persistência ou migração; I02 permanece fechado. | CONFORME |
| 8 | Artefatos | F7/F9 | Run/job, ZIP com CRC/hash/recibo, manifesto e candidatos pinados, gates literal e browser aprovados. | CONFORME |
| 9 | Experimental | F7/F9 | Fronteira privada, não selecionar na UI nem Automático; sem ganho de velocidade ou hardware físico. | CONFORME |
| 10 | Limitações | F7/F9 | Memória de transporte, não pico; falta prepare/resume F6/F1 e integração produtiva; exigir novos testes antes I05. | CONFORME |

## 5. Parecer independente

Parecer F9: accepted

Revisor independente: F9, distinto da frente produtora F7.
Commit SHA auditado: 1aa12b0761cc8593b191d70eae72fa55fa6d3aa3.
Data (UTC): 2026-12-24.

**Decisão:** aceitar exclusivamente os três blobs da fronteira privada I04 V3 e sua demonstração sintética do certificado em navegador. Não habilitar rota pública, não qualificar VI real, lote, hardware, desempenho ou Automático. Atualização do estado/cota e publicação cabem ao Maestro.
