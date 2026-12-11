# Handoff F9 — WP-V2-P02-01-F9-ORACLES

Congelamento da referência independente pré-motor; não constitui aceite de síntese, paridade ou navegador. Os dados não foram retirados de código, políticas ou arquivos privados.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Três arquivos, todos nos caminhos autorizados de fixtures, oráculos e documentação de auditoria F9. |
| 2. | Catálogo semântico de falhas: ponto fora do domínio, alvo sem nó, custo não positivo ou não finito e limites invertidos. Não define códigos RPC. |
| 3. | Solução de tempo mínimo analítica, passo e quadratura resolvidos em racionais, referência fina validada contra fórmula fechada. |
| 4. | Cinco pontos fora dos nós tanto finos quanto grossos, erro de referência fino abaixo de 0,003 e menor que o grosso em todos os pontos. Critério adaptativo definido separadamente, sem afirmar cota de erro. |
| 5. | Tolerâncias absolutas e casos congelados antes do motor; o teste de custo separa esquerda, direita, ponto médio e trapezoidal. Nenhum ajuste de fixture, tolerância ou teste de outra bancada. |
| 6. | Navegador, operabilidade offline, cancelamento e recuperação especificados para aceite posterior no build real; não ensaiados neste pacote. |
| 7. | Nenhum produto, mudança de contrato de transporte/persistência, arquivo privado ou dependência no motor. Alvo pontual analítico não implica o mesmo tempo para alvo com largura. |
| 8. | python -m pytest -q tests/oracles/test_optimal_control_oracles.py: cinco testes passaram sem skips. git diff --check limpo. |
| 9. | Fixture sintética de carga 5D separa 3.125 nós de 101^5 para recusa; um único vetor float32 já supera 2 GB no caso maior. Picos e tempos são métricas futuras, não resultados. |
| 10. | A partir da referência congelada, F6 verifica transporte, Bellman e refinamento; F9 confronta as saídas produzidas e as jornadas, sem dar aceite antecipado. |

## 5. Registro da revisão

- Revisor independente: F9 (referência independente antes das frentes produtoras).
- Commit SHA auditado: a6543ae450aff1b352442e97dcb6408c818369c6.
- Base: bfd6b3b (aceite local da Fase 1).
- Data (UTC): 2026-12-11.
- Veredito F9: accepted.
