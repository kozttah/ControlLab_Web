# Manutenção do código da prévia 2.0

Esta revisão reúne implementações repetidas sem mudar os contratos RPC, os
algoritmos científicos ou os fluxos da interface. O código compartilhado fica
na frente que o utiliza, não em um módulo genérico de utilidades.

| Se você precisa mudar... | Comece por... | Permanece separado |
| --- | --- | --- |
| Dimensões, valores-padrão, premissas ou avaliação das matrizes simbólicas TS | [`fuzzy/_symbolic_plant.py`](../../control_lab/fuzzy/_symbolic_plant.py) | Derivação por setor, decomposição TPMT e interpolação FEMT |
| Empacotamento denso/esparso de desigualdades escalares do solver nativo | [`backends/_native_cones.py`](../../control_lab/optimization/backends/_native_cones.py) | Iteradores primal-dual e HSDE, critérios de parada e certificados |
| Reconhecimento de tokens das expressões LMI | [`lmi_expression_tokens.ts`](../../web/features/views/lmi_expression_tokens.ts) | Gramáticas e avaliações de compilação, `recover` e pertinências |
| Inversão de matrizes na aba LMI | [`lmi_matrix_inverse.ts`](../../web/features/views/lmi_matrix_inverse.ts) | Limites de ordem, políticas de validação e diagnósticos dos chamadores |

A ordem da matriz de planta empacotada é `[A B Bw; C D Dyw; Cz Dzu Dzw]`.
Um canal ausente só ocupa um bloco de zeros se as dimensões da perturbação ou
das saídas de desempenho forem conhecidas a partir dos demais canais.
A ordem declarada dos limites continua determinando a ordem das premissas.
No lado Web, compartilhar o scanner não torna as três linguagens equivalentes:
por exemplo, `;` e a célula de simetria `*` pertencem à compilação matricial,
não ao avaliador de pertinências.

## Como verificar

- `python -m pytest tests/unit/f5 tests/unit/f6`: modelagem TS e solvers.
- `npm --prefix web test`: DSL, recuperação, pertinências e integração Web.
- `python scripts/check_python_format.py`: nenhuma nova dívida de formatação.

Para uma próxima rodada, a ordem de prioridade é separar a montagem da UI
das operações científicas nas bancadas TS/LMI e reduzir a lógica repetida
entre os caminhos real e simulado da ponte Worker. Nesses dois casos, convém
primeiro congelar o comportamento com testes de integração. Arquivos grandes
não são, por si só, razão para criar novas abstrações.
