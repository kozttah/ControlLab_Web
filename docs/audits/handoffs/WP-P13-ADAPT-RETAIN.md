# Parecer F9 · WP-P13-ADAPT-RETAIN

Correção adicional ao uso de malha adaptativa até o orçamento. Quando Howard não converge em um nível mais fino, o solver devolve a última política estacionária já validada, identifica o nível rejeitado e mantém o resultado adaptativo parcial. Se o primeiro nível não converge, não há política anterior nem token de simulação. Erros de entrada e cancelamento não retornam token. Os limites de memória e de tamanho continuam intactos.

## Checklist do Apêndice E

| Item | Evidência |
|---|---|
| 1 | Contrato representa separadamente o nível da política e o nível rejeitado. |
| 2 | Trabalho do nível rejeitado continua no histórico; snapshot contabiliza a política que serve o rollout. |
| 3 | Contorno histórico leva a uma política válida com 521 nós e chegada em 0,5 s, idêntica ao limite de quatro níveis. |
| 4 | F9 independente reproduziu Python e Auto nativo, além de quatro jornadas Chromium sem mudar o teste histórico. |
| 5 | Mudanças segregadas em F1 e F6 e seus testes, sem alteração de UI ou workflow. |
| 6 | Build fresco com Wasm COV11, 4/4 Chromium; árvore final formatada equivalente por AST e F1/F6 8/8. |
| 7 | Nível inicial parcial, erro tipado e cancelamento não geram token; compatibilidade de arquivos preservada. |
| 8 | Caso de 808 nós volta ao nível 4, preservando custo, política, trajetória e a causa de iteração limite. |
| 9 | Limite de RAM não é elevado; a estimativa reserva também os arrays da política retida. |
| 10 | Não é promessa de convergência do nível rejeitado, tolerância externa satisfeita, ou medição de RSS. |

## 5. Revisão independente

- Revisor independente: F9, separado dos autores F1 e F6.
- Commit SHA auditado: 84aa5fe54377245e88409467b3dca1dd625279c3, árvore 0f9b1b4bd99a67f080c76f945e35d2802f063908 idêntica à de 38f85cf1a47089afb942699fb9c4994c4de5617a.
- Data (UTC): 2026-12-21.
- Veredito F9: accepted para preservação da última política válida e recuperação do teste histórico, pendente de CI remoto para a prévia.
