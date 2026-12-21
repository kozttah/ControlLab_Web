# Handoff — WP-P13-MAX-05-F9-GPI-GN-GATE

## Escopo
Medição comparativa pública do Worker para a propagação RK4 em lotes do Gauss–Newton convencional. A referência A é a MAX03 `cfc7bfd`, sem ativação do lote; a B é o código MAX04 `772d565` com atestado em `5945054`. Não se mede ou ativa proposta Gauss–Newton inteiramente nativa, outro perfil, ou mudança de Automático.

## Checklist de aceite

| Item | Evidência |
| --- | --- |
| 1 | Patch R2 SHA-256 `3f8bbbff18b4beb67efa555b14f27e7d7fb2620dd62106bd9d2f1875dec09deb` reproduziu árvore `28420627d1b5340be7bebb83e10fdd7925129e1b`. |
| 2 | A F9 verificou atestado MAX04 e os 48 ativos de cada revisão byte a byte. Ambos usam o mesmo Wasm. |
| 3 | Corpus SHA-256 `bdf2a913d66599edb6841d0ea92f92050accfa69172b6cf6ac1d185b2e020f41`: 50 pares aquecidos AB/BA, 40 braços frios, 40 sondagens RSS/PSS e 20 controles Auto. |
| 4 | Python é referência separada. Paridade por perna/estágio (pesos, ações, traços, diagnóstico e estados) preservada, sem selecionar só ensaios vantajosos. |
| 5 | Contadores medem estêncil/tentativa, lote e rechecagem real sem dupla contagem; diagnóstico embutido point é Python e não recebe crédito Rust. |
| 6 | Corpus fail-closed testado com quatro mutantes. IDs de execução anonimizados; números e indicadores preservados. |
| 7 | A F9 reproduziu seis testemunhos no Chromium e mais um 404 point real isolado, conferiu Ruff e formato. Não repetiu cronômetro. |
| 8 | No GN-on caixa, 12×4 e 20×4 têm medianas 4,508× e 5,201× contra Python. Somente esses dois perfis passam triagem numérica incremental. |
| 9 | Caixa 6×2 mediana 1,794×, mínimo 1,257×, limítrofe; os pontos com GN continuam abaixo de Python. Cold, RSS/PSS, IQR e ND estão no relatório; GN-off é controle. |
| 10 | Nenhuma promoção, alteração de roteamento ou extrapolação por família/dispositivo. Novo gate de proposta GN completa continua pendente. |

## 5. Revisão independente

- Revisor independente: F9, distinto da autoria do corpus e do código do motor.
- Commit SHA auditado: f894056c6d4fb7f89c3b199ba02e41c6c900ee31
- Data (UTC): 2026-12-21.
- Veredito F9: accepted para publicação da evidência na árvore exata R2, não para fechamento do COV15 ou da fase.
