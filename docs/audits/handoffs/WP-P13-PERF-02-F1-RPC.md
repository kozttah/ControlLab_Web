# WP-P13-PERF-02-F1-RPC · Handoff F1

Base: `7f4074918890f6767007281fc54f7fcc2acc5898` (WP01 aceito). Candidato F1 para verificação independente pela F9.

1. **Escopo.** Apenas fronteira RPC e testes da F1. Não há alterações científicas em RK4, VI, ator, LQR ou seleção de ações.
2. **Entrada canônica.** DTO JSON permanece inalterado. O argumento interno, nomeado e opcional `meshless_rust_kernels` da função `control_lab.core.rpc.dispatch` deve receber um mapeamento Python com duas funções chamáveis, `vi_fn` e `vjp_fn`, vindas do Worker após verificar módulo e ABI. Não é campo do envelope nem do payload. Falha de carga pode ser devolvida pelo Worker diretamente ou representada pela ausência desse argumento.
3. **Roteamento.** O crítico, o treino conjunto VI e o reajuste por snapshot encaminham o pedido explícito Rust e os kernels ao treinador. Python e automático continuam Python. Alvo terminal LQR e GPI não qualificam Rust no treino deste pacote. A bateria de diagnóstico permanece Python e é reportada como tal.
4. **Falhas.** Treino Rust explícito sem adaptador, com adaptador parcial, com perfil não suportado ou com zero operação Rust verificada não produz resultado de sucesso. Cancelamento mantém o código CANCELLED e libera o lock.
5. **Proveniência.** A disponibilidade indica o par de funções injetado; o despacho efetivo é calculado a partir dos contadores observados no relatório do treinador. O reajuste reporta rotulagem do crítico congelado separada do ator, sem contá-la como uma atualização da VI.
6. **Compatibilidade.** Seleção de motor não altera identidade da síntese ou assinatura do crítico. Snapshot validado pelo leitor canônico continua compatível. Nenhuma revisão de schema, tolerância ou fixture ouro.
7. **Testes de contrato.** Comando integral do pacote: `python -m pytest -q tests/unit/f1/test_rust_execution_contract.py tests/unit/f1/test_rust_meshless_rpc.py`, 17 testes aprovados. O adaptador instrumentado verifica as chamadas solicitadas e a propagação de resultados e erros pelo envelope público.
8. **Entrada operacional.** Testes cobrem preparação, crítico, treino conjunto, reajuste com o mesmo crítico assinado, automático, módulo ausente, dados do payload sem possibilidade de injetar funções e cancelamento antes/durante execução com liberação do lock.
9. **Limite de evidência.** Simulação do adaptador em CPython valida o contrato F1; não atesta carregamento Wasm, paridade numérica Rust, desempenho ou tráfego do Worker do site.
10. **Próxima frente.** A F7 implementará a ponte síncrona do Worker, sem redistribuir callbacks no JSON; a F9 deve auditar o candidato antes do aceite. A produção Rust real será medida em WP03/06/07.
