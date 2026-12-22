# Fase 13 — MAX11D: diagnóstico independente C point no Worker real

**Resultado diagnóstico: aprovado na árvore experimental congelada; aceite integral MAX11D ainda pendente do gate padrão após integração.** Sem promoção do Automático ou alegação de desempenho.

## Identidade e escopo

A [execução 50972945648](https://github.com/kozttah/ControlLab_Web/actions/runs/50972945648/job/157362525690), job 157362525690, executou o candidato isolado V3 com Chromium 151.0.7922.34, 48 ativos verificados. A fonte do produto já havia sido aceita no MAX11C; a alteração experimental acrescentou somente os dois arquivos de teste MAX11D.

- Base: 083ba5f5b21236650917205ff6d514c5105dccb3; dispatch: 262ba59be982944bba0e0dc6ae968b7ffb45a061.
- Commit privado diagnosticado: f5064dfcb02f76d960504cb2ae41219ba976c288; árvore a54f11488060b62f5a148c94b840ae25921b9f74.
- Patch SHA-256: 654789bffa5a1ab3526827b5e652bb6296d67f7292623dcb72020965b079b5c1.
- Manifesto SHA-256: a5067ab7b8078ba4bfa546a230c55904974e1caadddbab70022cd4b9ad7814f6.
- Worker SHA-256: 51d38a8272735f63505be9b1e06e0272543be8082ab238fd5f81e8f368d779eb.
- WASM SHA-256: e14ac9a5e92bd35c1765c6b2aada70d9052bcd2cebf26e06f3561568f2acb76d.
- Wheel SHA-256: aac378fad3b7fd7d5364f9246afc851917e8646a567b7ec6de442097da3278bb.
- App SHA-256: 4074aa12e148f1dd1d0316de86518d44d6c6da70bbabc29c2c00611a5a3e2c88.
- [Artefato bruto de execução 17510144477](https://github.com/kozttah/ControlLab_Web/actions/runs/50972945648/artifacts/17510144477): 61989 bytes, SHA-256 22da1383e3cdd3a6fdfaf96fb5c79e2da0a76ca5a169e61c9a400937ac9b4d0a.

O oráculo F9 reexecutou as verificações científicas das nove testemunhas JSON e confirmou os SHA-256 de cada entrada. Os brutos não são copiados para o repositório: o resumo sanitizado contém apenas identificadores públicos de run, revisões, hashes, contadores, estados dos motores e resultados dos casos, sem pesos, DTO integral, IDs privados, trajetórias brutas ou caminhos de executor.

| Suíte | Casos | Skips | Falhas | Erros |
|---|---:|---:|---:|---:|
| MAX-11D-C-CORPUS | 1 | 0 | 0 | 0 |
| MAX-11D-C-WORKER | 9 | 0 | 0 | 0 |
| MAX-11D-OLD-WORKER | 23 | 0 | 0 | 0 |

## Quatro cruzamentos de refit

Cada cruzamento cria um crítico explícito Python, congela sua identidade/assinatura e reutiliza a mesma cópia nos motores Python, Rust explícito, Automático e legado. Compara-se, na tolerância vigente, cada termo exposto (valor, valor ponderado, norma de gradiente e inválidos), história, pesos, alvo LQR, validação, ações e trajetória, chegada, permanência, custo e admissibilidade. A matriz demonstra composição C no mesmo estágio principal que a avaliação LQR, não mera presença de terminal ou replay auxiliar. Não prova identidade de todo gradiente intermediário não exposto no RPC, nem igualdade bitwise anterior à serialização.

| Perfil | C: amostragem RK4 | C: objetivo RK4 retido | C: VJP MLP | C: linhas terminais | C: objetivo terminal | Terminal total no ator | Chegada/permanência |
|---|---:|---:|---:|---:|---:|---:|---|
| quadratic-C | 143 | 131 | 143 | 744 | 441 | 744 | 2/2; 2/2 |
| quadratic-RBC | 143 | 132 | 143 | 743 | 440 | 991 | 2/2; 2/2 |
| zero-C | 143 | 131 | 143 | 601 | 298 | 601 | 2/2; 2/2 |
| zero-RBC | 143 | 131 | 143 | 601 | 298 | 769 | 2/2; 2/2 |

Python explícito, Automático e legado mantiveram motor efetivo Python e zero execução Rust. Nos quatro positivos, Rust explícito foi híbrido: teacher/ator efetivamente nativos onde previsto, diagnóstico Python, contadores C exclusivos do ator. O crítico permaneceu imutável. Todos os casos têm 2/2 chegadas e 2/2 permanências nessa bateria sintética local; não extrapolar para VANT, sistemas de alta dimensão ou outro domínio.

## Negativas, cancelamento e rotas preservadas

| Caso | Evidência |
|---|---|
| negative-404 | UNSUPPORTED_MODEL / wasm_unavailable; resultado nulo; 3 requisições ao recurso afetado; retry Auto Python e crítico conservado, comparado ao Python explícito. |
| negative-missing_domain | UNSUPPORTED_MODEL / wasm_unavailable; resultado nulo; 2 requisições ao recurso afetado; retry Auto Python e crítico conservado, comparado ao Python explícito. |
| negative-missing_terminal | UNSUPPORTED_MODEL / wasm_unavailable; resultado nulo; 2 requisições ao recurso afetado; retry Auto Python e crítico conservado, comparado ao Python explícito. |
| cancel-retry | CANCELLED aceito após progresso 1; resultado nulo; retry na mesma sessão Rust composto e comparado ao oráculo Python. |
| CD | Fallback histórico main_method_uses_python_for_point_target: teacher/actor Python, terminal 2392 linhas e replay 4 linhas Rust; zero crédito principal ou C, paridade e crítico imutável. |
| CE | Fallback histórico main_method_uses_python_for_point_target: teacher/actor Python, terminal 2139 linhas e replay 4 linhas Rust; zero crédito principal ou C, paridade e crítico imutável. |

A primeira execução V2, [50971827301](https://github.com/kozttah/ControlLab_Web/actions/runs/50971827301/job/157358820999), obteve 23 regressões antigas e cinco novos casos aprovados; três negativas falharam na configuração do Playwright síncrono (instâncias aninhadas), e uma expectativa de teste confundiu o fallback híbrido auxiliar CD/CE com motor inteiramente Python. Não se tratou de falha matemática observada do caminho C. A revisão V3 alterou apenas escopo do fixture e asserções de fallback, com whitelist estrita dos auxiliares, mantendo as negativas e a exigência de zero crédito nativo principal para CD/CE. Os nove casos foram então executados integralmente no novo run.

## Decisão e limites

Integrar apenas os dois testes V3 e a configuração dos jobs D/G que prepara pin externo de fonte/árvore/manifesto e diretório vazio de evidência após o build oficial. Não alterar os comandos dos gates, preservar as regressões antigas e rejeitar corpus ausente/incompleto. **Não declarar aceite MAX11D, MAX20, COV15 ou qualificação de desempenho antes dos gates exigidos na main.** Não afrouxar o critério Auto nem atribuir suporte a D/E, treinamento conjunto, outros métodos ou outros alvos. O ZIP bruto de diagnóstico fica no artefato da execução; a [evidência numérica sanitizada](evidence/MAX_POINT_C/MAX11D_WORKER_DIAGNOSTIC.json) contém hashes verificáveis por caso e resultados sem registrar pesos ou IDs privados.
