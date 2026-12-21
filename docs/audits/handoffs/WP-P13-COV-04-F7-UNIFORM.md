# WP-P13-COV-04-F7-UNIFORM · Handoff para a F9

**Escopo:** RPC real `optimal_control.solve` no Worker, malha uniforme com alvo em caixa. Não ativa adaptativa, passagem de alvo LQR, sem malha nova ou outros solucionadores. A conexão confiável F1 usa seu próprio componente de propriedade; o patch F7 não altera o Python nem a fila.

- O Worker carrega a ABI existente e só oferece mapa confiável quando transporte uniforme e Howard estão presentes. Callbacks não vêm do payload. O núcleo Python continua responsável pelo problema validado, orçamento, aceitação dos retornos e proveniência efetiva. Sem ABI, informa tentativa sem fornecer kernels.
- São enviados somente nós ativos ao transporte. Os estênceis voltam com índices globais; a reexpansão preserva absorção e é responsabilidade da F6. Howard recebe a tabela montada, não uma reconstrução paralela. São os exports `cl_transport_uniform` e `cl_howard_solve`, não `cl_transport_advance`.
- Empresta buffers NumPy contíguos pelo Pyodide e libera em `finally`, inclusive em erro. Só IR e metadados pequenos cruzam como JSON. O teste mede os bytes de entrada/saída lógica dos arrays no caso 5×3 (76/432 no transporte, 600/60 no Howard), sem incluir arena intermediária, IR, conversão de máscara e montagem Python. Isso não é medição de pico de memória ou alegação de aceleração.
- O erro DSL -2 é convertido em erro de entrada, não tentativa de outro motor. A contagem Picard retorna à F6; a decisão de fallback permanece na rota. Cancelamento usa o sinal ativo compartilhado quando disponível e o mecanismo existente de término/recuperação quando necessário. Limpeza de contexto e proxies não modifica a publicação do lease.
- Gate: typecheck, suíte F7, e teste dedicado do ABI compilado; este último verifica valor analítico, política nodal, índices globais, contagem real 1+1, cancelamento/liberação e -2 sem inflar contadores. Na conferência combinada Chromium/Pyodide, os RPCs 1D de 5 e 9 nós produziram resíduo zero e 1 chamada real por estágio. A recusa de malha 1001×1001 foi `RESOURCE_LIMIT` (orçamento estimado 689376736 B), e o cliente retomou a rota Rust após cancelamento com reinício do Worker.
- A prova de aceitação, paridade expandida e medição de desempenho ficam com F9. Sem alegação de ganho, de cobertura de outras variantes ou de publicação antes do aceite.

## Checklist do Apêndice E

| Item | Evidência |
|---|---|
| 1 | ABI uniforme e Howard chamadas por adaptadores internos confiáveis, não por payload. |
| 2 | Contadores Rust de uma operação por estágio; Python Auto 404 registra duas etapas Python e motivo. |
| 3 | Oráculo 1D em 5 e 9 nós, resíduo zero, política e valor em paridade. |
| 4 | F9 reproduziu em independente, incluindo seletor real e erro DSL em Auto. |
| 5 | F7 preserva os caminhos próprios. Assistência separada F1 para apenas quatro arquivos na fila; teste negativo histórico cobre perfil adaptativo não comprovado. |
| 6 | Build de 48 ativos; manifesto 1c77338e, wheel a0a972fc, WASM 5dca9a75. |
| 7 | Alvo em caixa uniforme apenas; adaptativa, LQR e diagnóstico não promovidos. |
| 8 | Typecheck, 138 testes F7, 34 F1, Chromium direto 2/2, 404 isolado 1/1 e passagens adicionais pelo seletor. |
| 9 | Orçamento acima de 689376736 B recusado; retomada após término do Worker; nenhum ganho alegado. |
| 10 | Não cobre RSS de pico, Firefox, nem latência de cancelamento cooperativo dentro de uma chamada WASM. |

## 5. Revisão independente

- Revisor independente: F9, distinto dos autores F7 e F1.
- Commit SHA auditado: d3a927e9da28524f0a15ca7ce4041ef3890afc34; árvore de53d0eba019fb1cf09a55062998f02c75bf255c idêntica à de f8009172c1320c670e114e25344b3f14c1ab7940.
- Data (UTC): 2026-12-21.
- Veredito F9: accepted para a síntese uniforme com alvo em caixa no Worker Chromium.
- Teste ABI versionado: tests/unit/f7/rust_cov_uniform.test.ts. A repetição Chromium usou perfil 1D analítico do WP01 e dist verificado; catalogar essa jornada na matriz E2E do fechamento.
