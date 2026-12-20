# Handoff F7 para F9: WP-P13-PERF-03-F7-WASM

**Decisão F7: candidato a revisão independente.** Base: `46301855897e8b00017b28c164305c3a0ab6ff03`.

O Worker que despacha o RPC Pyodide abre uma sessão Wasm apenas para PREPARE/TRAIN sem malha em Rust explícito. O dicionário Python de callbacks entra como argumento interno; nenhum dado do problema é interpretado como código. O adaptador Python constante valida e transfere o grafo uma vez. Cada callback adquire e libera vistas NumPy síncronas. O Rust recebe blocos de até 256 linhas, usando a mesma arena alocada por solicitação. A seleção Python e Automático conservador mantém a rota anterior. Módulo indisponível não instala callbacks; o RPC F1 informa indisponibilidade no PREPARE e recusa treino explícito, sem invocar treino Python. O endereço parte da URL do Worker e preserva `/preview/`. A saída encerra a sessão, libera a arena e destrói os proxies.

## Checklist do Apêndice E

| Item | Evidência |
|---|---|
| 1 | Apenas Worker, testes F7 e este handoff foram modificados. |
| 2 | Nenhum campo novo no JSON RPC, pesos ou arquivo de projeto. |
| 3 | ABI antiga permanece disponível; ambas as funções novas são chamadas de fato no teste do módulo compilado. |
| 4 | Dimensões, comprimentos, dt e subpassos conferidos; grafo validado antes da primeira transferência. |
| 5 | Teste analítico de integração e derivadas em 257 linhas, incluindo a transição entre blocos. |
| 6 | Memória scratch tem tamanho limitado por bloco; as vistas são renovadas após eventual crescimento. |
| 7 | Cancelamento checado entre blocos, vistas liberadas inclusive por exceção, encerramento da sessão idempotente. |
| 8 | PREPARE/TRAIN sem capacidade não recebem callbacks e seguem as regras do contrato F1 para escolha forçada. |
| 9 | Typecheck, despacho Rust legado, suíte F7 (135 testes) e teste dedicado passaram. |
| 10 | Não se trata de validação de desempenho nem de qualificação do modo Automático. |
