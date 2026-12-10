# ControlLab Web 2.0 — Frente O: controle ótimo harmônico

**Proposta v0.1.** Piloto didático para sistemas pequenos, inspirado no [artigo e exemplos de referência](https://arxiv.org/abs/2403.16859v4). Começar com **uma política monoobjetivo**, para dimensionar custo e memória sem manter população evolutiva. CPI com múltiplos pesos, MEPI e frente de Pareto ficam como extensão posterior, não como requisito da primeira bancada.

## Fluxo piloto

Galeria → modelo permitido → limites de estado e ação, alvo, passo e custo → prévia de nós/ações e estimativa de memória → executar/cancelar no Worker → mostrar valor, política, histórico do resíduo e parada → acompanhar x(t) e u(t) em malha fechada → salvar um ensaio reproduzível no Workspace. Usar catálogo de dinâmicas ou representação declarativa validada, sem executar Python/JS fornecido em texto. Usar problema analítico 1D, um caso didático 2D e um teste até 5D para estabelecer a faixa real; não prometer 5D para qualquer discretização.

## Orçamento e precisão

- Aplicar **dois limites simultâneos**: dimensão no máximo 5 (incluindo estados adicionais) e orçamento de nós/ações por perfil, calculado antes de alocar. O produto de nós dos eixos e o número de ações determinam o porte do grid; nem um limite dimensional nem um número de nós sozinho basta.
- Meta máxima de laboratório: **pico total atribuível à página e aos Workers inferior a 2 GB decimais**, medido em navegadores suportados. Registrar também o pico incremental da bancada e distingui-lo do tamanho da memória linear Wasm. Aprovar teto operacional menor, com margem e perfil móvel separado após medir. Incluir cópias JS/Python, tabela de vizinhos/pesos, valores/políticas velha e nova, trajetórias e temporários. Recusar antes da alocação, com diagnóstico e sugestão de resolução menor. Não prometer que todo dispositivo comporta o teto.
- Começar com grid cartesiano, possivelmente não uniforme. Usar avaliação monolítica, sem DDM ou troca com disco no piloto. Distinguir resíduo da avaliação, melhora/estagnação de política, erro fora dos nós e chegada em malha fechada. Não declarar uma política ótima quando apenas a avaliação interna parou. Casos saturados ou sem alvo alcançável devem aparecer no diagnóstico.
- Validar usando mesma malha, custo e regras de parada em referência Python e navegador, sem carregar soluções salvas do MATLAB. Verificar ao menos casos analíticos positivos e inválidos, limite de memória, cancelamento durante execução e repetição sem alteração de estado. Não exigir Numba no navegador para o piloto.
- Em etapa posterior, avaliar exportação por índices/quantização e HOSVD em grades de produto. Compressão pós-síntese não reduz o custo de encontrar a política. Não importar código, tabelas ou artefatos privados do `pesquisa` para o projeto público sem licença e autorização específicas.

**Saída da prova de conceito:** relatório com maior combinação efetivamente testada (dimensão, nós e ações), tempo frio/quente, pico de memória, erro e cenário reproduzível, além de limites recomendados por perfil. Até isso ser aceito pela F9, a função permanece experimental.
