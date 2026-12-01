# WP-PDC12-01-F9-PATHVIEW-ODE-PROBE — Qualificação inicial do PathView

A F9 construiu um caso fixo de regulação TS/PDC com duas regras, dois estados e pesos que variam ao longo da trajetória. As matrizes de planta e os ganhos dependem da regra. A prova usa o conversor original do PathView 0.21.0, o registro oficial de ODE e Scope e a simulação no PathSim 0.31.0. O oráculo independente expande os termos cruzados em duas equações escalares e integra por DOP853 no SciPy.

## Evidência

| Sinal | Amostras em cada estado | Erro absoluto máximo |
| --- | ---: | ---: |
| Negativo | 501 | 4,611 × 10⁻¹² |
| Positivo | 501 | 2,005 × 10⁻¹² |

O limite pré-definido foi 10⁻⁶. A simulação usa RKCK54, passo fixo de 1 ms e duração de 0,5 s. O ensaio registra posições e índices das duas conexões e verifica a variação efetiva das premissas dentro do domínio. Para repetir, use o ambiente de scripts/requirements-pathview.lock com pytest e execute `python -m pytest tests/e2e/test_phase12_pathview_pdc_prototype.py -qs`.

## Checklist do Apêndice E

| # | Evidência |
| --- | --- |
| 1 | O ensaio valida o subconjunto do formato .pvm 1.0.0 consumido pelo conversor externo, sem exigir um RPC novo para o protótipo. |
| 2 | Asserções verificam versões, parâmetros de blocos, dimensões, amostras, domínio e erro por sinal. |
| 3 | O caso de qualificação antecede o exportador TS/PDC de produção. |
| 4 | Equações escalares e DOP853 fornecem uma referência separada do callback matricial e do PathSim. |
| 5 | A prova fica nos testes de integração da F9 e usa dados próprios. Fixtures e tolerâncias preexistentes seguem íntegras. |
| 6 | A execução ocorre no runtime externo alvo, CPython/PathView/PathSim. O aceite pelo fluxo Pyodide pertence à auditoria do produto. |
| 7 | Os ensaios usam o formato externo 1.0.0 e o registro da versão fixada. |
| 8 | A tabela registra o erro e o número de amostras para os dois sinais. O teste recompõe o arquivo do ensaio e o converte de forma reproduzível. |
| 9 | A evidência qualifica o bloco e o conversor para o protótipo. |
| 10 | O plano da Fase 12 registra o escopo e exige ensaio posterior com download e abertura na interface oficial do PathView. |

## 5. Assinatura da auditoria

- **Veredito F9**: accepted
- **Revisor independente**: F9 (integração)
- **Commit SHA auditado**: 63a97bf0ae3fa2e053d2ada9cdecf332e7c74c0f (base do ensaio inicial)
- **Data (UTC)**: 2026-12-01
