# WP-MNT17-06-F5-OBSERVER · Parecer F9 sobre refatoração do observador TS

**Decisão: `accepted`**, no escopo da refatoração, sem mudar o método de síntese ou reabrir gates de produto.
**Commit SHA auditado:** `51a9868121222782acc686231372af127fa98456`.
**Revisor independente:** F9. **Data (UTC):** 2026-12-11.

## Escopo e limites

O candidato separa a preparação da base medida, vértices, validação e simulação. A fachada pública continua orquestrando os métodos existentes. O conjunto dos 37 nós AST de definição no topo (funções e classes, com corpos, anotações e decoradores) é idêntico ao da base, excetuando posição no arquivo. A classe e funções movidas conservam seus imports públicos; seus nomes internos de módulo para introspecção refletem o novo local. O aceite cobre API e persistência declarativa do projeto, não serialização Python privada ou nova prova de estabilidade.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. Escopo e ownership | Seis arquivos modificados; todos em `control_lab/fuzzy/` ou `tests/unit/f5/`. Nenhum contrato, oráculo independente, gate ou arquivo de estado modificado no candidato. |
| 2. Requisitos | Base de premissas, vértices, diagnósticos e simulação movidos para módulos privados coesos; síntese continua na fachada. AST das 37 definições é idêntico antes/depois. |
| 3. API e dimensões | Importações públicas pelo pacote e pela fachada permanecem compatíveis. Verificação independente: dois estados, uma saída, índices medido `(0,)` e não medido `(1,)`, vértices de estado 2×2 somente na coluna não medida e de saída 1×2. |
| 4. Evidência independente | Vértices DMVT conferidos contra produto cartesiano dos extremos calculado fora do produto; erro de estimação conferido contra a solução analítica `[exp(-4t), -3 exp(-3t)]`, com desvio máximo de 8,11×10⁻⁹. |
| 5. Testes positivos | Aceite exato `python -m pytest tests/unit/f5/ -q`: 167 passaram; cobre setor, TPMT e FEMT, premissas medidas e não medidas, DMVT, fatoração gradiente e modos de integração de simulação já suportados. |
| 6. Testes negativos | Ganho com dimensão incompatível é rejeitado; caso de ganho de entrada não mensurado fora do perfil continua recusado. O verificador AST do pacote F9-ERRORS contou 32 capturas abrangentes em toda a árvore e nenhuma nova ou modificada. |
| 7. Tolerâncias e dados | Nenhuma alteração em algoritmo, tolerância numérica, fixture ou dado externo; caso analítico local reproduzido sem reutilizar saídas do código. |
| 8. Build e navegador | Build local verificado para 46 ativos. Chromium real: 2 E2E passaram em 63,37 s, composição PDC + observador no Workspace e controlador dinâmico não linear executado pelo Worker. Não é benchmark de desempenho. |
| 9. Limitações | Refatoração estritamente conservadora: desempenho em outros navegadores, bibliotecas privadas e novos perfis de controle não são objeto de aceite. |
| 10. Rastreabilidade | SHA do candidato acima; `git diff --check HEAD^ HEAD` e Ruff nos arquivos editados sem apontamentos. Evidência limitada à F5 e ao pacote indicado. |

**Integração com F1:** a fachada reexporta explicitamente o mesmo helper de pesos completos utilizado pela operação RPC de simulação. A revisão confirmou apenas dois imports privados no consumidor, ambos preservados. O novo caso cruzado usa quatro regras da planta, duas regras medidas do observador e verifica 21 comandos contra a lei analítica, com erro absoluto até `1e-12`; mypy e os testes dos RPCs da Fase 15 passaram.
